# Data dictionary

All data is synthetic, written by `opsdash generate`: fictional order IDs, customer IDs and free-text notes, with no real people or companies. Timestamps are stored as `timestamptz` in UTC. The dashboard converts them for display only, in a time zone the user picks.

Schema DDL: [`backend/sql/migrations/001_schema.sql`](../backend/sql/migrations/001_schema.sql). Views: [`002_views.sql`](../backend/sql/migrations/002_views.sql). Grants for the read-only role: [`grants.sql`](../backend/sql/grants.sql), re-applied on every `opsdash migrate`.

## Layers

| Schema | Purpose | Written by | Read by the API |
|---|---|---|---|
| `raw` | Every source row exactly as received, as text, tagged with run, file and row number | `opsdash ingest` | yes (source-row view only) |
| `clean` | Typed rows that passed validation, one per `order_id` (upsert) | `opsdash ingest` | no |
| `analytics` | Star schema and metric views | `opsdash transform` | yes |
| `ops` | Ingestion runs, row issues, data-quality results, metric definitions | ingest / transform | yes |

## Source file: `data/raw/orders_YYYY-MM.csv`

One file per month of placed dates. Columns, in order: `order_id, customer_id, placed_at, region, warehouse, category, channel, quantity, order_value, promised_date, picked_at, packed_at, shipped_at, delivered_at, cancelled_at, status, return_reason, reshipped, delivery_note`. Timestamps are ISO 8601 with an offset (for example `-05:00` or `Z`) and are converted to UTC on load. A timestamp without an offset is read as UTC. `_injected_defects.json` lists every defect the generator injected, so the tests can prove that validation catches each one.

## `ops.ingestion_runs`: one row per file per ingest attempt

| Column | Type | Meaning |
|---|---|---|
| run_id | bigserial PK | |
| source_file | text | File name |
| file_sha256 | text | Content hash. A file already loaded successfully is recorded as `skipped` and not loaded again (unique partial index) |
| started_at / finished_at | timestamptz | Ingestion timestamps (UTC) |
| status | text | `running`, `succeeded`, `failed` or `skipped` |
| rows_read / rows_loaded / rows_rejected / rows_warned | integer | Row counts; read = loaded + rejected |
| message | text | Error message for failed runs |

## `raw.orders`

Every source column stored as `text`, unparsed, plus `run_id`, `source_file` and `source_row` (the 1-based data row, header excluded). Raw rows are never changed, so any issue can be traced back to the exact input.

## `ops.row_issues`: one row per broken rule per source row

| Column | Meaning |
|---|---|
| run_id, source_file, source_row, order_id | Where the issue is |
| severity | `rejected` (the row is kept out of `clean`) or `warning` (kept and flagged) |
| rule | Rule name; see [data-quality.md](data-quality.md) |
| dimension | `completeness`, `uniqueness`, `validity` or `consistency` |
| field, detail | Which column, and a plain-language description |

## `clean.orders`

Typed version of the source columns. Constraints: `quantity > 0`, `order_value >= 0`, `status` in (`placed`, `picked`, `packed`, `shipped`, `delivered`, `returned`, `cancelled`). Extra columns: `is_outlier` (validation warning), `run_id`, `source_file`, `source_row`, `loaded_at`.

## Star schema (`analytics`)

Grain of the fact table: **one row per order**. Dimensions are joined by surrogate keys.

| Table | Key | Columns |
|---|---|---|
| `dim_date` | `date_key` (yyyymmdd) | full_date, week_start, month_start, quarter, year, iso_dow (1 = Monday), is_weekend |
| `dim_region` | `region_key` | region |
| `dim_warehouse` | `warehouse_key` | warehouse, region_key → dim_region (each warehouse belongs to one region) |
| `dim_category` | `category_key` | category |
| `dim_channel` | `channel_key` | channel |

### `analytics.fact_orders`

| Column | Type | Meaning |
|---|---|---|
| order_id | text PK | |
| placed_date_key | → dim_date | UTC calendar date the order was placed. Every KPI groups orders by this date |
| region_key, warehouse_key, category_key, channel_key | → dims | |
| customer_id | text | Fictional |
| status | text | Latest status |
| quantity, order_value | integer, numeric(12,2) | |
| placed_at … cancelled_at | timestamptz | Step timestamps (UTC) |
| promised_date | date | Promised delivery date (UTC) |
| return_reason | text | `damaged`, `wrong_item` or another reason |
| delivery_note | text | Customer free text: **untrusted**. Neutralised in CSV export |
| is_cancelled, is_shipped, is_delivered | 0/1 | Step reached |
| is_on_time | 0/1 | Delivered on or before `promised_date` (UTC date) |
| is_defect | 0/1 | Returned as damaged or wrong item |
| is_reshipped | 0/1 | Shipped a second time (rework) |
| processing_hours | numeric | placed → shipped in hours; NULL until shipped |
| is_outlier | boolean | quantity > 100 or order_value > 20,000 (kept, flagged) |
| source_file, source_row | | Traceability back to `raw.orders` |

The 0/1 flags are `smallint`, so a rate is `sum(numerator flag) / sum(denominator flag)` under any filter.

### Views

- `analytics.v_orders`: the fact table joined to every dimension, one row per order.
- `analytics.v_daily_kpis`: summed numerators and denominators by placed date × region × warehouse × category × channel. Rates are computed from these sums, never by averaging daily rates.

## `ops.data_quality_results`

One row per check per `opsdash transform`: dimension, check_name, scope, checked_rows, failed_rows, threshold (the maximum allowed failure ratio), passed and detail. Freshness is checked again on every API request against the current time.

## `ops.metric_definitions`

Loaded from [`backend/metrics/metric_definitions.yaml`](../backend/metrics/metric_definitions.yaml). For each metric: key, label, meaning, formula, numerator, denominator, unit, grain, date_basis, filters, owner, caveats and higher_is_better. Rendered as [metric-dictionary.md](metric-dictionary.md).

## `public.schema_migrations`

The migration files that have been applied (`opsdash migrate`).
