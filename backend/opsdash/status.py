"""Pipeline status (freshness, last failure) and data-quality read models for the API."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from opsdash.analytics import data_as_of
from opsdash.generate import COLUMNS

ISSUE_SEVERITIES = ("rejected", "warning")


def pipeline_status(conn: psycopg.Connection, stale_after_hours: float, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    with conn.cursor(row_factory=dict_row) as cur:
        last_success = cur.execute(
            "SELECT run_id, source_file, started_at, finished_at FROM ops.ingestion_runs "
            "WHERE status = 'succeeded' ORDER BY finished_at DESC LIMIT 1"
        ).fetchone()
        last_attempt = cur.execute(
            "SELECT run_id, source_file, status, started_at, finished_at, message FROM ops.ingestion_runs "
            "WHERE status IN ('succeeded', 'failed') ORDER BY started_at DESC LIMIT 1"
        ).fetchone()
        facts = cur.execute("SELECT count(*) AS n FROM analytics.fact_orders").fetchone()
    fact_rows = int(facts["n"]) if facts else 0
    if last_success is None:
        state = "failed" if last_attempt and last_attempt["status"] == "failed" else "empty"
        return {
            "state": state,
            "last_success": None,
            "last_attempt": last_attempt,
            "stale": True,
            "stale_after_hours": stale_after_hours,
            "data_as_of": None,
            "fact_rows": fact_rows,
            "checked_at": now,
        }
    stale = now - last_success["finished_at"] > timedelta(hours=stale_after_hours)
    failed_since = last_attempt is not None and last_attempt["status"] == "failed"
    state = "failed" if failed_since else ("stale" if stale else ("empty" if fact_rows == 0 else "ok"))
    return {
        "state": state,
        "last_success": last_success,
        "last_attempt": last_attempt,
        "stale": stale,
        "stale_after_hours": stale_after_hours,
        "data_as_of": data_as_of(conn),
        "fact_rows": fact_rows,
        "checked_at": now,
    }


CURRENT_RUNS = """
    SELECT DISTINCT ON (source_file) run_id FROM ops.ingestion_runs
    WHERE status = 'succeeded' ORDER BY source_file, finished_at DESC
"""


def quality_summary(conn: psycopg.Connection, stale_after_hours: float) -> dict[str, Any]:
    with conn.cursor(row_factory=dict_row) as cur:
        checks = cur.execute(
            "SELECT dimension, check_name, scope, checked_rows, failed_rows, threshold, passed, detail, checked_at "
            "FROM ops.data_quality_results "
            "WHERE checked_at = (SELECT max(checked_at) FROM ops.data_quality_results) ORDER BY result_id"
        ).fetchall()
        by_rule = cur.execute(
            f"SELECT severity, dimension, rule, count(*) AS issues, count(DISTINCT (run_id, source_row)) AS rows "
            f"FROM ops.row_issues WHERE run_id IN ({CURRENT_RUNS}) GROUP BY 1, 2, 3 ORDER BY 1, 5 DESC"
        ).fetchall()
        runs = cur.execute(
            "SELECT run_id, source_file, status, started_at, finished_at, rows_read, rows_loaded, rows_rejected, "
            "rows_warned, message FROM ops.ingestion_runs ORDER BY run_id DESC LIMIT 50"
        ).fetchall()
    status = pipeline_status(conn, stale_after_hours)
    # Freshness is judged now, not when the pipeline last ran.
    for check in checks:
        if check["dimension"] == "freshness":
            check["passed"] = status["last_success"] is not None and not status["stale"]
            check["failed_rows"] = 0 if check["passed"] else 1
            check["detail"] = f"last successful load must be within {stale_after_hours:g} h (evaluated now)"
    for check in checks:
        rows = check["checked_rows"] or 0
        check["failure_ratio"] = (check["failed_rows"] / rows) if rows else None
    return {"checks": checks, "by_rule": by_rule, "runs": runs, "status": status}


def issues(
    conn: psycopg.Connection,
    *,
    rule: str | None = None,
    severity: str | None = None,
    source_file: str | None = None,
    order_id: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    page, page_size = max(page, 1), min(max(page_size, 1), 200)
    parts: list[sql.Composable] = [sql.SQL(f"run_id IN ({CURRENT_RUNS})")]
    params: dict[str, Any] = {"limit": page_size, "offset": (page - 1) * page_size}
    for name, value in (("rule", rule), ("severity", severity), ("source_file", source_file), ("order_id", order_id)):
        if value:
            parts.append(sql.SQL("{} = %({})s").format(sql.Identifier(name), sql.SQL(name)))
            params[name] = value
    where_clause = sql.SQL(" AND ").join(parts)
    with conn.cursor(row_factory=dict_row) as cur:
        items = cur.execute(
            sql.SQL(
                "SELECT issue_id, run_id, source_file, source_row, order_id, severity, rule, dimension, field, detail "
                "FROM ops.row_issues WHERE {} ORDER BY source_file, source_row, issue_id "
                "LIMIT %(limit)s OFFSET %(offset)s"
            ).format(where_clause),
            params,
        ).fetchall()
        total = cur.execute(
            sql.SQL("SELECT count(*) AS n FROM ops.row_issues WHERE {}").format(where_clause), params
        ).fetchone()
    return {"items": items, "total": int(total["n"]) if total else 0, "page": page, "page_size": page_size}


def source_row(conn: psycopg.Connection, run_id: int, row_number: int) -> dict[str, Any] | None:
    """The raw row exactly as received, for tracing an issue back to its source."""
    columns = sql.SQL(", ").join(sql.Identifier(c) for c in ("run_id", "source_file", "source_row", *COLUMNS))
    with conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(
            sql.SQL("SELECT {} FROM raw.orders WHERE run_id = %s AND source_row = %s").format(columns),
            (run_id, row_number),
        ).fetchone()
