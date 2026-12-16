"""HTTP API: filters, validation, drill-down, CSV export safety, pipeline states."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime, timedelta

import psycopg
from fastapi.testclient import TestClient

from opsdash import status
from opsdash.api import csv_safe

WINDOW = {"start": "2026-03-01", "end": "2026-03-02"}


def test_kpis_endpoint_with_filters(client: TestClient) -> None:
    body = client.get("/api/v1/kpis", params=WINDOW).json()
    assert body["current"]["order_volume"]["value"] == 8
    assert body["prior_window"] == {"start": "2026-02-27", "end": "2026-02-28", "days": 2}
    north = client.get("/api/v1/kpis", params={**WINDOW, "region": ["North", "East"]}).json()
    assert north["current"]["order_volume"]["value"] == 5


def test_default_window_is_the_last_30_days_of_data(client: TestClient) -> None:
    body = client.get("/api/v1/kpis").json()
    assert body["window"] == {"start": "2026-02-02", "end": "2026-03-03", "days": 30}


def test_bad_input_is_rejected(client: TestClient) -> None:
    assert client.get("/api/v1/kpis", params={"start": "2026-03-05", "end": "2026-03-01"}).status_code == 422
    assert client.get("/api/v1/kpis", params={"start": "2020-01-01", "end": "2026-03-01"}).status_code == 422
    assert client.get("/api/v1/kpis", params={"status": "lost"}).status_code == 422
    assert client.get("/api/v1/trends", params={"grain": "hour"}).status_code == 422
    assert client.get("/api/v1/breakdown", params={"by": "customer_id"}).status_code == 422
    assert client.get("/api/v1/records", params={"sort": "1;drop"}).status_code == 422
    assert client.get("/api/v1/records", params={"exception": "nope"}).status_code == 422
    assert client.get("/api/v1/records", params={"page_size": 1000}).status_code == 422


def test_trends_breakdown_funnel_exceptions(client: TestClient) -> None:
    trend = client.get("/api/v1/trends", params={**WINDOW, "grain": "day"}).json()
    assert [p["order_volume"]["value"] for p in trend["points"]] == [4, 4]
    rows = client.get("/api/v1/breakdown", params={**WINDOW, "by": "channel"}).json()["rows"]
    assert sum(r["order_volume"]["value"] for r in rows) == 8
    assert client.get("/api/v1/funnel", params=WINDOW).json()[0] == {
        "step": "Placed",
        "orders": 8,
        "share_of_placed": 1.0,
    }
    kinds = {e["kind"]: e["orders"] for e in client.get("/api/v1/exceptions", params=WINDOW).json()}
    assert kinds["stuck"] == 1


def test_records_drilldown(client: TestClient) -> None:
    body = client.get("/api/v1/records", params={**WINDOW, "exception": "stuck"}).json()
    assert body["total"] == 1 and body["items"][0]["order_id"] == "T-007"
    assert body["items"][0]["placed_at"] == "2026-03-02T13:00:00Z"


def test_csv_export_matches_the_filter_and_neutralises_formulas(client: TestClient) -> None:
    response = client.get("/api/v1/records.csv", params={**WINDOW, "sort": "order_id", "desc": "false"})
    assert response.status_code == 200
    assert response.headers["content-disposition"] == 'attachment; filename="orders_2026-03-01_2026-03-02.csv"'
    assert response.headers["x-row-count"] == "8"
    rows = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert [r["order_id"] for r in rows] == ["T-001", "T-002", "T-003", "T-004", "T-005", "T-007", "T-009", "T-011"]
    assert rows[0]["placed_at"] == "2026-03-01T10:00:00Z"  # UTC, explicit
    assert rows[3]["placed_at"] == "2026-03-01T19:00:00Z"  # converted from +05:30
    notes = {r["order_id"]: r["delivery_note"] for r in rows}
    assert notes["T-001"] == "'-fragile-" and notes["T-002"] == "'=1+1" and notes["T-007"] == "'@desk"


def test_csv_safe_escapes_formula_prefixes() -> None:
    assert csv_safe("=1+1") == "'=1+1"
    assert csv_safe("+1 555") == "'+1 555"
    assert csv_safe("-fragile-") == "'-fragile-"
    assert csv_safe("@desk") == "'@desk"
    assert csv_safe("Leave at reception") == "Leave at reception"
    assert csv_safe(-15) == -15  # numbers stay numbers
    assert csv_safe(datetime(2026, 3, 1, 10, tzinfo=UTC)) == "2026-03-01T10:00:00Z"


def test_quality_endpoints_trace_issues_to_source_rows(client: TestClient) -> None:
    summary = client.get("/api/v1/quality").json()
    assert {c["dimension"] for c in summary["checks"]} >= {
        "completeness",
        "uniqueness",
        "validity",
        "consistency",
        "freshness",
    }
    assert summary["runs"][0]["rows_read"] == 13
    issues = client.get("/api/v1/quality/issues", params={"severity": "rejected"}).json()
    assert issues["total"] == 3
    first = issues["items"][0]
    source = client.get("/api/v1/quality/source-row", params={"run_id": first["run_id"], "row": first["source_row"]})
    assert source.json()["source_row"] == 10 and source.json()["order_id"] == ""
    assert client.get("/api/v1/quality/source-row", params={"run_id": 999, "row": 1}).status_code == 404
    assert client.get("/api/v1/metrics").json()[0]["metric_key"] == "avg_processing_hours"


def test_status_states(loaded: psycopg.Connection) -> None:
    now = datetime.now(UTC)
    assert status.pipeline_status(loaded, 24, now)["state"] == "ok"
    assert status.pipeline_status(loaded, 24, now + timedelta(hours=25))["state"] == "stale"
    loaded.execute(
        "INSERT INTO ops.ingestion_runs (source_file, file_sha256, status, message, finished_at) "
        "VALUES ('orders_bad.csv', repeat('0', 64), 'failed', 'ValueError: boom', now())"
    )
    failed = status.pipeline_status(loaded, 24, now)
    assert failed["state"] == "failed" and failed["last_attempt"]["message"] == "ValueError: boom"


def test_status_when_nothing_was_loaded(db: psycopg.Connection) -> None:
    assert status.pipeline_status(db, 24)["state"] == "empty"
