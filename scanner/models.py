from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime | None) -> str | None:
    return dt.astimezone(IST).isoformat(timespec="seconds") if dt else None


def parse_iso(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None


@dataclass
class Bid:
    """One bid as read from GeM, before keyword matching."""

    bid_number: str
    gem_id: str
    title: str
    description: str
    department: str
    ministry: str
    url: str
    start: datetime | None
    end: datetime | None
    quantity: int | None = None
    parent_bid_number: str | None = None
    gem_stage: str | None = None
    cancelled: bool = False
    pdf_text: str = ""

    @property
    def department_text(self) -> str:
        return " | ".join(x for x in (self.ministry, self.department) if x)


@dataclass
class Tender:
    """One stored match, keyed by bid_number."""

    bid_number: str
    url: str
    title: str
    description: str = ""
    department: str = ""
    ministry: str = ""
    quantity: int | None = None
    parent_bid_number: str | None = None
    bid_start_date: str | None = None
    bid_end_date: str | None = None
    status: str = "active"  # active, expiring, closed
    gem_stage: str | None = None
    matched_keywords: list[str] = field(default_factory=list)
    matched_in: list[str] = field(default_factory=list)
    relevance: str = "likely"  # likely, review
    match_snippet: str = ""
    first_seen_at: str | None = None
    last_seen_at: str | None = None
    first_seen_run: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> Tender:
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in names})


def status_for(end: datetime | None, now: datetime, expiring_days: int, cancelled: bool = False) -> str:
    if cancelled or (end and end <= now):
        return "closed"
    if end and end - now <= timedelta(days=expiring_days):
        return "expiring"
    return "active"


@dataclass
class Coverage:
    """What a run actually looked at. Shown on the dashboard so a quiet day and a blocked day look different."""

    pages_scraped: int = 0
    active_bids_reported: int | None = None  # GeM's own count of open bids
    active_bids_parsed: int = 0  # unique open bids this run read
    closed_bids_parsed: int = 0
    lookback_days: int = 90
    cutoff_date: str | None = None
    within_cutoff_count: int = 0  # matching tenders kept inside the window
    lookback_from: str | None = None  # closed-bid search start date for this run
    lookback_complete: bool | None = None  # None: not attempted
    blocked: bool = False
    captcha: bool = False
    block_reason: str | None = None
    dom_fallback_pages: int = 0
    pdfs_scanned: int = 0
    pdfs_failed: int = 0
    rejected_records: int = 0
    searches: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def searches_complete(self) -> bool:
        active = [s for s in self.searches if s["scope"] == "open"]
        return bool(active) and all(s["complete"] for s in active)


@dataclass
class Run:
    run_id: str
    started_at: str
    mode: str
    finished_at: str | None = None
    status: str = "running"  # ok, partial, blocked, failed
    error: str | None = None
    matches_found: int = 0
    new_tenders: int = 0
    coverage_report: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)
