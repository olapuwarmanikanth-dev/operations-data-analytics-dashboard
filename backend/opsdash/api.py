"""Read-only dashboard API. Connects with READER_DATABASE_URL (a SELECT-only role in deployments)."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from opsdash import __version__, analytics, status
from opsdash.config import get_settings
from opsdash.db import to_psycopg_url

_pool: ConnectionPool | None = None


def get_pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        url = get_settings().api_database_url
        if not url:
            raise RuntimeError("READER_DATABASE_URL / DATABASE_URL is not set")
        _pool = ConnectionPool(
            to_psycopg_url(url),
            min_size=1,
            max_size=5,
            open=True,
            kwargs={"options": "-c TimeZone=UTC -c default_transaction_read_only=on", "autocommit": True},
        )
    return _pool


def get_conn() -> Iterator[psycopg.Connection]:
    with get_pool().connection() as conn:
        yield conn


@asynccontextmanager
async def lifespan(_: FastAPI):  # type: ignore[no-untyped-def]
    yield
    if _pool is not None:
        _pool.close()


app = FastAPI(title="Operations analytics API", version=__version__, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_methods=["GET"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)

Conn = Annotated[psycopg.Connection, Depends(get_conn)]
MAX_WINDOW_DAYS = 731


@app.exception_handler(ValueError)
async def value_error(_: Request, error: ValueError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": str(error)})


def filters(
    conn: Conn,
    start: date | None = None,
    end: date | None = None,
    region: Annotated[list[str] | None, Query()] = None,
    warehouse: Annotated[list[str] | None, Query()] = None,
    category: Annotated[list[str] | None, Query()] = None,
    channel: Annotated[list[str] | None, Query()] = None,
    status_: Annotated[list[str] | None, Query(alias="status")] = None,
) -> analytics.Filters:
    """Date window defaults to the last 30 days of available data (inclusive, UTC dates)."""
    if end is None:
        row = conn.execute("SELECT max(placed_date) FROM analytics.v_orders").fetchone()
        end = row[0] if row and row[0] else datetime.now(UTC).date()
    if start is None:
        start = end - timedelta(days=29)
    if start > end:
        raise HTTPException(422, "start must be on or before end")
    if (end - start).days + 1 > MAX_WINDOW_DAYS:
        raise HTTPException(422, f"date window is limited to {MAX_WINDOW_DAYS} days")
    for value in status_ or []:
        if value not in analytics.STATUSES:
            raise HTTPException(422, f"unknown status: {value}")
    return analytics.Filters(
        start=start,
        end=end,
        region=tuple(region or ()),
        warehouse=tuple(warehouse or ()),
        category=tuple(category or ()),
        channel=tuple(channel or ()),
        status=tuple(status_ or ()),
    )


F = Annotated[analytics.Filters, Depends(filters)]


@app.get("/api/v1/health")
def health(conn: Conn) -> dict[str, Any]:
    conn.execute("SELECT 1")
    return {"status": "ok", "version": __version__}


@app.get("/api/v1/status")
def pipeline_status(conn: Conn) -> dict[str, Any]:
    return status.pipeline_status(conn, get_settings().stale_after_hours)


@app.get("/api/v1/options")
def options(conn: Conn) -> dict[str, Any]:
    return analytics.filter_options(conn)


@app.get("/api/v1/metrics")
def metric_definitions(conn: Conn) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        return cur.execute("SELECT * FROM ops.metric_definitions ORDER BY metric_key").fetchall()


@app.get("/api/v1/kpis")
def kpis(conn: Conn, f: F) -> dict[str, Any]:
    return analytics.kpi_summary(conn, f)


@app.get("/api/v1/trends")
def trends(conn: Conn, f: F, grain: str = "day") -> dict[str, Any]:
    return {"grain": grain, "points": analytics.trends(conn, f, grain)}


@app.get("/api/v1/breakdown")
def breakdown(conn: Conn, f: F, by: str = "region") -> dict[str, Any]:
    return {"by": by, "rows": analytics.breakdown(conn, f, by)}


@app.get("/api/v1/funnel")
def funnel(conn: Conn, f: F) -> list[dict[str, Any]]:
    return analytics.funnel(conn, f)


@app.get("/api/v1/exceptions")
def exceptions(conn: Conn, f: F) -> list[dict[str, Any]]:
    return analytics.exception_counts(conn, f)


@app.get("/api/v1/records")
def records(
    conn: Conn,
    f: F,
    exception: str | None = None,
    sort: str = "placed_at",
    desc: bool = True,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict[str, Any]:
    return analytics.records(conn, f, exception=exception, sort=sort, descending=desc, page=page, page_size=page_size)


FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def csv_safe(value: Any) -> Any:
    """Neutralise spreadsheet formula injection in text cells (OWASP CSV injection guidance)."""
    if isinstance(value, datetime):
        return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(value, Decimal | date | int | float | bool) or value is None:
        return value
    text = str(value)
    return "'" + text if text.startswith(FORMULA_PREFIXES) else text


@app.get("/api/v1/records.csv")
def export_records(
    conn: Conn, f: F, exception: str | None = None, sort: str = "placed_at", desc: bool = True
) -> Response:
    rows = analytics.export_rows(conn, f, exception=exception, sort=sort, descending=desc)
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(analytics.RECORD_COLUMNS)
    for row in rows:
        writer.writerow([csv_safe(row[c]) for c in analytics.RECORD_COLUMNS])
    name = f"orders_{f.start.isoformat()}_{f.end.isoformat()}" + (f"_{exception}" if exception else "") + ".csv"
    return Response(
        content="﻿" + buffer.getvalue(),  # BOM so spreadsheet apps read UTF-8
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "X-Row-Count": str(len(rows)),
            "X-Timezone": "UTC",
        },
    )


@app.get("/api/v1/quality")
def quality(conn: Conn) -> dict[str, Any]:
    return status.quality_summary(conn, get_settings().stale_after_hours)


@app.get("/api/v1/quality/issues")
def quality_issues(
    conn: Conn,
    rule: str | None = None,
    severity: str | None = None,
    source_file: str | None = None,
    order_id: str | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict[str, Any]:
    if severity and severity not in status.ISSUE_SEVERITIES:
        raise HTTPException(422, "severity must be rejected or warning")
    return status.issues(
        conn, rule=rule, severity=severity, source_file=source_file, order_id=order_id, page=page, page_size=page_size
    )


@app.get("/api/v1/quality/source-row")
def quality_source_row(conn: Conn, run_id: int, row: Annotated[int, Query(ge=1)]) -> dict[str, Any]:
    found = status.source_row(conn, run_id, row)
    if found is None:
        raise HTTPException(404, "source row not found")
    return found


# Optional: serve the built dashboard from the same process (single-container deployment).
_web = get_settings().web_dist_dir
if _web and Path(_web).is_dir():
    web_root = Path(_web).resolve()

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise HTTPException(404)
        candidate = (web_root / path).resolve()
        if path and candidate.is_file() and web_root in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(web_root / "index.html")
