-- Live repair (version 5): both answers for each payment, signed approvals, and sealed records.
-- Safe to run again.

-- What the version before the last release said about the same payment. NULL: it was not asked.
ALTER TABLE ops.scores ADD COLUMN IF NOT EXISTS release_id text;
ALTER TABLE ops.scores ADD COLUMN IF NOT EXISTS older_version text;
ALTER TABLE ops.scores ADD COLUMN IF NOT EXISTS older_score real CHECK (older_score BETWEEN 0 AND 1);
ALTER TABLE ops.scores ADD COLUMN IF NOT EXISTS older_is_alert boolean;
CREATE INDEX IF NOT EXISTS scores_release_idx ON ops.scores (release_id, scored_at);

ALTER TABLE ops.repairs ADD COLUMN IF NOT EXISTS fix jsonb;
ALTER TABLE ops.repairs ADD COLUMN IF NOT EXISTS fix_fingerprint text;
ALTER TABLE ops.repairs ADD COLUMN IF NOT EXISTS proposed_at timestamptz NOT NULL DEFAULT now();
ALTER TABLE ops.repairs ADD COLUMN IF NOT EXISTS applied_at timestamptz;
ALTER TABLE ops.repairs ADD COLUMN IF NOT EXISTS finished_at timestamptz;
ALTER TABLE ops.repairs ADD COLUMN IF NOT EXISTS outcome text
  CHECK (outcome IN ('recovered', 'not_recovered'));
ALTER TABLE ops.repairs ADD COLUMN IF NOT EXISTS corrected int;

-- One row for each person and fix. The signatures are checked again before every use.
CREATE TABLE IF NOT EXISTS ops.approvals (
  fix_fingerprint text NOT NULL,
  signed_by       text NOT NULL,
  approval        json NOT NULL,
  approved_at     timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (fix_fingerprint, signed_by)
);

-- The signed chain. "json", not "jsonb", so that the text stays exactly as it was signed.
CREATE TABLE IF NOT EXISTS ops.seals (
  seq       bigint PRIMARY KEY,
  subject   text NOT NULL UNIQUE,
  record    json NOT NULL,
  sealed_at timestamptz NOT NULL DEFAULT now()
);

CREATE OR REPLACE FUNCTION ops.refuse_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'Sealed records cannot be changed or removed';
END
$$;
DROP TRIGGER IF EXISTS seals_stay ON ops.seals;
CREATE TRIGGER seals_stay BEFORE UPDATE OR DELETE OR TRUNCATE ON ops.seals
  FOR EACH STATEMENT EXECUTE FUNCTION ops.refuse_change();

GRANT SELECT, INSERT ON ops.approvals, ops.seals TO palamedes_app;
GRANT SELECT ON ops.approvals, ops.seals TO palamedes_dbt, palamedes_eval;
