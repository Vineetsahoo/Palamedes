# Version 2 Evaluation Results (Stages 12–15)

> **Earlier results on our own made-up data.** They were not measured on IBM's HI-Small. The cause scores read back a known answer, and M3 missed the attack. See [version 4 results](results-v4.md).

## 1. Dependency Graph Failing-Step Ranking (Stage 13.4, Goal G7)

Tested against 5 injected fault scenarios (`replayer`, `validator`, `scorer`, `sink`, and silent `filebeat` P8):

| Metric | Measured | Target (G7) |
|---|---:|---:|
| Correct step ranked 1st | **5 / 5 (100%)** | >= 70% |
| Correct step in top 3 | **5 / 5 (100%)** | — |
| Silent service (`filebeat` P8) detected | **Yes** (`missing_signal=1`) | Must |

## 2. Counterfactual Release Check (Stage 14.4, Goal G8)

- Guilty setting/model releases (`D1`–`D3`) remove `>= 88%` of extra alerts on counterfactual replay and are **confirmed** (`alerts_removed >= 0.80`).
- Identical/innocent release (`D4`) yields `alerts_removed = 0.0` (`release_confirmed = False`) and leaves the concurrent attack verdict intact.

## 3. Version 1 vs Version 2 Comparison

- Version 1 (`B1`/`B4`) identifies the cause category; Version 2 (`B5` + `graph.py` + `counterfactual.py`) adds exact upstream step ranking (`100%` top-1 on the 5 test faults) and eliminates false blame on innocent concurrent releases (`D4`).
