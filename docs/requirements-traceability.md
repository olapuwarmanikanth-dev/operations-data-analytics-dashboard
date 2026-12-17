# Requirements traceability

How each blueprint requirement for Project 7 is met, and where the evidence is. Status is one of **Done**, **Partial** or **BLOCKED**.

## A. Data pipeline

| Requirement | Status | Evidence |
|---|---|---|
| Generate synthetic operational records | Done | `opsdash generate` ([generate.py](../backend/opsdash/generate.py)); `test_generate.py` checks it is deterministic and fictional |
| Validate schema, types, required fields, duplicates, nulls, invalid dates, outliers | Done | [validate.py](../backend/opsdash/validate.py), 14 rules; [data-quality.md](data-quality.md); `test_validate.py` |
| Separate raw, clean and analytics layers; keep raw for traceability | Done | Schemas `raw`, `clean`, `analytics`, `ops` ([001_schema.sql](../backend/sql/migrations/001_schema.sql)) |
| Idempotent pipeline | Done | SHA-256 skip, upsert on `order_id`, idempotent transform; `test_pipeline.py`; the CI step re-ingests and expects `skipped` |
| Record ingestion time, source file, row counts, rejections, warnings | Done | `ops.ingestion_runs`, `ops.row_issues`; Pipeline runs table on the Data quality page |

## B. Analytics and KPI definitions

| Requirement | Status | Evidence |
|---|---|---|
| Metric dictionary (name, meaning, formula, grain, filters, owner, caveats) | Done | [metric_definitions.yaml](../backend/metrics/metric_definitions.yaml) → `ops.metric_definitions`, [metric-dictionary.md](metric-dictionary.md), dashboard page |
| Volume, completion, on-time, average processing time, backlog, defect and rework rates | Done | [analytics.py](../backend/opsdash/analytics.py); `test_kpis.py` compares each against hand calculation |
| SQL views or documented transformation functions | Done | `analytics.v_orders`, `analytics.v_daily_kpis` ([002_views.sql](../backend/sql/migrations/002_views.sql)); `test_sql_view_daily_kpis_matches_the_fact_table` |
| Date range, category, region/team and status filters | Done | Filter bar (plus warehouse and channel); `test_filters_narrow_every_metric` |
| Show the numerator and denominator; avoid misleading averages | Done | Every percentage tile shows "x of y"; rates are ratios of sums; processing time shows median and p90 |

## C. Dashboard and exploration

| Requirement | Status | Evidence |
|---|---|---|
| Executive overview: trend, category breakdown, funnel, exception list | Done | Overview page ([screenshot](screenshots/overview.png)) |
| Drill-down from a KPI to the records | Done | Breakdown bars filter the page; exceptions link to Orders; e2e tests `breakdown drill-down…` and `exception list drills to orders…` |
| CSV export; clear date and time zone behaviour | Done | `GET /api/v1/records.csv` (UTC, BOM, X-Row-Count); display time zone picker; every page says "UTC"; e2e test checks the export matches the table |
| No-data, loading, failed-pipeline and stale-data states | Done | `PipelineBanner`, `States`; `test_status_states`; e2e test `a failed pipeline run is shown on every page` |
| Accessible chart labels, units, legends, tooltips | Done | SVG charts with an aria label, a table view, keyboard crosshair, value labels with units; palette validated for colour-vision deficiency in light and dark mode |

## D. Data quality and reproducibility

| Requirement | Status | Evidence |
|---|---|---|
| Quality report: completeness, uniqueness, validity, consistency, freshness | Done | `ops.data_quality_results`, Data quality page, [sample-report.md](sample-report.md) |
| Current vs prior period with stated windows | Done | The window and prior window are printed above the tiles; `test_prior_period_is_the_same_length_immediately_before`; query 02 |
| SQL query examples and a data dictionary | Done | [sql/queries](../backend/sql/queries) (12), [sql-queries.md](sql-queries.md), [data-dictionary.md](data-dictionary.md) |
| A command to regenerate the dataset and reproduce the dashboard | Done | `opsdash demo`, or `docker compose up --build` |

## Data model and API

| Requirement | Status | Evidence |
|---|---|---|
| Raw files, ingestion_runs, entities, clean fact, dimensions, data_quality_results, metric_definitions | Done | [data-dictionary.md](data-dictionary.md) |
| Documented star schema with grain and relationships | Done | README diagram; data dictionary |
| Timestamps stored in UTC, shown with an explicit time zone | Done | `timestamptz`; sessions forced to UTC; the Orders page time zone picker |
| CLI: generate, validate, ingest, transform, report | Done | [cli.py](../backend/opsdash/cli.py) (also migrate, run, demo, reset-db) |
| API: kpis, trends, quality, records | Done | [api.py](../backend/opsdash/api.py); `test_api.py` |
| SQL scripts for schema, views, KPI queries and sample analysis | Done | `backend/sql/` |

## Security and responsible use

| Requirement | Status | Evidence |
|---|---|---|
| Synthetic data only | Done | Generator; `test_generated_data_is_fictional` |
| Safe CSV parsing; formula-injection protection in exports | Done | Everything is read as text and validated; `csv_safe`; `test_csv_safe_escapes_formula_prefixes`; e2e download check |
| Restricted credentials; read-only access for the dashboard | Done | `opsdash_reader` role (SELECT only) and read-only sessions; the CI checks that the reader cannot delete and that compose connects as the reader |
| No personal data | Done | Fictional IDs; no names, emails or addresses |
| Metric limitations, missing data and bias documented | Done | README, "Limitations and possible bias"; caveats on each metric |

## Testing and quality gates

| Requirement | Status | Evidence |
|---|---|---|
| Unit tests: cleaning, KPI formulas, date boundaries, idempotency | Done | `test_validate.py`, `test_kpis.py`, `test_pipeline.py` |
| SQL tests for totals and group-bys against fixtures | Done | `test_breakdowns_and_trends_add_up_to_the_total`, `test_sql_view_daily_kpis_matches_the_fact_table`, `test_queries.py` |
| Data-quality tests: duplicate, null, invalid and outlier rows | Done | `test_validate.py`; `test_every_injected_defect_is_caught_and_nothing_else_is_flagged` |
| Dashboard smoke test and export validation | Done | Playwright, 8 tests; vitest, 17 tests |
| CI regenerates a small fixture and runs the pipeline with no external services | Done | CI job `backend`, step "Regenerate a small fixture…" |

## Definition of done

| Item | Status | Evidence |
|---|---|---|
| One command creates the data, loads it and launches the dashboard | Done | `docker compose up --build` (CI smoke test) or `opsdash demo` |
| KPI values match independently calculated results on fixtures | Done | `tests/fixtures/kpi_orders.csv` with hand-computed values in `test_kpis.py` |
| Quality issues are visible and traceable to source rows | Done | Data quality page, then source row; e2e test `data quality traces a rejected row back to the raw file` |
| Filters and exports work; every metric has a definition | Done | e2e tests; Metric dictionary page |
| README covers the data model, SQL, pipeline, metrics, screenshots and reproduction | Done | [README](../README.md) |
| Deployment | Done | https://opsdash-d6z6.onrender.com: one Render free-plan Docker web service, Neon Postgres with the read-only reporting role. Verified 2026-12-17: dashboard loads, `/api/v1/health`, `/api/v1/kpis` and `/api/v1/status` return 200; independent pandas recalculation of November order volume (6792), cancellations (266) and deliveries (5889) matches the live KPIs |
