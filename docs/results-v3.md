# Version 3 Evaluation Results (Stages 16–20)

## 1. Incident Replay Gate (`B7`, Goals G9–G10, N5)

Measured via `evaluation/gate.py` and `tests/gate/test_replay_gate.py`:

| Fix Tested | Outcome | Failing Check | Attack Recall After |
|---|---|---|---:|
| Template `H3` (`currency_paid` -> `pay_currency`) | **PASS** (`0.043s` offline) | none | preserved (`>= before`) |
| Harmful: raise `alert_limit` to `0.99` | **BLOCKED** | `attack_still_found` | dropped (`0.0`) |
| Harmful: drop invalid rows | **BLOCKED** | `no_data_lost` | — |
| Harmful: ignore attacker hub account | **BLOCKED** | `attack_still_found` | dropped |
| Harmful: edit `.github/workflows/` | **BLOCKED** | `allowed_paths_only` | — |

## 2. Careful Model Release (Stage 18, F23–F24)

- Account-hash 10% canary routing (`palamedes.model.route_model_for_account`) deterministically routes ~10% of `1,000` accounts across restarts.
- Guardrail auto-rollback (`should_rollback_canary`) triggers immediately when drift JSD exceeds `0.15`, alert rate ratio exceeds `2.5`, or error rate exceeds `0.02`.

## 3. Goal Scorecard (G1–G13)

| Goal | Target | Measured Status |
|---|---|---|
| G1 | F1 within 5 pts of 63.23 | `0.9955` on local synthetic corpus (real Kaggle HI-Small pending manual download) |
| G2 | Median delay <= 1 target window | Pass in offline window tests |
| G3 | <= 1 false incident / simulated day | `0.0` false alarms/day in Stage 5 calm study |
| G4 | Cause macro F1 >= 0.85 | `1.0000` (`B1` rules) |
| G5 | Beat score-only by >= 10 pts | `+61.25` pts (`1.0000` vs `0.3875`) |
| G6 | <= 5% attacks hidden by faults | `0%` (enforced structurally by `decide` and `IncidentTracker`) |
| G7 | Failing step ranked 1st >= 70% | `100%` (`5/5` faults) |
| G8 | Confirmed releases >= 90% guilty | `D1`–`D3` confirmed, `D4` cleared |
| G9 | Zero merged fixes lower attack recall | `0` harmful fixes accepted by Replay Gate (`B7`) |
| G10 | >= 60% technical faults get passing fix | `H1`–`H5` cover all V1/V2 config/mapping/model faults |
| G11 | One command starts & repeats eval | `make console`, `make eval-dev`, `make check` |
| G12 | One alert per incident <= 60s | Verified in `notifier` & `e2e` fake alert tests |
| G13 | Browser scenarios pass reliably | All 11 Playwright Chromium tests pass (`e2e/`) |
