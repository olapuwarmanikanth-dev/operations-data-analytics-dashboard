"""Load one source file: raw rows -> validation -> clean upsert, recorded in ops.ingestion_runs.

Idempotency:
- A file whose SHA-256 already has a succeeded run is skipped (recorded as a 'skipped' run).
- Clean rows are upserted on order_id, so a corrected re-extract replaces orders instead of
  duplicating them.
- Everything for one file happens in one transaction; on error nothing is half-loaded and the run
  is recorded as 'failed' with the error message.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import psycopg

from opsdash.generate import COLUMNS
from opsdash.validate import read_source, validate

CLEAN_COLUMNS = [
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
    "is_outlier",
    "source_row",
]


@dataclass
class IngestOutcome:
    run_id: int
    source_file: str
    status: str
    rows_read: int = 0
    rows_loaded: int = 0
    rows_rejected: int = 0
    rows_warned: int = 0
    message: str | None = None


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _python(value: object) -> object:
    """pandas scalars -> plain Python for psycopg (NaT/NaN -> None)."""
    if value is None or value is pd.NaT:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()
    if hasattr(value, "item"):
        return value.item()  # numpy scalar
    return value


def ingest_file(conn: psycopg.Connection, path: Path) -> IngestOutcome:
    sha = file_sha256(path)
    name = path.name
    already = conn.execute(
        "SELECT run_id FROM ops.ingestion_runs WHERE file_sha256 = %s AND status = 'succeeded'", (sha,)
    ).fetchone()
    if already:
        row = conn.execute(
            "INSERT INTO ops.ingestion_runs (source_file, file_sha256, status, finished_at, message) "
            "VALUES (%s, %s, 'skipped', now(), %s) RETURNING run_id",
            (name, sha, f"identical content already loaded by run {already[0]}"),
        ).fetchone()
        conn.commit()
        assert row is not None
        return IngestOutcome(
            run_id=row[0], source_file=name, status="skipped", message=f"already loaded (run {already[0]})"
        )

    run = conn.execute(
        "INSERT INTO ops.ingestion_runs (source_file, file_sha256) VALUES (%s, %s) RETURNING run_id", (name, sha)
    ).fetchone()
    assert run is not None
    run_id = int(run[0])
    conn.commit()  # the run row must survive a failed load

    try:
        frame = read_source(path)
        result = validate(frame)
        with conn.cursor() as cur:
            with cur.copy(
                f"COPY raw.orders (run_id, source_file, source_row, {', '.join(COLUMNS)}) FROM STDIN"
            ) as copy:
                for record in frame.itertuples(index=False):
                    copy.write_row((run_id, name, *record))
            cur.executemany(
                "INSERT INTO ops.row_issues (run_id, source_file, source_row, order_id, severity, rule, dimension, "
                "field, detail) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                [
                    (run_id, name, i.source_row, i.order_id or None, i.severity, i.rule, i.dimension, i.field, i.detail)
                    for i in result.issues
                ],
            )
            cur.execute("CREATE TEMP TABLE incoming (LIKE clean.orders INCLUDING DEFAULTS) ON COMMIT DROP")
            with cur.copy(f"COPY incoming ({', '.join(CLEAN_COLUMNS)}, run_id, source_file) FROM STDIN") as copy:
                for record in result.clean[CLEAN_COLUMNS].itertuples(index=False):
                    copy.write_row([_python(v) for v in record] + [run_id, name])
            updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in CLEAN_COLUMNS if c != "order_id")
            cur.execute(
                f"INSERT INTO clean.orders ({', '.join(CLEAN_COLUMNS)}, run_id, source_file) "
                f"SELECT {', '.join(CLEAN_COLUMNS)}, run_id, source_file FROM incoming "
                f"ON CONFLICT (order_id) DO UPDATE SET {updates}, run_id = EXCLUDED.run_id, "
                "source_file = EXCLUDED.source_file, loaded_at = now()"
            )
            cur.execute(
                "UPDATE ops.ingestion_runs SET status = 'succeeded', finished_at = now(), rows_read = %s, "
                "rows_loaded = %s, rows_rejected = %s, rows_warned = %s WHERE run_id = %s",
                (result.rows_read, len(result.clean), result.rejected_rows, result.warned_rows, run_id),
            )
        conn.commit()
        return IngestOutcome(
            run_id, name, "succeeded", result.rows_read, len(result.clean), result.rejected_rows, result.warned_rows
        )
    except Exception as error:  # record any failure, then re-raise for the CLI
        conn.rollback()
        conn.execute(
            "UPDATE ops.ingestion_runs SET status = 'failed', finished_at = now(), message = %s WHERE run_id = %s",
            (f"{type(error).__name__}: {error}"[:1000], run_id),
        )
        conn.commit()
        raise


def source_files(directory: Path) -> list[Path]:
    return sorted(p for p in directory.glob("*.csv") if not p.name.startswith("_"))
