-- 04. Processing time (placed -> shipped) by warehouse and month: mean, median and p90.
-- The median and p90 show whether a high mean comes from a few slow orders or a general slowdown.
SELECT
    warehouse,
    date_trunc('month', placed_date)::date                                         AS month,
    count(processing_hours)                                                        AS shipped,
    round(avg(processing_hours), 1)                                                AS mean_h,
    round(percentile_cont(0.5) WITHIN GROUP (ORDER BY processing_hours)::numeric, 1) AS median_h,
    round(percentile_cont(0.9) WITHIN GROUP (ORDER BY processing_hours)::numeric, 1) AS p90_h
FROM analytics.v_orders
WHERE processing_hours IS NOT NULL
GROUP BY warehouse, month
ORDER BY mean_h DESC
LIMIT 15;
