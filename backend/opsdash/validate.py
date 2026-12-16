"""Row validation and cleaning rules (pure pandas, no database).

Input: a DataFrame of strings exactly as read from a source file, with `source_row`.
Output: the cleaned, typed rows that passed, plus one issue per broken rule.

Severity:
- rejected: the row is excluded from the clean layer (it stays in raw, traceable by file + row).
- warning:  the row is kept but flagged (`is_outlier`), e.g. unusually large orders.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from opsdash.generate import CHANNELS, COLUMNS, REGIONS

REQUIRED = [
    "order_id",
    "customer_id",
    "placed_at",
    "region",
    "warehouse",
    "category",
    "channel",
    "quantity",
    "order_value",
    "promised_date",
    "status",
]
TIMESTAMPS = ["placed_at", "picked_at", "packed_at", "shipped_at", "delivered_at", "cancelled_at"]
CATEGORIES = ["Electronics", "Home", "Apparel", "Grocery", "Toys"]
STATUSES = ["placed", "picked", "packed", "shipped", "delivered", "returned", "cancelled"]
RETURN_REASONS = ["damaged", "wrong_item", "changed_mind", "size_or_fit", "late_delivery"]
BOOLEANS = {"true": True, "false": False, "yes": True, "no": False, "1": True, "0": False, "": False}
# Outlier thresholds (warning only). Documented in docs/data-quality.md.
MAX_NORMAL_QUANTITY = 100
MAX_NORMAL_ORDER_VALUE = 20_000.0

WAREHOUSE_REGION = {wh: region for region, (_, whs) in REGIONS.items() for wh in whs}


@dataclass(frozen=True)
class Issue:
    source_row: int
    order_id: str
    severity: str
    rule: str
    dimension: str
    field: str | None
    detail: str


@dataclass
class ValidationResult:
    clean: pd.DataFrame
    issues: list[Issue]
    rows_read: int

    @property
    def rejected_rows(self) -> int:
        return len({i.source_row for i in self.issues if i.severity == "rejected"})

    @property
    def warned_rows(self) -> int:
        return len({i.source_row for i in self.issues if i.severity == "warning"})


def _bad_timestamp(column: str) -> Callable[[pd.Series], str]:
    return lambda row: f"{column} '{row[column]}' is not a valid ISO-8601 timestamp"


def _canonical(series: pd.Series, allowed: list[str]) -> pd.Series:
    """Trim and case-fold to the canonical spelling; unknown values become NA."""
    lookup = {value.lower(): value for value in allowed}
    return series.str.strip().str.lower().map(lookup)


def validate(frame: pd.DataFrame) -> ValidationResult:
    df = frame.copy()
    for column in COLUMNS:
        if column not in df.columns:
            raise ValueError(f"missing column: {column}")
        df[column] = df[column].fillna("").astype(str).str.strip()

    issues: list[Issue] = []
    rejected = pd.Series(False, index=df.index)

    def flag(
        mask: pd.Series,
        rule: str,
        dimension: str,
        field: str | None,
        detail: str | Callable[[pd.Series], str],
        severity: str = "rejected",
    ) -> None:
        nonlocal rejected
        for index in df.index[mask.fillna(False)]:
            row = df.loc[index]
            text = detail(row) if callable(detail) else detail
            issues.append(Issue(int(row["source_row"]), row["order_id"], severity, rule, dimension, field, text))
        if severity == "rejected":
            rejected = rejected | mask.fillna(False)

    # --- completeness ---
    for column in REQUIRED:
        flag(df[column] == "", "missing_required", "completeness", column, f"{column} is empty")

    # --- validity: types and domains ---
    quantity = pd.to_numeric(df["quantity"].where(df["quantity"].str.fullmatch(r"-?\d+")), errors="coerce")
    value = pd.to_numeric(
        df["order_value"].where(df["order_value"].str.fullmatch(r"-?\d+(\.\d{1,2})?")), errors="coerce"
    )
    flag(
        (df["quantity"] != "") & quantity.isna(),
        "invalid_number",
        "validity",
        "quantity",
        lambda r: f"quantity '{r['quantity']}' is not a whole number",
    )
    flag(
        (df["order_value"] != "") & value.isna(),
        "invalid_number",
        "validity",
        "order_value",
        lambda r: f"order_value '{r['order_value']}' is not a number with up to 2 decimals",
    )
    flag(
        quantity <= 0,
        "non_positive_quantity",
        "validity",
        "quantity",
        lambda r: f"quantity {r['quantity']} must be > 0",
    )
    flag(
        value < 0, "negative_value", "validity", "order_value", lambda r: f"order_value {r['order_value']} is negative"
    )

    times: dict[str, pd.Series] = {}
    for column in TIMESTAMPS:
        parsed = pd.to_datetime(df[column], utc=True, errors="coerce", format="ISO8601")
        flag(
            (df[column] != "") & parsed.isna(),
            "invalid_timestamp",
            "validity",
            column,
            _bad_timestamp(column),
        )
        times[column] = parsed
    promised = pd.to_datetime(df["promised_date"], errors="coerce", format="%Y-%m-%d")
    flag(
        (df["promised_date"] != "") & promised.isna(),
        "invalid_timestamp",
        "validity",
        "promised_date",
        lambda r: f"promised_date '{r['promised_date']}' is not YYYY-MM-DD",
    )

    region = _canonical(df["region"], list(REGIONS))
    category = _canonical(df["category"], CATEGORIES)
    channel = _canonical(df["channel"], CHANNELS)
    status = _canonical(df["status"], STATUSES)
    warehouse = df["warehouse"].str.upper()
    flag(
        (df["region"] != "") & region.isna(),
        "unknown_region",
        "validity",
        "region",
        lambda r: f"region '{r['region']}' is not a known region",
    )
    flag(
        (df["category"] != "") & category.isna(),
        "unknown_value",
        "validity",
        "category",
        lambda r: f"category '{r['category']}' is not a known category",
    )
    flag(
        (df["channel"] != "") & channel.isna(),
        "unknown_value",
        "validity",
        "channel",
        lambda r: f"channel '{r['channel']}' is not a known channel",
    )
    flag(
        (df["status"] != "") & status.isna(),
        "unknown_value",
        "validity",
        "status",
        lambda r: f"status '{r['status']}' is not a known status",
    )
    flag(
        (df["warehouse"] != "") & ~warehouse.isin(list(WAREHOUSE_REGION)),
        "unknown_value",
        "validity",
        "warehouse",
        lambda r: f"warehouse '{r['warehouse']}' is not a known warehouse",
    )
    reason_known = df["return_reason"].isin(RETURN_REASONS) | (df["return_reason"] == "")
    flag(
        ~reason_known,
        "unknown_value",
        "validity",
        "return_reason",
        lambda r: f"return_reason '{r['return_reason']}' is not a known reason",
    )
    reshipped = df["reshipped"].str.lower().map(BOOLEANS)
    flag(
        reshipped.isna(),
        "invalid_boolean",
        "validity",
        "reshipped",
        lambda r: f"reshipped '{r['reshipped']}' is not true/false",
    )

    # --- consistency ---
    known_wh = warehouse.map(WAREHOUSE_REGION)
    flag(
        region.notna() & known_wh.notna() & (known_wh != region),
        "warehouse_region_mismatch",
        "consistency",
        "warehouse",
        lambda r: f"warehouse {r['warehouse']} does not belong to region {r['region']}",
    )
    order = ["placed_at", "picked_at", "packed_at", "shipped_at", "delivered_at"]
    # Compare each step with the latest earlier step that is present (steps may be blank).
    for position, later in enumerate(order[1:], start=1):
        earlier_steps = pd.concat([times[c] for c in order[:position]], axis=1)
        latest_earlier = earlier_steps.max(axis=1)
        bad = times[later].notna() & latest_earlier.notna() & (times[later] < latest_earlier)
        flag(bad, "timeline_order", "consistency", later, f"{later} is before an earlier step")
    cancel_before = (
        times["cancelled_at"].notna() & times["placed_at"].notna() & (times["cancelled_at"] < times["placed_at"])
    )
    flag(cancel_before, "timeline_order", "consistency", "cancelled_at", "cancelled_at is before placed_at")
    needs = {
        "picked": ["picked_at"],
        "packed": ["picked_at", "packed_at"],
        "shipped": ["shipped_at"],
        "delivered": ["shipped_at", "delivered_at"],
        "returned": ["shipped_at", "delivered_at"],
        "cancelled": ["cancelled_at"],
    }
    for state, columns in needs.items():
        missing = pd.Series(False, index=df.index)
        for column in columns:
            missing = missing | times[column].isna()
        flag(
            (status == state) & missing,
            "status_mismatch",
            "consistency",
            "status",
            f"status '{state}' needs {', '.join(columns)}",
        )
    flag(
        (status == "cancelled") & times["shipped_at"].notna(),
        "status_mismatch",
        "consistency",
        "status",
        "cancelled order has a shipped_at timestamp",
    )
    flag(
        (status == "returned") & (df["return_reason"] == ""),
        "status_mismatch",
        "consistency",
        "return_reason",
        "returned order needs a return_reason",
    )
    flag(
        (status != "returned") & status.notna() & (df["return_reason"] != ""),
        "status_mismatch",
        "consistency",
        "return_reason",
        "return_reason is set but the order was not returned",
    )

    # --- uniqueness (within the file; across files the later extract updates the order) ---
    exact = df.duplicated(subset=COLUMNS, keep="first")
    flag(exact, "duplicate_row", "uniqueness", None, "exact copy of an earlier row in this file")
    same_key = df.duplicated(subset=["order_id"], keep="first") & (df["order_id"] != "") & ~exact
    flag(
        same_key,
        "duplicate_key",
        "uniqueness",
        "order_id",
        lambda r: f"order_id {r['order_id']} already appeared earlier in this file with different values",
    )

    # --- outliers: kept, flagged ---
    outlier = (quantity > MAX_NORMAL_QUANTITY) | (value > MAX_NORMAL_ORDER_VALUE)
    flag(
        outlier & ~rejected,
        "outlier",
        "validity",
        None,
        lambda r: f"unusually large order (quantity {r['quantity']}, value {r['order_value']})",
        severity="warning",
    )

    keep = ~rejected
    clean = pd.DataFrame(
        {
            "order_id": df["order_id"],
            "customer_id": df["customer_id"],
            "placed_at": times["placed_at"],
            "region": region,
            "warehouse": warehouse,
            "category": category,
            "channel": channel,
            "quantity": quantity,
            "order_value": value,
            "promised_date": promised.dt.date,
            "picked_at": times["picked_at"],
            "packed_at": times["packed_at"],
            "shipped_at": times["shipped_at"],
            "delivered_at": times["delivered_at"],
            "cancelled_at": times["cancelled_at"],
            "status": status,
            "return_reason": df["return_reason"].replace("", None),
            "reshipped": reshipped.astype(object).where(reshipped.notna(), False).astype(bool),
            "delivery_note": df["delivery_note"].replace("", None),
            "is_outlier": outlier.fillna(False).astype(bool),
            "source_row": df["source_row"].astype(int),
        }
    )[keep]
    clean = clean.astype({"quantity": "int64"})
    return ValidationResult(clean=clean.reset_index(drop=True), issues=issues, rows_read=len(df))


def read_source(path: str | Path) -> pd.DataFrame:
    """Read a CSV as text only (no type guessing), numbering data rows from 1."""
    frame = pd.read_csv(path, dtype=str, keep_default_na=False, na_filter=False, encoding="utf-8")
    missing = [c for c in COLUMNS if c not in frame.columns]
    if missing:
        raise ValueError(f"file is missing columns: {', '.join(missing)}")
    frame = frame[COLUMNS].copy()
    frame.insert(0, "source_row", range(1, len(frame) + 1))
    return frame
