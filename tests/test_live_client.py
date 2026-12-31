"""The real Playwright client against a local copy of GeM's page behaviour."""

import pytest

from scanner.gem.sources import Blocked, LiveGem, PortalError, Search


def live(settings, gem, **kw):
    return settings(scrape_mode="live", base_url=gem.url, lookback_mode=kw.pop("lookback_mode", "auto"), **kw)


def test_full_scan_through_the_browser(settings, scan, gem):
    r = scan(live(settings, gem))
    assert (r.status, r.matches_found) == ("ok", 35), r
    assert r.coverage_report["dom_fallback_pages"] == 0
    closed = [c for c in gem.calls if c["filter"].get("bidStatusType") == "bidrastatus"]
    assert closed[0]["filter"]["byEndDate"] == {"from": "2026-10-02", "to": "2026-12-31"}


@pytest.mark.parametrize("mode, captcha", [("captcha", True), ("refused", False), ("http403", False)])
def test_refusal_stops_at_once_and_leaves_evidence(settings, gem, tmp_path, mode, captcha):
    gem.mode = mode
    with pytest.raises(Blocked) as e:
        LiveGem(live(settings, gem, page_timeout=2, max_retries=4), tmp_path).__enter__()
    assert e.value.captcha is captcha
    assert [p.name for p in sorted(tmp_path.iterdir())] == ["01-blocked.html", "01-blocked.png"]


def test_block_in_the_middle_of_a_scan(settings, scan, gem):
    gem.block_after = 4
    r = scan(live(settings, gem))
    assert r.status == "blocked" and r.matches_found > 0
    assert len(gem.calls) == 5, "no retry after a refusal"


def test_server_errors_are_retried(settings, gem, tmp_path):
    with LiveGem(live(settings, gem, max_retries=3), tmp_path) as src:
        gem.fail_next = 1
        assert src.fetch(Search("SBOM")).total == 2
        gem.fail_next = 99
        with pytest.raises(PortalError, match="503|could not"):
            src.fetch(Search("SBOM"))


def test_reads_the_page_when_json_changes(settings, gem, tmp_path):
    with LiveGem(live(settings, gem), tmp_path) as src:
        gem.bad_json = True
        r = src.fetch(Search("SBOM"))
        assert r.via == "dom" and r.bids[0].bid_number == "GEM/2026/R/797971"


def test_uses_the_search_box_when_the_loader_is_renamed(settings, gem, tmp_path):
    gem.hide_loader = True
    with LiveGem(live(settings, gem, max_retries=1), tmp_path) as src:
        assert src.fetch(Search("CBOM")).total == 6
        assert gem.calls[-1]["param"]["searchBid"] == "CBOM"
        with pytest.raises(PortalError, match="closed bids"):
            src.fetch(Search("CBOM", "closed"))
