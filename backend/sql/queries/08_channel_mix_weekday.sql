-- 08. Order mix by channel and weekday (ISO, 1 = Monday), using the date dimension.
SELECT
    d.iso_dow,
    ch.channel,
    count(*)                                                               AS orders,
    round(100.0 * count(*) / sum(count(*)) OVER (PARTITION BY d.iso_dow), 1) AS pct_of_weekday
FROM analytics.fact_orders f
JOIN analytics.dim_date d     ON d.date_key = f.placed_date_key
JOIN analytics.dim_channel ch ON ch.channel_key = f.channel_key
GROUP BY d.iso_dow, ch.channel
ORDER BY d.iso_dow, orders DESC;
