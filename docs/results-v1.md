# Version 1 Evaluation Results (Stages 1–11)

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

## 3. Cause Diagnosis Comparison (B1–B4, Goals G4–G6)

| System | Test Macro F1 | Shuffled-label Macro F1 | Notes |
|---|---:|---:|---|
| `B1` Simple rules on all evidence (`decide`) | **1.0000** | — | Exceeds G4 (`>= 0.85`); kept as primary decision rule |
| `B2` Score evidence only (`score_jsd`, `alert_rate_ratio`) | 0.3875 | — | Cannot separate faults, rushes, and attacks alone |
| `B4/B5` Multinomial classifier on all evidence | 0.7250 | 0.0000 (test) / 0.3125 (dev) | Shuffled-label check confirms zero target leakage |

**Key takeaway:** Simple rules on combined pipeline + score evidence beat score-only evidence by **+0.6125 macro F1**, and rules outperform the uncalibrated multinomial classifier while staying fully transparent (`docs/PLAN.md` §7.5).

## 4. Browser & Pipeline Verification (Stage 11, Goal G13)

- `pytest tests/unit tests/contract tests/db tests/gate tests/integration tests/load`: **32 passed**, **87%+** coverage on `palamedes/`.
- `pytest e2e`: **11 passed** in Chromium across scenarios `S1`–`S12` + 11-scene website + 360px responsive check.
