"""Deterministic synthetic order-fulfilment data for a fictional retailer.

Everything here is invented: customers are random ids, regions and warehouses are made-up names.
The generator injects known data-quality defects into a small share of rows and writes a manifest
(`_injected_defects.json`) so tests can prove the validator catches every one of them.
"""

from __future__ import annotations

import csv
import json
import random
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path

COLUMNS = [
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
    "picked_at",
    "packed_at",
    "shipped_at",
    "delivered_at",
    "cancelled_at",
    "status",
    "return_reason",
    "reshipped",
    "delivery_note",
]

# Fictional regions. Source systems send placed_at in the region's local offset.
REGIONS: dict[str, tuple[str, list[str]]] = {
    "North": ("+00:00", ["WH-N1", "WH-N2"]),
    "South": ("+02:00", ["WH-S1", "WH-S2"]),
    "East": ("+05:30", ["WH-E1", "WH-E2"]),
    "West": ("-05:00", ["WH-W1", "WH-W2"]),
    "Central": ("+01:00", ["WH-C1", "WH-C2"]),
}
REGION_WEIGHTS = [0.24, 0.18, 0.22, 0.2, 0.16]
CATEGORIES = {"Electronics": 180.0, "Home": 65.0, "Apparel": 40.0, "Grocery": 22.0, "Toys": 30.0}
CATEGORY_WEIGHTS = [0.2, 0.22, 0.25, 0.2, 0.13]
CHANNELS = ["Web", "Mobile App", "Marketplace", "Phone"]
CHANNEL_WEIGHTS = [0.42, 0.33, 0.18, 0.07]
PROMISE_DAYS = {"Web": 3, "Mobile App": 3, "Marketplace": 5, "Phone": 4}
DEFECT_REASONS = ["damaged", "wrong_item"]
OTHER_RETURN_REASONS = ["changed_mind", "size_or_fit", "late_delivery"]
NOTES = [
    "Leave at reception",
    "Call before delivery",
    "Gate code on file",
    "Deliver after 5pm",
]
# Free-text notes that look like spreadsheet formulas; exports must neutralise them.
FORMULA_LIKE_NOTES = [
    '=HYPERLINK("https://example.invalid","track")',
    "+1 555 0100 call first",
    "@reception desk",
    "-fragile-",
]

DEFAULT_START = date(2026, 6, 1)
DEFAULT_DAYS = 183  # 2026-06-01 .. 2026-11-30
DEFAULT_ORDERS_PER_DAY = 180

# Injected defect kinds -> the validator rule expected to catch them.
DEFECT_RULES = {
    "missing_order_id": "missing_required",
    "missing_placed_at": "missing_required",
    "missing_region": "missing_required",
    "bad_quantity": "invalid_number",
    "bad_value": "invalid_number",
    "bad_date": "invalid_timestamp",
    "negative_value": "negative_value",
    "zero_quantity": "non_positive_quantity",
    "unknown_region": "unknown_region",
    "shipped_before_placed": "timeline_order",
    "delivered_without_timestamp": "status_mismatch",
    "duplicate_row": "duplicate_row",
    "duplicate_key": "duplicate_key",
    "outlier_quantity": "outlier",
    "outlier_value": "outlier",
}


@dataclass
class Row:
    values: dict[str, str]
    defect: str | None = None


@dataclass
class GenerationResult:
    files: list[Path]
    rows: int
    injected: list[dict[str, object]] = field(default_factory=list)


def _iso_utc(ts: datetime | None) -> str:
    return "" if ts is None else ts.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _iso_local(ts: datetime, offset: str) -> str:
    sign = 1 if offset[0] == "+" else -1
    hours, minutes = int(offset[1:3]), int(offset[4:6])
    tz = timezone(sign * timedelta(hours=hours, minutes=minutes))
    return ts.astimezone(tz).isoformat(timespec="seconds")


