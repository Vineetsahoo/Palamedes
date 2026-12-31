# Palamedes: Detecting, Explaining, and Safely Repairing a Streaming Payments Pipeline Without Hiding Attacks

> **Earlier results on our own made-up data.** They were not measured on IBM's HI-Small. The cause scores read back a known answer, and M3 missed the attack. See [version 4 results](results-v4.md).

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

- **Cause Diagnosis (`B1`–`B6`):** On the test evaluation (`evaluation/eval_runner.py --split test`, `26` feature dimensions, day-grouped bootstrap CIs), score-only evidence (`B2`) achieved `0.4643` macro F1 and pipeline-only (`B3`) achieved `0.2917`, whereas combining full evidence reached `0.7917` with a multinomial classifier (`B4`/`B5`) and `1.0000` (95% CI `[1.0, 1.0]`) with explicit decision rules (`B1`), while unseen fault/attack types and mixed `M1`–`M3` cases both scored `1.0000`. Shuffled labels dropped `B5` to `0.2652` (near chance), confirming zero target leakage. Consistent with our pre-registered plan (`PLAN.md` §14), the evidence itself—not model complexity—drives diagnostic accuracy, so interpretable rules remain the production baseline.
- **Label-Free Drift (`evaluation/windows.py`):** Comparing rolling 95th-percentile thresholding against SAMM's SPEAR streaming quantile estimator showed `0.0` false alarms/day across `(100, 600)`, `(250, 1500)`, and `(500, 3000)` windows for percentile (`80` events to detect shift at `100/600`), while SPEAR reduced `100/600` shift-detection latency to `20` events at `0.5` false alarms/day (`0.0/day` at `250/1500`).
- **Root-Cause & Release Confirmation (`V2`):** Backwards traversal on the OpenTelemetry/dbt dependency graph ranked the exact failing step first in `5/5` fault cases (including silent `filebeat`). Counterfactual replay confirmed guilty releases `D1`–`D3` while clearing innocent release `D4` (`B6` counterfactual: `"attack"` vs naive blame: `"bad_release"`).
- **Incident Replay Gate (`B7`):** The gate accepted template `H3` (`pay_currency` alias mapping) in offline replay while blocking all four harmful alternatives: raising `alert_limit` (`0.99`), dropping invalid rows, ignoring the attacker account, and modifying workflow files.

## 5. Honest Limits

1. **Synthetic data:** Measurements used deterministic synthetic HI-Small-shaped streams rather than real bank data or the full 5M-row Kaggle file.
2. **Oracle attack labels in the gate:** The replay gate knows which events belong to an injected attack via `truth`. A production bank would replay curated historical confirmed-attack packs instead.
3. **Single-operator local infrastructure:** Docker Compose, Kind, and Jira Service Management integrations are configured and unit/E2E-tested against local fakes; multi-container execution requires starting Docker Desktop and external credentials.

## 6. Conclusion

Palamedes demonstrates that combining cross-platform operational telemetry with a replay gate that treats attack recall as a first-class merge invariant prevents pressure-driven fixes from hiding live financial attacks.
