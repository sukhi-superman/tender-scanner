import json
from datetime import timedelta

from conftest import NOW

from scanner.gem.sources import Blocked, FixtureGem
from scanner.storage.base import JsonStore


def stored(s):
    return JsonStore(s.data_dir).load()


def test_first_run_then_repeat(settings, scan):
    s = settings()
    r1 = scan(s)
    assert (r1.status, r1.new_tenders) == ("ok", 35)
    r2 = scan(s, now=NOW + timedelta(hours=16))
    assert (r2.new_tenders, r2.matches_found) == (0, 35)
    t = stored(s)["GEM/2026/B/8228455"]
    assert t.first_seen_at.startswith("2026-12-31") and t.last_seen_at.startswith("2027-01-01")
    assert [r["run_id"] for r in JsonStore(s.data_dir).runs()] == [r2.run_id, r1.run_id]


def test_coverage_report(settings, scan):
    c = scan(settings()).coverage_report
    assert c["cutoff_date"] == c["lookback_from"] == "2026-10-02"
    assert c["lookback_complete"] and c["searches_complete"] and not c["blocked"]
    assert c["within_cutoff_count"] == 35
    assert next(x for x in c["searches"] if x["query"] == "CBOM" and x["scope"] == "closed")["parsed"] > 10  # 2 pages


def test_lookback_shrinks_after_a_full_pass(settings, scan):
    s = settings()
    scan(s)
    assert scan(s, now=NOW + timedelta(hours=16)).coverage_report["lookback_from"] == "2026-12-28"
    s.lookback_mode = "full"
    assert scan(s, now=NOW + timedelta(hours=17)).coverage_report["lookback_from"] == "2026-10-03"


def test_status_moves_with_time_and_old_tenders_leave(settings, scan):
    s = settings()
    scan(s)
    n = "GEM/2026/B/8228455"  # ends 7 January, 5 PM
    empty = settings(fixture_dir=s.data_dir)  # GeM returns nothing
    for days, want in ((5, "expiring"), (8, "closed")):
        scan(empty, now=NOW + timedelta(days=days))
        assert stored(s)[n].status == want
    scan(empty, now=NOW + timedelta(days=100))
    assert n not in stored(s)


def test_pdf_scan_is_off_by_default_and_remembered(settings, scan):
    n = "GEM/2026/B/8460001"
    s = settings()
    scan(s)
    assert n not in stored(s)
    s.scan_pdf_specs = True
    assert scan(s, now=NOW + timedelta(hours=1)).coverage_report["pdfs_scanned"] == 1
    assert stored(s)[n].matched_in == ["pdf_spec"]
    r = scan(s, now=NOW + timedelta(hours=2))
    assert r.coverage_report["pdfs_scanned"] == 0
    assert stored(s)[n].matched_in == ["pdf_spec"], "a later scan without the PDF keeps the match"


def test_block_mid_run_keeps_what_was_read(settings, scan):
    class Refusing(FixtureGem):
        n = 0

        def fetch(self, search, page=1):
            Refusing.n += 1
            if Refusing.n > 3:
                raise Blocked("GeM showed a CAPTCHA", captcha=True)
            return super().fetch(search, page)

    s = settings()
    r = scan(s, source_factory=Refusing)
    c = r.coverage_report
    assert (r.status, c["blocked"], c["captcha"]) == ("blocked", True, True)
    assert r.matches_found > 0
    assert "lookback_done_at" not in JsonStore(s.data_dir).state()


def test_dry_run_changes_nothing(settings, scan, tmp_path):
    s = settings()
    r = scan(s, dry_run=True)
    assert not s.data_dir.exists()
    assert len(json.loads((tmp_path / "artifacts" / r.run_id / "data/tenders.json").read_text("utf-8"))["tenders"]) == 35


def test_page_limit_is_reported(settings, scan):
    r = scan(settings(search_max_pages=1))
    assert r.status == "partial" and any("stopped at page 1 of 2" in n for n in r.coverage_report["notes"])
