"""All settings come from environment variables. See .env.example for what each one does."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_dotenv(path: Path = ROOT / ".env") -> None:
    """Minimal .env reader. Real environment variables win."""
    if not path.exists():
        return
    for line in path.read_text("utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            v = re.split(r"(?:^|\s)#", v, maxsplit=1)[0]  # allow a comment after the value
            os.environ.setdefault(k.strip(), v.strip().strip("\"'"))


def _s(name: str, default: str = "") -> str:
    # GitHub Actions passes unset secrets as "", which must mean "use the default"
    return (os.environ.get(name) or "").strip() or default


def _b(name: str, default: bool) -> bool:
    v = _s(name).lower()
    return default if not v else v in {"1", "true", "yes", "on"}


def _i(name: str, default: int) -> int:
    v = _s(name)
    try:
        return int(v) if v else default
    except ValueError:
        raise SystemExit(f"{name} must be a whole number, got {v!r}") from None


def _f(name: str, default: float) -> float:
    v = _s(name)
    try:
        return float(v) if v else default
    except ValueError:
        raise SystemExit(f"{name} must be a number, got {v!r}") from None


@dataclass
class Settings:
    scrape_mode: str = field(default_factory=lambda: _s("SCRAPE_MODE", "live").lower())
    base_url: str = field(default_factory=lambda: _s("GEM_BASE_URL", "https://bidplus.gem.gov.in").rstrip("/"))
    fixture_dir: Path = field(default_factory=lambda: Path(_s("FIXTURE_DIR", str(ROOT / "tests/fixtures/gem"))))

    max_pages: int = field(default_factory=lambda: _i("MAX_PAGES", 60))
    search_max_pages: int = field(default_factory=lambda: _i("SEARCH_MAX_PAGES", 250))
    lookback_days: int = field(default_factory=lambda: _i("LOOKBACK_DAYS", 90))
    lookback_mode: str = field(default_factory=lambda: _s("LOOKBACK_MODE", "auto").lower())
    expiring_days: int = field(default_factory=lambda: _i("EXPIRING_DAYS", 3))

    min_delay: float = field(default_factory=lambda: _f("MIN_DELAY_SECONDS", 2.0))
    max_delay: float = field(default_factory=lambda: _f("MAX_DELAY_SECONDS", 4.5))
    max_retries: int = field(default_factory=lambda: _i("MAX_RETRIES", 4))
    backoff_base: float = field(default_factory=lambda: _f("BACKOFF_BASE_SECONDS", 5.0))
    page_timeout: int = field(default_factory=lambda: _i("PAGE_TIMEOUT_SECONDS", 60))
    max_run_minutes: int = field(default_factory=lambda: _i("MAX_RUN_MINUTES", 45))

    headless: bool = field(default_factory=lambda: _b("HEADLESS", True))
    browser_channel: str = field(default_factory=lambda: _s("BROWSER_CHANNEL"))
    user_agents: list[str] = field(
        default_factory=lambda: [u.strip() for u in _s("USER_AGENTS").split("||") if u.strip()]
    )
    proxy_url: str = field(default_factory=lambda: _s("PROXY_URL"))
    proxy_username: str = field(default_factory=lambda: _s("PROXY_USERNAME"))
    proxy_password: str = field(default_factory=lambda: _s("PROXY_PASSWORD"))

    scan_pdf_specs: bool = field(default_factory=lambda: _b("SCAN_PDF_SPECS", False))
    pdf_max_per_run: int = field(default_factory=lambda: _i("PDF_MAX_PER_RUN", 40))
    pdf_max_mb: int = field(default_factory=lambda: _i("PDF_MAX_MB", 15))

    database_url: str = field(default_factory=lambda: _s("DATABASE_URL"))
    data_dir: Path = field(default_factory=lambda: Path(_s("DATA_DIR", str(ROOT / "data"))))
    artifacts_dir: Path = field(default_factory=lambda: Path(_s("ARTIFACTS_DIR", str(ROOT / "artifacts"))))


    def __post_init__(self) -> None:
        if self.scrape_mode not in {"live", "fixture"}:
            raise SystemExit("SCRAPE_MODE must be live or fixture")
        if self.lookback_mode not in {"auto", "full", "off"}:
            raise SystemExit("LOOKBACK_MODE must be auto, full or off")
        self.max_delay = max(self.max_delay, self.min_delay)
