# Product requirements

What Palamedes must do, for whom, and how each requirement is checked. If another document disagrees with this one about **what** to build, this one wins.

| | |
|---|---|
| Product | Palamedes |
| Type | Personal project, one developer |
| Data | Public synthetic payments only |
| Status | Versions 1 to 3 built and tested on a simulator. Version 4, the case study, is in progress. |
| Related | [Architecture](ARCHITECTURE.md), [Plan](PLAN.md), [Testing](TESTING.md), [Tasks](AGENTS.md) |

## 1. The problem

A payment company scores each transaction with a fraud model. High scores become alerts, and people review them. One morning there are five times more alerts than yesterday. The right action depends on the cause, and all four causes look the same on the alert chart.

| Cause | What happened | Right action |
|---|---|---|
| Attack | A group is moving money through many accounts | Block the accounts and investigate |
| Sales rush | A festival or payday brought more normal payments | Add reviewers, block nobody |
| Pipeline fault | Upstream data broke, or a service failed | Repair the data path and score again |
| Bad release | A new model, dbt change or setting went live | Roll it back |

A wrong guess is costly in every direction. Treating a bug as an attack blocks honest customers. Treating an attack as a bug lets the money leave.

Teams get stuck for these reasons:

- Confirmed fraud labels arrive days or weeks later.
- The model still returns a score when its input is broken.
- Scores, logs, data tests and release history sit in different tools.
- A quick fix, such as raising the alert limit, removes the spike and can hide a real attack.

## 2. The product in one paragraph

Palamedes watches a live stream of payments. When alerts change suddenly it opens one incident, collects evidence from every part of the platform and names the cause with reasons. It calls the right person. In version 3 it also proposes a repair, and that repair can only be merged after a replay of the same incident proves two things: the false alerts are gone, and the attacker is still caught.

## 3. Principles

These settle arguments when a requirement is unclear.

1. **An attack is never hidden.** A technical cause does not cancel attack evidence. If both exist, the verdict says both.
2. **"I do not know" is a valid answer.** `undetermined` is better than a confident wrong verdict.
3. **Every verdict shows its reasons.** A verdict without a measured reason is a bug.
4. **Missing is not zero.** If a source is down, its value is unknown and the product says so.
5. **A human approves every release.** Palamedes proposes. It does not merge, deploy or block accounts.

## 4. Users

| User | Story |
|---|---|
| Fraud analyst | As an analyst, I want to know if a spike is real, so that I do not block honest customers. |
| Data engineer | As a data engineer, I want the failing step and a tested fix, so that I can review instead of searching logs. |
| Risk manager | As a manager, I want proof that a repair did not weaken fraud detection, so that I can approve it. |
| You, the builder | As the developer, I want to replay any incident, so that I can test a change fairly. |

### What each user does with it

**Fraud analyst.** Gets a P1 alert, opens the link, reads the verdict and the listed accounts, accepts the alert and investigates.

**Data engineer.** Gets a P2 alert, sees which evidence is unusual, opens the logs at the right time range and, from version 3, reviews a ready pull request.

**Risk manager.** Opens the repair page and compares attack recall before and after the fix, then approves in GitHub.

**Builder.** Injects a known incident with a fixed seed, changes the code, and checks whether the verdict is still correct.

## 5. Goals

These are targets chosen for this project. They are not results.

| ID | Release | Goal | Target |
|---|---|---|---|
| G1 | 1 | Reproduce the published model | F1 within 5 points of 63.23 on HI-Small |
| G2 | 1 | Notice incidents quickly | Median delay of one target window or less |
| G3 | 1 | Stay quiet on normal days | At most 1 false incident per simulated day |
| G4 | 1 | Name the right cause | Macro F1 of 0.85 or more |
| G5 | 1 | Beat score evidence alone | At least 10 points higher macro F1, with a 95% interval above zero |
| G6 | 1 | Never hide an attack | At most 5% of attacks labelled as only a fault, release or rush |
| G7 | 2 | Point to the failing step | Correct step ranked first in 70% of technical incidents |
| G8 | 2 | Confirm bad releases | At least 90% of confirmed releases are truly at fault |
| G9 | 3 | Repair safely | No merged fix lowers attack recall on its own incident |
| G10 | 3 | Repair usefully | At least 60% of technical incidents get a fix that passes the gate |
| G11 | All | Be repeatable | One command starts it, one command repeats the evaluation |
| G12 | 1 | Reach the right person once | One alert per incident, sent within 60 seconds of the verdict |
| G13 | All | Prove the whole flow in a browser | All Must scenarios pass 20 nightly runs in a row |

G6 and G9 matter most. A slow repair wastes time, but a repair that hides an attack loses money.

