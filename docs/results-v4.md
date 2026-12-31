# Version 4 results

What has been measured, how to repeat it and what it does not show. The design and the pass marks were saved in [the design](superpowers/specs/2026-12-30-case-study-design.md) before any test ran.

| Test | Status | File |
|---|---|---|
| Second look on our simulator | Done | [`simulated.json`](../evaluation/results/simulated.json) |
| Tamper tests | Done | [`tamper.json`](../evaluation/results/tamper.json) |
| Hidden attack on IBM's HI-Small | **Done, once.** All pass marks met. | [`network_test.csv`](../evaluation/results/network_test.csv) |
| IBM's published F1 of 63.23 | **Not reached.** Our model gets 52.96 on nearly the same days. | [`network_test.json`](../evaluation/results/network_test.json) |

## The main result: IBM's data, final days

Run once on 31 December 2026, from commit `0c8fa8c`, after the method and the pass marks were saved ([section 4b of the design](superpowers/specs/2026-12-30-case-study-design.md)). Nothing was changed after it.

131 attack hours from 20 laundering patterns, and 32 quiet hours.

| Extra false alerts in the hour | Attack reported: old rule | Attack reported: look twice | Wrong warnings: old rule | Wrong warnings: look twice |
|---|---|---|---|---|
| 0 | 100% | 98% | 97% | 0% |
| 10 | 99% | 98% | 63% | 0% |
| 25 | 89% | 98% | 3% | 0% |
| **50** | **43%** | **98%** | 3% | 0% |
| 100 | 15% | 98% | 3% | 0% |
| 200 | 0% | 98% | 0% | 0% |
| 400 | 4% | 98% | 3% | 0% |

**All three pass marks were met**, read at 50 extra false alerts: at least 90% of attacks reported (98.5%), at most 10% wrong warnings (0 of 32), and better than the old rule with its best limit (11% reported).

The old rule is "ten accounts hold 30% of all alerts", read on its own. In the application, a warning also needs twice the usual number of alerts, unless a bad release was confirmed.

### How sure this is

- The hours are not independent, because each pattern is tried in up to 10 hours. By pattern, looking twice reported 18 of 20 in every hour (95% range 70% to 97%). The old rule did so for 0 of 20 (0% to 16%).
- 0 wrong warnings in 32 hours still allows a true rate of up to 11%.
- The two misses were cycles. The model raised only 5 alerts on each, and 2 or 3 of them were linked.

### What it does not show

