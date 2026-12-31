# Version 4 results

What has been measured, how to repeat it and what it does not show. The design and the pass marks were saved in [the design](superpowers/specs/2026-12-30-case-study-design.md) before any test ran.

| Test | Status | File |
|---|---|---|
| Second look on our simulator | Done | [`simulated.json`](../evaluation/results/simulated.json) |
| Tamper tests | Done | [`tamper.json`](../evaluation/results/tamper.json) |
| Hidden attack on IBM's HI-Small | **Not run.** The data file is not here yet. | `summary_test.csv` when it exists |
| IBM's published F1 of 63.23 | **Not repeated.** It is IBM's result, not ours. | |

## 1. Second look on our simulator

360 hours with a bad model and an attack at the same time (4 attack shapes, 3 strengths, 30 seeds), and 90 hours with only the bad model.

| | Attack reported | Wrong warnings |
|---|---|---|
| Before | 0 of 360 | 0 of 90 |
| After | 360 of 360 | 0 of 90 |

**This is a check of the rule, not a finding about the world.** The simulator gives every attack payment the same high score and lets the bad model flag every payment, so all cases behave alike. A real model misses some payments, and real false alerts gather around busy accounts.

Repeat it: `python -m evaluation.simulated`

## 2. Tamper tests

A chain of 20 signed records and 200 attempts for each attack. "Off" is a plain JSON record, as the project had before.

| Attack | Accepted, seal off | Accepted, seal on |
|---|---|---|
| Change a number in an old record | 200 of 200 | 0 of 200 |
| Delete a record from the middle | 200 of 200 | 0 of 200 |
| Swap two records | 200 of 200 | 0 of 200 |
| Approve a fix with one stolen key | 200 of 200 | 0 of 200 |
| Replace the model file | 200 of 200 | 0 of 200 |

- **Known gap:** cutting off the newest records cannot be seen from the chain alone. It shows only when the last fingerprint was published somewhere else.
- **Cost on the test machine:** 0.22 ms to seal a record and 0.17 ms to check one. The quantum-safe signature adds 3,309 bytes, and the common one 64 bytes.
- **Python version:** measured on Python 3.14.6. The signing package did not load on the 3.15 beta used here, and it has not been checked on the final 3.15.

Repeat it: `pip install -e '.[sign]'`, then `python -m evaluation.tamper`

## 3. What the rule checks B1 to B7 are

Earlier documents reported a cause score of 1.0000 for B1. That evidence is built from the known answer of each case, so the rules only read the answer back. It shows that the rules work as written, and nothing about accuracy. The runner now says so in its output.