def _simulate_order(rng: random.Random, seq: int, day: date, as_of: datetime) -> dict[str, str]:
    region = rng.choices(list(REGIONS), REGION_WEIGHTS)[0]
    offset, warehouses = REGIONS[region]
    warehouse = rng.choice(warehouses)
    category = rng.choices(list(CATEGORIES), CATEGORY_WEIGHTS)[0]
    channel = rng.choices(CHANNELS, CHANNEL_WEIGHTS)[0]
    hour = rng.choices(range(24), [1, 1, 1, 1, 1, 2, 3, 5, 7, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 7, 6, 4, 3, 2])[0]
    placed = datetime(day.year, day.month, day.day, hour, rng.randrange(60), rng.randrange(60), tzinfo=UTC)
    quantity = rng.choices([1, 2, 3, 4, 5], [0.55, 0.22, 0.12, 0.07, 0.04])[0]
    value = round(quantity * CATEGORIES[category] * rng.uniform(0.6, 1.5), 2)
    promised = placed.date() + timedelta(days=PROMISE_DAYS[channel])
    month_index = (day.year - DEFAULT_START.year) * 12 + day.month - DEFAULT_START.month

    picked = packed = shipped = delivered = cancelled = None
    return_reason = ""
    reshipped = False
    if rng.random() < 0.04:
        cancelled = placed + timedelta(hours=rng.uniform(0.2, 6))
    else:
        pick_hours = rng.uniform(1, 16)
        if placed.weekday() >= 5:
            pick_hours += 8
        if warehouse == "WH-E2" and day.month == 10:
            pick_hours *= 2.5  # a slow month at one warehouse, visible in the exception list
        picked = placed + timedelta(hours=pick_hours)
        packed = picked + timedelta(hours=rng.uniform(0.5, 4))
        shipped = packed + timedelta(hours=rng.uniform(1, 10))
        transit_days = rng.uniform(0.8, 3.6) * max(0.85, 1.15 - 0.05 * month_index)
        if region == "West":
            transit_days += 0.7
        reshipped = rng.random() < 0.02
        if reshipped:
            transit_days += 2
        delivered = shipped + timedelta(days=transit_days)
        if rng.random() < 0.004:  # put on hold after picking: never packed or shipped (shows as "stuck")
            packed = shipped = delivered = None
            reshipped = False
        roll = rng.random()
        if roll < 0.03:
            return_reason = rng.choice(DEFECT_REASONS)
        elif roll < 0.06:
            return_reason = rng.choice(OTHER_RETURN_REASONS)

    # The extract reflects what had happened by `as_of`.
    def seen(ts: datetime | None) -> datetime | None:
        return ts if ts is not None and ts <= as_of else None

    picked, packed, shipped, delivered, cancelled = map(seen, (picked, packed, shipped, delivered, cancelled))
    if cancelled:
        status = "cancelled"
    elif delivered:
        status = "returned" if return_reason else "delivered"
    elif shipped:
        status = "shipped"
    elif packed:
        status = "packed"
    elif picked:
        status = "picked"
    else:
        status = "placed"
    if status != "returned":
        return_reason = ""

    note = ""
    note_roll = rng.random()
    if note_roll < 0.004:
        note = rng.choice(FORMULA_LIKE_NOTES)
    elif note_roll < 0.12:
        note = rng.choice(NOTES)

    values = {
        "order_id": f"ORD-{seq:07d}",
        "customer_id": f"CUST-{rng.randrange(1, 9000):05d}",
        "placed_at": _iso_local(placed, offset),
        "region": region,
        "warehouse": warehouse,
        "category": category,
        "channel": channel,
        "quantity": str(quantity),
        "order_value": f"{value:.2f}",
        "promised_date": promised.isoformat(),
        "picked_at": _iso_utc(picked),
        "packed_at": _iso_utc(packed),
        "shipped_at": _iso_utc(shipped),
        "delivered_at": _iso_utc(delivered),
        "cancelled_at": _iso_utc(cancelled),
        "status": status,
        "return_reason": return_reason,
        "reshipped": "true" if reshipped and shipped else "false",
        "delivery_note": note,
    }
    # Harmless formatting noise that cleaning must normalise (not reject).
    noise = rng.random()
    if noise < 0.01:
        values["region"] = f"  {region.lower()} "
    elif noise < 0.02:
        values["category"] = category.upper()
    elif noise < 0.03:
        values["channel"] = channel.lower()
    return values


