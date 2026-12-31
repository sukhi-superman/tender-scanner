from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Protocol

from ..models import Run, Tender

KEEP_RUNS = 120


class Store(Protocol):
    def load(self) -> dict[str, Tender]: ...
    def save(self, tenders: dict[str, Tender]) -> None: ...
    def runs(self) -> list[dict]: ...  # newest first
    def save_run(self, run: Run) -> None: ...
    def state(self) -> dict: ...
    def save_state(self, state: dict) -> None: ...


def write_json(path: Path, obj) -> None:
    """Write then rename, so a crash never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", "utf-8")
    os.replace(tmp, path)


def read_json(path: Path, default):
    return json.loads(path.read_text("utf-8")) if path.exists() else default


class JsonStore:
    """Files in data/, committed by the workflow. The dashboard reads the same files."""

    def __init__(self, data_dir: Path):
        self.dir = data_dir

    def load(self) -> dict[str, Tender]:
        raw = read_json(self.dir / "tenders.json", {})
        return {t["bid_number"]: Tender.from_dict(t) for t in raw.get("tenders", [])}

    def save(self, tenders: dict[str, Tender]) -> None:
        pass  # export() writes tenders.json for every store

    def runs(self) -> list[dict]:
        return read_json(self.dir / "runs.json", {}).get("runs", [])

    def save_run(self, run: Run) -> None:
        rest = [r for r in self.runs() if r["run_id"] != run.run_id]
        write_json(self.dir / "runs.json", {"runs": [run.to_dict(), *rest][:KEEP_RUNS]})

    def state(self) -> dict:
        return read_json(self.dir / "state.json", {})

    def save_state(self, state: dict) -> None:
        write_json(self.dir / "state.json", state)


def export(data_dir: Path, tenders: list[Tender], runs: list[dict], keywords: list[dict], at: str) -> None:
    """The dashboard's data files, written whichever store is in use."""
    write_json(
        data_dir / "tenders.json",
        {"generated_at": at, "keywords": keywords, "tenders": [t.to_dict() for t in tenders]},
    )
    write_json(data_dir / "runs.json", {"runs": runs[:KEEP_RUNS]})


def open_store(database_url: str, data_dir: Path) -> Store:
    if database_url:
        from .postgres import PostgresStore

        return PostgresStore(database_url)
    return JsonStore(data_dir)
