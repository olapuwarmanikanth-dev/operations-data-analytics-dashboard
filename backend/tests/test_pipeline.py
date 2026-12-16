"""Ingestion idempotency, failure handling, transform and data-quality results (PostgreSQL)."""

from __future__ import annotations

from pathlib import Path

import psycopg
import pytest

from opsdash.ingest import ingest_file, source_files
from opsdash.pipeline import transform


def scalar(conn: psycopg.Connection, query: str) -> int:
    row = conn.execute(query).fetchone()
    assert row is not None
    return int(row[0])


def test_ingest_records_counts_and_keeps_raw_rows(db: psycopg.Connection, fixture_dir: Path) -> None:
    outcome = ingest_file(db, source_files(fixture_dir)[0])
    assert (outcome.status, outcome.rows_read, outcome.rows_loaded, outcome.rows_rejected, outcome.rows_warned) == (
        "succeeded",
        13,
        10,
        3,
        1,
    )
    assert scalar(db, "SELECT count(*) FROM raw.orders") == 13  # raw keeps every row, including rejected ones
    assert scalar(db, "SELECT count(*) FROM clean.orders") == 10
    row = db.execute(
        "SELECT source_file, source_row, rule, detail FROM ops.row_issues WHERE rule = 'unknown_region'"
    ).fetchone()
    assert row == ("orders_2026-03.csv", 11, "unknown_region", "region 'Atlantis' is not a known region")


def test_reingesting_the_same_file_is_a_no_op(db: psycopg.Connection, fixture_dir: Path) -> None:
    path = source_files(fixture_dir)[0]
    ingest_file(db, path)
    transform(db)
    again = ingest_file(db, path)
    transform(db)
    assert again.status == "skipped"
    assert scalar(db, "SELECT count(*) FROM raw.orders") == 13
    assert scalar(db, "SELECT count(*) FROM clean.orders") == 10
    assert scalar(db, "SELECT count(*) FROM analytics.fact_orders") == 10
    assert scalar(db, "SELECT count(*) FROM ops.ingestion_runs WHERE status = 'succeeded'") == 1


def test_corrected_extract_updates_orders_instead_of_duplicating(db: psycopg.Connection, fixture_dir: Path) -> None:
    path = source_files(fixture_dir)[0]
    ingest_file(db, path)
    corrected = fixture_dir / "orders_2026-03_corrected.csv"
    corrected.write_text(path.read_text().replace("T-011,CUST-00012", "T-011,CUST-99999"), encoding="utf-8")
    assert ingest_file(db, corrected).status == "succeeded"
    transform(db)
    assert scalar(db, "SELECT count(*) FROM analytics.fact_orders") == 10
    row = db.execute("SELECT customer_id, source_file FROM analytics.fact_orders WHERE order_id = 'T-011'").fetchone()
    assert row == ("CUST-99999", "orders_2026-03_corrected.csv")


def test_a_broken_file_is_recorded_as_failed_and_loads_nothing(db: psycopg.Connection, tmp_path: Path) -> None:
    bad = tmp_path / "orders_bad.csv"
    bad.write_text("order_id,customer_id\nX,Y\n", encoding="utf-8")
    with pytest.raises(ValueError):
        ingest_file(db, bad)
    run = db.execute("SELECT status, message FROM ops.ingestion_runs").fetchone()
    assert run is not None and run[0] == "failed" and "missing columns" in run[1]
    assert scalar(db, "SELECT count(*) FROM raw.orders") == 0


def test_transform_is_idempotent_and_builds_the_star_schema(loaded: psycopg.Connection) -> None:
    before = scalar(loaded, "SELECT count(*) FROM analytics.fact_orders")
    transform(loaded)
    transform(loaded)
    assert scalar(loaded, "SELECT count(*) FROM analytics.fact_orders") == before == 10
    assert scalar(loaded, "SELECT count(*) FROM analytics.dim_region") == 5
    # dim_date covers every day between the first and last placed date (UTC): 2026-02-28 .. 2026-03-03
    assert scalar(loaded, "SELECT count(*) FROM analytics.dim_date") == 4
    flags = loaded.execute(
        "SELECT is_on_time, is_defect, is_reshipped, processing_hours FROM analytics.fact_orders "
        "WHERE order_id = 'T-004'"
    ).fetchone()
    assert flags is not None and flags[:3] == (1, 1, 0) and float(flags[3]) == 6.0
    assert scalar(loaded, "SELECT placed_date_key FROM analytics.fact_orders WHERE order_id = 'T-004'") == 20260301


def test_quality_results_cover_every_dimension(loaded: psycopg.Connection) -> None:
    rows = loaded.execute(
        "SELECT dimension, check_name, checked_rows, failed_rows, passed FROM ops.data_quality_results"
    ).fetchall()
    by_name = {r[1]: r for r in rows}
    assert {r[0] for r in rows} == {"completeness", "uniqueness", "validity", "consistency", "freshness"}
    assert by_name["source rows rejected for completeness"][2:] == (13, 1, False)  # 1/13 > 1% threshold
    assert by_name["source rows rejected for uniqueness"][2:] == (13, 1, False)
    assert by_name["source rows rejected for validity"][2:] == (13, 1, False)
    assert by_name["fact rows match clean rows"][3:] == (0, True)
    assert scalar(loaded, "SELECT count(*) FROM ops.metric_definitions") == 8
