-- Reusable metric views. Rates are always built from summed numerators and denominators,
-- so any filter combination gives the same answer as computing from the order rows.

CREATE OR REPLACE VIEW analytics.v_orders AS
SELECT
    f.order_id,
    d.full_date        AS placed_date,
    r.region,
    w.warehouse,
    c.category,
    ch.channel,
    f.customer_id,
    f.status,
    f.quantity,
    f.order_value,
    f.placed_at,
    f.promised_date,
    f.picked_at,
    f.packed_at,
    f.shipped_at,
    f.delivered_at,
    f.cancelled_at,
    f.return_reason,
    f.delivery_note,
    f.is_cancelled,
    f.is_shipped,
    f.is_delivered,
    f.is_on_time,
    f.is_defect,
    f.is_reshipped,
    f.processing_hours,
    f.is_outlier,
    f.source_file,
    f.source_row
FROM analytics.fact_orders f
JOIN analytics.dim_date d       ON d.date_key = f.placed_date_key
JOIN analytics.dim_region r     ON r.region_key = f.region_key
JOIN analytics.dim_warehouse w  ON w.warehouse_key = f.warehouse_key
JOIN analytics.dim_category c   ON c.category_key = f.category_key
JOIN analytics.dim_channel ch   ON ch.channel_key = f.channel_key;

-- Grain: placed date (UTC) x region x warehouse x category x channel.
CREATE OR REPLACE VIEW analytics.v_daily_kpis AS
SELECT
    placed_date,
    region,
    warehouse,
    category,
    channel,
    count(*)                                   AS orders,
    sum(is_cancelled)                          AS cancelled,
    count(*) - sum(is_cancelled)               AS active_orders,
    count(picked_at)                           AS picked,
    count(packed_at)                           AS packed,
    sum(is_shipped)                            AS shipped,
    sum(is_delivered)                          AS delivered,
    sum(is_on_time)                            AS on_time,
    sum(is_defect)                             AS defects,
    sum(is_reshipped)                          AS reshipped,
    coalesce(sum(processing_hours), 0)         AS processing_hours_sum,
    sum(order_value)                           AS order_value_sum
FROM analytics.v_orders
GROUP BY placed_date, region, warehouse, category, channel;
