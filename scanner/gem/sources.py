"""Where bids come from: the live portal (Playwright) or saved fixtures. Both have the same three methods."""

from __future__ import annotations

import io
import json
import logging
import math
import random
import re
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlparse

from ..config import Settings
from ..models import Bid
from .parse import detect_block, parse_html, parse_json, portal

log = logging.getLogger("scanner.gem")


class Blocked(Exception):
    """GeM refused the visit. Never retried: repeating it makes a block last longer."""

    def __init__(self, reason: str, captcha: bool = False):
        super().__init__(reason)
        self.captcha = captcha


class PortalError(Exception):
    """The portal did not give a usable answer after every retry."""


@dataclass
class Search:
    query: str = ""
    scope: str = "open"  # open or closed
    end_from: str = ""  # yyyy-mm-dd, filters on bid end date
    end_to: str = ""

    def state(self) -> tuple[dict, dict]:
        p = portal()
        closed = self.scope == "closed"
        return (
            {"searchBid": self.query, "searchType": "fullText"},
            {
                "bidStatusType": p["status_closed" if closed else "status_open"],
                "byType": "all",
                "highBidValue": "",
                "byEndDate": {"from": self.end_from, "to": self.end_to},
                "sort": p["sort_closed" if closed else "sort_newest"],
            },
        )


@dataclass
class PageResult:
    bids: list[Bid]
    total: int
    rejected: int = 0
    via: str = "json"

    @property
    def page_count(self) -> int:
        return math.ceil(self.total / portal()["page_size"])


