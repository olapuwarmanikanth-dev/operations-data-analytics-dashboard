-- 01. Monthly KPI summary with numerators and denominators.
-- Grain: calendar month of the placed date (UTC). Rates are ratios of sums, never averages of daily rates.
SELECT
    date_trunc('month', placed_date)::date                         AS month,
    sum(orders)                                                    AS orders,
    sum(delivered)                                                 AS delivered,
    sum(on_time)                                                   AS on_time,
    round(sum(on_time)::numeric / nullif(sum(delivered), 0), 4)    AS on_time_rate,
    sum(cancelled)                                                 AS cancelled,
    round(sum(cancelled)::numeric / nullif(sum(orders), 0), 4)     AS cancellation_rate,
    round(sum(processing_hours_sum) / nullif(sum(shipped), 0), 2)  AS avg_processing_hours
FROM analytics.v_daily_kpis
GROUP BY 1
ORDER BY 1;
