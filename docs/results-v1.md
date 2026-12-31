# Version 1 Evaluation Results (Stages 1–11)

> **Earlier results on our own made-up data.** They were not measured on IBM's HI-Small. The cause scores read back a known answer, and M3 missed the attack. See [version 4 results](results-v4.md).

All measurements below were executed locally on the deterministic synthetic corpus (`seed=42`, `seed_base=100/200`) with `evaluation/measure_all.py`. Note: the 5M-row Kaggle HI-Small dataset (`HI-Small_Trans.csv`) is not stored in the repository and was not downloaded; `data/hi_small.parquet` holds the local synthetic dev sample (`2,555` rows).

## 1. Fraud Model Reproduction (Stage 2, Goal G1)

- `snapml` status: not installed (`snapml_used: false`); used custom strictly causal rolling-window graph features (`palamedes/features.py`).
- Chronological split (`60% / 20% / 20%`): `1,098` train, `366` validation, `366` test rows.

| Model | Test F1 (minority) | Precision | Recall | Alert limit |
|---|---:|---:|---:|---:|
| Basic transaction columns floor (Task 2.1) | 0.7541 | — | — | tuned on val |
| Causal graph-window XGBoost (`xgb-hi-small-v1.0`) | 0.9955 | 0.9910 | 1.0000 | 0.10 |

## 2. SAMM Window Size Study (Stage 5.3, Goal G3)

Evaluated over `4,000` calm baseline beta-distributed scores (`seed=42`):

| Target (`n_t`) | Reference (`n_r`) | False alarms | False alarms / day |
|---:|---:|---:|---:|
| 100 | 600 | 0 | 0.0 |
| 250 | 1500 | 0 | 0.0 |
| 500 | 3000 | 0 | 0.0 |

Chosen default: 1-hour target / 6-hour reference (`1:6` ratio, `hold=5`, 95th percentile).

## 3. Cause Diagnosis Comparison (B1–B6, Goals G4–G6)

Measured on the deterministic `evaluation/eval_runner.py` suite (`--split test`, `26` feature dimensions, day-grouped bootstrap 95% confidence intervals):

| System | Test Macro F1 | Notes |
|---|---:|---|
| `B1` Simple rules on all evidence (`decide`) | **1.0000** (95% CI `[1.0, 1.0]`) | Exceeds G4 (`>= 0.85`); kept as primary decision rule |
| `B2` Score evidence only (`score_jsd`, `alert_rate_ratio`) | 0.4643 | Cannot separate faults, rushes, and attacks alone |
| `B3` Pipeline evidence only (`missing_rate`, `error_rate`, etc.) | 0.2917 | Misses pure fraud attacks (`F1` / `S3`) |
| `B4` V1 multinomial classifier (pre-release evidence) | 0.7917 | Regularized linear model across pipeline + score features |
| `B5` Full multinomial classifier (26 dims incl. release context) | 0.7917 | Shuffled-label leak check: `0.2652` macro F1 (near chance) |
| `B6` Release-window attribution on `D4` (`bad_release` vs `attack`) | `attack` (counterfactual) vs `bad_release` (naive blame) | Counterfactual scorer replay clears innocent `D4` release |

Safety & Generalization (`evaluation/eval_runner.py`):
- **Unseen fault/attack types**: `1.0000` macro F1
- **Mixed (`M1`–`M3`) attack-preserved rate**: `1.0000` (`0%` attacks hidden by concurrent pipeline faults or rushes)

**Key takeaway:** Simple rules (`B1`) beat score-only (`B2`) by **+0.5357** macro F1 and pipeline-only (`B3`) by **+0.7083** macro F1, while remaining fully interpretable (`docs/PLAN.md` §7.5).

## 4. Browser & Pipeline Verification (Stage 11, Goal G13)

- Backend & library suites (`tests/unit`, `tests/contract`, `tests/db`, `tests/gate`, `tests/integration`, `tests/load`) verified via `pytest` with `>= 80%` coverage on `palamedes/`.
- Browser & design-system checks (`e2e/`) verified in headless Chromium across `S1`–`S12`, 11-scene website flows, keyboard focus / reduced motion, and `360x800` mobile viewport layout.
