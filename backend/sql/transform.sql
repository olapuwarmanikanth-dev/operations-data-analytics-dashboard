-- clean.orders -> star schema. Idempotent: dimensions and facts are upserted; facts whose order
-- left the clean layer are deleted. Safe to run any number of times.

INSERT INTO analytics.dim_date (date_key, full_date, week_start, month_start, quarter, year, iso_dow, is_weekend)
SELECT to_char(d, 'YYYYMMDD')::int, d::date, date_trunc('week', d)::date, date_trunc('month', d)::date,
       extract(quarter FROM d)::smallint, extract(year FROM d)::smallint, extract(isodow FROM d)::smallint,
       extract(isodow FROM d) IN (6, 7)
FROM generate_series(
        (SELECT min((placed_at AT TIME ZONE 'UTC')::date) FROM clean.orders),
        (SELECT max((placed_at AT TIME ZONE 'UTC')::date) FROM clean.orders),
        interval '1 day') AS d
ON CONFLICT (date_key) DO NOTHING;

INSERT INTO analytics.dim_region (region) SELECT DISTINCT region FROM clean.orders ON CONFLICT (region) DO NOTHING;
INSERT INTO analytics.dim_category (category) SELECT DISTINCT category FROM clean.orders ON CONFLICT (category) DO NOTHING;
INSERT INTO analytics.dim_channel (channel) SELECT DISTINCT channel FROM clean.orders ON CONFLICT (channel) DO NOTHING;
INSERT INTO analytics.dim_warehouse (warehouse, region_key)
SELECT DISTINCT o.warehouse, r.region_key
FROM clean.orders o JOIN analytics.dim_region r ON r.region = o.region
ON CONFLICT (warehouse) DO NOTHING;

INSERT INTO analytics.fact_orders AS f (
    order_id, placed_date_key, region_key, warehouse_key, category_key, channel_key, customer_id, status,
    quantity, order_value, placed_at, promised_date, picked_at, packed_at, shipped_at, delivered_at, cancelled_at,
    return_reason, delivery_note, is_cancelled, is_shipped, is_delivered, is_on_time, is_defect, is_reshipped, processing_hours,
    is_outlier, source_file, source_row)
SELECT
    o.order_id,
    to_char(o.placed_at AT TIME ZONE 'UTC', 'YYYYMMDD')::int,
    r.region_key, w.warehouse_key, c.category_key, ch.channel_key,
    o.customer_id, o.status, o.quantity, o.order_value, o.placed_at, o.promised_date,
    o.picked_at, o.packed_at, o.shipped_at, o.delivered_at, o.cancelled_at, o.return_reason, o.delivery_note,
    (o.status = 'cancelled')::int,
    (o.shipped_at IS NOT NULL)::int,
    (o.delivered_at IS NOT NULL)::int,
    (o.delivered_at IS NOT NULL AND (o.delivered_at AT TIME ZONE 'UTC')::date <= o.promised_date)::int,
    coalesce(o.return_reason IN ('damaged', 'wrong_item'), false)::int,
    (o.reshipped AND o.shipped_at IS NOT NULL)::int,
    CASE WHEN o.shipped_at IS NOT NULL
         THEN round((extract(epoch FROM o.shipped_at - o.placed_at) / 3600)::numeric, 2) END,
    o.is_outlier, o.source_file, o.source_row
FROM clean.orders o
JOIN analytics.dim_region r     ON r.region = o.region
JOIN analytics.dim_warehouse w  ON w.warehouse = o.warehouse
JOIN analytics.dim_category c   ON c.category = o.category
JOIN analytics.dim_channel ch   ON ch.channel = o.channel
ON CONFLICT (order_id) DO UPDATE SET
    placed_date_key = EXCLUDED.placed_date_key, region_key = EXCLUDED.region_key,
    warehouse_key = EXCLUDED.warehouse_key, category_key = EXCLUDED.category_key,
    channel_key = EXCLUDED.channel_key, customer_id = EXCLUDED.customer_id, status = EXCLUDED.status,
    quantity = EXCLUDED.quantity, order_value = EXCLUDED.order_value, placed_at = EXCLUDED.placed_at,
    promised_date = EXCLUDED.promised_date, picked_at = EXCLUDED.picked_at, packed_at = EXCLUDED.packed_at,
    shipped_at = EXCLUDED.shipped_at, delivered_at = EXCLUDED.delivered_at, cancelled_at = EXCLUDED.cancelled_at,
    return_reason = EXCLUDED.return_reason, delivery_note = EXCLUDED.delivery_note, is_cancelled = EXCLUDED.is_cancelled, is_shipped = EXCLUDED.is_shipped,
    is_delivered = EXCLUDED.is_delivered, is_on_time = EXCLUDED.is_on_time, is_defect = EXCLUDED.is_defect,
    is_reshipped = EXCLUDED.is_reshipped, processing_hours = EXCLUDED.processing_hours,
    is_outlier = EXCLUDED.is_outlier, source_file = EXCLUDED.source_file, source_row = EXCLUDED.source_row;

DELETE FROM analytics.fact_orders f WHERE NOT EXISTS (SELECT 1 FROM clean.orders o WHERE o.order_id = f.order_id);
