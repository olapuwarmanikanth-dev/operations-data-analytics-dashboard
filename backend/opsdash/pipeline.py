"""Transform (clean -> star schema), metric dictionary load and dataset-level data-quality checks."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import psycopg
import yaml

from opsdash.config import BACKEND_DIR
from opsdash.db import read_sql

METRICS_FILE = BACKEND_DIR / "metrics" / "metric_definitions.yaml"

FILTERS_TEXT = "date range (placed_date), region, warehouse, category, channel, status"

# Max share of current source rows allowed to fail each dimension before the check fails.
THRESHOLDS = {"completeness": 0.01, "uniqueness": 0.005, "validity": 0.02, "consistency": 0.01}


@dataclass
class QualityCheck:
    dimension: str
    check_name: str
    scope: str
    checked_rows: int
    failed_rows: int
    threshold: float
    detail: str

    @property
    def passed(self) -> bool:
        if self.checked_rows == 0:
            return self.failed_rows == 0
        return self.failed_rows / self.checked_rows <= self.threshold


def load_metric_definitions(conn: psycopg.Connection) -> int:
    definitions: dict[str, dict[str, Any]] = yaml.safe_load(METRICS_FILE.read_text(encoding="utf-8"))
    with conn.cursor() as cur:
        cur.execute("DELETE FROM ops.metric_definitions")
        cur.executemany(
            "INSERT INTO ops.metric_definitions (metric_key, label, meaning, formula, numerator, denominator, unit, "
            "grain, date_basis, filters, owner, caveats, higher_is_better) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            [
                (
                    key,
                    d["label"],
                    d["meaning"],
                    d["formula"],
                    d.get("numerator"),
                    d.get("denominator"),
                    d["unit"],
                    d["grain"],
                    d["date_basis"],
                    FILTERS_TEXT,
                    d["owner"],
                    d["caveats"],
                    d.get("higher_is_better"),
                )
                for key, d in definitions.items()
            ],
        )
    return len(definitions)


# Rows of the most recent successful load of each source file are the "current" source rows.
CURRENT_RUNS = """
    SELECT DISTINCT ON (source_file) run_id
    FROM ops.ingestion_runs WHERE status = 'succeeded'
    ORDER BY source_file, finished_at DESC
"""


def run_quality_checks(conn: psycopg.Connection) -> list[QualityCheck]:
    total = conn.execute(f"SELECT count(*) FROM raw.orders WHERE run_id IN ({CURRENT_RUNS})").fetchone()
    source_rows = int(total[0]) if total else 0
    by_dimension: dict[str, int] = dict(
        conn.execute(
            f"""SELECT dimension, count(DISTINCT (run_id, source_row))
                FROM ops.row_issues WHERE severity = 'rejected' AND run_id IN ({CURRENT_RUNS})
                GROUP BY dimension"""
        ).fetchall()
    )
    warned = conn.execute(
        f"SELECT count(DISTINCT (run_id, source_row)) FROM ops.row_issues "
        f"WHERE severity = 'warning' AND run_id IN ({CURRENT_RUNS})"
    ).fetchone()
    checks = [
        QualityCheck(
            dim,
            f"source rows rejected for {dim}",
            "raw.orders (current files)",
            source_rows,
            int(by_dimension.get(dim, 0)),
            threshold,
            f"rows with at least one {dim} rule broken; see ops.row_issues",
        )
        for dim, threshold in THRESHOLDS.items()
    ]
    checks.append(
        QualityCheck(
            "validity",
            "outlier rows flagged (kept)",
            "raw.orders (current files)",
            source_rows,
            int(warned[0]) if warned else 0,
            0.01,
            "quantity > 100 or order_value > 20,000; kept with is_outlier",
        )
    )

    def count(sql: str) -> int:
        row = conn.execute(sql).fetchone()
        return int(row[0]) if row else 0

    clean_rows = count("SELECT count(*) FROM clean.orders")
    fact_rows = count("SELECT count(*) FROM analytics.fact_orders")
    checks += [
        QualityCheck(
            "consistency",
            "fact rows match clean rows",
            "analytics.fact_orders",
            clean_rows,
            abs(clean_rows - fact_rows),
            0.0,
            f"clean={clean_rows}, fact={fact_rows}",
        ),
        QualityCheck(
            "consistency",
            "delivered orders were shipped first",
            "analytics.fact_orders",
            fact_rows,
            count(
                "SELECT count(*) FROM analytics.fact_orders WHERE delivered_at IS NOT NULL "
                "AND (shipped_at IS NULL OR delivered_at < shipped_at)"
            ),
            0.0,
            "delivered_at needs an earlier shipped_at",
        ),
        QualityCheck(
            "uniqueness",
            "one fact row per order",
            "analytics.fact_orders",
            fact_rows,
            fact_rows - count("SELECT count(DISTINCT order_id) FROM analytics.fact_orders"),
            0.0,
            "order_id is unique in the fact table",
        ),
        QualityCheck(
            "freshness",
            "last successful load within the freshness window",
            "ops.ingestion_runs",
            1,
            0 if count("SELECT count(*) FROM ops.ingestion_runs WHERE status = 'succeeded'") else 1,
            0.0,
            "re-evaluated live by the API against STALE_AFTER_HOURS",
        ),
    ]
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO ops.data_quality_results (dimension, check_name, scope, checked_rows, failed_rows, "
            "threshold, passed, detail) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            [
                (c.dimension, c.check_name, c.scope, c.checked_rows, c.failed_rows, c.threshold, c.passed, c.detail)
                for c in checks
            ],
        )
    return checks


def transform(conn: psycopg.Connection) -> dict[str, int]:
    """Rebuild the star schema from the clean layer, load metric definitions, run quality checks."""
    with conn.cursor() as cur:
        cur.execute(read_sql("transform.sql"))
    metrics = load_metric_definitions(conn)
    checks = run_quality_checks(conn)
    conn.commit()
    row = conn.execute("SELECT count(*) FROM analytics.fact_orders").fetchone()
    return {
        "fact_rows": int(row[0]) if row else 0,
        "metrics": metrics,
        "quality_checks": len(checks),
        "quality_failed": sum(1 for c in checks if not c.passed),
    }
