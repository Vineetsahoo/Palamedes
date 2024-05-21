-- Palamedes initial schema, indexes, and least-privilege roles (Task 3.4, 4.1)
-- Source of truth: docs/DATABASE.md

CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS ops;
CREATE SCHEMA IF NOT EXISTS truth;

CREATE TABLE IF NOT EXISTS raw.transactions (
  event_id      uuid PRIMARY KEY,
  event_time    timestamptz NOT NULL,
  from_bank     text NOT NULL,
  from_account  text NOT NULL,
  to_bank       text NOT NULL,
  to_account    text NOT NULL,
  amount_paid   numeric(20,2),
  pay_currency  text,
  amount_recv   numeric(20,2),
  recv_currency text,
  pay_format    text,
  loaded_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS transactions_time_idx ON raw.transactions (event_time);
CREATE INDEX IF NOT EXISTS transactions_from_idx ON raw.transactions (from_account, event_time);
CREATE INDEX IF NOT EXISTS transactions_to_idx   ON raw.transactions (to_account, event_time);

CREATE TABLE IF NOT EXISTS ops.scores (
  event_id      uuid NOT NULL,
  revision      int  NOT NULL DEFAULT 1 CHECK (revision >= 1),
  event_time    timestamptz NOT NULL,
  score         real NOT NULL CHECK (score BETWEEN 0 AND 1),
  is_alert      boolean NOT NULL,
  model_version text NOT NULL,
  is_shadow     boolean NOT NULL DEFAULT false,
  scored_at     timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (event_id, revision, model_version)
);
CREATE INDEX IF NOT EXISTS scores_time_idx  ON ops.scores (event_time);
CREATE INDEX IF NOT EXISTS scores_alert_idx ON ops.scores (event_time) WHERE is_alert AND NOT is_shadow;

CREATE TABLE IF NOT EXISTS ops.incidents (
  incident_id   uuid PRIMARY KEY,
  opened_at     timestamptz NOT NULL,
  closed_at     timestamptz,
  trigger       text NOT NULL,
  verdict       text NOT NULL CHECK (verdict IN (
                  'attack', 'sales_rush', 'undetermined',
                  'pipeline_fault', 'pipeline_fault_and_possible_attack',
                  'bad_release', 'bad_release_and_possible_attack')),
  stage         text NOT NULL CHECK (stage IN ('preliminary', 'final')),
  confidence    real CHECK (confidence BETWEEN 0 AND 1),
  reasons       jsonb NOT NULL,
  failing_steps jsonb NOT NULL DEFAULT '[]'::jsonb,
  feedback      text CHECK (feedback IN ('right', 'wrong')),
  CHECK (closed_at IS NULL OR closed_at >= opened_at)
);
CREATE INDEX IF NOT EXISTS incidents_open_idx ON ops.incidents (opened_at) WHERE closed_at IS NULL;

CREATE TABLE IF NOT EXISTS ops.evidence (
  window_start  timestamptz PRIMARY KEY,
  window_end    timestamptz NOT NULL,
  incident_id   uuid REFERENCES ops.incidents,
  metrics       jsonb NOT NULL,
  CHECK (window_end > window_start)
);
CREATE INDEX IF NOT EXISTS evidence_incident_idx ON ops.evidence (incident_id);

CREATE TABLE IF NOT EXISTS ops.releases (
  release_id    uuid PRIMARY KEY,
  released_at   timestamptz NOT NULL,
  part          text NOT NULL CHECK (part IN ('model', 'dbt', 'config', 'service')),
  old_version   text NOT NULL,
  new_version   text NOT NULL,
  commit_sha    text NOT NULL,
  outcome       text NOT NULL CHECK (outcome IN ('live', 'rolled_back'))
);
CREATE INDEX IF NOT EXISTS releases_time_idx ON ops.releases (released_at);

CREATE TABLE IF NOT EXISTS ops.repairs (
  repair_id     uuid PRIMARY KEY,
  incident_id   uuid NOT NULL REFERENCES ops.incidents,
  template      text NOT NULL CHECK (template ~ '^H[1-7]$'),
  pull_request  text,
  gate_passed   boolean,
  gate_report   jsonb,
  approved_at   timestamptz
);
CREATE INDEX IF NOT EXISTS repairs_incident_idx ON ops.repairs (incident_id);

CREATE TABLE IF NOT EXISTS ops.alert_queue (
  incident_id   uuid NOT NULL REFERENCES ops.incidents,
  action        text NOT NULL CHECK (action IN ('create', 'close')),
  payload       jsonb NOT NULL,
  attempts      int  NOT NULL DEFAULT 0,
  sent_at       timestamptz,
  accepted_by   text,
  PRIMARY KEY (incident_id, action)
);
CREATE INDEX IF NOT EXISTS alert_queue_unsent_idx ON ops.alert_queue (incident_id) WHERE sent_at IS NULL;

CREATE TABLE IF NOT EXISTS ops.dbt_runs (
  run_id        text PRIMARY KEY,
  executed_at   timestamptz NOT NULL DEFAULT now(),
  status        text NOT NULL CHECK (status IN ('pass', 'fail')),
  failed_count  int  NOT NULL DEFAULT 0,
  run_results   jsonb NOT NULL
);

CREATE TABLE IF NOT EXISTS truth.injections (
  injection_id  uuid PRIMARY KEY,
  cause         text NOT NULL CHECK (cause IN ('attack', 'rush', 'fault', 'release', 'mixed')),
  variant       text NOT NULL,
  severity      text NOT NULL CHECK (severity IN ('easy', 'medium', 'hard')),
  started_at    timestamptz NOT NULL,
  ended_at      timestamptz NOT NULL,
  seed          bigint NOT NULL,
  params        jsonb NOT NULL,
  CHECK (ended_at > started_at)
);

-- Least-privilege roles (idempotent creation)
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'palamedes_app') THEN
    CREATE ROLE palamedes_app;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'palamedes_dbt') THEN
    CREATE ROLE palamedes_dbt;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'palamedes_injector') THEN
    CREATE ROLE palamedes_injector;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'palamedes_eval') THEN
    CREATE ROLE palamedes_eval;
  END IF;
END
$$;

CREATE SCHEMA IF NOT EXISTS mart AUTHORIZATION palamedes_dbt;

GRANT USAGE ON SCHEMA raw, ops TO palamedes_app;
GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA raw TO palamedes_app;
GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA ops TO palamedes_app;
GRANT UPDATE ON ops.incidents, ops.evidence, ops.repairs, ops.alert_queue TO palamedes_app;
REVOKE ALL ON SCHEMA truth FROM palamedes_app;

GRANT USAGE ON SCHEMA raw, ops TO palamedes_dbt;
GRANT SELECT ON ALL TABLES IN SCHEMA raw, ops TO palamedes_dbt;
GRANT INSERT ON ops.dbt_runs TO palamedes_dbt;
REVOKE ALL ON SCHEMA truth FROM palamedes_dbt;

GRANT USAGE ON SCHEMA truth TO palamedes_injector;
GRANT INSERT ON truth.injections TO palamedes_injector;
REVOKE SELECT ON truth.injections FROM palamedes_injector;

GRANT USAGE ON SCHEMA raw, ops, truth, mart TO palamedes_eval;
GRANT SELECT ON ALL TABLES IN SCHEMA raw, ops, truth TO palamedes_eval;
GRANT USAGE ON SCHEMA mart TO palamedes_app, palamedes_eval;