## 6. Functional requirements

**Must** means the release fails without it. **Should** means important but able to wait. **Could** means nice to have.

### 6.1 Version 1: detect

| ID | The system must... | Priority | How to check it |
|---|---|---|---|
| F1 | Replay transactions in time order at a chosen speed | Must | A 60x replay of one hour takes 60 seconds, within 5% |
| F2 | Check every event against a schema and send bad ones to a side topic | Must | An event with a missing account lands in `tx.dlq` |
| F3 | Score each valid event and record the model version | Must | Row counts match between valid events and scores |
| F4 | Load transactions into the warehouse and build tested tables with dbt | Must | `dbt build` passes on clean data |
| F5 | Compute score drift without using labels | Must | The detector code never reads the label column |
| F6 | Explain which features changed | Must | An injected currency fault puts currency among the top 3 features |
| F7 | Collect logs from all services in one searchable place | Must | One `run_id` search shows events from every service |
| F8 | Inject a chosen incident with a known start, end and cause | Must | A row appears in `truth.injections` |
| F9 | Open one incident per event, not one per alarm | Must | A 2-hour incident gives exactly one record |
| F10 | Give a verdict with reasons, or say "undetermined" | Must | Each verdict lists at least one measured reason |
| F11 | Update the early verdict when slower evidence arrives | Should | A dbt failure changes the stage from preliminary to final |
| F12 | Test, build and release every service through GitHub Actions | Must | A merged change reaches the cluster only after approval |
| F13 | Show incidents on a Kibana dashboard | Should | A new incident is visible within 30 seconds |
| F27 | Show each incident in a web console with verdict, evidence and links | Must | The incident page opens from the alert link |
| F28 | Send one alert per incident to the right team | Must | Three updates to one incident still give one alert |
| F29 | Escalate an attack that nobody accepts | Must | An ignored P1 alert moves to the second contact |
| F30 | Close the alert when the incident closes | Should | The alert shows as closed without a manual step |
| F31 | Test the full flow in a browser on every release | Must | A broken console page stops the release |

### 6.2 Version 2: explain

| ID | The system must... | Priority | How to check it |
|---|---|---|---|
| F14 | Compute features and scores in Flink with safe recovery | Must | Killing a task manager loses and repeats no scores |
| F15 | Trace one payment through every service | Must | One trace ID shows all steps |
| F16 | Rank the most likely failing step | Must | The injected step appears in the ranked list |
| F17 | Notice when expected data or logs do not arrive | Must | Stopping a log shipper raises a missing-signal flag |
| F18 | Record every release as evidence | Must | A deployment appears on the incident timeline |
| F19 | Test a suspect release by replaying events on the older version | Must | A bad model is confirmed, an innocent release is not |

### 6.3 Version 3: heal

| ID | The system must... | Priority | How to check it |
|---|---|---|---|
| F20 | Save each incident as a replay pack | Must | A pack reproduces the same verdict on another machine |
| F21 | Propose a fix from the approved list as a pull request | Must | A renamed field produces a mapping change |
| F22 | Block a fix unless the replay gate passes | Must | A fix that raises the alert limit is rejected |
| F23 | Release a new model to a small share of accounts first | Must | 10% of accounts get the new model, always the same ones |
| F24 | Roll back by itself when the new model behaves badly | Should | An injected bad model returns to the old version |
| F25 | Score the affected payments again after a repair | Must | Corrected scores replace wrong ones, and both stay in history |
| F26 | Write a plain-language summary with an LLM | Could | The summary contains only values from the evidence record |

### 6.4 Version 4: case study

| ID | The system must... | Priority | How to check it |
|---|---|---|---|
| F33 | Check the alerts that remain after a confirmed bad release, and compare them with chance | Must | M3 reports both causes in every strength |
| F34 | Answer "unknown" when too few alerts are left | Must | Four alerts give "too few to tell" |
| F35 | Seal each incident record so that a later change shows | Must | The five tamper attacks are caught |
| F36 | Need two people to approve a fix | Must | One stolen key is not enough |
| F37 | Measure hidden attacks on IBM's HI-Small, with pass marks fixed before the run | Must | `evaluation/results/network_test.csv` exists. Done on 31 December 2026, all pass marks met. |

Not connected yet: the live classifier service does not replay releases, so F33 works offline and in the console's simulator. Incident records are sealed by the library and not yet by a service.

### 6.5 Not scheduled

| ID | The system must... | Priority | How to check it |
|---|---|---|---|
| F32 | Explain the project on a public intro page that follows [the design system](DESIGN_SYSTEM.md) | Could | The page passes the checks in the design system |

