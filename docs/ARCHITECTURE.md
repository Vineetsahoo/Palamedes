# Architecture

How the parts of Palamedes fit together and why. The schema is in [Database](DATABASE.md), the rules for tokens and networks are in [Security](SECURITY.md).

Contents: [overview](#1-overview), [rules](#2-five-architecture-rules), [tools](#3-tools), [components](#4-components), [topics](#5-kafka-topics), [events](#6-event-format), [clocks](#7-the-two-clocks), [verdicts](#8-from-evidence-to-verdict), [incident flow](#9-one-incident-from-start-to-finish), [alerts](#10-alerts), [console](#11-console), [delivery](#12-build-and-release), [replay gate](#13-the-replay-gate), [failures](#14-when-parts-fail), [folders](#15-folders), [decisions](#16-decision-log)

## 1. Overview

```mermaid
flowchart LR
    subgraph Stream
        R[Replayer] --> RAW([tx.raw])
        I[Incident injector] --> RAW
        RAW --> V[Validator]
        V --> VALID([tx.valid])
        V --> DLQ([tx.dlq])
        VALID --> S[Scorer]
        S --> SCORED([tx.scored])
    end
    subgraph Store
        SCORED --> SINK[Sink]
        VALID --> SINK
        SINK --> PG[(PostgreSQL)]
        PG <--> DBT[dbt and Airflow]
        LOGS[Service logs] --> ELK[(Elasticsearch)]
    end
    subgraph Diagnose
        SCORED --> D[Drift detector]
        D --> E[Evidence collector]
        DLQ --> E
        PG --> E
        ELK --> E
        E --> C[Cause classifier]
    end
    subgraph People
        C --> N[Notifier] --> J[Jira Service Management]
        C --> W[Console]
    end
    subgraph Repair
        C --> B[Fix bot] --> PR[Pull request]
        PR --> G{Replay gate}
        G -->|passes| H[Human approval]
        H --> K[Release to Kind]
    end
    K -.->|release record| E
```

The system is a loop. Payments, data tests, logs and releases become evidence. Evidence becomes a verdict. A technical verdict becomes a proposed fix, and the gate decides whether that fix may go back into the platform. The Repair block arrives in version 3.

## 2. Five architecture rules

1. **Logic lives in the `palamedes/` library.** That library never imports Kafka, a database driver, an HTTP client or a clock. Services pass data in and write results out. The live system, the offline evaluation and the replay gate then run the same code.
2. **Services talk through Kafka or PostgreSQL only.** No service calls another service directly. The console reads the database.
3. **Every write can be repeated safely.** Each consumer may see an event twice after a restart, so writes use a natural key and ignore repeats.
4. **The label never enters the live path.** `Is Laundering` stays in a separate file used for training and scoring results.
5. **Detection does not depend on people tools.** If Jira, Kibana or the console is down, incidents still open.

## 3. Tools

| Tool | From | Job | Why this one |
|---|---|---|---|
| Python 3 | V1 | Core library and services | One language for model, detector and tools |
| Kafka (KRaft mode) | V1 | Moves events between services | Replay and consumer lag are both needed |
| PostgreSQL | V1 | Warehouse and incident store | Light and enough for this data size |
| dbt Core and Airflow | V1 | Build, test and schedule tables | Test results are direct pipeline evidence |
| Elasticsearch, Logstash, Kibana, Filebeat | V1 | Collect, store and show logs | Central to the cause analysis |
| XGBoost | V1 | Fraud scoring | Best published result on HI-Small in the paper |
| GitHub Actions | V1 | Test, build, approve and release | Free for public repositories, with built-in approval |
| Kind and Kustomize | V1 | Local Kubernetes and its settings | Same commands as a real cluster |
| FastAPI with HTML templates | V1 | Palamedes Console | Small, Python only, easy to test |
| Jira Service Management (free plan) | V1 | On-call alerts and escalation | The official successor to Opsgenie |
| Playwright with pytest | V1 | Browser and full-flow tests | Waits by itself and records a trace of failures |
| Flink | V2 | Features and scoring at scale | State, event time and recovery are built in |
| OpenTelemetry | V2 | Traces across services | Shows the path of one payment |
| Chaos Mesh | V3 | Breaks things on purpose | Works inside Kubernetes |

Pin an exact version of every image, package and action. Do not use the `latest` tag, because a silent upgrade can change your results.

## 4. Components

Every component has one job, a health signal and a known way to fail.

### Data and scoring

| Component | Job | Health signal | If it fails | Checked by |
|---|---|---|---|---|
| Replayer | Sends stored payments in time order | Events per second | Stream stops; restart from the last offset | Integration |
| Validator | Checks the schema and counts bad or repeated events | Invalid and duplicate rate | Events wait in Kafka | Contract |
| Scorer | Computes features and fraud scores | Delay and lag | Lag grows; no scores are lost | Unit, load |
| Sink | Writes payments and scores to Postgres | Rows per minute | Retries; duplicates are ignored | Failure |
| Postgres | Stores payments, scores, incidents and repairs | Connections and disk | Sink waits; Kafka keeps the events | Failure |
| dbt and Airflow | Build and test tables | Last successful run | Verdict stays preliminary | Data |

### Detection and people

| Component | Job | Health signal | If it fails | Checked by |
|---|---|---|---|---|
| Drift detector | Compares new scores with recent ones | Signal value every minute | Other triggers still open incidents | Unit |
| Log path (Filebeat to Kibana) | Collects and shows logs | Log lines per service | Log evidence is marked missing, not zero | Integration |
| Evidence collector | Joins all signals for one window | Records per hour | Incident stays open as undetermined | Integration |
| Cause classifier | Names the cause with reasons | Verdicts per incident | Rules take over from the model | Unit |
| Notifier | Creates, updates and closes alerts | Queue length | Alerts wait in a queue and are retried | Alert tests |
| Palamedes Console | Shows incidents, evidence and links | Page response time | Alerts still carry the main facts | Playwright |
| Watchdog | Checks that Palamedes itself is alive | Its own log | Weekly manual check | Failure |

### Explain, repair and release

| Component | Job | Health signal | If it fails | Checked by |
|---|---|---|---|---|
| GitHub Actions (public) | Tests, builds and asks for approval | Workflow results | Nothing is released | Workflow |
| Deploy runner (private) | Applies releases to Kind and rolls back | Last deployment | Old version keeps running | Workflow |
| Flink job | Features and scores at scale | Checkpoint age | Restarts from the last checkpoint | Failure |
| Dependency graph | Ranks the likely failing step | Age of the graph | Verdict is shown without a step | Unit |
| Counterfactual replay | Tests a suspect release | Run time | Release stays a suspect | Unit |
| Fix bot | Opens a pull request from a template | Open pull requests | Human writes the fix | Repair tests |
| Repair service | Compares both versions on live payments, passes on a fix that two people signed, checks the result, corrects scores and seals every step | Its log and the sealed records | Nothing is rolled back. The older model keeps judging silently. | Unit, integration, live test |
| Replay gate | Accepts or blocks a fix | Gate minutes | Fix cannot be merged | Bad-fix tests |

## 5. Kafka topics

| Topic | Written by | Content |
|---|---|---|
| `tx.raw` | Replayer | Every event, including injected ones. Never the label. |
| `tx.valid` | Validator | Events that passed the schema check |
| `tx.dlq` | Validator | Rejected events with the reason (dead-letter queue) |
| `tx.scored` | Scorer | Event ID, score, alert flag, model version |
| `ops.logs` | Filebeat | JSON logs from all services |
| `ops.releases` | Deploy workflow and scorer | What was released or taken back, when, and which version it replaced |
| `ops.control` | Repair service | Signed orders to go back. The scorer trusts only the signatures. |
| `ops.incidents` | Classifier | Incident opened, updated and closed |

| Setting | Value | Why |
|---|---|---|
| Partitions of `tx.valid` in version 1 | 1 | Graph features need events in order for both the sender and the receiver |
| Message key | `event_id` for `tx.*`, `incident_id` for `ops.incidents` | Makes repeats easy to spot |
| Consumer commit | After the database commit, never before | A crash causes a repeat, not a loss |
| Retention | 7 days of wall-clock time | Longer than any single replay |

Version 2 removes the one-partition limit in Flink. Each payment is sent once under its sender and once under its receiver. Features are computed for both, and the two halves are joined by event ID.

## 6. Event format

```json
{
  "event_id": "6f1c2a34-0b51-4c0e-9a55-2f6f0c1d7e10",
  "schema_version": 1,
  "event_time": "2022-09-06T10:14:00Z",
  "from_bank": "070",
  "from_account": "100428660",
  "to_bank": "1124",
  "to_account": "800825340",
  "amount_paid": "389769.39",
  "pay_currency": "US Dollar",
  "amount_received": "389769.39",
  "receiving_currency": "US Dollar",
  "pay_format": "Cheque"
}
```

- Money is text because floating-point numbers lose cents. Convert it to `Decimal` in Python and `numeric` in SQL.
- Times are UTC in ISO 8601 format and end in `Z`.
- `schema_version` goes up when a field is added, removed or changes meaning. The validator accepts only the versions it knows.
- A rejected event goes to `tx.dlq` unchanged, wrapped with `reason`, `field` and `rejected_at`.

## 7. The two clocks

The replay runs 60 times faster than real time. This detail causes more confusion than any other.

| Action | Simulated time | Your clock |
|---|---|---|
| One day of payments | 24 hours | 24 minutes |
| Target window | 1 hour | 1 minute |
| Reference window | 6 hours | 6 minutes |
| dbt run | Every 5 hours | Every 5 minutes |

A dbt run needs real seconds to start, so it cannot follow every simulated minute. That is why verdicts have two stages. Fast evidence gives a **preliminary** verdict, and dbt results later make it **final**.

Always name the clock in code: `event_time` is simulated, `wall_time`, `loaded_at` and `scored_at` are real. A bare variable called `time` or `now` is not allowed.

## 8. From evidence to verdict

An incident opens when any of these is true:

- the drift alarm fires;
- the alert count is more than twice its usual level for that hour;
- the invalid or duplicate rate goes above 1%;
- an expected signal is missing (version 2).

Triggers inside one target window join the same incident. It closes after two calm windows. If an attack is possible, an analyst must close it.

```mermaid
flowchart TD
    A[Incident opens] --> B{Release confirmed by replay<br/>or fault evidence?}
    B -->|yes| C{Are the alerts focused<br/>on a few accounts?}
    C -->|yes| D[Technical cause<br/>and possible attack]
    C -->|no, and a release<br/>was confirmed| L{Second look: are the alerts<br/>that remain focused<br/>beyond chance?}
    L -->|yes| D
    L -->|no or unknown| E
    C -->|no| E[Pipeline fault<br/>or bad release]
    B -->|no| F{Has the alert rate risen<br/>and are few accounts involved?}
    F -->|yes| G[Attack]
    F -->|no| H{Is volume high<br/>with a normal alert rate?}
    H -->|yes| I[Sales rush]
    H -->|no| J[Undetermined]
```

**The most important safety rule.** A technical cause must never cancel attack evidence. A smart attacker could cause errors on purpose to hide behind them.

**The second look (version 4).** A bad release adds false alerts, and those can push an attack below the 30% limit. So the alerts that the older version also raises are checked again. It asks how many of them are linked through shared accounts, and compares that with alerts that followed each other on calm days. The linked share must be higher than in 99% of those draws. Fewer than five alerts, or more alerts than the history holds, is unknown. The code is in `palamedes/concentration.py`.

The live classifier does not run the replay with the older version yet, so this step works offline and in the console's simulator.

The evidence fields are listed in [Database](DATABASE.md#evidence-record). The code for each step is in [the plan](PLAN.md#7-how-the-core-logic-works).

## 9. One incident from start to finish

| Step | What happens | Component | What the test confirms |
|---|---|---|---|
| 1 | Payments arrive with `currency_paid` in place of `pay_currency` | Injector, Kafka | A truth row exists |
| 2 | The invalid rate and alert rate rise | Validator, scorer | Both values pass their limits |
| 3 | One incident opens | Drift detector, collector | Exactly one incident |
| 4 | The verdict is "pipeline fault and possible attack" | Classifier | The text appears in the console |
| 5 | A P1 alert reaches the fraud team with a link | Notifier | One alert, correct team and priority |
| 6 | You open the link and see the evidence | Console | Evidence rows and Kibana link work |
| 7 | You accept the alert | Jira Service Management | The console shows who accepted it |
| 8 | A mapping fix is proposed (version 3) | Fix bot | The console links to the pull request |
| 9 | The incident is replayed with the fix | Replay gate | All four checks pass |
| 10 | You merge and approve the release | GitHub Actions | No release happens before approval |
| 11 | The new version starts and passes a smoke test | Deploy runner | The version number in the console changes |
| 12 | Affected payments are scored again | Scorer | Second revisions exist |
| 13 | The incident and the alert close | Classifier, notifier | Both show as closed, and the attack is still listed |

Steps 1 to 7 and 13 work in version 1. Steps 8 to 12 are added in version 3. Until then you make the repair by hand.

## 10. Alerts

| Verdict | Team | Priority | If nobody accepts | Closes when |
|---|---|---|---|---|
| Attack, or any verdict with a possible attack | Fraud | P1 | Second contact after 5 minutes | An analyst closes it |
| Pipeline fault | Data | P2 | Second contact after 15 minutes | Two calm windows |
| Bad release | Data | P2 | Second contact after 15 minutes | Two calm windows |
| Undetermined | Fraud | P3 | No escalation | Two calm windows |
| Sales rush | Fraud | P4 | No escalation | Two calm windows |

- **One incident, one alert.** The alert's `alias` is the incident ID, so sending again updates the open alert.
- **Queue first.** The alert is written to `ops.alert_queue` in the same transaction as the incident. A network failure delays it and does not lose it.
- **Ask for the status.** The laptop cannot be reached from the internet, so the notifier reads the alert status every 30 seconds.
- **The link works only on your laptop.** The console listens on `127.0.0.1`, so the alert text must make sense without opening the link.
- **Watch the watcher.** A separate script sends an alert if Palamedes has been silent for 10 minutes.

## 11. Console

| Page | Shows | Actions |
|---|---|---|
| Incidents | Status, verdict, priority, start time, who accepted it | Filter and open |
| Incident detail | Timeline, evidence with reasons, failing step, alert status | Open logs, open pull request, mark verdict right or wrong |
| Repair (version 3) | Before and after results of the four gate checks | Open GitHub to approve |
| System | Running versions and the health signal of each component | None |

A release is approved only in GitHub. A live rollback needs two signatures, made with `scripts/approve_fix.py` on each person's own computer. The console shows both and has no approve button, because it has no login. The look of the console is defined in [Design system](DESIGN_SYSTEM.md#8-console).

## 12. Build and release

```mermaid
sequenceDiagram
    actor You
    participant Pub as palamedes (public)
    participant Dep as palamedes-deploy (private)
    participant Kind as Kind on your laptop
    You->>Pub: Merge a pull request
    Pub->>Pub: Test, build images, record digests
    Pub->>You: Ask for approval (production)
    You->>Pub: Approve
    Pub->>Dep: Send the image digest
    Dep->>Kind: Apply settings and wait for health checks
    Kind-->>Dep: Smoke test result
    alt Smoke test fails
        Dep->>Kind: Roll back
    end
    Dep->>Kind: Write the release record
```

There are two repositories because a self-hosted runner on a public repository would let a stranger's pull request run code on your laptop. The public one holds the code. The private one holds Kubernetes settings and owns the laptop runner.

| Rule | Effect on the plan |
|---|---|
| Standard runners are free for public repositories: 4 CPUs, 16 GB of memory, 14 GB of disk | The gate can run Kafka and Postgres, but not the full ELK stack |
| On Free, Pro and Team plans, required reviewers work only on public repositories | The approval step stays in the public repository |
| GitHub warns against self-hosted runners on public repositories | The laptop runner serves only the private repository |
| A pull request opened with the default workflow token waits for approval before its checks run | The fix bot uses its own GitHub App token |

**This repository is private today.** The design above needs it to be public before task 7.1. The reasons and the alternative are in [Security](SECURITY.md#public-or-private).

## 13. The replay gate

```mermaid
flowchart LR
    P[Replay pack] --> A[Replay without the fix]
    P --> B[Replay with the fix]
    A --> C{Four checks}
    B --> C
    O[All older packs] --> C
    C -->|all pass| M[Merge is allowed]
    C -->|any fail| X[Merge is blocked]
```

A replay pack is a small folder that recreates an incident: the time window, the injector recipe and seed, the model and settings versions, and the expected verdict. It stores the recipe instead of the payments.

| Check | Passes when |
|---|---|
| `problem_is_gone` | False alerts are at most 1.2 times the normal level |
| `attack_still_found` | Attack recall is not lower than before the fix |
| `no_data_lost` | Events out equal events in |
| `old_incidents_pass` | Every saved incident still gets its expected verdict |

If the original incident had no attack, the gate adds a standard one. Every fix is therefore tested against at least one attack.

## 14. When parts fail

| What stops | What still works | What the user sees |
|---|---|---|
| Scorer | Events wait in Kafka | Lag rises, and an incident opens |
| PostgreSQL | Scoring continues, the sink waits | The console shows a clear error, then catches up |
| Elasticsearch | Verdicts from all other evidence | Log evidence shows "Missing" |
| dbt or Airflow | Preliminary verdicts | The stage stays "preliminary" |
| Jira Service Management | Detection and console | The alert arrives late |
| Console | Detection and alerts | The alert text carries the main facts |
| GitHub | Detection | No release and no fix until it returns |

## 15. Folders

```text
palamedes/                      (public repository)
  .github/workflows/            ci.yml  build.yml  e2e.yml  replay-gate.yml  promote.yml
  docker-compose.yml     .env.example     Makefile     README.md
  data/                  # downloaded files, ignored by Git
  palamedes/             # core library, no Kafka or database code
    features.py  model.py  samm.py  explain.py  evidence.py  decide.py
    graph.py  counterfactual.py  repair.py  concentration.py  rollback.py
    seal.py  envelope.py
  services/
    replayer/  validator/  scorer/  sink/  detector/  classifier/  notifier/  fixbot/
    repairer/
  live/                  # the live test, as threads or real containers
  console/               # web pages for incidents
  streaming/             # Flink job (version 2)
  injector/              # incident recipes
  packs/                 # replay packs, one folder per incident
  docs/                  # these documents
  assets/                # artwork, scenes, fonts, design canvas and the scripts that draw them
  adapters/  config/     # field mappings and settings the fix bot may edit
  warehouse/  dags/      # dbt project and Airflow
  elk/                   # Logstash pipeline, index templates, dashboards
  evaluation/            # offline runs, gate, metrics, plots
  tests/                 # unit, contract, database, integration, gate and load tests
  e2e/                   # Playwright tests and the fake alert server

palamedes-deploy/               (private repository)
  base/  overlays/local/        # Kubernetes settings
  .github/workflows/deploy.yml  # runs on your laptop
```

## 16. Decision log

Add a row when you make a choice that would be expensive to reverse. Do not delete old rows. Mark them "replaced by".

| # | Date | Decision | Reason | Reopen when |
|---|---|---|---|---|
| A1 | Dec 2026 | GitHub Actions deploys, not Argo CD | One tool fewer to run, with built-in approval | The cluster stops being a laptop |
| A2 | Dec 2026 | Two repositories | Keeps the laptop runner away from public code | Deployment moves to a cloud cluster |
| A3 | Dec 2026 | Jira Service Management, not Opsgenie | Opsgenie is closed to new users and shutting down | The free plan changes |
| A4 | Dec 2026 | Playwright, not Selenium | Waits by itself and records a trace of failures | A browser is needed that Playwright lacks |
| A5 | Dec 2026 | Python scorer first, Flink in version 2 | Version 1 can finish without learning Flink | Speed goal N1 is missed |
| A6 | Dec 2026 | XGBoost with graph features | Best published result on HI-Small in the paper we repeat | It is more than 5 points below the paper |
| A7 | Dec 2026 | Databases stay in Docker Compose, services go to Kind | Saves memory and avoids stateful Kubernetes work | More than one machine is used |
| A9 | Dec 2026 | Evidence is signed with ML-DSA-65 and Ed25519 together | A break in one method is not enough to forge a record | Replaced by A14 |
| A10 | Dec 2026 | The second look compares with chance, not with a fixed limit | Few alerts always look focused, so a fixed 30% would warn too often | The test on HI-Small shows a simpler rule is as good |
| A11 | Dec 2026 | The second look counts linked alerts, not the top ten accounts | It works with few alerts, and it sees chains as well as hubs. Found on the practice days of HI-Small. | The test days show no gain |
| A12 | Jan 2027 | After a release, the older model keeps judging silently | The comparison and the way back are ready at once. It costs a second score for each payment. | Scoring gets too slow |
| A13 | Jan 2027 | A live rollback needs two signatures, and the scorer checks them | Anyone who can write to Kafka could send an order | A bank has its own approval system |
| A14 | Jan 2027 | Three signatures (replaces A9) | Ed25519 and ML-DSA could both fall to quantum attacks. SLH-DSA rests on hash functions only. | One of them is no longer trusted |
| A8 | Dec 2026 | Repairs come from fixed templates | Small, reviewable and testable | Never for free-form AI changes |

## 17. Known gaps

Found by reading every file on 31 December 2026, and updated on 1 January 2027. None of them changes a published result.

| Gap | What happens today |
|---|---|
| Only one scorer has been tested with a live rollback | Several copies would each go back by themselves, not at the same moment |
| A release needs a new `release_id` in `config/scoring.yml` | If someone forgets it, an old approval could count again for the same two versions |
| The scorer does not check the signature of its model file | `seal.py` can do it. No service calls it yet. |
| The console checks at most 100 sealed records | `scripts/verify_seals.py` checks them all |
| The deploy workflow receives no version numbers | It records 1.0.0 to 1.0.1 every time |
| The Airflow container has no dbt and no database address | The job needs both added before it can run there. `make dbt` works from the host. |
| The Flink job is an outline | Only the Python simulation runs. See [the comparison](flink-comparison.md). |
| Rescoring an incident always writes revision 2 | A second rescore stores nothing, but still prints a count |
| The Kibana dashboards name panels that are not in the file | They need to be built in Kibana and exported again |
