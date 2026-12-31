"""One scan, start to finish: search, match, store, export."""

from __future__ import annotations

import logging
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

from .config import Settings
from .gem.parse import portal
from .gem.sources import Blocked, PortalError, Search, first_line, open_source
from .matching import Matcher
from .models import IST, Bid, Coverage, Run, Tender, iso, parse_iso, status_for, utcnow
from .storage.base import Store, export

log = logging.getLogger("scanner")


class OutOfTime(Exception):
    pass


class Scan:
    def __init__(self, s: Settings, store: Store, run_dir: Path, run_id: str, now: datetime | None = None,
                 matcher: Matcher | None = None, source_factory=open_source, dry_run: bool = False):
        self.s, self.store, self.run_dir, self.dry_run = s, store, run_dir, dry_run
        self.now = now or utcnow()
        self.matcher = matcher or Matcher()
        self.source_factory = source_factory
        self.run = Run(run_id=run_id, started_at=iso(self.now), mode=s.scrape_mode)
        self.cutoff = self.now - timedelta(days=s.lookback_days)
        self.cov = Coverage(lookback_days=s.lookback_days, cutoff_date=self.cutoff.astimezone(IST).date().isoformat())
        self.open: dict[str, Bid] = {}
        self.closed: dict[str, Bid] = {}
        self.deadline = time.monotonic() + s.max_run_minutes * 60

    # ---- reading GeM
    def _page(self, src, search: Search, page: int):
        if time.monotonic() > self.deadline:
            raise OutOfTime
        r = src.fetch(search, page)
        self.cov.pages_scraped += 1
        self.cov.dom_fallback_pages += r.via == "dom"
        self.cov.rejected_records += r.rejected
        (self.open if search.scope == "open" else self.closed).update({b.bid_number: b for b in r.bids})
        return r

    def _search_all(self, src, search: Search) -> bool:
        """Reads every page of one keyword search. Returns True if nothing was left out."""
        entry = {"query": search.query, "scope": search.scope, "reported": None, "parsed": 0, "complete": False}
        self.cov.searches.append(entry)
        page = 1
        while True:
            r = self._page(src, search, page)
            entry["reported"] = r.total
            entry["parsed"] += len(r.bids)
            if page >= r.page_count:
                entry["complete"] = True
                return True
            if page >= self.s.search_max_pages:
                self.cov.notes.append(
                    f'Search "{search.query}" ({search.scope}) stopped at page {page} of {r.page_count}.'
                )
                return False
            page += 1

    def _sweep_newest(self, src) -> None:
        """Newest open bids, read in full. Supplies PDF candidates and catches text GeM's search misses."""
        for page in range(1, self.s.max_pages + 1):
            r = self._page(src, Search(), page)
            self.cov.active_bids_reported = r.total
            if page >= r.page_count:
                return

    def _lookback(self, src, state: dict) -> None:
        if self.s.lookback_mode == "off":
            return
        start = self.cutoff
        done = parse_iso(state.get("lookback_done_at"))
        # Re-read only what may have closed since the last full pass, with three days to spare
        if self.s.lookback_mode == "auto" and done and state.get("lookback_terms") == self._terms():
            start = max(start, done - timedelta(days=3))
        frm, to = (d.astimezone(IST).date().isoformat() for d in (start, self.now))
        self.cov.lookback_from, self.cov.lookback_complete = frm, False
        results = [
            self._search_all(src, Search(q, "closed", frm, to)) for q in self.matcher.portal_queries()
        ]
        self.cov.lookback_complete = all(results)
        if self.cov.lookback_complete:
            state["lookback_done_at"], state["lookback_terms"] = iso(self.now), self._terms()

    def _terms(self) -> list[str]:
        return sorted(self.matcher.portal_queries())

    def _scan_pdfs(self, src, state: dict) -> None:
        wanted = re.compile(portal()["pdf_candidates"], re.I)
        seen: dict = state.setdefault("pdf_seen", {})
        for number in [n for n, d in seen.items() if d < self.cov.cutoff_date]:
            del seen[number]
        for bid in list(self.open.values()):
            if self.cov.pdfs_scanned + self.cov.pdfs_failed >= self.s.pdf_max_per_run:
                self.cov.notes.append(f"PDF reading stopped at the limit of {self.s.pdf_max_per_run}.")
                return
            if bid.bid_number in seen or self._match(bid) or not wanted.search(bid.description):
                continue
            if time.monotonic() > self.deadline:
                raise OutOfTime
            try:
                bid.pdf_text = src.pdf_text(bid)
                self.cov.pdfs_scanned += 1
            except Blocked:
                raise
            except Exception as e:  # noqa: BLE001 - one bad document must not end the run
                self.cov.pdfs_failed += 1
                log.info("could not read the document for %s: %s", bid.bid_number, first_line(e))
            seen[bid.bid_number] = self.now.astimezone(IST).date().isoformat()

    def _collect(self, state: dict) -> None:
        with self.source_factory(self.s, self.run_dir) as src:
            for q in self.matcher.portal_queries():
                self._search_all(src, Search(q))
            self._sweep_newest(src)
            self._lookback(src, state)
            if self.s.scan_pdf_specs:
                self._scan_pdfs(src, state)

    # ---- matching and storing
    def _match(self, b: Bid):
        return self.matcher.match(
            title=b.title, description=b.description, department=b.department_text, pdf_spec=b.pdf_text
        )

    def _in_window(self, start: datetime | None, end: datetime | None) -> bool:
        return any(d and d >= self.cutoff for d in (start, end)) or not (start or end)

    def _merge(self, known: dict[str, Tender]) -> list[str]:
        new = []
        # open last: if a bid is in both lists, the open record is the current one
        for b in {**self.closed, **self.open}.values():
            m, old = self._match(b), known.get(b.bid_number)
            if not m and not old:
                continue
            if not self._in_window(b.start, b.end):
                continue
            t = old or Tender(b.bid_number, b.url, b.title, first_seen_at=iso(self.now), first_seen_run=self.run.run_id)
            t.url, t.title, t.description = b.url, b.title or b.description[:100], b.description
            t.department, t.ministry, t.quantity = b.department, b.ministry, b.quantity
            t.parent_bid_number, t.gem_stage = b.parent_bid_number, b.gem_stage
            t.bid_start_date, t.bid_end_date = iso(b.start), iso(b.end)  # end dates get extended
            t.last_seen_at = iso(self.now)
            if m:
                keep_pdf = "pdf_spec" in t.matched_in and not b.pdf_text
                order = [k.key for k in self.matcher.keywords]
                kws = set(m.keywords) | (set(t.matched_keywords) if keep_pdf else set())
                t.matched_keywords = sorted(kws, key=lambda k: order.index(k) if k in order else 99)
                t.matched_in = m.matched_in + (["pdf_spec"] if keep_pdf else [])
                t.relevance, t.match_snippet = m.relevance, m.snippet
            if not old:
                known[b.bid_number] = t
                new.append(b.bid_number)
        return new

    def _refresh(self, known: dict[str, Tender]) -> None:
        """Time passes for tenders this run did not see, too."""
        for t in known.values():
            cancelled = t.gem_stage == "Bid cancelled"
            t.status = status_for(parse_iso(t.bid_end_date), self.now, self.s.expiring_days, cancelled)

    def execute(self) -> Run:
        run, cov = self.run, self.cov
        known, state = self.store.load(), self.store.state()
        try:
            self._collect(state)
            run.status = "ok"
        except Blocked as e:
            run.status, cov.blocked, cov.captcha, cov.block_reason = "blocked", True, e.captcha, str(e)
            log.error("stopped: %s", e)
        except OutOfTime:
            run.status = "partial"
            cov.notes.append(f"Stopped at the {self.s.max_run_minutes}-minute limit.")
        except PortalError as e:
            run.status, run.error = "partial" if cov.pages_scraped else "failed", first_line(e)
            log.error("stopped: %s", e)
        except Exception as e:  # noqa: BLE001 - keep what was read and leave a record
            run.status, run.error = "failed", f"{type(e).__name__}: {self._redact(first_line(e))}"
            log.exception("scan failed")

        cov.active_bids_parsed, cov.closed_bids_parsed = len(self.open), len(self.closed)
        if run.status == "ok" and (not cov.searches_complete or cov.lookback_complete is False):
            run.status = "partial"

        new = self._merge(known)
        self._refresh(known)
        kept = {
            n: t for n, t in known.items() if self._in_window(parse_iso(t.bid_start_date), parse_iso(t.bid_end_date))
        }
        run.matches_found, run.new_tenders, cov.within_cutoff_count = len(kept), len(new), len(kept)

        run.finished_at = iso(self.now if self.s.scrape_mode == "fixture" else utcnow())
        run.coverage_report = {**cov.__dict__, "searches_complete": cov.searches_complete}
        keywords = [{"key": k.key, "label": k.label} for k in self.matcher.keywords]
        ordered = sorted(kept.values(), key=lambda t: (t.first_seen_at or "", t.bid_number), reverse=True)
        if self.dry_run:
            export(self.run_dir / "data", ordered, [run.to_dict(), *self.store.runs()], keywords, run.finished_at)
        else:
            self.store.save(kept)
            self.store.save_state(state)
            self.store.save_run(run)
            export(self.s.data_dir, ordered, self.store.runs(), keywords, run.finished_at)
        return run

    def _redact(self, text: str) -> str:
        for secret in (self.s.proxy_url, self.s.proxy_password, self.s.database_url):
            text = text.replace(secret, "[hidden]") if secret else text
        return text
