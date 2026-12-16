-- 12. Repeat-customer share per month: customers (fictional IDs) with 2+ orders in that month.
WITH per_customer AS (
    SELECT date_trunc('month', placed_date)::date AS month, customer_id, count(*) AS orders
    FROM analytics.v_orders
    GROUP BY 1, 2
)
SELECT
    month,
    count(*)                                                      AS customers,
    count(*) FILTER (WHERE orders >= 2)                           AS repeat_customers,
    round(100.0 * count(*) FILTER (WHERE orders >= 2) / count(*), 1) AS repeat_pct
FROM per_customer
GROUP BY month
ORDER BY month;
