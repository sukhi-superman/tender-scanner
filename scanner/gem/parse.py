"""Turns GeM JSON records or listing-page HTML into Bid objects. No browser needed, so it is easy to test."""

from __future__ import annotations

import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml
from bs4 import BeautifulSoup

from ..models import Bid

BID_NUMBER = re.compile(r"GEM/\d{4}/[A-Z]{1,3}/\d+")


@lru_cache
def portal() -> dict:
    return yaml.safe_load(Path(__file__).with_name("portal.yml").read_text("utf-8"))


def dig(obj, path: str):
    for part in path.split("."):
        if not isinstance(obj, dict) or part not in obj:
            return None
        obj = obj[part]
    return obj


def _get(doc: dict, name: str):
    for key in portal()["fields"][name]:
        v = doc.get(key)
        if isinstance(v, list):
            v = v[0] if v else None
        if v not in (None, ""):
            return v
    return None


def _int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _time(v: str | None) -> datetime | None:
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v).rstrip("Z")).replace(tzinfo=ZoneInfo(portal()["time_zone"]))
    except ValueError:
        return None


def tidy(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def dedupe_items(text: str) -> str:
    """Multi-lot bids repeat the same item name many times. Keep the first of each."""
    parts, seen, out = [p.strip() for p in text.split(",")], set(), []
    for p in parts:
        if p.lower() not in seen:
            seen.add(p.lower())
            out.append(p)
    return ", ".join(out)


def short_title(title: str, description: str) -> str:
    """GeM cuts titles at about 100 characters, mid-word. Drop the broken last word: it can read as a
    keyword when it is not (part number SBOMO2RMA cut to SBOM)."""
    if len(title) >= 90 and len(description) > len(title) and " " in title:
        return title.rsplit(" ", 1)[0].rstrip(" ,;-") + "…"
    return title


def document_url(base_url: str, gem_id: str, bid_type: int | None, eval_type: int | None) -> str:
    paths = portal()["document_paths"]
    if bid_type == 5:
        p = paths["direct_ra"]
    elif bid_type == 2:
        p = paths["ra_schedules"] if (eval_type or 0) > 0 else paths["reverse_auction"]
    else:
        p = paths["bid"]
    return base_url + p.format(id=gem_id)


def bid_from_json(doc: dict, base_url: str) -> Bid | None:
    number, gem_id = tidy(str(_get(doc, "bid_number") or "")), _get(doc, "gem_id")
    if not BID_NUMBER.fullmatch(number) or gem_id is None:
        return None
    cfg = portal()
    stage = None
    buyer_status, status = _int(_get(doc, "buyer_status")) or 0, _int(_get(doc, "status"))
    cancelled = status in cfg["cancelled_status"]
    if cancelled:
        stage = "Bid cancelled"
    elif 0 <= buyer_status < len(cfg["buyer_stages"]):
        stage = cfg["buyer_stages"][buyer_status]
    parent = _get(doc, "parent_bid_number")
    description = dedupe_items(tidy(_get(doc, "description")))
    return Bid(
        bid_number=number,
        gem_id=str(gem_id),
        title=short_title(dedupe_items(tidy(_get(doc, "title"))), description),
        description=description,
        department=tidy(_get(doc, "department")),
        ministry=tidy(_get(doc, "ministry")),
        url=document_url(base_url, str(gem_id), _int(_get(doc, "bid_type")), _int(_get(doc, "eval_type"))),
        start=_time(_get(doc, "start")),
        end=_time(_get(doc, "end")),
        quantity=_int(_get(doc, "quantity")),
        parent_bid_number=parent if parent != number else None,
        gem_stage=stage,
        cancelled=cancelled,
    )


def parse_json(payload: dict, base_url: str) -> tuple[list[Bid], int, int]:
    """Returns (bids, GeM's total for this search, records that could not be read).

    Raises ValueError when the reply does not look like GeM's, which sends the caller to the DOM.
    """
    cfg = portal()["json"]
    if payload.get("code") == cfg["no_results_code"]:
        return [], 0, 0
    docs, total = dig(payload, cfg["docs"]), dig(payload, cfg["total"])
    if not isinstance(docs, list) or not isinstance(total, int):
        raise ValueError("reply has no record list; check json.docs and json.total in portal.yml")
    bids = [bid_from_json(d, base_url) for d in docs]
    good = [b for b in bids if b]
    if docs and not good:
        raise ValueError("no record had a usable bid number; check fields in portal.yml")
    return good, total, len(docs) - len(good)


def parse_html(html: str, base_url: str) -> tuple[list[Bid], int | None]:
    cfg = portal()["dom"]
    soup = BeautifulSoup(html, "html.parser")
    bids: list[Bid] = []
    for card in soup.select(cfg["card"]):
        links = card.select(cfg["bid_link"])
        if not links:
            continue
        link = links[-1]
        number = BID_NUMBER.search(link.get_text())
        href = link.get("href", "")
        gem_id = re.search(r"/(\d+)/?$", href)
        if not number or not gem_id:
            continue

        items = card.select_one(cfg["items"])
        full = items.select_one(f"[{cfg['items_full_attr']}]") if items else None
        title = re.sub(r"^Items:\s*", "", tidy(items.get_text(" "))) if items else ""
        description = tidy(full[cfg["items_full_attr"]]) if full else title
        dept_el = card.select_one(cfg["department"])
        dept = [tidy(s) for s in dept_el.stripped_strings] if dept_el else []
        qty_el = card.select_one(cfg["quantity"])
        qty = re.search(r"\d+", qty_el.get_text()) if qty_el else None

        def when(sel: str, card=card) -> datetime | None:
            el = card.select_one(sel)
            try:
                return datetime.strptime(tidy(el.get_text()), cfg["date_format"]).replace(
                    tzinfo=ZoneInfo(portal()["time_zone"])
                )
            except (AttributeError, ValueError):
                return None

        bids.append(
            Bid(
                bid_number=number.group(),
                gem_id=gem_id.group(1),
                # the visible title is cut to 30 characters, so use the full list
                title=short_title(dedupe_items(description)[:100], dedupe_items(description)),
                description=dedupe_items(description),
                department=dept[-1] if dept else "",
                ministry=dept[0] if len(dept) > 1 else "",
                url=base_url + "/" + href.lstrip("/"),
                start=when(cfg["start"]),
                end=when(cfg["end"]),
                quantity=int(qty.group()) if qty else None,
                parent_bid_number=tidy(links[0].get_text()) if len(links) > 1 else None,
            )
        )
    total_el = soup.select_one(cfg["total"])
    total = re.search(r"of\s+(\d+)\s+records", total_el.get_text()) if total_el else None
    return bids, int(total.group(1)) if total else None


def detect_block(status: int | None, html: str, has_listing: bool) -> tuple[str, bool] | None:
    """Returns (reason, is_captcha) when the page is a refusal instead of the listing."""
    cfg = portal()["block"]
    if status in cfg["statuses"]:
        return f"GeM answered with HTTP {status}", _is_captcha(html)
    if has_listing:
        return None  # the real page may mention these words in a tender title
    low = html.lower()
    if _is_captcha(html):
        return "GeM showed a CAPTCHA", True
    for marker in cfg["refused"]:
        if marker in low:
            return f'GeM\'s firewall refused the visit ("{marker}")', False
    return None


def _is_captcha(html: str) -> bool:
    return any(m in html.lower() for m in portal()["block"]["captcha"])
