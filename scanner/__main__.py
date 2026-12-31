from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime

from .config import Settings, load_dotenv
from .models import IST, utcnow
from .pipeline import Scan
from .storage.base import open_store

EXIT = {"ok": 0, "partial": 0, "failed": 1, "blocked": 2}


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    p = argparse.ArgumentParser(prog="python -m scanner", description="Scan GeM for tenders matching keywords.yml")
    p.add_argument("--max-pages", type=int, help="newest-bids pages to read (10 bids each)")
    p.add_argument("--scan-pdf-specs", action=argparse.BooleanOptionalAction, help="read bid PDFs for generic titles")
    p.add_argument("--dry-run", action="store_true", help="change nothing; results go to artifacts/")
    p.add_argument("--now", help=argparse.SUPPRESS)  # fixed clock for fixtures
    a = p.parse_args(argv)

    s = Settings()
    if a.max_pages is not None:
        s.max_pages = max(0, a.max_pages)
    if a.scan_pdf_specs is not None:
        s.scan_pdf_specs = a.scan_pdf_specs

    now = datetime.fromisoformat(a.now) if a.now else utcnow()
    run_id = now.astimezone(IST).strftime("%Y%m%d-%H%M%S")
    run_dir = s.artifacts_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(message)s",
        handlers=[logging.StreamHandler(), logging.FileHandler(run_dir / "run.log", encoding="utf-8")],
    )

    run = Scan(s, open_store(s.database_url, s.data_dir), run_dir, run_id, now=now, dry_run=a.dry_run).execute()
    c = run.coverage_report
    print(
        f"\n{run.status.upper()}: {run.matches_found} matching tenders, {run.new_tenders} new. "
        f"Read {c['pages_scraped']} pages, {c['active_bids_parsed']} open bids "
        f"(GeM lists {c['active_bids_reported'] or 'unknown'}), {c['closed_bids_parsed']} closed."
    )
    if run.error or c["block_reason"]:
        print("Reason:", run.error or c["block_reason"])
    return EXIT[run.status]


if __name__ == "__main__":
    sys.exit(main())
