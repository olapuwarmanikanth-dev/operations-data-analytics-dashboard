-- 10. Trace every rejected row of one rule back to the exact row as received (all text, unparsed).
SELECT
    i.source_file,
    i.source_row,
    i.rule,
    i.detail,
    r.order_id,
    r.placed_at,
    r.region,
    r.warehouse,
    r.status
FROM ops.row_issues i
JOIN raw.orders r
  ON r.run_id = i.run_id AND r.source_row = i.source_row
WHERE i.rule = 'unknown_region'
ORDER BY i.source_file, i.source_row
LIMIT 20;
