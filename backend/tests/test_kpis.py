"""KPI values against numbers worked out by hand from tests/fixtures/kpi_orders.csv.

Window 2026-03-01..2026-03-02 (UTC) holds T-001, 002, 003, 004 (placed 00:30 +05:30 = 1 Mar UTC), 005 (23:59:59Z),
007, 009, 011. T-006 (placed 3 Mar 00:00Z) and T-008 (28 Feb) are outside it.
"""

from __future__ import annotations

from datetime import date

import psycopg
import pytest

from opsdash import analytics as a

WINDOW = a.Filters(start=date(2026, 3, 1), end=date(2026, 3, 2))


def values(conn: psycopg.Connection, f: a.Filters = WINDOW) -> dict[str, dict[str, float | None]]:
    return a.kpi_summary(conn, f)["current"]


def test_headline_kpis_match_hand_calculation(loaded: psycopg.Connection) -> None:
    k = values(loaded)
    assert k["order_volume"]["value"] == 8
    assert (k["cancellation_rate"]["numerator"], k["cancellation_rate"]["denominator"]) == (1, 8)
    assert (k["completion_rate"]["numerator"], k["completion_rate"]["denominator"]) == (5, 7)
    assert k["on_time_rate"]["value"] == pytest.approx(4 / 5)
    assert (k["avg_processing_hours"]["numerator"], k["avg_processing_hours"]["denominator"]) == (62, 6)
    assert k["avg_processing_hours"]["value"] == pytest.approx(62 / 6)
    assert k["defect_rate"]["value"] == pytest.approx(1 / 5)
    assert k["rework_rate"]["value"] == pytest.approx(1 / 6)
    assert k["backlog"]["value"] == 3  # T-005 (ships next day), T-007 (on hold), T-008 (older, ships 3 Mar)


def test_processing_time_percentiles(loaded: psycopg.Connection) -> None:
    # shipped orders' hours: 4, 6, 6, 10, 12, 24
    p = a.processing_percentiles(loaded, WINDOW)
    assert p["median"] == pytest.approx(8.0) and p["p90"] == pytest.approx(18.0)


def test_prior_period_is_the_same_length_immediately_before(loaded: psycopg.Connection) -> None:
    summary = a.kpi_summary(loaded, WINDOW)
    assert summary["prior_window"] == {"start": date(2026, 2, 27), "end": date(2026, 2, 28), "days": 2}
    assert summary["prior"]["order_volume"]["value"] == 1  # T-008
    assert summary["prior"]["on_time_rate"]["value"] == 0.0


def test_date_boundaries_are_inclusive_utc_days(loaded: psycopg.Connection) -> None:
    only_2nd = a.Filters(start=date(2026, 3, 2), end=date(2026, 3, 2))
    assert values(loaded, only_2nd)["order_volume"]["value"] == 4  # T-005 at 23:59:59 in, T-006 at 00:00 out
    only_1st = a.Filters(start=date(2026, 3, 1), end=date(2026, 3, 1))
    assert values(loaded, only_1st)["order_volume"]["value"] == 4  # includes T-004 via its +05:30 offset


def test_filters_narrow_every_metric(loaded: psycopg.Connection) -> None:
    north = a.Filters(start=WINDOW.start, end=WINDOW.end, region=("North",))
    k = values(loaded, north)
    assert k["order_volume"]["value"] == 3 and k["on_time_rate"]["value"] == pytest.approx(2 / 3)
    assert k["backlog"]["value"] == 2  # T-005 and T-008
    delivered = a.Filters(start=WINDOW.start, end=WINDOW.end, status=("delivered",))
    assert values(loaded, delivered)["order_volume"]["value"] == 4


def test_breakdowns_and_trends_add_up_to_the_total(loaded: psycopg.Connection) -> None:
    for by in a.DIMENSIONS:
        rows = a.breakdown(loaded, WINDOW, by)
        assert sum(r["order_volume"]["value"] for r in rows) == 8
        assert sum(r["on_time_rate"]["numerator"] for r in rows) == 4
    regions = {r["key"]: r["order_volume"]["value"] for r in a.breakdown(loaded, WINDOW, "region")}
    assert regions == {"Central": 1, "East": 2, "North": 3, "South": 1, "West": 1}
    days = a.trends(loaded, WINDOW, "day")
    assert [(p["period"], p["order_volume"]["value"]) for p in days] == [(date(2026, 3, 1), 4), (date(2026, 3, 2), 4)]
    assert a.trends(loaded, WINDOW, "month")[0]["order_volume"]["value"] == 8
    with pytest.raises(ValueError):
        a.trends(loaded, WINDOW, "hour")


def test_funnel_and_exceptions(loaded: psycopg.Connection) -> None:
    steps = {s["step"]: s["orders"] for s in a.funnel(loaded, WINDOW)}
    assert steps == {"Placed": 8, "Picked": 7, "Packed": 6, "Shipped": 6, "Delivered": 5, "Cancelled": 1}
    counts = {e["kind"]: e["orders"] for e in a.exception_counts(loaded, WINDOW)}
    assert counts == {"late": 1, "stuck": 1, "defect": 1, "reshipped": 1, "outlier": 1}


def test_drilldown_returns_the_rows_behind_an_exception(loaded: psycopg.Connection) -> None:
    late = a.records(loaded, WINDOW, exception="late")
    assert [r["order_id"] for r in late["items"]] == ["T-002"] and late["total"] == 1
    page = a.records(loaded, WINDOW, sort="order_value", descending=True, page=1, page_size=3)
    assert page["total"] == 8 and [r["order_id"] for r in page["items"]] == ["T-009", "T-001", "T-005"]
    assert page["items"][0]["source_file"] == "orders_2026-03.csv" and page["items"][0]["source_row"] == 9
    with pytest.raises(ValueError):
        a.records(loaded, WINDOW, sort="customer_id; drop table x")


def test_sql_view_daily_kpis_matches_the_fact_table(loaded: psycopg.Connection) -> None:
    view = loaded.execute(
        "SELECT sum(orders), sum(delivered), sum(on_time) FROM analytics.v_daily_kpis "
        "WHERE placed_date BETWEEN '2026-03-01' AND '2026-03-02'"
    ).fetchone()
    assert view == (8, 5, 4)
