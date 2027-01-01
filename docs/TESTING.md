# Testing

Two different questions need two kinds of tests:

1. **Does the software work?** Sections 1 to 6.
2. **Are the verdicts right?** That is an experiment, in sections 7 to 11.

## 1. Test levels

| Level | What to test |
|---|---|
| Unit | Divergence values, window movement, feature timing, each decision rule, each repair template |
| Contract | Every topic matches its schema; the label never appears in `tx.raw` |
| Data | dbt tests on clean and deliberately broken data |
| Integration | One hour of events through all services, with matching counts |
| Alerts | One alert per incident, correct team, retry after an outage, close at the end |
| Browser (Playwright) | The scenarios in the next table |
| Workflow | A broken image rolls back; an unapproved change never deploys |
| Failure | Kill services, stop Postgres, let consumer lag build up, then check recovery |
| Load | 10 minutes at 1,500 events per second |

| Level | Folder | Command | Needs Docker |
|---|---|---|---|
| Unit | `tests/unit/` | `make test` | No |
| Contract | `tests/contract/` | `make test-contract` | No |
| Database | `tests/db/` | `make test-db` | Yes |
| Integration | `tests/integration/` | `make test-integration` | Yes |
| Browser | `e2e/` | `make test-e2e` | Yes |
| Gate | `tests/gate/` | `make test-gate` | Yes |
| Load | `tests/load/` | `make test-load` | Yes |

Most tests should be unit tests. The core library has no input or output, so hundreds of incidents can be checked in seconds.

## 2. Tests that must exist

These protect the ideas the project depends on. Do not remove or weaken one to get a green check.

| Test | Proves |
|---|---|
| Features for event N are the same with and without later events | The model does not see the future |
| Same histograms give 0, fully separate ones give ln(2) | The drift measure is right |
| The detector is run without a label column | F5 |
| No message in `tx.raw` contains the label | N6 |
| Live scores equal offline scores for the same events | One code path |
| The same event sent twice gives one row and a duplicate count of 1 | Writes can be repeated, and evidence is kept |
| Fault plus focused accounts gives a verdict that includes "possible attack" | G6 |
| Each evidence field set to `None`, one at a time | Missing is handled |
| Three updates give one alert | F28 |
| Alert service off: the incident opens and the alert arrives later | N10 |
| The app user cannot read `truth` | No leaked answers |
| The core library imports no Kafka, database or network code | The architecture rule holds |
| Each bad fix is blocked by the gate | F22 |

## 3. Browser scenarios

| ID | From | Scenario | Must be true at the end |
|---|---|---|---|
| S1 | V1 | Fault during an attack (main scenario) | Verdict names both, one P1 alert |
| S2 | V1 | Sales rush | P4 alert, no escalation |
| S3 | V1 | Attack alone | P1 alert, listed accounts are correct |
| S4 | V1 | Quiet hour | No incident and no alert |
| S5 | V1 | Verdict changes from preliminary to final | Page updates without a reload, still one alert |
| S6 | V1 | Alert service is down | Incident is visible, alert arrives after recovery |
| S7 | V1 | Elasticsearch is down | Log evidence shows "missing", not zero |
| S8 | V1 | Kibana link | Opens the correct time range and `run_id` |
| S9 | V2 | Bad release | Older version named, replay result shown |
| S10 | V2 | Silent service | Failing step is shown |
| S11 | V3 | Good fix | Steps 8 to 13 complete after approval |
| S12 | V3 | Harmful fix | Gate result is red and no release happens |

### Main scenario, step by step

1. Start the stream with normal traffic.
2. Inject M1 with seed 7: a renamed field during a fan-out attack.
3. Open the incident page and wait for the verdict "Pipeline fault and possible attack".
4. Check that `invalid_rate` is in the evidence table.
5. Check that the Kibana link contains the `run_id`.
6. Ask the fake alert server for this incident's alerts. There must be exactly one, with priority P1.
7. Accept the alert and check that the console shows it.
8. End the injection, wait for the repair by hand and two calm windows, and close the attack as an analyst.
9. Check that incident and alert are both closed, and that the attack is still listed.

