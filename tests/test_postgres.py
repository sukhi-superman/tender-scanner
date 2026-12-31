"""Runs only when TEST_DATABASE_URL points at a throwaway database."""

import os
from datetime import timedelta

import pytest
from conftest import NOW

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")


def test_same_results_as_the_json_store(settings, scan):
    import psycopg

    from scanner.storage.base import JsonStore
    from scanner.storage.postgres import PostgresStore

    with psycopg.connect(URL, autocommit=True) as c:
        c.execute("drop table if exists tenders, scan_runs, scan_state")
    s = settings()
    r = scan(s, store=PostgresStore(URL))
    assert r.new_tenders == 35
    r2 = scan(s, now=NOW + timedelta(hours=16), store=PostgresStore(URL))
    assert r2.new_tenders == 0
    assert r2.coverage_report["lookback_from"] == "2026-12-28"

    store = PostgresStore(URL)
    db, files = store.load(), JsonStore(s.data_dir).load()
    assert {k: v.to_dict() for k, v in db.items()} == {k: v.to_dict() for k, v in files.items()}
    assert len(store.runs()) == 2
