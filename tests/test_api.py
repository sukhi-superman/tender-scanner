import importlib

from fastapi.testclient import TestClient


def test_api(settings, scan, monkeypatch):
    s = settings()
    monkeypatch.setenv("DATA_DIR", str(s.data_dir))
    import api.main as m

    c = TestClient(importlib.reload(m).app)
    assert c.get("/api/health").json() == {"status": "no_runs"}
    assert c.get("/data/tenders.json").status_code == 404
    scan(s)
    assert c.get("/api/health").json()["status"] == "ok"
    assert c.get("/api/tenders").json()["count"] == 35
    assert c.get("/api/tenders", params={"keyword": "hbom"}).json()["count"] == 1
    assert c.get("/data/state.json").status_code == 404
