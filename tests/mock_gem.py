"""A small stand-in for bidplus.gem.gov.in: same element ids, same loadBids() contract, same JSON shape."""

from __future__ import annotations

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

FIXTURES = Path(__file__).parent / "fixtures/gem"
CARD = (FIXTURES / "listing_card.html").read_text("utf-8")

PAGE = """<!doctype html><title>GeM | All Bids on GeM</title>
<input id="searchBid"><button id="searchBidRA" onclick="uiSearch()">go</button>
<div id="holder"></div><div id="light-pagination"><a class="next" href="#" onclick="uiNext();return false">Next</a></div>
<script>
const CARD = %s;
window.param = {searchBid: "", searchType: "fullText"};
window.filter = {bidStatusType: "ongoing_bids"};
window.currentPage = 1;
async function LOADER(page) {
  const body = new URLSearchParams({payload: JSON.stringify({page, param: window.param, filter: window.filter}), csrf_bd_gem_nk: "tok"});
  const r = await fetch("/all-bids-data", {method: "POST", body});
  document.getElementById("holder").innerHTML = r.ok ? CARD : '<div id="bidCard">No data found</div>';
}
function uiSearch() { window.param.searchBid = document.getElementById("searchBid").value; window.currentPage = 1; LOADER(1); }
function uiNext() { LOADER(++window.currentPage); }
LOADER(1);
</script>"""


class MockGem:
    """Set behaviour with attributes: mode, fail_next, hide_loader, bad_json, block_after."""

    def __init__(self):
        self.mode = "ok"  # ok, captcha, refused, http403
        self.fail_next = 0  # this many data calls answer 503
        self.hide_loader = False
        self.bad_json = False
        self.block_after: int | None = None  # refuse data calls after this many
        self.calls: list[dict] = []
        mock = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def reply(self, code: int, body: str | bytes, kind="text/html"):
                data = body.encode() if isinstance(body, str) else body
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path != "/all-bids":
                    return self.reply(404, "")
                if mock.mode == "captcha":
                    return self.reply(200, "<h1>Please solve this CAPTCHA to continue</h1>")
                if mock.mode == "refused":
                    return self.reply(200, "Request Rejected. The requested URL was rejected. Your support ID is: 123")
                if mock.mode == "http403":
                    return self.reply(403, "Forbidden")
                page = PAGE % json.dumps(CARD)
                self.reply(200, page.replace("LOADER", "hiddenLoader" if mock.hide_loader else "loadBids"))

            def do_POST(self):
                raw = self.rfile.read(int(self.headers["Content-Length"])).decode()
                form = parse_qs(raw)
                p = json.loads(form["payload"][0])
                assert form["csrf_bd_gem_nk"] == ["tok"]
                mock.calls.append(p)
                if mock.block_after is not None and len(mock.calls) > mock.block_after:
                    return self.reply(200, "Request Rejected. Your support ID is: 999")
                if mock.fail_next:
                    mock.fail_next -= 1
                    return self.reply(503, "busy")
                if mock.bad_json:
                    return self.reply(200, '{"code":200,"response":{"moved":[]}}', "application/json")
                scope = "closed" if p["filter"].get("bidStatusType") == "bidrastatus" else "open"
                slug = re.sub(r"[^a-z0-9]+", "-", p["param"]["searchBid"].lower()) or "all"
                f = FIXTURES / f"{scope}_{slug}_p{p['page']}.json"
                if not f.exists() or '"code":404' in f.read_text("utf-8"):
                    return self.reply(404, '{"status":0,"code":404,"message":"No data found"}', "application/json")
                self.reply(200, f.read_bytes(), "application/json")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
