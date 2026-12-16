-- 05. Fulfilment funnel: how many orders reached each step (by the data cut-off), with step conversion.
WITH steps AS (
    SELECT 1 AS step_no, 'placed'    AS step, count(*)            AS orders FROM analytics.v_orders
    UNION ALL SELECT 2, 'picked',    count(picked_at)    FROM analytics.v_orders
    UNION ALL SELECT 3, 'packed',    count(packed_at)    FROM analytics.v_orders
    UNION ALL SELECT 4, 'shipped',   count(shipped_at)   FROM analytics.v_orders
    UNION ALL SELECT 5, 'delivered', count(delivered_at) FROM analytics.v_orders
)
SELECT
    step,
    orders,
    round(100.0 * orders / first_value(orders) OVER (ORDER BY step_no), 1)  AS pct_of_placed,
    round(100.0 * orders / nullif(lag(orders) OVER (ORDER BY step_no), 0), 1) AS pct_of_previous_step
FROM steps
ORDER BY step_no;
