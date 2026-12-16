-- 07. Defect rate (returned damaged / wrong item, per delivered order) and rework rate
--     (re-shipped, per shipped order) by category.
SELECT
    category,
    sum(delivered)                                               AS delivered,
    sum(defects)                                                 AS defects,
    round(100.0 * sum(defects) / nullif(sum(delivered), 0), 2)   AS defect_pct,
    sum(shipped)                                                 AS shipped,
    sum(reshipped)                                               AS reshipped,
    round(100.0 * sum(reshipped) / nullif(sum(shipped), 0), 2)   AS rework_pct
FROM analytics.v_daily_kpis
GROUP BY category
ORDER BY defect_pct DESC;