F32 has no hours in the plan. The owner asked for it on 27 December 2026. It is published without the console.

## 7. Non-functional requirements

| ID | Quality | Requirement | How to check it |
|---|---|---|---|
| N1 | Speed | Score 1,500 events per second on your machine | Load test for 10 minutes |
| N2 | Delay | 95% of events scored within 2 seconds | Compare Kafka and score timestamps |
| N3 | Recovery | No lost events if a service is killed | Kill it mid-run and compare counts |
| N4 | Repeatability | Same seed gives the same offline result | Run twice and compare files |
| N5 | Gate time | The replay gate finishes within 15 minutes | Read the workflow duration |
| N6 | Security | No passwords in Git, no label in live topics | Secret scan and a schema test |
| N7 | Traceability | Any verdict or fix leads back to its raw evidence | Follow one incident by ID |
| N8 | Test quality | Core library has at least 80% test coverage | Coverage report in GitHub Actions |
| N9 | Least power | The fix bot cannot merge, deploy or edit workflows | Try each action with its token |
| N10 | Alert safety | An outage of the alert service never stops detection | Block the alert service and check that incidents still open |

## 8. Key flows and acceptance criteria

### 8.1 A fault during an attack

This is the main scenario. If only one thing works, it must be this.

- **Given** normal traffic, a running attack, and an upstream change that renames `pay_currency` to `currency_paid`
- **When** the invalid rate and the alert rate rise
- **Then** exactly one incident opens
- **And** its verdict is "Pipeline fault and possible attack"
- **And** it lists `invalid_rate` and `top_account_share` as reasons
- **And** one P1 alert reaches the fraud team with a link to the incident

### 8.2 A sales rush

- **Given** three times the normal traffic with the usual share of alerts
- **When** the alert count passes its limit
- **Then** the verdict is "Sales rush" with priority P4, and nobody is called

### 8.3 Evidence is missing

- **Given** Elasticsearch is stopped
- **When** an incident opens
- **Then** the incident still gets a verdict from the other evidence
- **And** the log row shows "Missing", not 0

### 8.4 The verdict changes

- **Given** a preliminary verdict is on screen
- **When** the dbt result arrives and changes it
- **Then** the page updates without a reload, the stage becomes "final", and no second alert is created

### 8.5 A harmful fix (version 3)

- **Given** a pull request that raises the alert limit so the spike disappears
- **When** the replay gate runs
- **Then** the check `attack_still_found` fails and GitHub blocks the merge

## 9. Scope

| In scope | Out of scope |
|---|---|
| Public synthetic data | Real customer or bank data |
| Four causes, mixed cases and "undetermined" | Blocking accounts automatically |
| Fixes proposed as pull requests | Merging a fix without a human |
| GitHub Actions for testing and release | Argo CD (kept as a later option) |
| On-call alerts through Jira Service Management | Opsgenie itself (closed to new users) |
| Browser tests with Playwright | Selenium, and testing on many browsers |
| A local Kubernetes cluster (Kind) | High availability across data centres |
| Technical repairs from a fixed list | Free-form changes written by an AI |

## 10. Release plan

| Release | What a user gets | Epics | Hours | Target |
|---|---|---|---|---|
| 1.0 Detect | A named cause with reasons, a console and on-call alerts | E1 to E11 | 252 | 18 Jul 2027 |
| 2.0 Explain | The failing step, and confirmed or cleared releases | E12 to E15 | 120 | 24 Oct 2027 |
| 3.0 Heal | Tested repairs behind the replay gate | E16 to E20 | 130 | 30 Jan 2028 |

The dates assume 9 hours a week from 4 January 2027 and do not include the 6-week buffer.

A release is ready when every Must requirement in it passes its check, the scenarios for that release pass in [Testing](TESTING.md), and its goals are measured and written down, including the ones that were missed.

## 11. Assumptions and limits

- The payments are synthetic, and the incidents are the ones we thought of. Good results here do not prove that it works in a real bank.
- The gate knows which payments belong to the attack because the injector created them. A real company would not have that answer and would replay known past attacks instead.
- One person is the builder, reviewer and on-call contact, so approval here shows the process. It is not a second opinion.

## 12. Open decisions

| # | Decision | Needed before | Recommendation |
|---|---|---|---|
| D1 | Should this repository be public? It is private today. | Task 7.1 | Make it public. The approval step and the free, larger GitHub machines in the plan depend on it. See [Security](SECURITY.md#public-or-private). |
| D2 | Will HI-Medium fit on the machine? | Task 11.4 | Measure disk and memory with HI-Small first |
| D3 | Who is the second contact for alerts? | Task 10.2 | A second email address of your own |
