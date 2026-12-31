# Contributing to Palamedes

Thank you for contributing to **Palamedes**. This guide summarizes the local setup, engineering invariants, testing workflow, and review rules defined across the project documentation.

> **Research notice:** Palamedes uses synthetic payments only: our own simulator, and IBM's public data for the case study ([data note](docs/DATA_AND_MODEL.md)). Never add real customer or bank payment records.

## 1. Quick Start

```sh
make setup          # creates .venv (Python 3.15), installs dependencies & Chromium
cp .env.example .env
make console        # starts Website + Incident Console at http://127.0.0.1:8080
```

Enable pre-commit hooks once in `.venv`:

```sh
pre-commit install
```

## 2. Architecture & Safety Invariants

Every change must preserve these core rules (verified automatically in `make check`):

1. **Pure domain core (`palamedes/`):** Zero Kafka, database, HTTP, `os.environ`, or wall-clock (`datetime.now()`) imports inside `palamedes/`. Frozen `dataclass` types live here; live services (`services/`), PyFlink (`streaming/`), offline evaluation (`evaluation/`), and the Replay Gate all execute the same library code.
2. **Never hide attacks (`G6`, `G9`):** Technical evidence (`invalid_rate`, `dbt_failed`, `lag_ratio`, `alerts_removed`) must never cancel concentrated-account attack evidence (`top_account_share`).
3. **Unknown is never zero:** Missing telemetry (for example, an unreachable Elasticsearch instance) must be recorded as `None`/`null` with an `unavailable` reason rather than `0`.
4. **No label leaks (`N6`):** `Is Laundering` never enters Kafka topics (`tx.raw`, `tx.valid`, `tx.dlq`, `tx.scored`), service logs, or `ops.*` tables. Keep injector outputs isolated from Filebeat and the Fix Bot.
5. **No arbitrary alert suppression:** Never raise `alert_limit`, drop broken rows, or ignore accounts to silence a spike.
6. **Human approval on releases (`N9`):** Automated bots and Fix Bot proposals may open PRs touching only `adapters/`, `config/`, and `warehouse/models/`; they never merge PRs, deploy to clusters, or modify workflows, tests, or `packs/`.

## 3. Making Changes

1. Pick one focused task and branch from `main`:
   ```sh
   git switch -c feat/<task>-<short-name>
   ```
2. Follow [Code style](docs/CODE_STYLE.md) (`ruff format`, `ruff check`, strict type hints in `palamedes/`, line length 100, parameterized SQL only, UI tokens from [Design system](docs/DESIGN_SYSTEM.md)).
3. Write or update unit/contract/gate/E2E tests before opening a PR; never skip or weaken assertions.
4. Keep local ports bound strictly to `127.0.0.1` and never commit secrets or `.env`.

## 4. Verification Before Opening a Pull Request

Run the local quality gates cleanly before committing:

```sh
make format       # format Python sources
make check        # ruff check, mypy --strict palamedes, unit tests (>=80% cov), contracts, gate, secret scan
make test-e2e     # headless Chromium Playwright suite across S1-S12 and design-system checks
make release-check # secret scan (working tree + Git history), licences, SHA-pinned workflows, Kustomize overlays
```

If you modified core evaluation logic or parameters in `config/`, re-run the dev evaluation (never tune parameters on `--split test`):

```sh
make eval-dev
```

## 5. Pull Requests & Review

- Open pull requests targeting `main` with clear descriptions of what changed, what commands were run, and any environment prerequisites not exercised locally (for example, live Docker/Kind/Jira integrations).
- `ci` and `replay-gate` are required checks on `main`. Production deployments require manual approval in the `production` GitHub environment.

## 6. Further Documentation

- [Project Plan & Build Guide](docs/PLAN.md)
- [Product Requirements](docs/PRD.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Database Schema & Roles](docs/DATABASE.md)
- [Testing & Experiment Design](docs/TESTING.md)
- [Security Policy & Release Checklist](docs/SECURITY.md)
- [Contributor & Agent Task Board](docs/AGENTS.md)
