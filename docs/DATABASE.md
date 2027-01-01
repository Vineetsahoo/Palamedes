# Database

PostgreSQL holds the payments, scores, incidents and repairs. This file is the source of truth for the schema. Change it in the same pull request as any migration.

The SQL below was run on PostgreSQL (the PGlite build) before it was added. The tables were created, the queries returned the expected rows, and the forbidden actions in [Who may do what](#who-may-do-what) were refused.

## The five rules

1. **Payments are never edited.** `raw.transactions` is insert-only.
2. **Scores are never overwritten.** A repair adds a row with a higher `revision`, so you can always see what the system believed at the time.
3. **Truth stays separate.** What the injector did lives in `truth`, and services cannot read it. If they could, the evaluation would mean nothing.
4. **Missing is not zero.** If a source is down, store `null` with a reason. Never store `0`.
5. **Two clocks, two columns.** `event_time` is when the payment happened in the replay. `loaded_at` and `scored_at` are real time.

## Map

```mermaid
erDiagram
    TRANSACTIONS ||--o{ SCORES : "is scored as"
    INCIDENTS ||--o{ EVIDENCE : "is explained by"
    INCIDENTS ||--o{ REPAIRS : "is fixed by"
    INCIDENTS ||--o{ ALERT_QUEUE : "is announced by"
    TRANSACTIONS {
        uuid event_id PK
        timestamptz event_time
        text from_account
        text to_account
        numeric amount_paid
    }
    SCORES {
        uuid event_id PK
        int revision PK
        real score
        bool is_alert
        text model_version
    }
    INCIDENTS {
        uuid incident_id PK
        text verdict
        text stage
        jsonb reasons
    }
    EVIDENCE {
        timestamptz window_start PK
        uuid incident_id FK
        jsonb metrics
    }
    REPAIRS {
        uuid repair_id PK
        uuid incident_id FK
        text template
        bool gate_passed
    }
    ALERT_QUEUE {
        uuid incident_id PK
        text action PK
        timestamptz sent_at
    }
    RELEASES {
        uuid release_id PK
        text part
        text old_version
        text new_version
    }
    INJECTIONS {
        uuid injection_id PK
        text cause
        bigint seed
    }
```

- `RELEASES` joins to incidents by time, because a release does not know which incident it may cause.
- `INJECTIONS` also joins by time, and only during evaluation.
- `SCORES` has no foreign key to `TRANSACTIONS`. They come from different topics and can arrive in either order.

## Schemas

| Schema | Holds | Written by |
|---|---|---|
| `raw` | Payments exactly as they arrived | Sink |
| `ops` | Scores, evidence, incidents, releases, repairs, alerts | Services |
| `truth` | What the injector really did | Injector only |
| `mart` | Tables built by dbt | dbt only |

## Tables

```sql
CREATE SCHEMA raw;    -- payments exactly as they arrived
CREATE SCHEMA ops;    -- what Palamedes computed and decided
CREATE SCHEMA truth;  -- what the injector really did

CREATE TABLE raw.transactions (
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
CREATE INDEX transactions_time_idx ON raw.transactions (event_time);
CREATE INDEX transactions_from_idx ON raw.transactions (from_account, event_time);
CREATE INDEX transactions_to_idx   ON raw.transactions (to_account, event_time);

CREATE TABLE ops.scores (
  event_id      uuid NOT NULL,
  revision      int  NOT NULL DEFAULT 1 CHECK (revision >= 1),
  event_time    timestamptz NOT NULL,
  score         real NOT NULL CHECK (score BETWEEN 0 AND 1),
  is_alert      boolean NOT NULL,
  model_version text NOT NULL,
  scored_at     timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (event_id, revision)
);
CREATE INDEX scores_time_idx  ON ops.scores (event_time);
CREATE INDEX scores_alert_idx ON ops.scores (event_time) WHERE is_alert;

CREATE TABLE ops.incidents (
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
  feedback      text CHECK (feedback IN ('right', 'wrong')),
  CHECK (closed_at IS NULL OR closed_at >= opened_at)
);
CREATE INDEX incidents_open_idx ON ops.incidents (opened_at) WHERE closed_at IS NULL;

CREATE TABLE ops.evidence (
  window_start  timestamptz PRIMARY KEY,
  window_end    timestamptz NOT NULL,
  incident_id   uuid REFERENCES ops.incidents,
  metrics       jsonb NOT NULL,
  CHECK (window_end > window_start)
);
CREATE INDEX evidence_incident_idx ON ops.evidence (incident_id);

CREATE TABLE ops.releases (
  release_id    uuid PRIMARY KEY,
  released_at   timestamptz NOT NULL,
  part          text NOT NULL CHECK (part IN ('model', 'dbt', 'config', 'service')),
  old_version   text NOT NULL,
  new_version   text NOT NULL,
  commit_sha    text NOT NULL,
  outcome       text NOT NULL CHECK (outcome IN ('live', 'rolled_back'))
);
CREATE INDEX releases_time_idx ON ops.releases (released_at);

CREATE TABLE ops.repairs (
  repair_id     uuid PRIMARY KEY,
  incident_id   uuid NOT NULL REFERENCES ops.incidents,
  template      text NOT NULL CHECK (template ~ '^H[1-7]$'),
  pull_request  text,
  gate_passed   boolean,
  gate_report   jsonb,
  approved_at   timestamptz
);
CREATE INDEX repairs_incident_idx ON ops.repairs (incident_id);

CREATE TABLE ops.alert_queue (
  incident_id   uuid NOT NULL REFERENCES ops.incidents,
  action        text NOT NULL CHECK (action IN ('create', 'close')),
  payload       jsonb NOT NULL,
  attempts      int  NOT NULL DEFAULT 0,
  sent_at       timestamptz,
  accepted_by   text,
  PRIMARY KEY (incident_id, action)
);
CREATE INDEX alert_queue_unsent_idx ON ops.alert_queue (incident_id) WHERE sent_at IS NULL;

CREATE TABLE truth.injections (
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
```

### Added for the live repair (migration 0003)

| Table or columns | What for | Who writes |
|---|---|---|
| `ops.scores`: `release_id`, `older_version`, `older_score`, `older_is_alert` | The silent answer of the older model beside the live one | Sink |
| `ops.repairs`: `fix`, `fix_fingerprint`, `applied_at`, `finished_at`, `outcome`, `corrected` | The exact rollback and how it ended | Fix bot and repair service |
| `ops.approvals` | One row for each signature | `scripts/approve_fix.py` |
| `ops.seals` | The chain of sealed records. A trigger refuses changes and deletions. The signatures show them even if someone removes the trigger. | Repair service |

### Notes on columns

| Column | Why it is like this |
|---|---|
| `amount_paid`, `amount_recv` | `numeric`, never `float`, because floating-point numbers lose cents. They may be null. |
| `pay_currency`, `recv_currency` | Nullable, because an empty currency is evidence of a fault. The validator counts it. |
| `scores.revision` | Starts at 1. Each repair adds 1. |
| `incidents.trigger` | What opened the incident: `drift`, `alert_count`, `invalid_rate`, `duplicate_rate` or `missing_signal` |
| `incidents.reasons` | List of evidence field names that decided the verdict |
| `evidence.metrics` | The evidence record described below |
| `repairs.template` | `H1` to `H7`, from [the repair list](PLAN.md#78-step-h-propose-a-fix-version-3) |
| `alert_queue` | Written in the same transaction as the incident, then sent |

An event with a missing account never reaches `raw.transactions`. It goes to the `tx.dlq` topic instead, which is why the account columns can be `NOT NULL`.

## Evidence record

`ops.evidence.metrics` always contains every field. Ratios compare the window with the same hour on earlier days, so 1.0 means normal.

```json
{
  "schema_version": 1,
  "score_jsd": 0.21,
  "alert_rate_ratio": 5.2,
  "volume_ratio": 1.0,
  "mix_jsd": 0.18,
  "top_account_share": 0.44,
  "invalid_rate": 0.31,
  "duplicate_rate": 0.0,
  "lag_ratio": 1.1,
  "error_ratio": null,
  "dbt_failed": 2,
  "release_recent": 0,
  "missing_signal": null,
  "alerts_removed": null,
  "unavailable": {
    "error_ratio": "elasticsearch_down",
    "missing_signal": "not_built",
    "alerts_removed": "not_built"
  }
}
```

| Field | Unit | Meaning |
|---|---|---|
| `score_jsd` | 0 to 0.693 | How different the score histogram is from the reference window |
| `alert_rate_ratio` | times normal | Share of payments that became alerts |
| `volume_ratio` | times normal | Number of payments |
| `mix_jsd` | 0 to 0.693 | Change in the mix of payment formats and currencies |
| `top_account_share` | 0 to 1 | Share of alerts that touch the ten most-alerted accounts |
| `invalid_rate` | 0 to 1 | Share of events that failed the schema or had an empty required value |
| `duplicate_rate` | 0 to 1 | Share of events seen before |
| `lag_ratio` | times normal | Kafka consumer lag |
| `error_ratio` | times normal | Error log lines |
| `dbt_failed` | count | Failed dbt tests in the last run |
| `release_recent` | 0 or 1 | A release happened in the two hours before |
| `missing_signal` | count | Expected signals that did not arrive (version 2) |
| `alerts_removed` | 0 to 1 | Share of extra alerts that vanish on the older version (version 2) |

A field that is `null` must have an entry in `unavailable`. Code that reads evidence must handle `null` on purpose, and a test must cover it.

## Useful queries

```sql
-- Newest score for each payment
SELECT DISTINCT ON (event_id) event_id, score, is_alert, model_version
FROM ops.scores
ORDER BY event_id, revision DESC;

-- Alert rate per hour, using only the newest revision
WITH newest AS (
  SELECT DISTINCT ON (event_id) event_id, event_time, is_alert
  FROM ops.scores ORDER BY event_id, revision DESC
)
SELECT date_trunc('hour', event_time) AS hour,
       count(*) AS payments,
       avg(is_alert::int) AS alert_rate
FROM newest GROUP BY 1 ORDER BY 1;

-- Releases in the two hours before an incident opened
SELECT i.incident_id, r.part, r.old_version, r.new_version, i.opened_at - r.released_at AS age
FROM ops.incidents i
JOIN ops.releases r ON r.released_at BETWEEN i.opened_at - interval '2 hours' AND i.opened_at
ORDER BY i.opened_at, age;
```

## Why each index exists

| Index | Serves |
|---|---|
| `transactions_time_idx` | Replaying or counting one time window |
| `transactions_from_idx`, `transactions_to_idx` | Account history for graph features |
| `scores_time_idx` | Alert rate per hour |
| `scores_alert_idx` | Listing alerts. It is partial because alerts are rare. |
| `incidents_open_idx` | The console's list of open incidents |
| `evidence_incident_idx`, `repairs_incident_idx` | The incident detail page |
| `releases_time_idx` | Finding releases shortly before an incident |
| `alert_queue_unsent_idx` | The notifier's "what is left to send" query |

Do not add an index without a query that needs it. Show `EXPLAIN ANALYZE` before and after in the pull request.

## Who may do what

Each service signs in as its own user, and that user is a member of one of these roles.

```sql
CREATE ROLE palamedes_app;       -- services
CREATE ROLE palamedes_dbt;       -- dbt and Airflow
CREATE ROLE palamedes_injector;  -- incident injector
CREATE ROLE palamedes_eval;      -- evaluation and replay gate

GRANT USAGE ON SCHEMA raw, ops TO palamedes_app;
GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA raw TO palamedes_app;
GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA ops TO palamedes_app;
GRANT UPDATE ON ops.incidents, ops.evidence, ops.repairs, ops.alert_queue TO palamedes_app;

GRANT USAGE ON SCHEMA raw, ops TO palamedes_dbt;
GRANT SELECT ON ALL TABLES IN SCHEMA raw, ops TO palamedes_dbt;

GRANT USAGE ON SCHEMA truth TO palamedes_injector;
GRANT INSERT ON truth.injections TO palamedes_injector;

GRANT USAGE ON SCHEMA raw, ops, truth TO palamedes_eval;
GRANT SELECT ON ALL TABLES IN SCHEMA raw, ops, truth TO palamedes_eval;

CREATE SCHEMA mart AUTHORIZATION palamedes_dbt;  -- dbt builds its tables here
GRANT USAGE ON SCHEMA mart TO palamedes_app, palamedes_eval;
```

These actions must fail, and `make test-db` must prove it:

- `palamedes_app` reads `truth.injections`
- `palamedes_app` updates `ops.scores` or deletes from `raw.transactions`
- `palamedes_dbt` reads `truth`
- `palamedes_injector` reads back what it wrote

`GRANT ... ON ALL TABLES` covers only the tables that exist at that moment. A migration that adds a table must also grant access to it. The same is true for tables that dbt creates in `mart`: set dbt's `grants` config so the console can read them.

## dbt layers

| Layer | Example | Rule |
|---|---|---|
| Staging | `stg_transactions` | One per raw table. Rename and cast only. |
| Intermediate | `int_account_hour` | Hourly counts and amounts per account |
| Mart | `mart_hourly_health`, `mart_incident_timeline` | Read by the console and the evidence collector |

Every model needs a description, and its key needs `unique` and `not_null` tests. Keep the `run_results.json` file from each run, because it is evidence.

## Changing the schema

1. Add a numbered file in `warehouse/migrations/`, such as `0007_add_alert_priority.sql`. Never edit an old one.
2. Update this file and the tests.
3. If a running service still uses the old shape, change it in two releases: add first, remove later.
4. Run `make db-migrate` on an empty database and on one with data.

## Keeping it small

| Data | Keep for | Reason |
|---|---|---|
| `raw.transactions`, `ops.scores` | The current replay | Both can be rebuilt from the original file |
| `ops.incidents`, `evidence`, `repairs`, `releases` | Always | Needed for the report |
| `truth.injections` | Always | Needed to repeat the evaluation |

HI-Small has about 5 million rows. For HI-Medium, with 32 million, partition `raw.transactions` and `ops.scores` by day before loading. A partitioned table needs the partition column in its primary key, so plan that migration first.