def _inject(rng: random.Random, rows: list[Row], defect_rate: float) -> None:
    kinds = [k for k in DEFECT_RULES if not k.startswith("duplicate")]  # duplicates are added below
    count = max(len(kinds), round(len(rows) * defect_rate)) if rows else 0
    targets = rng.sample(range(len(rows)), min(count, len(rows)))
    for i, index in enumerate(targets):
        kind = kinds[i % len(kinds)]  # spread kinds evenly
        row = rows[index]
        v = row.values
        if row.defect:
            continue
        if kind == "missing_order_id":
            v["order_id"] = ""
        elif kind == "missing_placed_at":
            v["placed_at"] = ""
        elif kind == "missing_region":
            v["region"] = ""
        elif kind == "bad_quantity":
            v["quantity"] = "two"
        elif kind == "bad_value":
            v["order_value"] = "12.5.0"
        elif kind == "bad_date":
            v["placed_at"] = "2026-02-30T10:00:00Z"
        elif kind == "negative_value":
            v["order_value"] = "-15.00"
        elif kind == "zero_quantity":
            v["quantity"] = "0"
        elif kind == "unknown_region":
            v["region"] = "Atlantis"
        elif kind == "shipped_before_placed":
            if not v["shipped_at"]:
                continue
            placed = datetime.fromisoformat(v["placed_at"])
            v["picked_at"] = v["packed_at"] = ""
            v["shipped_at"] = _iso_utc(placed - timedelta(hours=2))
        elif kind == "delivered_without_timestamp":
            v["status"] = "delivered"
            v["delivered_at"] = ""
            v["return_reason"] = ""
        elif kind == "outlier_quantity":
            v["quantity"] = "900"
        elif kind == "outlier_value":
            v["order_value"] = "75000.00"
        row.defect = kind
    # Duplicates are added as extra rows so the original stays valid.
    for kind in ("duplicate_row", "duplicate_key"):
        source = rng.choice([r for r in rows if r.defect is None])
        copy = dict(source.values)
        if kind == "duplicate_key":
            copy["order_value"] = f"{float(copy['order_value']) + 1:.2f}"
        rows.insert(rng.randrange(rows.index(source) + 1, len(rows) + 1), Row(copy, kind))


def _months(start: date, days: int) -> Iterator[tuple[str, list[date]]]:
    current: list[date] = []
    key = ""
    for offset in range(days):
        day = start + timedelta(days=offset)
        month = day.strftime("%Y-%m")
        if month != key and current:
            yield key, current
            current = []
        key = month
        current.append(day)
    if current:
        yield key, current


def generate(
    out_dir: Path,
    *,
    seed: int = 42,
    start: date = DEFAULT_START,
    days: int = DEFAULT_DAYS,
    orders_per_day: int = DEFAULT_ORDERS_PER_DAY,
    defect_rate: float = 0.025,
) -> GenerationResult:
    """Write one CSV per month (orders placed that month, state as of the end of the window)."""
    rng = random.Random(seed)  # noqa: S311 - reproducible synthetic data, not security
    as_of = datetime.combine(start + timedelta(days=days), datetime.min.time(), tzinfo=UTC)
    out_dir.mkdir(parents=True, exist_ok=True)
    result = GenerationResult(files=[], rows=0)
    seq = 0
    for month, month_days in _months(start, days):
        rows: list[Row] = []
        for day in month_days:
            # Mild weekly seasonality and growth over the window.
            weekday_factor = 0.75 if day.weekday() >= 5 else 1.08
            growth = 1 + 0.002 * (day - start).days
            for _ in range(max(1, round(orders_per_day * weekday_factor * growth * rng.uniform(0.9, 1.1)))):
                seq += 1
                rows.append(Row(_simulate_order(rng, seq, day, as_of)))
        _inject(rng, rows, defect_rate)
        path = out_dir / f"orders_{month}.csv"
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=COLUMNS)
            writer.writeheader()
            for number, row in enumerate(rows, start=1):
                writer.writerow(row.values)
                if row.defect:
                    result.injected.append(
                        {
                            "file": path.name,
                            "source_row": number,
                            "defect": row.defect,
                            "rule": DEFECT_RULES[row.defect],
                        }
                    )
        result.files.append(path)
        result.rows += len(rows)
    manifest = {
        "seed": seed,
        "start": start.isoformat(),
        "days": days,
        "orders_per_day": orders_per_day,
        "as_of_utc": _iso_utc(as_of),
        "files": [p.name for p in result.files],
        "rows": result.rows,
        "injected": result.injected,
    }
    (out_dir / "_injected_defects.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return result
