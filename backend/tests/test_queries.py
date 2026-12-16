"""Every documented query in sql/queries runs against the fixture load and returns rows."""

from __future__ import annotations

from pathlib import Path

import psycopg
import pytest

QUERIES = sorted((Path(__file__).resolve().parent.parent / "sql" / "queries").glob("*.sql"))


def test_there_are_at_least_ten_documented_queries() -> None:
    assert len(QUERIES) >= 10
    for q in QUERIES:
        assert q.read_text(encoding="utf-8").startswith("-- "), f"{q.name} needs a leading comment"


@pytest.mark.parametrize("path", QUERIES, ids=lambda p: p.stem)
def test_query_runs(loaded: psycopg.Connection, path: Path) -> None:
    rows = loaded.execute(path.read_text(encoding="utf-8")).fetchall()  # type: ignore[arg-type]
    assert rows, f"{path.name} returned no rows on the fixture"


def test_reconciliation_query_is_all_ok(loaded: psycopg.Connection) -> None:
    path = next(p for p in QUERIES if p.stem.startswith("11_"))
    rows = loaded.execute(path.read_text(encoding="utf-8")).fetchall()  # type: ignore[arg-type]
    assert all(r[1] for r in rows), rows
