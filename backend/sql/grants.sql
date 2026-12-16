-- Applied on every `opsdash migrate` (idempotent), so the grants also reach a role created after the schema.
-- Read-only access for the dashboard API. The role itself (with its password) is created by an
-- administrator outside version control: CREATE ROLE opsdash_reader LOGIN PASSWORD '...';
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'opsdash_reader') THEN
        GRANT USAGE ON SCHEMA analytics, ops, raw TO opsdash_reader;
        -- raw rows are synthetic; reading them lets the dashboard show the source row behind each issue.
        GRANT SELECT ON raw.orders TO opsdash_reader;
        GRANT SELECT ON ALL TABLES IN SCHEMA analytics TO opsdash_reader;
        GRANT SELECT ON ops.ingestion_runs, ops.row_issues, ops.data_quality_results, ops.metric_definitions
            TO opsdash_reader;
        ALTER DEFAULT PRIVILEGES IN SCHEMA analytics GRANT SELECT ON TABLES TO opsdash_reader;
    END IF;
END
$$;
