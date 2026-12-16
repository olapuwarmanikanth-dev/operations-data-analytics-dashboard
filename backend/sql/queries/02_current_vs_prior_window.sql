-- 02. Current 30-day window vs the 30 days immediately before it, on-time rate in percentage points.
-- Windows are inclusive UTC calendar days ending at the latest placed date in the data.
WITH bounds AS (
    SELECT max(placed_date) AS end_date FROM analytics.v_orders
), w AS (
    SELECT
        CASE WHEN o.placed_date >  b.end_date - 30 THEN 'current'
             WHEN o.placed_date >  b.end_date - 60 THEN 'prior' END AS window_name,
        o.*
    FROM analytics.v_orders o CROSS JOIN bounds b
)
SELECT
    window_name,
    min(placed_date)                                                  AS from_date,
    max(placed_date)                                                  AS to_date,
    count(*)                                                          AS orders,
    sum(is_on_time)                                                   AS on_time,
    sum(is_delivered)                                                 AS delivered,
    round(100.0 * sum(is_on_time) / nullif(sum(is_delivered), 0), 1)  AS on_time_pct
FROM w
WHERE window_name IS NOT NULL
GROUP BY window_name
ORDER BY window_name DESC;
