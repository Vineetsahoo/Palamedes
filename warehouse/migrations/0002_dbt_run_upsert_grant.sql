-- The dbt DAG upserts into ops.dbt_runs (ON CONFLICT DO UPDATE), which also needs UPDATE.
GRANT UPDATE ON ops.dbt_runs TO palamedes_dbt;
