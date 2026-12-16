-- Layers: raw (as received) -> clean (typed, validated) -> analytics (star schema) ; ops = pipeline metadata.
-- All timestamps are timestamptz and stored in UTC. Dates used for grouping are UTC calendar dates.

CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS clean;
CREATE SCHEMA IF NOT EXISTS analytics;
CREATE SCHEMA IF NOT EXISTS ops;

-- ---------- ops: pipeline runs ----------
CREATE TABLE ops.ingestion_runs (
    run_id         bigserial PRIMARY KEY,
    source_file    text        NOT NULL,
    file_sha256    char(64)    NOT NULL,
    started_at     timestamptz NOT NULL DEFAULT now(),
    finished_at    timestamptz,
    status         text        NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'succeeded', 'failed', 'skipped')),
    rows_read      integer     NOT NULL DEFAULT 0,
    rows_loaded    integer     NOT NULL DEFAULT 0,
    rows_rejected  integer     NOT NULL DEFAULT 0,
    rows_warned    integer     NOT NULL DEFAULT 0,
    message        text
);
-- A file's content can only be loaded successfully once (idempotent re-runs).
CREATE UNIQUE INDEX ingestion_runs_one_success_per_file
    ON ops.ingestion_runs (file_sha256) WHERE status = 'succeeded';

-- ---------- raw: every source row exactly as received (all text) ----------
CREATE TABLE raw.orders (
    run_id          bigint  NOT NULL REFERENCES ops.ingestion_runs (run_id) ON DELETE CASCADE,
    source_file     text    NOT NULL,
    source_row      integer NOT NULL,           -- 1-based data row number in the file (header excluded)
    order_id        text,
    customer_id     text,
    placed_at       text,
    region          text,
    warehouse       text,
    category        text,
    channel         text,
    quantity        text,
    order_value     text,
    promised_date   text,
    picked_at       text,
    packed_at       text,
    shipped_at      text,
    delivered_at    text,
    cancelled_at    text,
    status          text,
    return_reason   text,
    reshipped       text,
    delivery_note   text,
    PRIMARY KEY (run_id, source_row)
);

-- ---------- ops: row-level data-quality outcomes, traceable to the source row ----------
CREATE TABLE ops.row_issues (
    issue_id     bigserial PRIMARY KEY,
    run_id       bigint  NOT NULL REFERENCES ops.ingestion_runs (run_id) ON DELETE CASCADE,
    source_file  text    NOT NULL,
    source_row   integer NOT NULL,
    order_id     text,
    severity     text    NOT NULL CHECK (severity IN ('rejected', 'warning')),
    rule         text    NOT NULL,
    dimension    text    NOT NULL CHECK (dimension IN ('completeness', 'uniqueness', 'validity', 'consistency')),
    field        text,
    detail       text    NOT NULL
);
CREATE INDEX row_issues_run ON ops.row_issues (run_id);
CREATE INDEX row_issues_order ON ops.row_issues (order_id);

-- ---------- clean: one row per order, typed and validated ----------
CREATE TABLE clean.orders (
    order_id        text PRIMARY KEY,
    customer_id     text        NOT NULL,
    placed_at       timestamptz NOT NULL,
    region          text        NOT NULL,
    warehouse       text        NOT NULL,
    category        text        NOT NULL,
    channel         text        NOT NULL,
    quantity        integer     NOT NULL CHECK (quantity > 0),
    order_value     numeric(12, 2) NOT NULL CHECK (order_value >= 0),
    promised_date   date        NOT NULL,
    picked_at       timestamptz,
    packed_at       timestamptz,
    shipped_at      timestamptz,
    delivered_at    timestamptz,
    cancelled_at    timestamptz,
    status          text        NOT NULL CHECK (status IN ('placed', 'picked', 'packed', 'shipped', 'delivered', 'returned', 'cancelled')),
    return_reason   text,
    reshipped       boolean     NOT NULL DEFAULT false,
    delivery_note   text,
    is_outlier      boolean     NOT NULL DEFAULT false,
    run_id          bigint      NOT NULL REFERENCES ops.ingestion_runs (run_id),
    source_file     text        NOT NULL,
    source_row      integer     NOT NULL,
    loaded_at       timestamptz NOT NULL DEFAULT now()
);