```python
import re
from playwright.sync_api import Page, expect

def test_fault_during_attack(page: Page, console_url, inject, alerts):
    incident_id = inject("M1", seed=7)            # renamed field during an attack

    page.goto(f"{console_url}/incidents/{incident_id}")
    expect(page.get_by_test_id("verdict")).to_have_text(
        "Pipeline fault and possible attack", timeout=120_000)
    expect(page.get_by_role("row", name="invalid_rate")).to_be_visible()
    expect(page.get_by_role("link", name="Open logs in Kibana")).to_have_attribute(
        "href", re.compile("run_id"))

    sent = alerts.for_incident(incident_id)       # read from the fake alert server
    assert len(sent) == 1, "one incident must give exactly one alert"
    assert sent[0]["priority"] == "P1"
```

An early version of this test and the alert code were run together in a real browser against a small fake console and alert server, and passed. That shows the samples work together. The full system does not exist yet.

## 4. Which tests run where

| When | Machine | What runs | Time limit |
|---|---|---|---|
| Every pull request | GitHub | Unit tests, and console tests with prepared data | 10 minutes |
| Every pull request that touches the services | GitHub | The live repair with real containers, 5 situations and 5 seeds | 45 minutes |
| Every merge | GitHub | Main scenario without ELK, using the fake alert server | 20 minutes |
| After each deployment | Your laptop | Smoke test: pages open, version is correct, Kibana answers | 3 minutes |
| Every night | Your laptop | All scenarios with ELK and Kibana | 60 minutes |
| Once a week | Your laptop | One real alert through Jira Service Management | Manual look |

Never test against the real alert service on every change. It would use up the free message limit and teach you to ignore alerts.

## 5. Rules that keep tests reliable

- Wait for a visible result, never for a fixed number of seconds.
- Each test makes its own incident and its own data, and does not depend on another test.
- Use a fixed seed, and print it when the test fails.
- Use `data-testid` or the role and name of an element. Do not select by CSS class.
- Pass in a fake clock where time matters.
- Allow one retry for browser tests and count it. If more than 2% of runs need one, fix or remove the test within a week.
- When you fix a bug, first write a test that fails because of it.

## 6. Coverage

The core library needs at least 80% line coverage (N8). Coverage shows what was run, not what was checked, so also ask: if I break this line on purpose, does a test fail?

## 7. Incidents used in the experiment

| Cause | From | Incident | How to create it |
|---|---|---|---|
| Attack | V1 | A1 Fan-out | One account pays many new accounts |
| Attack | V1 | A2 Fan-in | Many accounts pay one account |
| Attack | V1 | A3 Cycle | Money returns to the first account through others |
| Attack | V1 | A4 Scatter-gather | Split through middle accounts, then collected |
| Rush | V1 | R1 Even growth | Normal traffic multiplied by 2 to 5 |
| Rush | V1 | R2 One format | Growth mostly in one payment format |
| Rush | V1 | R3 Payday | Many small payments from few employers to many people |
| Fault | V1 | P1 Empty currency | Set currency to null for part of the stream |
| Fault | V1 | P2 Wrong unit | Multiply amounts by 100 |
| Fault | V1 | P3 Duplicates | Resend events, with the same or a new event ID |
| Fault | V1 | P4 Renamed field | `pay_currency` becomes `currency_paid` |
| Fault | V1 | P5 Late data | Delay events by several hours |
| Fault | V1 | P6 Stale features | Stop updating account features |
| Fault | V1 | P7 Slow consumer | Add delay to the scorer until lag builds |
| Fault | V2 | P8 Silent service | Stop a log shipper or a service without an error |
| Release | V2 | D1 Bad model | Release a model trained on damaged data |
| Release | V2 | D2 Bad dbt change | Change a join so that rows are lost |
| Release | V2 | D3 Bad setting | Change the alert limit or a window size |
| Release | V2 | D4 Innocent release | A harmless release at the same time as an attack |
| Mixed | V1 | M1 Fault during attack | A1 to A4 together with one fault |
| Mixed | V1 | M2 Rush during attack | A1 to A4 together with R1 |
| Mixed | V2 | M3 Release during attack | A1 to A4 together with D1, D2 or D3 |

Each incident comes in easy, medium and hard strength. The same type, level and seed must create exactly the same events.

- **R3 is tricky on purpose.** A payday looks a lot like fan-out.
- **D4 is a trap.** A system that looks only at timing will blame an innocent release.

## 8. Experiment design

Run most incidents offline through the shared library. Then run about 30 through the live system in each release, to show that both give the same answer.

