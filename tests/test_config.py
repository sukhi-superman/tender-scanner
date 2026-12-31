import os
from pathlib import Path

from scanner.config import Settings, load_dotenv


def test_env_example_loads(monkeypatch):
    monkeypatch.setattr(os, "environ", dict(os.environ))
    load_dotenv(Path(__file__).parent.parent / ".env.example")
    s = Settings()
    assert (s.max_delay, s.browser_channel, s.user_agents, s.scan_pdf_specs) == (4.5, "", [], False)
