<div align="center">
  <img src="assets/elements/palamedes-logo.jpg" alt="Palamedes logo" width="320">
  <h1>Palamedes</h1>
  <p><strong>Look twice at fraud alert spikes.</strong><br>Detect, explain, and safely repair a streaming payments pipeline without hiding a live attack.</p>
  <p>
    <img alt="Python 3.15" src="https://img.shields.io/badge/Python-3.15-0E0C0C">
    <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-Console-1C22E6">
    <img alt="PostgreSQL 17" src="https://img.shields.io/badge/PostgreSQL-17-0E0C0C">
    <a href="LICENSE.md"><img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-C8151C"></a>
  </p>
  <p>
    <a href="#why-palamedes">Why Palamedes</a> |
    <a href="#screenshots">Screenshots</a> |
    <a href="#features">Features</a> |
    <a href="#run-it-on-your-computer">Run it</a> |
    <a href="#tests">Tests</a> |
    <a href="docs/PLAN.md">Plan</a>
  </p>
</div>

![Palamedes opening scene: "Your fraud alerts are blindfolded. They count the spike. They cannot see the cause."](assets/previews/01-blindfold.jpg)

> **Research disclaimer:** Palamedes is a research project built exclusively on public synthetic transaction data ([IBM AMLworld](https://arxiv.org/abs/2306.16424)). It is not a compliance product and must not be used for decisions about real customers.

## Why Palamedes

When fraud alerts jump five times overnight, teams get stuck because confirmed laundering labels arrive days or weeks later, models still score broken inputs, and evidence sits across separate tools:

- **One symptom, four causes:** An attack, a sales rush, a pipeline fault, and a bad release can all move the alert chart in the same direction.
- **Attacks are never hidden:** If a pipeline fault or bad release occurs during an attack, the verdict always reports both (`*_and_possible_attack`).
- **The Incident Replay Gate:** A proposed fix can only be merged after replaying the incident proves the false alerts are gone, no payments were lost, older incidents still pass, and **attack recall did not drop**.

## Screenshots

These come directly from the [Palamedes Design System](docs/DESIGN_SYSTEM.md) and console views.

| 11-Scene Interactive Storyboard | Incident Console |
|---|---|
| ![Act one: Attack scene in bone, ink and red](assets/previews/05-attack.jpg) | ![Incident detail page with verdict, Possible Attack panel, and shared-timeline evidence](assets/previews/console.jpg) |
| **Act Two: Replay Gate** | **Verdicts** |
| ![Act two: Play it again in blue and blackletter](assets/previews/09-play-it-again.jpg) | ![Five verdict cards with distinct objects and grounds](assets/previews/verdicts.jpg) |

<p align="center">
  <img src="assets/previews/phone.jpg" alt="Mobile layouts for the blindfold and attack scenes" width="55%">
</p>

## Features

| Area | What you get |
|---|---|
| **Streaming & Scoring** | Time-ordered Kafka replayer (`tx.raw`), schema validator + adapter (`tx.valid` / `tx.dlq`), causal graph-window XGBoost scorer (`tx.scored`), and idempotent PostgreSQL sink |
| **Version 2 Scale & Tracing** | Two-sided PyFlink windowed feature join with watermarks, OpenTelemetry trace propagation, dependency-graph root-cause ranking, and counterfactual release replay |
| **Label-Free Drift (SAMM)** | Jensen-Shannon divergence over quantile-tailed score histograms, 50-tree depth-5 shift explainer, and seasonal same-hour reference |
| **Warehouse & Logs** | dbt staging/intermediate/mart models, Airflow ELT DAG storing `run_results.json`, and Filebeat -> Logstash -> Elasticsearch -> Kibana pipeline (injector logs isolated) |
| **Console & Alerts** | FastAPI + Jinja2 console (`Incidents`, `Incident detail`, `Repair gate`, `System`), 11-scene animated story + wireframe lab, and queue-first Jira Service Management alerts |
| **Safe Self-Healing** | Template fix bot (`H1`–`H7`) with least-privilege GitHub App scope, Incident Replay Gate in GitHub Actions, 10% account-hash canary rollout, and Kind deploy + Chaos Mesh |

## Built with

| Part | Tools |
|---|---|
| Core & Services | Python 3.15, XGBoost, scikit-learn, NumPy, PyFlink |
| Messaging & Store | Apache Kafka (KRaft), PostgreSQL 17, dbt Core, Apache Airflow |
| Observability | Elasticsearch, Logstash, Kibana, Filebeat, OpenTelemetry |
| Web & Console | FastAPI, Jinja2, custom scroll-velocity & parallax engine |
| Delivery & Tests | Docker Compose, Kind, Kustomize, Chaos Mesh, GitHub Actions, pytest, Playwright |

```mermaid
flowchart LR
  R[Replayer + Injector] --> RAW([tx.raw])
  RAW --> V[Validator] --> VALID([tx.valid]) --> S[Scorer / Flink] --> SCORED([tx.scored])
  V --> DLQ([tx.dlq])
  VALID --> SINK[Sink] --> PG[(PostgreSQL + dbt)]
  SCORED --> D[SAMM Drift] --> E[Evidence Collector]
  DLQ --> E
  PG --> E
  E --> C[Cause Classifier] --> W[Console & JSM Alerts]
  C --> B[Fix Bot H1-H7] --> G{Replay Gate} -->|passes + human approval| K[Deploy to Kind]
```

## Run it on your computer

You need **Python 3.15.0** and optionally [Docker Desktop](https://www.docker.com/products/docker-desktop/) for the full Kafka/PostgreSQL/ELK stack.

```sh
make setup        # creates .venv, installs pinned packages & Playwright Chromium
make console      # opens the 11-scene Website, Wireframe Lab & Console at http://127.0.0.1:8080
```

To run the containerized infrastructure profiles (`core`, `elt`, `logs`, `stream`, `ops`, `replay`):

```sh
cp .env.example .env
make up P=core    # starts Kafka (KRaft), PostgreSQL, and Console on 127.0.0.1
make inject TYPE=M1 LEVEL=medium SEED=7
make gate INCIDENT=sample-m1-seed7
```

## The public website

**Live: [palamedes-gules.vercel.app](https://palamedes-gules.vercel.app)**

The website is published on Vercel as plain files. The console is not part of it, because it has no login.

```sh
make site-data    # record the simulator answers again, after a change to the rules
make site         # build the website into dist/
```

Vercel runs the same build on every push to `main`. [`vercel.json`](vercel.json) holds its settings and security headers.

## Settings

Local secrets live in `.env` (git-ignored). Commit only [`.env.example`](.env.example).

| Setting | Needed | What it is |
|---|---|---|
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | For Postgres | Local database credentials |
| `JSM_API_KEY` | For live alerts | Jira Service Management integration key (fake server used in tests) |
| `DEPLOY_TOKEN` | For CI promote | Dispatches approved releases to `palamedes-deploy` |
| `FIXBOT_APP_KEY` | For Version 3 PRs | GitHub App token restricted to branches and PRs |

## Tests

```sh
make check        # ruff lint, mypy --strict, unit tests (>=80% cov), contract tests, gate tests, secret scan
make test-e2e     # Playwright Chromium scenarios S1-S12 + responsive website checks
make eval-dev     # B1-B7 ablation study & shuffled-label leakage check
```

## Where things are

| Folder | What is in it |
|---|---|
| `palamedes/` | Pure domain library (no Kafka, DB, network, or clock I/O) |
| `services/` | `replayer`, `validator`, `scorer`, `sink`, `detector`, `classifier`, `notifier`, `fixbot` |
| `console/` | FastAPI app, Jinja2 templates, and 11-scene animated website + wireframe lab |
| `injector/` | Deterministic recipes `A1`–`A4`, `R1`–`R3`, `P1`–`P8`, `D1`–`D4`, `M1`–`M3` |
| `warehouse/` & `dags/` | PostgreSQL migrations, roles, dbt models/tests, and Airflow ELT DAG |
| `streaming/` & `elk/` | PyFlink two-sided job and Filebeat/Logstash/Elasticsearch/Kibana configs |
| `packs/` & `evaluation/` | Incident replay packs, Replay Gate (`evaluation/gate.py`), training, and B1–B7 runner |
| `palamedes-deploy/` | Kustomize manifests, Chaos Mesh experiments, and self-hosted Kind deploy workflow |
| `tests/` & `e2e/` | Unit, contract, DB permission, gate, integration, load, and Playwright browser tests |
| `docs/` & `assets/` | PRD, architecture, database schema, security rules, artwork, and fonts |

## Licence

[MIT](LICENSE.md)
