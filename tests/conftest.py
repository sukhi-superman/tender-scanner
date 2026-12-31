import sys
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from mock_gem import MockGem  # noqa: E402

from scanner.config import Settings  # noqa: E402
from scanner.models import IST  # noqa: E402
from scanner.pipeline import Scan  # noqa: E402
from scanner.storage.base import JsonStore  # noqa: E402

NOW = datetime(2026, 12, 31, 19, 0, tzinfo=IST)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for k in ("DATABASE_URL", "SCRAPE_MODE",
              "SCAN_PDF_SPECS", "MAX_PAGES", "LOOKBACK_MODE", "PROXY_URL", "USER_AGENTS"):
        monkeypatch.delenv(k, raising=False)


@pytest.fixture
def gem():
    m = MockGem()
    yield m
    m.close()


@pytest.fixture
def settings(tmp_path):
    def make(**kw):
        s = Settings()
        s.scrape_mode = "fixture"
        s.data_dir, s.artifacts_dir = tmp_path / "data", tmp_path / "artifacts"
        s.min_delay = s.max_delay = s.backoff_base = 0.0
        s.page_timeout, s.max_retries = 5, 2
        for k, v in kw.items():
            setattr(s, k, v)
        return s

    return make


@pytest.fixture
def scan(tmp_path):
    def go(s, now=NOW, run_id=None, store=None, **kw):
        run_id = run_id or now.strftime("%Y%m%d-%H%M%S")
        return Scan(s, store or JsonStore(s.data_dir), tmp_path / "artifacts" / run_id, run_id, now=now, **kw).execute()

    return go