class LiveGem:
    """Drives the real listing page and reads the JSON it receives.

    It calls the page's own loadBids() instead of rebuilding the request, so the session cookie,
    CSRF token and firewall checks stay the browser's business.
    """

    def __init__(self, s: Settings, artifacts: Path):
        self.s, self.artifacts, self._shots = s, artifacts, 0
        self._last_request = 0.0

    # ---- lifecycle
    def __enter__(self) -> LiveGem:
        from playwright.sync_api import sync_playwright

        s = self.s
        self._pw = sync_playwright().start()
        try:
            launch: dict = {"headless": s.headless}
            if s.browser_channel:
                launch["channel"] = s.browser_channel
            if s.proxy_url:
                launch["proxy"] = {"server": s.proxy_url}
                if s.proxy_username:
                    launch["proxy"] |= {"username": s.proxy_username, "password": s.proxy_password}
            self._browser = self._pw.chromium.launch(**launch)
            # One consistent visitor per run. Changing headers mid-session looks odd and breaks GeM's cookies.
            width, height = random.choice([(1366, 768), (1440, 900), (1536, 864), (1920, 1080)])
            ctx: dict = {
                "viewport": {"width": width, "height": height},
                "locale": "en-IN",
                "timezone_id": "Asia/Kolkata",
                "extra_http_headers": {
                    "Accept-Language": random.choice(["en-IN,en;q=0.9", "en-IN,en-GB;q=0.9,en;q=0.8", "en-IN,en;q=0.9,hi;q=0.7"])
                },
            }
            if s.user_agents:
                ctx["user_agent"] = random.choice(s.user_agents)
            self._context = self._browser.new_context(**ctx)
            self._page = self._context.new_page()
            self._page.set_default_timeout(s.page_timeout * 1000)
            self._with_retry("open the bid listing", self._open)
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *_) -> None:
        for name in ("_browser", "_pw"):
            obj = getattr(self, name, None)
            if obj:
                try:
                    obj.close() if name == "_browser" else obj.stop()
                except Exception:  # noqa: BLE001 - closing must not hide the real error
                    pass

    # ---- politeness and retries
    def _wait_turn(self) -> None:
        gap = random.uniform(self.s.min_delay, self.s.max_delay)
        time.sleep(max(0.0, self._last_request + gap - time.monotonic()))
        self._last_request = time.monotonic()

    def _with_retry(self, what: str, fn):
        for attempt in range(1, self.s.max_retries + 1):
            try:
                self._wait_turn()
                return fn()
            except Blocked:
                self.save_debug("blocked")
                raise
            except Exception as e:  # noqa: BLE001 - Playwright raises many types; all get the same treatment
                log.warning("could not %s (try %d of %d): %s", what, attempt, self.s.max_retries, first_line(e))
                self.save_debug("retry" if attempt < self.s.max_retries else "failed")
                if attempt == self.s.max_retries:
                    raise PortalError(f"could not {what}: {first_line(e)}") from e
                time.sleep(self.s.backoff_base * 2 ** (attempt - 1) * random.uniform(0.8, 1.2))
                if fn != self._open:
                    self._try_reopen()

    def _try_reopen(self) -> None:
        """A fresh page gets a fresh token. If this fails the next attempt will report it."""
        try:
            self._open()
        except Blocked:
            self.save_debug("blocked")
            raise
        except Exception as e:  # noqa: BLE001
            log.warning("reopening the listing failed: %s", first_line(e))

    # ---- pages
    def _open(self) -> None:
        cfg = portal()
        resp = self._page.goto(self.s.base_url + cfg["listing_path"], wait_until="domcontentloaded")
        # The firewall's own check runs first and reloads the page, so wait for bids, not for "load".
        try:
            self._page.wait_for_selector(cfg["dom"]["ready"], state="attached")
        except Exception:
            self._raise_if_blocked(resp.status if resp else None)
            raise
        self._ui_page = 1

    def _raise_if_blocked(self, status: int | None) -> None:
        html = self._page.content()
        has_listing = self._page.query_selector(portal()["dom"]["ready"]) is not None
        if hit := detect_block(status, html, has_listing):
            raise Blocked(*hit)

    def fetch(self, search: Search, page: int = 1) -> PageResult:
        what = f"read page {page} of {search.scope} bids" + (f' for "{search.query}"' if search.query else "")
        return self._with_retry(what, lambda: self._fetch(search, page))

    def _fetch(self, search: Search, page: int) -> PageResult:
        cfg = portal()
        is_data = lambda r: r.request.method == "POST" and urlparse(r.url).path == cfg["data_path"]  # noqa: E731
        with self._page.expect_response(is_data) as info:
            self._trigger(search, page)
        resp = info.value
        body = resp.text()
        try:
            payload = json.loads(body)
        except ValueError:
            if hit := detect_block(resp.status, body, False):
                raise Blocked(*hit) from None
            payload = None
        if payload is None and resp.status >= 500:
            raise PortalError(f"GeM answered with HTTP {resp.status}")
        if resp.status in cfg["block"]["statuses"]:
            raise Blocked(f"GeM answered with HTTP {resp.status}")
        try:
            if payload is None:
                raise ValueError("reply was not JSON")
            bids, total, rejected = parse_json(payload, self.s.base_url)
            return PageResult(bids, total, rejected)
        except ValueError as e:
            log.warning("JSON not usable (%s); reading the page instead", e)
            return self._read_dom()

    def _trigger(self, search: Search, page: int) -> None:
        fn = portal()["page_function"]
        param, flt = search.state()
        if self._page.evaluate("fn => typeof window[fn] === 'function'", fn):
            self._page.evaluate(
                "([fn, param, filter, page]) => { window.param = param; window.filter = filter;"
                " window.currentPage = page; window[fn](page); }",
                [fn, param, flt, page],
            )
            return
        # loadBids is gone: use the search box and the Next link, which reach open bids only.
        dom = portal()["dom"]
        if search.scope != "open":
            raise PortalError(f"{fn}() is missing from the page, so closed bids cannot be searched")
        if page == 1:
            self._page.fill(dom["search_input"], search.query)
            self._page.click(dom["search_button"])
        else:
            if page != self._ui_page + 1:
                raise PortalError(f"{fn}() is missing from the page, so page {page} cannot be opened directly")
            self._page.click(dom["next_page"])
        self._ui_page = page

    def _read_dom(self) -> PageResult:
        self._page.wait_for_selector(portal()["dom"]["ready"], state="attached")
        bids, total = parse_html(self._page.content(), self.s.base_url)
        if not bids:
            raise PortalError("neither the JSON nor the page could be read; see docs/SELECTORS.md")
        return PageResult(bids, total if total is not None else len(bids), via="dom")

    # ---- documents
    def pdf_text(self, bid: Bid) -> str:
        """Text of the bid document plus the GeM-hosted files it links to (ATC, specification)."""
        text, links = self._pdf(bid.url)
        for link in links[: portal()["pdf_links_max"]]:
            try:
                text += "\n" + self._pdf(link)[0]
            except Blocked:
                raise
            except Exception as e:  # noqa: BLE001 - an attachment is a bonus, the main document counts
                log.info("skipped a file linked from %s: %s", bid.bid_number, first_line(e))
        return text

    def _pdf(self, url: str) -> tuple[str, list[str]]:
        self._wait_turn()
        resp = self._context.request.get(url, timeout=self.s.page_timeout * 1000)
        if resp.status in portal()["block"]["statuses"]:
            raise Blocked(f"GeM answered with HTTP {resp.status} for a bid document")
        limit = self.s.pdf_max_mb * 1024 * 1024
        if int(resp.headers.get("content-length") or 0) > limit:
            raise PortalError("document is larger than PDF_MAX_MB")
        data = resp.body()
        if not data.startswith(b"%PDF") or len(data) > limit:
            if not data.startswith(b"%PDF") and (hit := detect_block(resp.status, data[:200_000].decode("utf-8", "ignore"), False)):
                raise Blocked(*hit)
            raise PortalError("not a readable PDF")
        return read_pdf(data, url)

    # ---- evidence
    def save_debug(self, label: str) -> None:
        self._shots += 1
        if self._shots > 12 or not hasattr(self, "_page"):
            return
        self.artifacts.mkdir(parents=True, exist_ok=True)
        base = self.artifacts / f"{self._shots:02d}-{label}"
        try:
            base.with_suffix(".html").write_text(self._page.content(), "utf-8")
            self._page.screenshot(path=str(base.with_suffix(".png")), timeout=10_000)
        except Exception as e:  # noqa: BLE001
            log.info("could not save debug files: %s", first_line(e))


