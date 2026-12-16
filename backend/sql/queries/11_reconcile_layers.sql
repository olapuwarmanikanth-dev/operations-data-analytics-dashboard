-- 11. Reconciliation: rows read = loaded + rejected per run, and clean rows = fact rows.
--     Every result row should show ok = true.
SELECT 'run ' || run_id || ' ' || source_file AS check_name,
       rows_read = rows_loaded + rows_rejected AS ok,
       rows_read, rows_loaded, rows_rejected
FROM ops.ingestion_runs
WHERE status = 'succeeded'
UNION ALL
SELECT 'clean = fact',
       (SELECT count(*) FROM clean.orders) = (SELECT count(*) FROM analytics.fact_orders),
       NULL, (SELECT count(*) FROM clean.orders)::int, NULL
ORDER BY check_name;