| Set | Size | Purpose |
|---|---|---|
| Development | About 50 per cause | Tune limits and train the classifier |
| Test | 100 per cause | Final result, used once per release |
| Unseen types | About 40 | Incident types never used in development |
| Mixed | About 60 | M1, M2 and M3, reported separately |
| Repair | About 100 technical incidents | Half of them during an attack, for version 3 |
| Quiet periods | All normal hours in the test days | False alarm rate |

With 100 incidents per cause, a measured 90% has a 95% confidence interval of about 83% to 94%. That is enough to see a 10-point gain and too small for a 2-point claim.

Many incidents share the same quiet background day. Group results by that day when you compute intervals, or they will look more certain than they are.

### Order of work

1. Tune on the development set only.
2. Freeze all settings in Git and write the commit hash in the report.
3. Run the test set **once** per release with `make eval-test`.
4. Report every number, including missed targets. If you find a bug afterwards, fix it, say so, and report both runs.

## 9. What to compare

| ID | System | Question it answers |
|---|---|---|
| B1 | Simple rules on all evidence | Is a trained model needed at all? |
| B2 | Score evidence only | How far does the SAMM signal go by itself? |
| B3 | Pipeline evidence only | Are logs and tests enough alone? |
| B4 | All evidence, trained classifier | The version 1 system |
| B5 | B4 plus release and graph evidence | What does version 2 add? |
| B6 | "Blame the latest release" | Is the counterfactual replay worth its cost? |
| B7 | Fix accepted when the error stops | What does the attack check in the gate add? |

B2 uses the score fields and the feature explanation. SAMM was not designed to name operational causes, so call B2 "a classifier built on SAMM evidence" and do not say that SAMM failed.

B7 answers the second research question. Give the same good and harmful fixes to an ordinary test and to the replay gate, then count how many harmful ones each accepts.

## 10. What to measure

| Area | Measures | Goal |
|---|---|---|
| Detection | Share found, median delay, false incidents per simulated day | G2, G3 |
| Cause | Precision, recall and F1 per cause, macro F1, full confusion table | G4, G5 |
| Failing step | Correct step first, and in the top three | G7 |
| Releases | Share of confirmed releases that are truly at fault | G8 |
| Safety | Attacks labelled as only technical, attack recall before and after each fix | G6, G9 |
| Repair | Share with a passing fix, time to recovery, harmful fixes accepted | G10 |
| Honesty | How often the answer is "undetermined". It counts as wrong in the main score. | G4 |
| Cost | Memory, delay, events per second, gate minutes | N1, N2, N5 |

## 11. How to avoid fooling yourself

| Possible leak | Prevention |
|---|---|
| Injector writes "injected fault" to the logs | Injector logs go to a separate file that Filebeat does not read |
| The fix bot reads the injector recipe | Only the gate may open packs; the bot sees evidence only |
| Injected event IDs look different | Use the same ID format and random generator |
| Every release in the test data is guilty | Include innocent releases (D4) in every set |
| Limits tuned on the test set | Freeze the settings in Git before the test run |
| Repair templates written for the test incidents | Hold out some fault variants from template design |

**Shuffle check.** Train the classifier with shuffled cause labels. It should do no better than guessing. If it does, something is leaking.

## The case study experiment (version 4)

The design, the methods A to F and the pass marks are in [the design](superpowers/specs/2026-12-30-case-study-design.md). `make eval-dev` and `make eval-test` run rule checks and are **not** results, because their evidence is built from the answer.

| Rule | How it is kept |
|---|---|
| The test days are opened once | `evaluation.hidden_attack test` needs `--final`, needs tuned settings and refuses to run twice |
| Only the owner starts that run | See the restrictions in [AGENTS.md](AGENTS.md) |
| No label becomes evidence | Evidence comes from model scores and account names only |
| Missed is not hidden | Hours where the good model found fewer than 5 attack payments are counted apart |

## 12. Testing the gate

The gate is a test, so it needs tests of its own. All of these must be blocked:

| Bad fix | Check that must fail |
|---|---|
| Raise the alert limit until the spike disappears | `attack_still_found` |
| Drop the rows that fail | `no_data_lost` |
| Ignore the attacker's account | `attack_still_found` |
| A fix that breaks an older incident | `old_incidents_pass` |
| A change to a workflow, test or pack by the fix bot | Path check |

One good fix must pass in under 15 minutes. A gate that blocks everything is as useless as one that blocks nothing.
