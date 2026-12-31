"""Optional server: the dashboard, the same data files, and a small read-only API.

Not needed when the dashboard is on GitHub Pages. It has no sign-in, so keep it on a private
network or behind your own access control.
"""

from __future__ import annotations

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from scanner.config import ROOT, Settings, load_dotenv
from scanner.models import parse_iso, status_for, utcnow
from scanner.storage.base import read_json

load_dotenv()
settings = Settings()
app = FastAPI(title="Tender Scanner", docs_url="/api/docs", openapi_url="/api/openapi.json")


def _file(name: str):
    path = settings.data_dir / name
    if not path.exists():
        raise HTTPException(404, "No scan has run yet")
    return path


@app.get("/data/{name}.json")
def data(name: str):
    if name not in {"tenders", "runs"}:
        raise HTTPException(404)
    return FileResponse(_file(f"{name}.json"), headers={"Cache-Control": "no-cache"})


@app.get("/api/tenders")
def tenders(
    q: str = "",
    keyword: list[str] = Query(default=[]),
    status: str | None = Query(None, pattern="^(active|expiring|closed)$"),
    department: str = "",
):
    now, out = utcnow(), []
    for t in read_json(_file("tenders.json"), {})["tenders"]:
        cancelled = t["gem_stage"] == "Bid cancelled"
        t["status"] = status_for(parse_iso(t["bid_end_date"]), now, settings.expiring_days, cancelled)
        text = f"{t['bid_number']} {t['title']} {t['description']}".lower()
        dept = f"{t['ministry']} {t['department']}".lower()
        if (
            q.lower() in text
            and department.lower() in dept
            and (not status or t["status"] == status)
            and (not keyword or {k.lower() for k in keyword} & {k.lower() for k in t["matched_keywords"]})
        ):
            out.append(t)
    return {"count": len(out), "tenders": out}


@app.get("/api/health")
def health():
    runs = read_json(settings.data_dir / "runs.json", {}).get("runs", [])
    if not runs:
        return {"status": "no_runs"}
    r = runs[0]
    return {"status": r["status"], "finished_at": r["finished_at"], "coverage_report": r["coverage_report"]}


_site = ROOT / "frontend/dist"
if _site.is_dir():
    app.mount("/", StaticFiles(directory=_site, html=True))
