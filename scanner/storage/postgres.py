"""Supabase or any Postgres 13+. Set DATABASE_URL to use it."""

from __future__ import annotations

from dataclasses import fields
from datetime import datetime

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from ..config import ROOT
from ..models import Run, Tender, iso
from .base import KEEP_RUNS

COLUMNS = [f.name for f in fields(Tender)]
# Set once when the row is created, never overwritten by a later scan
FIXED = {"bid_number", "first_seen_at", "first_seen_run"}


class PostgresStore:
    def __init__(self, url: str):
        # prepare_threshold=None keeps Supabase's transaction pooler (port 6543) working
        self.db = psycopg.connect(url, row_factory=dict_row, prepare_threshold=None, connect_timeout=20)
        have = self.db.execute("select to_regclass('tenders') t, to_regclass('scan_state') s").fetchone()
        if not (have["t"] and have["s"]):
            self.db.execute((ROOT / "supabase/schema.sql").read_text("utf-8"))
        self.db.commit()

    def load(self) -> dict[str, Tender]:
        rows = self.db.execute("select * from tenders").fetchall()
        self.db.commit()
        for r in rows:
            for k, v in r.items():
                if isinstance(v, datetime):
                    r[k] = iso(v)
        return {r["bid_number"]: Tender.from_dict(r) for r in rows}

    def save(self, tenders: dict[str, Tender]) -> None:
        sets = ", ".join(f"{c} = excluded.{c}" for c in COLUMNS if c not in FIXED)
        sql = (
            f"insert into tenders ({', '.join(COLUMNS)}) values ({', '.join(f'%({c})s' for c in COLUMNS)}) "
            f"on conflict (bid_number) do update set {sets}"
        )
        with self.db.transaction(), self.db.cursor() as cur:
            if tenders:
                cur.executemany(sql, [t.to_dict() for t in tenders.values()])
        self.db.commit()

    def runs(self) -> list[dict]:
        rows = self.db.execute(
            "select body from scan_runs order by started_at desc limit %s", (KEEP_RUNS,)
        ).fetchall()
        self.db.commit()
        return [r["body"] for r in rows]

    def save_run(self, run: Run) -> None:
        self.db.execute(
            "insert into scan_runs values (%s, %s, %s) on conflict (run_id) do update set body = excluded.body",
            (run.run_id, run.started_at, Jsonb(run.to_dict())),
        )
        self.db.commit()

    def state(self) -> dict:
        row = self.db.execute("select body from scan_state where id = 1").fetchone()
        self.db.commit()
        return row["body"] if row else {}

    def save_state(self, state: dict) -> None:
        self.db.execute(
            "insert into scan_state values (1, %s) on conflict (id) do update set body = excluded.body",
            (Jsonb(state),),
        )
        self.db.commit()
