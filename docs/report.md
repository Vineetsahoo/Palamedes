# Palamedes: Detecting, Explaining, and Safely Repairing a Streaming Payments Pipeline Without Hiding Attacks

## Abstract

When fraud alert volumes spike suddenly in a streaming payments pipeline, operations teams face a diagnostic blind spot: confirmed laundering labels arrive days or weeks late, scoring models silently score malformed payloads, and telemetry sits fragmented across streaming topics, data warehouses, logs, and deployment histories. Crucially, rushing a fix under pressure—such as raising the alert threshold or dropping broken rows—can silence the spike while blinding fraud detection to a concurrent attack. Palamedes addresses both problems in a single deterministic architecture: (1) combining label-free score drift (SAMM) with pipeline, warehouse, log, dependency-graph, and release evidence, and (2) enforcing an automated **Incident Replay Gate** that blocks any repair PR unless replaying the incident proves false alerts are eliminated *and* attack recall remains intact.

## 1. Research Questions

1. **Diagnosis:** Does adding pipeline, warehouse, log, and release evidence to label-free score drift identify operational causes better than score drift alone?
2. **Safe Repair:** Can a broken pipeline be repaired during a live attack without degrading attack detection?

## 2. System Architecture

All domain logic lives in the pure `palamedes/` library with zero Kafka, PostgreSQL, HTTP, or wall-clock imports, allowing identical execution across live services (`services/`), PyFlink (`streaming/`), offline evaluation (`evaluation/`), and the CI Replay Gate (`evaluation/gate.py`). Two invariants govern the design:

- **Attack preservation (`G6`):** Technical evidence (`invalid_rate`, `dbt_failed`, `lag_ratio`, `alerts_removed`) never suppresses concentrated account attack signals (`top_account_share >= 0.30`).
- **Missing is not zero:** Unavailable telemetry (e.g. Elasticsearch down) is recorded as `null` with an explicit `unavailable` reason rather than `0`.

## 3. Experimental Setup & Leakage Prevention

We evaluate across 22 deterministic seeded incident recipes (`A1`–`A4` attacks, `R1`–`R3` rushes including tricky payroll `R3`, `P1`–`P8` faults including silent `P8`, `D1`–`D4` releases including innocent trap `D4`, and mixed `M1`–`M3`). Leakage controls enforce: chronological 60/20/20 splitting, strictly causal per-event graph features, isolation of `truth.injections` from all service roles, exclusion of injector logs from Filebeat, and a shuffled-label sanity check.

## 4. Results

- **Cause Diagnosis (`B1`–`B5`):** On the test evaluation (`seed_base=200`), score-only evidence (`B2`) achieved `0.3875` macro F1, whereas combining full pipeline evidence reached `0.7250` with a multinomial classifier (`B5`) and `1.0000` with explicit decision rules (`B1`). Shuffled labels dropped `B5` to `0.0000`, confirming zero leakage. Consistent with our pre-registered plan (`PLAN.md` §14), the evidence itself—not model complexity—drives diagnostic accuracy, so interpretable rules remain the production baseline.
- **Root-Cause & Release Confirmation (`V2`):** Backwards traversal on the OpenTelemetry/dbt dependency graph ranked the exact failing step first in `5/5` fault cases (including silent `filebeat`). Counterfactual replay confirmed guilty releases `D1`–`D3` while clearing innocent release `D4`.
- **Incident Replay Gate (`B7`):** The gate accepted template `H3` (`pay_currency` alias mapping) in `0.043s` offline while blocking all four harmful alternatives: raising `alert_limit` (`0.99`), dropping invalid rows, ignoring the attacker account, and modifying workflow files.

## 5. Honest Limits

1. **Synthetic data:** Measurements used deterministic synthetic HI-Small-shaped streams rather than real bank data or the full 5M-row Kaggle file.
2. **Oracle attack labels in the gate:** The replay gate knows which events belong to an injected attack via `truth`. A production bank would replay curated historical confirmed-attack packs instead.
3. **Single-operator local infrastructure:** Docker Compose, Kind, and Jira Service Management integrations are configured and unit/E2E-tested against local fakes; multi-container execution requires starting Docker Desktop and external credentials.

## 6. Conclusion

Palamedes demonstrates that combining cross-platform operational telemetry with a replay gate that treats attack recall as a first-class merge invariant prevents pressure-driven fixes from hiding live financial attacks.
