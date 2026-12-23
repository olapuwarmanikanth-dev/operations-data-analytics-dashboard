# Operations Data Analytics Dashboard: project guide

One page for anyone, technical or not: **what it does, how it works, every feature, and how to make your own copy for your requirements.** The technical details are in the [README](https://github.com/olapuwarmanikanth-dev/operations-data-analytics-dashboard#readme).

## In one minute

A data pipeline and dashboard that turns raw order files into checked business KPIs. Managers see delivery and fulfilment performance, drill down to the orders behind any number, and see which source rows were rejected and why.

**Who it is for:** Operations and supply-chain managers, and data analysts who need trustworthy KPIs.

## How it works

1. Order files (CSV) are validated by 14 rules. Rejected rows are kept with the reason and their source file and line.
2. Good rows are loaded into raw, clean and analytics layers in PostgreSQL (a star schema). Loading twice gives the same result.
3. Eight KPIs are calculated from one written metric dictionary (formula, numerator, denominator, owner).
4. Data-quality checks run on every load.
5. The dashboard shows KPI tiles, trends, breakdowns and the orders behind every figure, with CSV export.

## All features

| Feature | What it means |
|---|---|
| KPIs | order volume, completion, on-time delivery, processing time, backlog, cancellation, defect and rework rates |
| Overview | KPI tiles with change from the prior period, trend, breakdown by any dimension, funnel |
| Drill-down | the exact orders behind a number, with source file and line, CSV export |
| Data quality | every check with counts and threshold, each issue's raw source row, pipeline run history |
| Metric dictionary | one place that defines every KPI |
| Shareable views | all filters are kept in the URL |
| Accessible charts | colour-blind-safe palette, table view, keyboard access |
| Security | the API reads through a read-only database role |

## Try it

- **Live demo:** https://opsdash-d6z6.onrender.com (free hosting: the first visit after a quiet period can take 30–60 seconds).
- **Animated video guide:** [English](https://olapuwarmanikanth-dev.github.io/project-guide/?p=opsdash&lang=en) · [తెలుగు](https://olapuwarmanikanth-dev.github.io/project-guide/?p=opsdash&lang=te) · [हिन्दी](https://olapuwarmanikanth-dev.github.io/project-guide/?p=opsdash&lang=hi) · [தமிழ்](https://olapuwarmanikanth-dev.github.io/project-guide/?p=opsdash&lang=ta) · [ಕನ್ನಡ](https://olapuwarmanikanth-dev.github.io/project-guide/?p=opsdash&lang=kn)
- **Run it yourself:** follow [the README](https://github.com/olapuwarmanikanth-dev/operations-data-analytics-dashboard#one-command-demo). All sample data is fictional.

## Make your own copy for your requirements

### Option 1: no coding (about 5 minutes)

Open the [chat customizer for this app](https://olapuwarmanikanth-dev.github.io/project-guide/customize/?project=ops-dash) and describe what you need in English, Telugu, Hindi, Tamil or Kannada. It shows the plan, then builds your copy in your browser and downloads it as a ZIP. Nothing is uploaded.

It can change:

- the product name in the title, header, sign-in page and API
- the chart and accent colours (checked for readable contrast)

### Option 2: with a developer (bigger changes)

1. Fork or clone https://github.com/olapuwarmanikanth-dev/operations-data-analytics-dashboard.
2. Run it locally ([README](https://github.com/olapuwarmanikanth-dev/operations-data-analytics-dashboard#one-command-demo)) and run its tests, so you know the starting point works.
3. Change what you need:

| Requirement | Where |
|---|---|
| Define or change KPIs | edit `backend/metrics/metric_definitions.yaml`, see [docs/metric-dictionary.md](metric-dictionary.md) |
| Load your own data | match the columns in [docs/data-dictionary.md](data-dictionary.md) |
| Change data-quality checks | see [docs/data-quality.md](data-quality.md) |
| SQL behind the numbers | [docs/sql-queries.md](sql-queries.md) |

4. Run the tests again before you use your copy.

**Before you use real data:** the demo uses only fictional data. Put real personal or company data in it only after your own security, privacy and legal checks.

## Licence

MIT: you may copy, change and use it, including commercially, as long as you keep the copyright and licence notice. See [LICENSE](../LICENSE).

Created and maintained by **Manikanth Olapuwar**: [LinkedIn](https://www.linkedin.com/in/manikanth-olapuwar-6aa813324) · [all projects](https://github.com/olapuwarmanikanth-dev)
