"""KPI, trend, breakdown, funnel, exception and drill-down queries over analytics.v_orders.

All filtering is done with bound parameters; dimension and sort names are checked against allow-lists
before they are used as identifiers.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

DIMENSIONS = ("region", "warehouse", "category", "channel")
STATUSES = ("placed", "picked", "packed", "shipped", "delivered", "returned", "cancelled")
EXCEPTIONS = {
    "late": "Delivered after the promised date",
    "stuck": "Not shipped or cancelled 48+ hours after it was placed (at the data cut-off)",
    "defect": "Returned as damaged or the wrong item",
    "reshipped": "Had to be re-shipped",
    "outlier": "Unusually large order (kept, flagged by validation)",
}
SORTS = {
    "placed_at": "placed_at",
    "order_value": "order_value",
    "processing_hours": "processing_hours",
    "order_id": "order_id",
}
GRAINS = ("day", "week", "month")
STUCK_AFTER = timedelta(hours=48)
MAX_EXPORT_ROWS = 50_000


@dataclass(frozen=True)
class Filters:
    start: date
    end: date
    region: tuple[str, ...] = ()
    warehouse: tuple[str, ...] = ()
    category: tuple[str, ...] = ()
    channel: tuple[str, ...] = ()
    status: tuple[str, ...] = ()

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    def prior(self) -> Filters:
        """Same-length window immediately before this one."""
        return replace(self, start=self.start - timedelta(days=self.days), end=self.start - timedelta(days=1))


@dataclass
class Where:
    clause: sql.Composable
    params: dict[str, Any] = field(default_factory=dict)


def where(f: Filters, *, use_dates: bool = True, use_status: bool = True) -> Where:
    parts: list[sql.Composable] = []
    params: dict[str, Any] = {}
    if use_dates:
        parts.append(sql.SQL("placed_date BETWEEN %(start)s AND %(end)s"))
        params.update(start=f.start, end=f.end)
    for name in (*DIMENSIONS, "status"):
        values = getattr(f, name)
        if name == "status" and not use_status:
            continue
        if values:
            parts.append(sql.SQL("{} = ANY(%({})s)").format(sql.Identifier(name), sql.SQL(name)))
            params[name] = list(values)
    clause = sql.SQL(" AND ").join(parts) if parts else sql.SQL("TRUE")
    return Where(clause, params)


def _rate(numerator: Any, denominator: Any) -> dict[str, Any]:
    num = float(numerator or 0)
    den = float(denominator or 0)
    return {"value": (num / den) if den else None, "numerator": num, "denominator": den}


def _as_float(value: Any) -> float | None:
    return float(value) if isinstance(value, Decimal | int | float) else None


AGGREGATES = sql.SQL("""
    count(*)                         AS orders,
    coalesce(sum(is_cancelled), 0)   AS cancelled,
    count(picked_at)                 AS picked,
    count(packed_at)                 AS packed,
    coalesce(sum(is_shipped), 0)     AS shipped,
    coalesce(sum(is_delivered), 0)   AS delivered,
    coalesce(sum(is_on_time), 0)     AS on_time,
    coalesce(sum(is_defect), 0)      AS defects,
    coalesce(sum(is_reshipped), 0)   AS reshipped,
    coalesce(sum(processing_hours), 0) AS processing_hours_sum,
    coalesce(sum(order_value), 0)    AS order_value_sum
