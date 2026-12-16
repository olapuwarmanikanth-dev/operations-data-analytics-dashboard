"""Cleaning and validation rules (no database)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
import pytest

from opsdash.generate import COLUMNS
from opsdash.validate import read_source, validate

FIXTURES = Path(__file__).parent / "fixtures"

GOOD = {
    "order_id": "ORD-1",
    "customer_id": "CUST-1",
    "placed_at": "2026-03-01T10:00:00Z",
    "region": "North",
    "warehouse": "WH-N1",
    "category": "Home",
    "channel": "Web",
    "quantity": "1",
    "order_value": "10.00",
    "promised_date": "2026-03-04",
    "picked_at": "2026-03-01T11:00:00Z",
    "packed_at": "2026-03-01T12:00:00Z",
    "shipped_at": "2026-03-01T13:00:00Z",
    "delivered_at": "2026-03-02T10:00:00Z",
    "cancelled_at": "",
    "status": "delivered",
    "return_reason": "",
    "reshipped": "false",
    "delivery_note": "",
}


def frame(*rows: dict[str, str]) -> pd.DataFrame:
    df = pd.DataFrame([{**GOOD, **row} for row in rows], columns=COLUMNS)
    df.insert(0, "source_row", range(1, len(df) + 1))
    return df


def rules(df: pd.DataFrame) -> set[tuple[int, str]]:
    return {(i.source_row, i.rule) for i in validate(df).issues}


def test_valid_row_passes_and_is_typed() -> None:
    result = validate(frame({}))
    assert result.issues == [] and len(result.clean) == 1
    row = result.clean.iloc[0]
    assert row["placed_at"] == pd.Timestamp("2026-03-01T10:00:00Z")
    assert row["quantity"] == 1 and row["order_value"] == 10.0 and row["promised_date"] == date(2026, 3, 4)
    assert bool(row["reshipped"]) is False


def test_offsets_are_converted_to_utc_across_the_date_boundary() -> None:
    result = validate(
        frame(
            {
                "placed_at": "2026-03-02T00:30:00+05:30",
                "picked_at": "",
                "packed_at": "",
                "shipped_at": "",
                "delivered_at": "",
                "status": "placed",
            }
        )
    )
    placed = result.clean.iloc[0]["placed_at"]
    assert placed.to_pydatetime() == datetime(2026, 3, 1, 19, 0, tzinfo=UTC)


def test_whitespace_and_case_are_normalised_not_rejected() -> None:
    result = validate(frame({"region": "  north ", "category": "HOME", "channel": "mobile app", "warehouse": "wh-n1"}))
    assert result.issues == []
    row = result.clean.iloc[0]
    assert (row["region"], row["category"], row["channel"], row["warehouse"]) == (
        "North",
        "Home",
        "Mobile App",
        "WH-N1",
    )


@pytest.mark.parametrize(
    ("change", "rule"),
    [
        ({"order_id": ""}, "missing_required"),
        ({"region": ""}, "missing_required"),
        ({"quantity": "two"}, "invalid_number"),
        ({"order_value": "12.5.0"}, "invalid_number"),
        ({"order_value": "1.234"}, "invalid_number"),
        ({"quantity": "0"}, "non_positive_quantity"),
        ({"order_value": "-1.00"}, "negative_value"),
        ({"placed_at": "2026-02-30T10:00:00Z"}, "invalid_timestamp"),
        ({"promised_date": "03/04/2026"}, "invalid_timestamp"),
        ({"region": "Atlantis"}, "unknown_region"),
        ({"channel": "Fax"}, "unknown_value"),
        ({"warehouse": "WH-S1"}, "warehouse_region_mismatch"),
        ({"reshipped": "maybe"}, "invalid_boolean"),
        ({"shipped_at": "2026-03-01T09:00:00Z", "picked_at": "", "packed_at": ""}, "timeline_order"),
        ({"delivered_at": "2026-03-01T12:30:00Z"}, "timeline_order"),
        ({"delivered_at": ""}, "status_mismatch"),
        ({"status": "returned"}, "status_mismatch"),
        ({"status": "cancelled", "cancelled_at": "2026-03-01T10:30:00Z"}, "status_mismatch"),
        ({"return_reason": "damaged"}, "status_mismatch"),
    ],
)
def test_each_rule_rejects_the_bad_row(change: dict[str, str], rule: str) -> None:
    result = validate(frame(change))
    assert (1, rule) in {(i.source_row, i.rule) for i in result.issues}
    assert all(i.severity == "rejected" for i in result.issues)
    assert result.clean.empty


def test_exact_duplicates_and_conflicting_keys_keep_the_first_row() -> None:
    df = frame({}, {}, {"order_value": "11.00"}, {"order_id": "ORD-2"})
    found = rules(df)
    assert found == {(2, "duplicate_row"), (3, "duplicate_key")}
    assert list(validate(df).clean["order_id"]) == ["ORD-1", "ORD-2"]


def test_outliers_are_kept_with_a_warning() -> None:
    result = validate(frame({"quantity": "150"}, {"order_id": "ORD-2", "order_value": "25000.00"}))
    assert [(i.severity, i.rule) for i in result.issues] == [("warning", "outlier"), ("warning", "outlier")]
    assert list(result.clean["is_outlier"]) == [True, True]
    assert result.rejected_rows == 0 and result.warned_rows == 2


def test_fixture_file_counts() -> None:
    result = validate(read_source(FIXTURES / "kpi_orders.csv"))
    assert result.rows_read == 13
    assert result.rejected_rows == 3 and result.warned_rows == 1 and len(result.clean) == 10
    assert {(i.source_row, i.rule) for i in result.issues if i.severity == "rejected"} == {
        (10, "missing_required"),
        (11, "unknown_region"),
        (12, "duplicate_row"),
    }


def test_missing_column_is_a_file_error(tmp_path) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "bad.csv"
    path.write_text("order_id,customer_id\nA,B\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing columns"):
        read_source(path)
