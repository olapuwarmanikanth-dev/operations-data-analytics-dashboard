-- 09. Data-quality issues by source file and rule. Rejected rows never reach clean/analytics;
--     warnings (outliers) are kept and flagged. Latest successful run per file only.
WITH latest AS (
    SELECT DISTINCT ON (source_file) run_id, source_file
    FROM ops.ingestion_runs
    WHERE status = 'succeeded'
    ORDER BY source_file, run_id DESC
)
SELECT
    i.source_file,
    i.severity,
    i.dimension,
    i.rule,
    count(DISTINCT i.source_row) AS rows_affected
FROM ops.row_issues i
JOIN latest l USING (run_id)
GROUP BY i.source_file, i.severity, i.dimension, i.rule
ORDER BY i.source_file, rows_affected DESC;