""")


def metrics_from(row: dict[str, Any]) -> dict[str, Any]:
    orders = int(row["orders"])
    return {
        "order_volume": {"value": orders, "numerator": None, "denominator": None},
        "cancellation_rate": _rate(row["cancelled"], orders),
        "completion_rate": _rate(row["delivered"], orders - int(row["cancelled"])),
        "on_time_rate": _rate(row["on_time"], row["delivered"]),
        "avg_processing_hours": _rate(row["processing_hours_sum"], row["shipped"]),
        "defect_rate": _rate(row["defects"], row["delivered"]),
        "rework_rate": _rate(row["reshipped"], row["shipped"]),
    }


def _aggregate(conn: psycopg.Connection, f: Filters) -> dict[str, Any]:
    w = where(f)
    query = sql.SQL("SELECT {} FROM analytics.v_orders WHERE {}").format(AGGREGATES, w.clause)
    with conn.cursor(row_factory=dict_row) as cur:
        row = cur.execute(query, w.params).fetchone()
    assert row is not None
    return row


def backlog(conn: psycopg.Connection, f: Filters) -> int:
    """Orders placed by the end of the window and neither shipped nor cancelled by then."""
    w = where(f, use_dates=False, use_status=False)
    cutoff = datetime.combine(f.end + timedelta(days=1), datetime.min.time()).isoformat() + "+00:00"
    query = sql.SQL(
        "SELECT count(*) FROM analytics.v_orders WHERE {} AND placed_at < %(cutoff)s "
        "AND (shipped_at IS NULL OR shipped_at >= %(cutoff)s) AND (cancelled_at IS NULL OR cancelled_at >= %(cutoff)s)"
    ).format(w.clause)
    row = conn.execute(query, {**w.params, "cutoff": cutoff}).fetchone()
    return int(row[0]) if row else 0


def processing_percentiles(conn: psycopg.Connection, f: Filters) -> dict[str, float | None]:
    w = where(f)
    query = sql.SQL(
        "SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY processing_hours), "
        "percentile_cont(0.9) WITHIN GROUP (ORDER BY processing_hours) "
        "FROM analytics.v_orders WHERE {} AND processing_hours IS NOT NULL"
    ).format(w.clause)
    row = conn.execute(query, w.params).fetchone()
    return {"median": _as_float(row[0]) if row else None, "p90": _as_float(row[1]) if row else None}


def kpi_summary(conn: psycopg.Connection, f: Filters) -> dict[str, Any]:
    prior = f.prior()
    current_metrics = metrics_from(_aggregate(conn, f))
    prior_metrics = metrics_from(_aggregate(conn, prior))
    current_metrics["backlog"] = {"value": backlog(conn, f), "numerator": None, "denominator": None}
    prior_metrics["backlog"] = {"value": backlog(conn, prior), "numerator": None, "denominator": None}
    return {
        "window": {"start": f.start, "end": f.end, "days": f.days},
        "prior_window": {"start": prior.start, "end": prior.end, "days": prior.days},
        "current": current_metrics,
        "prior": prior_metrics,
        "processing_hours": processing_percentiles(conn, f),
    }


def trends(conn: psycopg.Connection, f: Filters, grain: str) -> list[dict[str, Any]]:
    if grain not in GRAINS:
        raise ValueError(f"grain must be one of {GRAINS}")
    w = where(f)
    query = sql.SQL(
        "SELECT date_trunc({grain}, placed_date)::date AS period, {agg} FROM analytics.v_orders "
        "WHERE {where} GROUP BY 1 ORDER BY 1"
    ).format(grain=sql.Literal(grain), agg=AGGREGATES, where=w.clause)
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(query, w.params).fetchall()
    return [{"period": r["period"], **metrics_from(r)} for r in rows]


def breakdown(conn: psycopg.Connection, f: Filters, by: str) -> list[dict[str, Any]]:
    if by not in DIMENSIONS:
        raise ValueError(f"by must be one of {DIMENSIONS}")
    w = where(f)
    query = sql.SQL("SELECT {by} AS key, {agg} FROM analytics.v_orders WHERE {where} GROUP BY 1 ORDER BY 1").format(
        by=sql.Identifier(by), agg=AGGREGATES, where=w.clause
    )
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(query, w.params).fetchall()
    return [{"key": r["key"], **metrics_from(r)} for r in rows]


def funnel(conn: psycopg.Connection, f: Filters) -> list[dict[str, Any]]:
    row = _aggregate(conn, f)
    steps = [
        ("Placed", row["orders"]),
        ("Picked", row["picked"]),
        ("Packed", row["packed"]),
        ("Shipped", row["shipped"]),
        ("Delivered", row["delivered"]),
    ]
    placed = int(row["orders"]) or 1
    return [{"step": name, "orders": int(count), "share_of_placed": int(count) / placed} for name, count in steps] + [
        {"step": "Cancelled", "orders": int(row["cancelled"]), "share_of_placed": int(row["cancelled"]) / placed}
    ]


def data_as_of(conn: psycopg.Connection) -> datetime | None:
    """Latest event timestamp in the data (the extract's cut-off, approximately)."""
    row = conn.execute(
        "SELECT max(greatest(placed_at, picked_at, packed_at, shipped_at, delivered_at, cancelled_at)) "
        "FROM analytics.fact_orders"
    ).fetchone()
    return row[0] if row else None


def _exception_condition(kind: str) -> sql.Composable:
    conditions = {
        "late": sql.SQL("is_delivered = 1 AND is_on_time = 0"),
        "stuck": sql.SQL(
            "shipped_at IS NULL AND cancelled_at IS NULL AND placed_at < %(as_of)s::timestamptz - interval '48 hours'"
        ),
        "defect": sql.SQL("is_defect = 1"),
        "reshipped": sql.SQL("is_reshipped = 1"),
        "outlier": sql.SQL("is_outlier"),
    }
    if kind not in conditions:
        raise ValueError(f"exception must be one of {tuple(conditions)}")
    return conditions[kind]


def exception_counts(conn: psycopg.Connection, f: Filters) -> list[dict[str, Any]]:
    w = where(f)
    as_of = data_as_of(conn)
    selects = sql.SQL(", ").join(
        sql.SQL("count(*) FILTER (WHERE {}) AS {}").format(_exception_condition(k), sql.Identifier(k))
        for k in EXCEPTIONS
    )
    with conn.cursor(row_factory=dict_row) as cur:
        row = cur.execute(
            sql.SQL("SELECT {} FROM analytics.v_orders WHERE {}").format(selects, w.clause),
            {**w.params, "as_of": as_of},
        ).fetchone()
    assert row is not None
    return [{"kind": k, "label": label, "orders": int(row[k])} for k, label in EXCEPTIONS.items()]


RECORD_COLUMNS = (
    "order_id",
    "placed_at",
    "placed_date",
    "region",
    "warehouse",
    "category",
    "channel",
    "status",
    "quantity",
    "order_value",
    "promised_date",
    "picked_at",
    "packed_at",
    "shipped_at",
    "delivered_at",
    "cancelled_at",
    "return_reason",
    "processing_hours",
    "is_on_time",
    "is_defect",
    "is_reshipped",
    "is_outlier",
    "customer_id",
    "source_file",
    "source_row",
    "delivery_note",
)


def _records_query(
    f: Filters, exception: str | None, sort: str, descending: bool
) -> tuple[sql.Composable, sql.Composable, dict[str, Any]]:
    """Returns (FROM ... WHERE ..., ORDER BY ..., params)."""
    if sort not in SORTS:
        raise ValueError(f"sort must be one of {tuple(SORTS)}")
    w = where(f)
    condition = _exception_condition(exception) if exception else sql.SQL("TRUE")
    query = sql.SQL("FROM analytics.v_orders WHERE {} AND {}").format(w.clause, condition)
    order = sql.SQL("ORDER BY {} {} NULLS LAST, order_id").format(
        sql.Identifier(SORTS[sort]), sql.SQL("DESC" if descending else "ASC")
    )
    return query, order, w.params


def records(
    conn: psycopg.Connection,
    f: Filters,
    *,
    exception: str | None = None,
    sort: str = "placed_at",
    descending: bool = True,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    page = max(page, 1)
    page_size = min(max(page_size, 1), 200)
    body, order, params = _records_query(f, exception, sort, descending)
    as_of = data_as_of(conn) if exception == "stuck" else None
    params = {**params, "as_of": as_of, "limit": page_size, "offset": (page - 1) * page_size}
    columns = sql.SQL(", ").join(sql.Identifier(c) for c in RECORD_COLUMNS)
    with conn.cursor(row_factory=dict_row) as cur:
        items = cur.execute(
            sql.SQL("SELECT {} {} {} LIMIT %(limit)s OFFSET %(offset)s").format(columns, body, order), params
        ).fetchall()
        total_query = sql.SQL("SELECT count(*) AS n {}").format(body)
        total_row = cur.execute(total_query, params).fetchone()
    return {"items": items, "total": int(total_row["n"]) if total_row else 0, "page": page, "page_size": page_size}


def export_rows(
    conn: psycopg.Connection,
    f: Filters,
    *,
    exception: str | None = None,
    sort: str = "placed_at",
    descending: bool = True,
) -> list[dict[str, Any]]:
    body, order, params = _records_query(f, exception, sort, descending)
    params = {**params, "as_of": data_as_of(conn) if exception == "stuck" else None, "limit": MAX_EXPORT_ROWS}
    columns = sql.SQL(", ").join(sql.Identifier(c) for c in RECORD_COLUMNS)
    with conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(sql.SQL("SELECT {} {} {} LIMIT %(limit)s").format(columns, body, order), params).fetchall()


def filter_options(conn: psycopg.Connection) -> dict[str, Any]:
    options: dict[str, Any] = {}
    for name in DIMENSIONS:
        options[name] = [
            r[0]
            for r in conn.execute(
                sql.SQL("SELECT DISTINCT {0} FROM analytics.v_orders ORDER BY 1").format(sql.Identifier(name))
            ).fetchall()
        ]
    options["status"] = list(STATUSES)
    row = conn.execute("SELECT min(placed_date), max(placed_date) FROM analytics.v_orders").fetchone()
    options["date_min"], options["date_max"] = (row[0], row[1]) if row else (None, None)
    return options
