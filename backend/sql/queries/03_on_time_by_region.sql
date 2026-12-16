-- 03. On-time delivery rate by region, worst first. The denominator is delivered orders only.
SELECT
    region,
    sum(delivered)                                                    AS delivered,
    sum(on_time)                                                      AS on_time,
    round(100.0 * sum(on_time) / nullif(sum(delivered), 0), 1)        AS on_time_pct
FROM analytics.v_daily_kpis
GROUP BY region
ORDER BY on_time_pct;
