# Data quality

Validation runs on every source file before anything is loaded ([`backend/opsdash/validate.py`](../backend/opsdash/validate.py)). A row that breaks a **rejected** rule is stored in `raw.orders` and `ops.row_issues`, but never reaches `clean` or `analytics`. A row that breaks only a **warning** rule is loaded and flagged. Every issue keeps its source file and row number, and the dashboard's Data quality page opens the raw row exactly as it was received.

You can run validation without a database: `opsdash validate` prints what would be rejected or flagged.

## Row rules

| Rule | Dimension | Severity | Fires when |
|---|---|---|---|
| missing_required | completeness | rejected | A required field is empty (id, customer, placed time, region, warehouse, category, channel, quantity, value, promised date, status) |
| invalid_number | validity | rejected | quantity or order_value is not a number |
| non_positive_quantity | validity | rejected | quantity ≤ 0 |
| negative_value | validity | rejected | order_value < 0 |
| invalid_timestamp | validity | rejected | A timestamp is not ISO 8601, or promised_date is not YYYY-MM-DD. A timestamp without an offset is read as UTC |
| unknown_region | validity | rejected | The region is not one of the five known regions (after trimming whitespace and fixing case) |
| unknown_value | validity | rejected | warehouse, category, channel or status is not a known value |
| invalid_boolean | validity | rejected | reshipped is not true/false |
| warehouse_region_mismatch | consistency | rejected | The warehouse belongs to a different region |
| timeline_order | consistency | rejected | A step is earlier than the latest earlier step that is present (picked < placed, delivered < shipped, …), or cancelled before placed |
| status_mismatch | consistency | rejected | The status does not match the timestamps (for example `delivered` with no delivered_at) |
| duplicate_row | uniqueness | rejected | An exact copy of an earlier row in the same file |
| duplicate_key | uniqueness | rejected | The same order_id with different content in the same file |
| outlier | validity | warning (kept) | quantity > 100 or order_value > 20,000 |

Whitespace and letter-case differences (`" north "`, `"WEB"`) are normalised rather than rejected. Formula-like free text (`=1+1`, `@desk`) is kept as data and neutralised when exported.

### Proof that validation catches the injected defects

`opsdash generate` injects 13 kinds of defect, plus duplicate rows and duplicate keys, and records each one in `_injected_defects.json`. `tests/test_generate.py` checks that every injected defect is rejected by the rule it was meant to break, and that no clean row is rejected (no false positives). `tests/test_validate.py` checks each rule on its own with one bad row.

## Dataset checks (`ops.data_quality_results`)

Recorded by every `opsdash transform`. The values below come from the full synthetic dataset ([sample report](sample-report.md)):

| Dimension | Check | Failed / checked | Allowed | Result |
|---|---|---|---|---|
| completeness | source rows rejected for completeness | 231 / 38,190 | 1.00% | pass |
| uniqueness | source rows rejected for uniqueness | 12 / 38,190 | 0.50% | pass |
| validity | source rows rejected for validity | 439 / 38,190 | 2.00% | pass |
| consistency | source rows rejected for consistency | 142 / 38,190 | 1.00% | pass |
| validity | outlier rows flagged (kept) | 142 / 38,190 | 1.00% | pass |
| consistency | fact rows match clean rows | 0 / 37,366 | 0 | pass |
| consistency | delivered orders were shipped first | 0 / 37,366 | 0 | pass |
| uniqueness | one fact row per order | 0 / 37,366 | 0 | pass |
| freshness | last successful load within the freshness window | 0 / 1 | 0 | pass at load time |

Freshness is evaluated again on every request. If the last successful load is older than `STALE_AFTER_HOURS` (24 h by default), the dashboard shows a **Stale data** banner on every page. A failed pipeline run shows a **Last pipeline run failed** banner with the error, and the figures stay at the last successful load.

## Idempotency

- Each file is loaded in a single transaction. A failure rolls the whole file back and is recorded as a `failed` run.
- A file whose SHA-256 matches a successful run is recorded as `skipped` and not loaded again.
- `clean.orders` is upserted on `order_id`, so a corrected re-delivery of a file updates rows instead of duplicating them.
- `opsdash transform` rebuilds the dimensions and the fact table with upserts and deletes orphaned facts. `tests/test_pipeline.py` runs the pipeline twice and checks that the counts don't change.