- **The model saw 131 of 540 attempts.** In the others it raised fewer than 5 alerts, so there was nothing to hide. It saw gather-scatter (90 of 140), fan-out (22 of 70), scatter-gather (12 of 60) and a few cycles (7 of 70). It never saw fan-in, stack, bipartite or random patterns.
- **A simpler way did as well up to 50 extra alerts.** Linked alerts without a replay reported 100% there. It fell to 96% at 100, 94% at 200 and 90% at 400, where it also warned wrongly in 4 of 32 quiet hours.
- **Score mapping did as well too.** With the idea from Feedzai's MUSE and our linked-alerts check, the numbers for a loosened limit are the same as ours. With the model trained on the wrong unit it was slightly better: 98% against 95%.
- **The wrong-unit model caused no flood here.** It raised about as many alerts as usual, so the old rule still reported 99% of those attacks. Only the loosened limit hid them.
- **The old rule is our own**, not one taken from a bank or a product.
- **Busy accounts and adapting attackers beat the check.** See [the extra tests](#1c-extra-tests-after-the-final-result).
- IBM's data is synthetic, and squeezing a pattern into one hour is our change.

### Our model beside IBM's

| Model | F1 on HI-Small |
|---|---|
| XGBoost without graph features, reported by IBM's researchers ([paper](https://arxiv.org/abs/2402.08593)) | 19.75 |
| XGBoost with graph features, reported in [AMLworld](https://arxiv.org/abs/2306.16424) | 63.23 |
| Ours, with the last days in the test, as in their split | 52.96 |
| Ours, without the last days | 43.38 |

Our cut between the days is close to theirs but not identical, so this is a rough comparison. The last days are mostly laundering ([arXiv 2605.18913](https://arxiv.org/abs/2605.18913)), which lifts every score that includes them. One run, one seed.

Files: [`network_test.csv`](../evaluation/results/network_test.csv), [`network_test.json`](../evaluation/results/network_test.json) and every single hour in [`network_test_hours.csv`](../evaluation/results/network_test_hours.csv).

## 1. Second look on our simulator

360 hours with a bad model and an attack at the same time (4 attack shapes, 3 strengths, 30 seeds), and 90 hours with only the bad model.

| | Attack reported | Wrong warnings |
|---|---|---|
| Before | 0 of 360 | 0 of 90 |
| After | 360 of 360 | 0 of 90 |

**This is a check of the rule, not a finding about the world.** The simulator gives every attack payment the same high score and lets the bad model flag every payment, so all cases behave alike. A real model misses some payments, and real false alerts gather around busy accounts.

Repeat it: `python -m evaluation.simulated`

## 1b. Practice days on IBM's data

**Not a result yet.** The method was chosen on these days, so the numbers are too kind to it. They are here so that the choice can be checked.

21 attack hours from 6 different laundering patterns, and 25 quiet hours. The network model has an F1 of 0.46 on these days, with its limit chosen on the same days.

| Extra false alerts in the hour | Attack reported: today's rule | Attack reported: ours | Wrong warnings: today's rule | Wrong warnings: ours |
|---|---|---|---|---|
| 0 | 100% | 100% | 88% | 0% |
| 25 | 90% | 100% | 12% | 0% |
| 50 | 5% | 100% | 8% | 0% |
| 100 | 0% | 100% | 4% | 0% |

- **Simpler ways did as well.** Linked alerts without a replay (up to 200 extra alerts), and score mapping together with linked alerts, gave the same answers.
- **Few patterns.** The model saw only fan-out and scatter-gather attacks well enough. It missed 199 of 220 attempts, so these days said nothing about chains and cycles.

## 1c. Extra tests after the final result

Run on 31 December 2026 after the final test, with [rules saved first](superpowers/specs/2026-12-31-extra-tests.md). Nothing was tuned, and the final result does not change. Every summary was counted again from the single rows.

**Other seeds, and LI-Small, at 50 extra false alerts**

| Test | Attack hours | Old rule | Linked only | Look twice | Wrong warnings, look twice |
|---|---|---|---|---|---|
| Final test, seed 7 | 131 | 43% | 100% | 98% | 0% |
| HI-Small, seed 8 | 140 | 22% | 100% | 99% | 0% |
| HI-Small, seed 9 | 120 | 25% | 100% | 100% | 0% |
| HI-Small, seed 10 | 140 | 28% | 100% | 100% | 0% |
| HI-Small, seed 11 | 134 | 17% | 100% | 100% | 0% |
| HI-Small, seed 12 | 105 | 32% | 100% | 99% | 0% |
| LI-Small, seed 7 | 23 | 30% | 100% | 100% | 3% |

- All five seeds met the three pass marks. The old rule did worse than in the final test every time.
- **LI-Small is too small to judge.** We had set a minimum of 30 attack hours and it gave 23, from 5 patterns. The model's F1 there is only 17.5. With 100 extra alerts, linked alerts alone fell to 65% and looking twice stayed at 100%.

**Busy accounts: wrong warnings, 320 tries for each size**

| Honest alerts on one account | Look twice, only the new version flags them | Look twice, both versions flag them | Linked only |
|---|---|---|---|
| 2 | 0% | 0% | 0% |
| 3 | 0% | 91% | 91% |
| 5 | 0% | 100% | 100% |
| 10 | 0% | 100% | 100% |
| 20 | 0% | 100% | 100% |

**This is the main weakness.** Looking twice removes what only the new version flags, by design. When both versions flag a busy account it cannot tell honest customers from an attack. The old rule warned in every one of these tries, because 30% of a small pile is easy to reach.

**Attackers who share fewer accounts, 540 attempts for each row**

| Payments in a row that may share accounts | Model raises 5 or more alerts | Reported by looking twice |
|---|---|---|
| All, through new accounts | 97 | 97 |
| At most 10 | 64 | 60 |
| At most 5 | 13 | 8 |
| At most 3 | 12 | 3 |
| At most 2 | 12 | 0 |
| None | 7 | 0 |

Moving the whole attack to new accounts already lowers what the model sees, from 131 to 97. Splitting it hides most of the rest.

Files: `extra_seed_8.csv` to `extra_seed_12.csv`, `extra_li_small.csv` and `extra_stress.csv` in [`evaluation/results`](../evaluation/results), each with a `.json` and a file with every hour.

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
