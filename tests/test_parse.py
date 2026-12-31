import io
import json
from datetime import datetime
from pathlib import Path

import pytest

from scanner.gem.parse import detect_block, document_url, parse_html, parse_json
from scanner.gem.sources import read_pdf
from scanner.models import IST

FX = Path(__file__).parent / "fixtures/gem"
BASE = "https://bidplus.gem.gov.in"


def test_json_record():
    bids, total, bad = parse_json(json.loads((FX / "open_sbom_p1.json").read_text("utf-8")), BASE)
    assert (len(bids), total, bad) == (2, 2, 0)
    b = next(b for b in bids if b.bid_number == "GEM/2026/B/8228455")
    assert b.url == BASE + "/showbidDocument/10113500"
    # GeM writes 17:00Z but its own page shows 5:00 PM Indian time
    assert b.end == datetime(2027, 1, 7, 17, 0, tzinfo=IST)
    assert b.ministry == "Ministry of Electronics and Information Technology"


def test_empty_search_is_not_an_error():
    assert parse_json({"status": 0, "code": 404, "message": "No data found"}, BASE) == ([], 0, 0)


def test_changed_json_is_reported():
    with pytest.raises(ValueError, match="portal.yml"):
        parse_json({"code": 200, "response": {"items": []}}, BASE)
    with pytest.raises(ValueError, match="portal.yml"):
        parse_json({"code": 200, "response": {"response": {"numFound": 1, "docs": [{"number": "x"}]}}}, BASE)


def test_html_fallback_reads_the_same_fields():
    bids, total = parse_html((FX / "listing_card.html").read_text("utf-8"), BASE)
    assert total == 45143
    ra, bid = bids
    assert (ra.bid_number, ra.parent_bid_number) == ("GEM/2026/R/797971", "GEM/2026/B/8418651")
    assert ra.description.endswith("CPT | Carriage Paid To")  # from the popover, not the cut-off label
    assert ra.end == datetime(2026, 12, 31, 18, 51, tzinfo=IST)
    assert ra.department == "Department of Heavy Industry"
    assert ra.url == BASE + "/showradocumentPdf/10370725"
    assert (bid.title, bid.quantity) == ("SBoM Analysis Tool-3 year license", 3)


@pytest.mark.parametrize(
    "bid_type, eval_type, path",
    [(1, 0, "showbidDocument"), (2, 0, "showradocumentPdf"), (2, 1, "list-ra-schedules"), (5, 0, "showdirectradocumentPdf")],
)
def test_document_links(bid_type, eval_type, path):
    assert document_url(BASE, "7", bid_type, eval_type) == f"{BASE}/{path}/7"


def test_block_detection():
    assert detect_block(403, "", False) == ("GeM answered with HTTP 403", False)
    assert detect_block(200, "Please solve the CAPTCHA", False)[1] is True
    assert "firewall" in detect_block(200, "Request Rejected. Your support ID is 1", False)[0]
    assert detect_block(200, "a tender for captcha software", True) is None
    assert detect_block(200, "still loading", False) is None


def test_pdf_links_stay_on_gem_and_skip_general_terms():
    from pypdf import PdfWriter
    from pypdf.annotations import Link

    w = PdfWriter()
    w.add_blank_page(200, 200)
    good = "https://mkp.gem.gov.in/uploaded_documents/1/tech_spec.pdf"
    for uri in (good, "https://admin.gem.gov.in/apis/v1/gtc/pdfByDate/?date=1", "https://evil.example/uploaded_documents/a.pdf",
                "https://notgem.gov.in/uploaded_documents/a.pdf", "https://mkp.gem.gov.in/uploaded_documents/1/boq.csv"):
        w.add_annotation(0, Link(rect=(0, 0, 9, 9), url=uri))
    buf = io.BytesIO()
    w.write(buf)
    assert read_pdf(buf.getvalue(), BASE + "/showbidDocument/1")[1] == [good]


def test_a_title_cut_mid_word_does_not_create_a_keyword():
    from scanner.gem.parse import short_title

    full = "SPRING " * 13 + "SBOMO2RMA3K1010 OUTER"
    assert short_title(full[:95], full).endswith("SPRING…")
    assert short_title("SBoM Analysis Tool", "SBoM Analysis Tool") == "SBoM Analysis Tool"
