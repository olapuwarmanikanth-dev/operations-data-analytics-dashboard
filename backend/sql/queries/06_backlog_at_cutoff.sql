-- 06. Backlog at the data cut-off: orders neither shipped nor cancelled, aged by days since placement.
WITH cutoff AS (
    SELECT max(greatest(placed_at, picked_at, packed_at, shipped_at, delivered_at, cancelled_at)) AS ts
    FROM analytics.v_orders
)
SELECT
    CASE
        WHEN c.ts - o.placed_at < interval '1 day'  THEN '0-1 days'
        WHEN c.ts - o.placed_at < interval '2 days' THEN '1-2 days'
        ELSE '2+ days (stuck)'
    END            AS age_band,
    count(*)       AS open_orders
FROM analytics.v_orders o CROSS JOIN cutoff c
WHERE o.shipped_at IS NULL AND o.cancelled_at IS NULL
GROUP BY age_band
ORDER BY age_band;