def read_pdf(data: bytes, base_url: str) -> tuple[str, list[str]]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    text, links = [], []
    wanted, skip = re.compile(portal()["pdf_links"], re.I), re.compile(portal()["pdf_links_skip"], re.I)
    for page in reader.pages[:80]:
        text.append(page.extract_text() or "")
        for ref in page.get("/Annots") or []:
            try:
                uri = ref.get_object().get("/A", {}).get("/URI")
            except Exception:  # noqa: BLE001 - malformed link in someone else's PDF
                continue
            if not uri:
                continue
            link = urljoin(base_url, str(uri))
            u = urlparse(link)
            on_gem = u.scheme == "https" and (u.hostname or "").endswith(".gem.gov.in")
            if on_gem and wanted.search(link) and not skip.search(link) and link not in links:
                links.append(link)
    return "\n".join(text), [x for x in links if x != base_url]


class FixtureGem:
    """Replays saved GeM replies. File names: {open|closed}_{query}_p{page}.json or .html"""

    def __init__(self, s: Settings, artifacts: Path):
        self.s = s
        if not s.fixture_dir.is_dir():
            raise SystemExit(f"FIXTURE_DIR not found: {s.fixture_dir}")

    def __enter__(self) -> FixtureGem:
        return self

    def __exit__(self, *_) -> None:
        pass

    def fetch(self, search: Search, page: int = 1) -> PageResult:
        slug = re.sub(r"[^a-z0-9]+", "-", search.query.lower()).strip("-") or "all"
        base = self.s.fixture_dir / f"{search.scope}_{slug}_p{page}"
        if (f := base.with_suffix(".json")).exists():
            bids, total, rejected = parse_json(json.loads(f.read_text("utf-8")), self.s.base_url)
            return PageResult(bids, total, rejected)
        if (f := base.with_suffix(".html")).exists():
            bids, dom_total = parse_html(f.read_text("utf-8"), self.s.base_url)
            return PageResult(bids, dom_total if dom_total is not None else len(bids), via="dom")
        return PageResult([], 0)

    def pdf_text(self, bid: Bid) -> str:
        f = self.s.fixture_dir / "pdf" / f"{bid.gem_id}.txt"
        if not f.exists():
            raise PortalError("no fixture for this document")
        return f.read_text("utf-8")


def first_line(e: BaseException) -> str:
    return (str(e).strip().splitlines() or [type(e).__name__])[0][:300]


def open_source(s: Settings, artifacts: Path):
    return LiveGem(s, artifacts) if s.scrape_mode == "live" else FixtureGem(s, artifacts)
