import pytest

from scanner.matching import Matcher

M = Matcher()


@pytest.mark.parametrize(
    "text, want",
    [
        ("SBoM Analysis Tool-3 year license", ["SBOM"]),
        ("Generate SBOMs for firmware", ["SBOM"]),
        ("HBOM/SBOM, CBOM and QBOM; AIBOM", ["SBOM", "CBOM", "AIBOM", "QBOM", "HBOM"]),
        ("Supply-Chain risk", ["supply chain"]),
        ("supply\n chain", ["supply chain"]),
        ("PQC migration", ["PQC"]),
        ("QUANTUM READINESS assessment", ["Quantum Readiness"]),
        ("SPRG INR SLV, SBOMO2RMA3K1010", []),  # real GeM part number
        ("Supply of chain sprocket", []),
        ("Quantum yield spectrometer readiness", []),
    ],
)
def test_whole_word_any_case(text, want):
    assert M.match(title=text).keywords == want


def test_reports_where_it_matched():
    r = M.match(title="Security tool", description="Security tool, SBOM export", department="Supply Chain Division", pdf_spec="PQC")
    assert r.matched_in == ["description", "department", "pdf_spec"]


@pytest.mark.parametrize(
    "text, relevance",
    [
        ("SHAFT AS PER DRG.112 REV.01 WITH MATL. AS PER CBOM 112 REV.01", "review"),
        ("COMPREHENSIVE BATTERY OPERATION AND MAINTENANCE (CBOM) OF BATTERY-2", "review"),
        ("Repair; Power House Equipment, LIFT; AS PER PQC", "review"),
        ("PQC readiness for network encryption", "likely"),
        ("Firmware audit as per drawing, SBOM required", "likely"),
        ("PIPE AS PER BHEL SPEC PQC, plus " + "x " * 100 + "PQC migration of VPN security", "likely"),
    ],
)
def test_lookalikes_are_kept_but_marked(text, relevance):
    r = M.match(title=text)
    assert r and r.relevance == relevance


def test_phrases_are_searched_by_their_rarest_word():
    assert M.portal_queries()["chain"] == ["supply chain"]