-- ---------- analytics: star schema ----------
CREATE TABLE analytics.dim_date (
    date_key     integer PRIMARY KEY,           -- yyyymmdd
    full_date    date    NOT NULL UNIQUE,
    week_start   date    NOT NULL,
    month_start  date    NOT NULL,
    quarter      smallint NOT NULL,
    year         smallint NOT NULL,
    iso_dow      smallint NOT NULL,             -- 1 = Monday
    is_weekend   boolean NOT NULL
);

CREATE TABLE analytics.dim_region (
    region_key   smallserial PRIMARY KEY,
    region       text NOT NULL UNIQUE
);

CREATE TABLE analytics.dim_warehouse (
    warehouse_key smallserial PRIMARY KEY,
    warehouse     text NOT NULL UNIQUE,
    region_key    smallint NOT NULL REFERENCES analytics.dim_region (region_key)
);

CREATE TABLE analytics.dim_category (
    category_key smallserial PRIMARY KEY,
    category     text NOT NULL UNIQUE
);

CREATE TABLE analytics.dim_channel (
    channel_key  smallserial PRIMARY KEY,
    channel      text NOT NULL UNIQUE
);

-- Grain: one row per order. Dates are UTC.
CREATE TABLE analytics.fact_orders (
    order_id            text PRIMARY KEY,
    placed_date_key     integer  NOT NULL REFERENCES analytics.dim_date (date_key),
    region_key          smallint NOT NULL REFERENCES analytics.dim_region (region_key),
    warehouse_key       smallint NOT NULL REFERENCES analytics.dim_warehouse (warehouse_key),
    category_key        smallint NOT NULL REFERENCES analytics.dim_category (category_key),
    channel_key         smallint NOT NULL REFERENCES analytics.dim_channel (channel_key),
    customer_id         text     NOT NULL,
    status              text     NOT NULL,
    quantity            integer  NOT NULL,
    order_value         numeric(12, 2) NOT NULL,
    placed_at           timestamptz NOT NULL,
    promised_date       date     NOT NULL,
    picked_at           timestamptz,
    packed_at           timestamptz,
    shipped_at          timestamptz,
    delivered_at        timestamptz,
    cancelled_at        timestamptz,
    return_reason       text,
    delivery_note       text,                   -- free text from the customer (untrusted)
    -- precomputed flags: every rate is SUM(flag) / SUM(eligibility flag) over any filter
    is_cancelled        smallint NOT NULL,
    is_shipped          smallint NOT NULL,
    is_delivered        smallint NOT NULL,
    is_on_time          smallint NOT NULL,      -- delivered on or before promised_date (UTC date)
    is_defect           smallint NOT NULL,      -- returned as damaged or wrong item
    is_reshipped        smallint NOT NULL,
    processing_hours    numeric(10, 2),         -- placed -> shipped, NULL until shipped
    is_outlier          boolean  NOT NULL,
    source_file         text     NOT NULL,
    source_row          integer  NOT NULL
);
CREATE INDEX fact_orders_placed ON analytics.fact_orders (placed_date_key);
CREATE INDEX fact_orders_dims ON analytics.fact_orders (region_key, category_key, channel_key);

-- ---------- ops: dataset-level data-quality results per pipeline run ----------
CREATE TABLE ops.data_quality_results (
    result_id    bigserial PRIMARY KEY,
    checked_at   timestamptz NOT NULL DEFAULT now(),
    run_id       bigint REFERENCES ops.ingestion_runs (run_id) ON DELETE CASCADE,
    dimension    text    NOT NULL CHECK (dimension IN ('completeness', 'uniqueness', 'validity', 'consistency', 'freshness')),
    check_name   text    NOT NULL,
    scope        text    NOT NULL,
    checked_rows integer NOT NULL,
    failed_rows  integer NOT NULL,
    threshold    numeric(6, 4) NOT NULL,        -- max allowed failure ratio
    passed       boolean NOT NULL,
    detail       text
);
CREATE INDEX data_quality_results_time ON ops.data_quality_results (checked_at DESC);

-- ---------- ops: metric dictionary (loaded from metrics/metric_definitions.yaml) ----------
CREATE TABLE ops.metric_definitions (
    metric_key    text PRIMARY KEY,
    label         text NOT NULL,
    meaning       text NOT NULL,
    formula       text NOT NULL,
    numerator     text,
    denominator   text,
    unit          text NOT NULL,
    grain         text NOT NULL,
    date_basis    text NOT NULL,
    filters       text NOT NULL,
    owner         text NOT NULL,
    caveats       text NOT NULL,
    higher_is_better boolean
);
