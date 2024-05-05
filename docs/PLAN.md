# Palamedes: project plan and build guide

*Detect, explain and safely repair a payments pipeline, without hiding an attack*

| Field | Details |
|---|---|
| Project type | Personal project, one developer |
| Domain | Financial payments |
| Main tools | Kafka, Flink, PostgreSQL, dbt, Airflow, ELK, Kubernetes, GitHub Actions, Jira Service Management, Playwright |
| Planned effort | 502 hours, about 56 weeks plus 6 weeks of buffer |
| Version of this plan | 2.0, 25 December 2026 |

> **How this file relates to the others.** This is the full background and build guide. The shorter documents beside it are the working rules: [PRD](PRD.md), [Architecture](ARCHITECTURE.md), [Database](DATABASE.md), [Security](SECURITY.md), [Code style](CODE_STYLE.md), [Testing](TESTING.md), [Design system](DESIGN_SYSTEM.md) and [Agent guide](AGENTS.md). If they disagree with this file, follow them.
>
> **The repository is private today.** The release design in Section 6.4 needs it to be public before Stage 7. See [Security](SECURITY.md#public-or-private).

## 1. Read this first

> **This document in one minute.** Palamedes is a streaming payments platform that looks after itself. When fraud alerts suddenly jump, it finds out why, writes a fix, proves the fix on a replay of the same incident, and releases it through GitHub Actions after you approve. The right person is called through Jira Service Management, and Playwright tests the whole flow in a real browser.

The project is built in three releases. **Version 1 detects** the problem and names the cause. **Version 2 explains** it by finding the exact failing step and checking recent releases. **Version 3 heals** it with a tested fix. Each release is a finished project by itself.

It starts by repeating two published papers. The first gives the data and the fraud model \[1\]. The second gives a way to notice that model scores have shifted before anyone knows which payments were truly bad \[2\].

The plan is 502 hours for one person. At 9 hours a week that is about 56 weeks, plus 6 weeks of buffer.

> **The signature feature: the incident replay gate.** Every incident is saved as a small replay pack. A fix can only be merged if GitHub Actions replays that incident and shows three things: the problem is gone, any real attack is still detected, and all older incidents still pass.

**Table 1.** How to use this document

| If you want to... | Go to |
|---|---|
| Understand the idea | Sections 2 to 4 |
| Know exactly what must be built | Section 5 (requirements) |
| See how the parts connect | Sections 6 and 7 |
| Start building | Section 9 (stage-by-stage guide) |
| Plan your weeks | Sections 8 and 10 |
| Prove that it works | Section 11 |
| Look up a word | Appendix A (glossary) |

### 1.1 Why it is called Palamedes

In Greek myth, Odysseus pretended to be mad so that he would not have to join the Trojan War. He ploughed his field in a senseless way to convince the visitors. Palamedes doubted the act and placed Odysseus's baby son in front of the plough. Odysseus turned aside at once, which proved that he was sane. The Roman writer Hyginus tells this version in his Fabulae (section 95).

The project works the same way. A spike in alerts can look like one thing and be another, so the system does not trust the first appearance. It brings in a second kind of evidence that exposes the real cause.

## 2. Background and problem

### 2.1 The situation

A payment company scores each transaction with a fraud model. Scores above a limit become alerts, and people review those alerts. One morning the alert count is five times higher than yesterday. Someone has to decide what to do, and the right action depends on the cause.

**Table 2.** One symptom, four causes

| Cause | What happened | Right action |
|---|---|---|
| Attack | A group is moving money through many accounts | Block the accounts and investigate |
| Sales rush | A festival or payday brought more normal payments | Add reviewers, block nobody |
| Pipeline fault | Upstream data broke, or a service failed | Repair the data path and score again |
| Bad release | A new model, dbt change or setting went live | Roll it back |

A wrong guess is costly in every direction. Treating a bug as an attack blocks honest customers. Treating an attack as a bug lets the money leave.

### 2.2 Why this happens

- **True labels arrive late.** A payment is often confirmed as fraud only days or weeks later, so accuracy cannot be checked on the day of the spike.
- **The model trusts its input.** If a field is empty or in the wrong unit, the model still returns a score. It does not report that the input was broken.
- **The evidence is split.** Model scores, pipeline logs, data tests and release history sit in different tools. Nobody sees them on one timeline.
- **Alarms say "something changed", not why.** A bug and an attack can move the same numbers in the same direction.
- **Quick fixes are risky.** Raising the alert limit makes the spike disappear, and it can hide a real attack at the same time.

A 2026 study of sensor data supports the fourth point. It argues that some causes look identical on a single channel, and can only be separated by bringing in outside information \[3\]. Here the outside information is the pipeline's own evidence.

### 2.3 Problem statement

> **Problem statement.** When fraud alerts change suddenly, teams cannot quickly tell an attack, a sales rush, a pipeline fault and a bad release apart, because confirmed labels arrive late and the evidence is spread over separate tools. Repairs made under pressure can also hide a real attack. This project will build a system that detects the change without labels, names the cause with reasons, proposes a fix, and allows that fix only after a replay proves that it solves the problem and keeps attack detection intact.

### 2.4 The questions to answer

1. **Diagnosis:** does adding pipeline and release evidence to score drift identify the cause better than score drift alone?
2. **Repair:** can a broken pipeline be repaired during a live attack without hiding that attack?

**What would prove the ideas wrong:** if simple rules do as well as the full system, or if the replay gate lets harmful fixes through as often as ordinary tests do, the matching idea has failed. Report that result honestly.

## 3. What the papers give us

### 3.1 Paper 1: AMLworld (data and model)

IBM researchers built a generator that simulates banks, people and companies, including criminals who move money in known patterns. Because the world is simulated, every laundering transaction is labelled \[1\]. The smaller "HI" (higher illicit rate) sets are the ones used here.

**Table 3.** Datasets used in this project, figures from the paper

| Dataset | Days | Transactions | Use here |
|---|---|---|---|
| HI-Small | 10 | 5 million | Development, baseline reproduction |
| HI-Medium | 16 | 32 million | Final evaluation, if your machine can hold it |

**Table 4.** Published F1 scores on HI-Small (minority class, percent)

| Model | F1 | Role here |
|---|---|---|
| GIN | 28.70 | Reference only |
| GIN + edge updates | 47.73 | Reference only |
| PNA | 56.77 | Reference only |
| Graph features + LightGBM | 62.86 | Backup model |
| Graph features + XGBoost | 63.23 | Reproduction target |

Tree models with graph features did as well as or better than the neural networks on this set, and they run on a normal laptop. That is why the plan uses XGBoost.

> **Why accuracy is the wrong measure.** About 1 transaction in 981 is laundering in HI-Small. A model that always answers "not laundering" is about 99.9% accurate and completely useless. Use F1, precision and recall on the laundering class.

### 3.2 Paper 2: SAMM (drift detection)

SAMM comes from Feedzai, a company that builds payment-fraud systems \[2\]. It works in four steps:

1. Keep two moving windows of model scores: the newest events (target) and the events just before them (reference).
2. Measure how different the two score histograms are, using Jensen-Shannon divergence. Zero means identical.
3. Raise an alarm when that number goes above a limit learned from its own history, normally the 95th percentile.
4. Train a small model to separate the two windows. The features it relies on explain what changed.

It never needs confirmed labels, which is exactly the situation in our problem.

**Table 5.** SAMM limits named by its authors, and our response

| Limit in the paper | What this project does |
|---|---|
| The limit is fixed when the model or pattern changes | Reset and relearn after a known model release |
| Daily and weekly patterns are not handled | Add a second reference window: the same hour on earlier days |
| No true labels for alarms, so experts rated them | Inject incidents ourselves, so the cause is known |
| It explains which features moved, not the operational cause | Add pipeline evidence and a cause classifier |

### 3.3 What is new here

**Table 6.** Scope of each piece of work

| Ability | AMLworld | SAMM | This project |
|---|---|---|---|
| Labelled transaction data | Yes | No | Reused |
| Fraud scoring model | Yes | Assumed | Reproduced |
| Drift alarm without labels | No | Yes | Reproduced |
| Names the cause and is scored on it | No | No | **New** |
| Checks a release by replaying the older version | No | No | **New** |
| Blocks a fix that weakens attack detection | No | No | **New** |

Some honest limits on that claim. The sensor study \[3\] already separates similar causes in another field. Replaying real traffic to test a system is also an established idea. The part to defend is the combination: a repair is judged on whether it **keeps attack evidence**, as well as on whether the error goes away. The search was not exhaustive, so check again before calling anything "first" in public.

A 2026 paper describes a self-healing design for data pipelines but reports no measurements, and names recovery time and repair precision as future work \[4\]. Version 3 can supply numbers of that kind for one setting.

Two more papers shape the safety rules. One shows that attackers can plant misleading text in logs to steer an automated operations agent \[5\]. Another tested log-based diagnosis, could not detect faults whose only symptom was missing evidence, and had to correct an earlier version because answers had leaked into the evidence \[6\].

## 4. Goals, users and scope

### 4.1 Goals and success measures

These are targets chosen for this project. They are not results.

**Table 7.** Success measures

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

### 4.2 Users and their needs

**Table 8.** User stories

| User | Story |
|---|---|
| Fraud analyst | As an analyst, I want to know if a spike is real, so that I do not block honest customers. |
| Data engineer | As a data engineer, I want the failing step and a tested fix, so that I can review instead of searching logs. |
| Risk manager | As a manager, I want proof that a repair did not weaken fraud detection, so that I can approve it. |
| You, the builder | As the developer, I want to replay any incident, so that I can test a change fairly. |

### 4.3 In scope and out of scope

**Table 9.** Scope boundary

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

## 5. Requirements

Priority uses MoSCoW: **Must** (the release fails without it), **Should** (important, can wait), **Could** (nice to have). Every requirement has a test you can run.

### 5.1 Version 1: detect

**Table 10.** Functional requirements for version 1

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

### 5.2 Version 2: explain

**Table 11.** Functional requirements for version 2

| ID | The system must... | Priority | How to check it |
|---|---|---|---|
| F14 | Compute features and scores in Flink with safe recovery | Must | Killing a task manager loses and repeats no scores |
| F15 | Trace one payment through every service | Must | One trace ID shows all steps |
| F16 | Rank the most likely failing step | Must | The injected step appears in the ranked list |
| F17 | Notice when expected data or logs do not arrive | Must | Stopping a log shipper raises a missing-signal flag |
| F18 | Record every release as evidence | Must | A deployment appears on the incident timeline |
| F19 | Test a suspect release by replaying events on the older version | Must | A bad model is confirmed, an innocent release is not |

### 5.3 Version 3: heal

**Table 12.** Functional requirements for version 3

| ID | The system must... | Priority | How to check it |
|---|---|---|---|
| F20 | Save each incident as a replay pack | Must | A pack reproduces the same verdict on another machine |
| F21 | Propose a fix from the approved list as a pull request | Must | A renamed field produces a mapping change |
| F22 | Block a fix unless the replay gate passes | Must | A fix that raises the alert limit is rejected |
| F23 | Release a new model to a small share of accounts first | Must | 10% of accounts get the new model, always the same ones |
| F24 | Roll back by itself when the new model behaves badly | Should | An injected bad model returns to the old version |
| F25 | Score the affected payments again after a repair | Must | Corrected scores replace wrong ones, and both stay in history |
| F26 | Write a plain-language summary with an LLM | Could | The summary contains only values from the evidence record |

### 5.4 Non-functional requirements

**Table 13.** Non-functional requirements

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

The 1,500 events per second figure comes from the data. HI-Medium averages about 2 million transactions a day, or 23 a second. At 60 times normal speed that is close to 1,400 a second.

## 6. System design

### 6.1 The whole picture

```mermaid
flowchart LR
    subgraph Stream
        R[Replayer] --> RAW([tx.raw])
        I[Incident injector] --> RAW
        RAW --> V[Validator]
        V --> VALID([tx.valid])
        V --> DLQ([tx.dlq])
        VALID --> S[Scorer]
        S --> SCORED([tx.scored])
    end
    subgraph Store
        SCORED --> SINK[Sink]
        VALID --> SINK
        SINK --> PG[(PostgreSQL)]
        PG <--> DBT[dbt and Airflow]
        LOGS[Service logs] --> ELK[(Elasticsearch)]
    end
    subgraph Diagnose
        SCORED --> D[Drift detector]
        D --> E[Evidence collector]
        DLQ --> E
        PG --> E
        ELK --> E
        E --> C[Cause classifier]
    end
    subgraph People
        C --> N[Notifier] --> J[Jira Service Management]
        C --> W[Console]
    end
    subgraph Repair
        C --> B[Fix bot] --> PR[Pull request]
        PR --> G{Replay gate}
        G -->|passes| H[Human approval]
        H --> K[Release to Kind]
    end
    K -.->|release record| E
```

*Figure 1. The whole system*

The system is a loop. Payments, warehouse tests, logs and releases become evidence. Evidence becomes a verdict. A technical verdict becomes a proposed fix, and GitHub Actions decides whether that fix may go back into the platform.

### 6.2 What each tool does and why

**Table 14.** Technology choices

| Tool | From | Job | Why this one |
|---|---|---|---|
| Python 3 | V1 | Core library and services | One language for model, detector and tools |
| Kafka (KRaft mode) | V1 | Moves events between services | Replay and consumer lag are both needed |
| PostgreSQL | V1 | Warehouse and incident store | Light and enough for this data size |
| dbt Core and Airflow | V1 | Build, test and schedule tables | Test results are direct pipeline evidence |
| Elasticsearch, Logstash, Kibana, Filebeat | V1 | Collect, store and show logs | Central to the cause analysis |
| XGBoost | V1 | Fraud scoring | Best published result on HI-Small in the paper |
| GitHub Actions | V1 | Test, build, approve and release | Free for public repositories, with built-in approval |
| Kind and Kustomize | V1 | Local Kubernetes and its settings | Same commands as a real cluster |
| FastAPI with HTML templates | V1 | Palamedes Console | Small, Python only, easy to test |
| Jira Service Management (free plan) | V1 | On-call alerts and escalation | The official successor to Opsgenie |
| Playwright with pytest | V1 | Browser and full-flow tests | Waits by itself and records a trace of failures |
| Flink | V2 | Features and scoring at scale | State, event time and recovery are built in |
| OpenTelemetry | V2 | Traces across services | Shows the path of one payment |
| Chaos Mesh | V3 | Breaks things on purpose | Works inside Kubernetes |

Pin an exact version for every image and action on day one. Do not use the `latest` tag, because a silent upgrade can change your results.

### 6.3 Two tool decisions: alerts and browser tests

**Opsgenie is replaced by Jira Service Management.** Atlassian no longer accepts new Opsgenie sign-ups \[7\]. Its pages have given 5 April 2027 as the shutdown date, and a December 2026 report says this moved to 15 December 2027 \[8\]. Either date falls during or soon after this project. Atlassian moved the same alert, schedule and escalation features into Jira Service Management, which has a free plan for up to 3 agents \[9\].

**Table 15.** Alert tools compared

| Option | Good | Bad |
|---|---|---|
| Opsgenie | You already know the name | No new accounts, and it is shutting down |
| **Jira Service Management (chosen)** | Free for 3 agents, with schedules and escalation | Phone calls and heartbeat checks need a paid plan |
| GoAlert, self-hosted | Free and open source | One more service to run and secure |

All alert code sits behind one small interface, so changing the provider later means writing one new adapter.

**Playwright is chosen over Selenium.** Pages in this project change by themselves as evidence arrives, which is where browser tests usually become unreliable.

**Table 16.** Browser test tools compared

| Point | Playwright | Selenium |
|---|---|---|
| Waiting for the page | Waits for elements by default \[10\] | You write explicit waits for each condition \[11\] |
| Finding out why a test failed | Trace viewer shows each step after the run | Needs extra tools or screenshots |
| Best reason to choose it | New project, one team, Python | Existing test suites, or very wide browser coverage |

Do not use both. Two browser tools double the upkeep and test nothing extra.

### 6.4 Release design with GitHub Actions

GitHub Actions replaces Argo CD in this plan. These were the options:

**Table 17.** Ways to deploy without Argo CD

| Option | Good | Bad |
|---|---|---|
| GitHub's machine deploys to a cloud cluster | Simple workflow | Needs a paid cluster that is reachable from the internet |
| Your laptop runs a runner for the public repository | Free and local | Unsafe: a stranger's pull request could run code on your laptop |
| **Two repositories (chosen)** | Free, local and safe | One extra repository to maintain |

The chosen design works like this:

1. **`palamedes`** is public. It holds the code. GitHub's own machines run tests, build images and run the replay gate.
2. You merge a change, and then approve a "production" step in the same repository.
3. That step sends a signal to **`palamedes-deploy`**, a private repository that holds only Kubernetes settings.
4. A runner on your laptop, connected only to the private repository, applies the change to Kind, waits for health checks, and rolls back if they fail.

**Table 18.** GitHub rules that led to this design (checked December 2026)

| Rule | Effect on the plan |
|---|---|
| Standard runners are free for public repositories: 4 CPUs, 16 GB of memory, 14 GB of disk \[12\] | The gate can run Kafka and Postgres, but not the full ELK stack |
| On Free, Pro and Team plans, required reviewers work only on public repositories \[13\] | The approval step stays in the public repository |
| GitHub warns against self-hosted runners on public repositories \[14\] | The laptop runner serves only the private repository |
| A pull request opened with the default workflow token waits for approval before its checks run \[15\] | The fix bot uses its own GitHub App token |

As the only developer, leave "prevent self-review" switched off, or you cannot approve your own release.

**If you add Argo CD later,** point it at `palamedes-deploy` and switch off the laptop runner. Nothing else has to change.

### 6.5 Component plan

Every component has one job, a health signal, and a known way to fail. "Checked by" names the main automated test.

**Table 19.** Data and scoring components

| Component | Job | Health signal | If it fails | Checked by |
|---|---|---|---|---|
| Replayer | Sends stored payments in time order | Events per second | Stream stops; restart from the last offset | Integration |
| Validator | Checks the schema and counts bad or repeated events | Invalid and duplicate rate | Events wait in Kafka | Contract |
| Scorer | Computes features and fraud scores | Delay and lag | Lag grows; no scores are lost | Unit, load |
| Sink | Writes payments and scores to Postgres | Rows per minute | Retries; duplicates are ignored | Failure |
| Postgres | Stores payments, scores, incidents and repairs | Connections and disk | Sink waits; Kafka keeps the events | Failure |
| dbt and Airflow | Build and test tables | Last successful run | Verdict stays preliminary | Data |

**Table 20.** Detection and people components

| Component | Job | Health signal | If it fails | Checked by |
|---|---|---|---|---|
| Drift detector | Compares new scores with recent ones | Signal value every minute | Other triggers still open incidents | Unit |
| Log path (Filebeat to Kibana) | Collects and shows logs | Log lines per service | Log evidence is marked missing, not zero | Integration |
| Evidence collector | Joins all signals for one window | Records per hour | Incident stays open as undetermined | Integration |
| Cause classifier | Names the cause with reasons | Verdicts per incident | Rules take over from the model | Unit |
| Notifier | Creates, updates and closes alerts | Queue length | Alerts wait in a queue and are retried | Alert tests |
| Palamedes Console | Shows incidents, evidence and links | Page response time | Alerts still carry the main facts | Playwright |
| Watchdog | Checks that Palamedes itself is alive | Its own log | Weekly manual check | Failure |

**Table 21.** Explain, repair and release components

| Component | Job | Health signal | If it fails | Checked by |
|---|---|---|---|---|
| GitHub Actions (public) | Tests, builds and asks for approval | Workflow results | Nothing is released | Workflow |
| Deploy runner (private) | Applies releases to Kind and rolls back | Last deployment | Old version keeps running | Workflow |
| Flink job | Features and scores at scale | Checkpoint age | Restarts from the last checkpoint | Failure |
| Dependency graph | Ranks the likely failing step | Age of the graph | Verdict is shown without a step | Unit |
| Counterfactual replay | Tests a suspect release | Run time | Release stays a suspect | Unit |
| Fix bot | Opens a pull request from a template | Open pull requests | Human writes the fix | Repair tests |
| Replay gate | Accepts or blocks a fix | Gate minutes | Fix cannot be merged | Bad-fix tests |

"Missing" and "zero" must be stored differently. If Elasticsearch is down, the error count is unknown. Writing it as zero would hide a fault.

### 6.6 One incident from start to finish

This walk-through is also the main Playwright scenario. A field is renamed while an attack is running.

**Table 22.** The full flow, with the check at each step

| Step | What happens | Component | What the test confirms |
|---|---|---|---|
| 1 | Payments arrive with `currency_paid` in place of `pay_currency` | Injector, Kafka | A truth row exists |
| 2 | The invalid rate and alert rate rise | Validator, scorer | Both values pass their limits |
| 3 | One incident opens | Drift detector, collector | Exactly one incident |
| 4 | The verdict is "pipeline fault and possible attack" | Classifier | The text appears in the console |
| 5 | A P1 alert reaches the fraud team with a link | Notifier | One alert, correct team and priority |
| 6 | You open the link and see the evidence | Console | Evidence rows and Kibana link work |
| 7 | You accept the alert | Jira Service Management | The console shows who accepted it |
| 8 | A mapping fix is proposed (version 3) | Fix bot | The console links to the pull request |
| 9 | The incident is replayed with the fix | Replay gate | All four checks pass |
| 10 | You merge and approve the release | GitHub Actions | No release happens before approval |
| 11 | The new version starts and passes a smoke test | Deploy runner | The version number in the console changes |
| 12 | Affected payments are scored again | Scorer | Second revisions exist |
| 13 | The incident and the alert close | Classifier, notifier | Both show as closed, and the attack is still listed |

Steps 1 to 7 and 13 work in version 1. Steps 8 to 12 are added in version 3. Until then you make the repair by hand.

### 6.7 Alert design

**Table 23.** Who is told, and how urgently

| Verdict | Team | Priority | If nobody accepts | Closes when |
|---|---|---|---|---|
| Attack, or any verdict with a possible attack | Fraud | P1 | Second contact after 5 minutes | An analyst closes it |
| Pipeline fault | Data | P2 | Second contact after 15 minutes | Two calm windows |
| Bad release | Data | P2 | Second contact after 15 minutes | Two calm windows |
| Undetermined | Fraud | P3 | No escalation | Two calm windows |
| Sales rush | Fraud | P4 | No escalation | Two calm windows |

For a personal project, create the two teams with yourself in both, and use a second email address as the second contact.

```python
import json
import urllib.request

ROUTES = {                     # verdict -> (team, priority)
    "attack": ("fraud", "P1"),
    "pipeline_fault": ("data", "P2"),
    "bad_release": ("data", "P2"),
    "sales_rush": ("fraud", "P4"),
    "undetermined": ("fraud", "P3"),
}

def build_alert(incident, console_url):
    verdict = incident["verdict"]
    possible_attack = verdict.endswith("_and_possible_attack")
    team, priority = ROUTES[verdict.replace("_and_possible_attack", "")]
    if possible_attack:        # an attack is never downgraded
        team, priority = "fraud", "P1"
    return {
        "message": f"Palamedes: {verdict.replace('_', ' ')}"[:130],
        "alias": incident["incident_id"],       # same incident = same alert
        "priority": priority,
        "tags": [team, incident["stage"]],
        "details": {"console": f"{console_url}/incidents/{incident['incident_id']}",
                    "reasons": ", ".join(incident["reasons"])},
    }

def send(alert, base_url, api_key, timeout=5):
    request = urllib.request.Request(
        f"{base_url}/v2/alerts", data=json.dumps(alert).encode(), method="POST",
        headers={"Content-Type": "application/json",
                 "Authorization": f"GenieKey {api_key}"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.status
```

The `alias` is the incident ID. Sending the same alias again updates the open alert and does not create a new one. Take the exact address and header from your integration page when you set it up, because they come from Atlassian and can change.

Four more rules keep alerts dependable:

- **Queue first.** Write the alert to a table in the same database transaction as the incident, then send it. A network failure then causes a delay, not a lost alert.
- **Ask for the status.** Your laptop is not reachable from the internet, so read the alert status every 30 seconds and do not wait for a webhook.
- **Never send payment details.** Send the verdict, reasons and link only.
- **Watch the watcher.** Heartbeat checks are a paid feature, so run a small separate script that sends an alert if Palamedes has been silent for 10 minutes.

### 6.8 Palamedes Console

The console is a small web page for people. Kibana stays the tool for searching logs.

**Table 24.** Console pages

| Page | Shows | Actions |
|---|---|---|
| Incidents | Status, verdict, priority, start time, who accepted it | Filter and open |
| Incident detail | Timeline, evidence with reasons, failing step, alert status | Open logs, open pull request, mark verdict right or wrong |
| Repair (version 3) | Before and after results of the four gate checks | Open GitHub to approve |
| System | Running versions and the health signal of each component | None |

Approval happens only in GitHub. The console links to it and has no approve button, so there is a single place where a release can be allowed. Give important elements a `data-testid`, so that a design change does not break the tests.

### 6.9 Kafka topics

**Table 25.** Topics

| Topic | Written by | Content |
|---|---|---|
| `tx.raw` | Replayer | Every event, including injected ones. Never the label. |
| `tx.valid` | Validator | Events that passed the schema check |
| `tx.dlq` | Validator | Rejected events with the reason (dead-letter queue) |
| `tx.scored` | Scorer | Event ID, score, alert flag, model version |
| `ops.logs` | Filebeat | JSON logs from all services |
| `ops.releases` | Deploy workflow | What was released, when, and which version it replaced |
| `ops.incidents` | Classifier | Incident opened, updated and closed |

Version 1 uses one partition for `tx.valid`, because graph features need events in order for both sender and receiver. Version 2 removes that limit in Flink: each payment is sent once under its sender and once under its receiver, features are computed for both, and the two halves are joined by event ID.

### 6.10 Event format

```json
{
  "event_id": "6f1c2a34-0b51-4c0e-9a55-2f6f0c1d7e10",
  "schema_version": 1,
  "event_time": "2022-09-06T10:14:00Z",
  "from_bank": "070",
  "from_account": "100428660",
  "to_bank": "1124",
  "to_account": "800825340",
  "amount_paid": "389769.39",
  "pay_currency": "US Dollar",
  "amount_received": "389769.39",
  "receiving_currency": "US Dollar",
  "pay_format": "Cheque"
}
```

Money is sent as text because floating-point numbers lose cents. The `Is Laundering` column stays in a separate file and never enters Kafka.

### 6.11 Database

The tables, columns, roles and queries are in [DATABASE.md](DATABASE.md), which is the source of truth.

### 6.12 The two clocks

This detail causes more confusion than any other, so settle it early. The replay runs 60 times faster than real time.

**Table 26.** Simulated time and wall-clock time at 60x

| Action | Simulated time | Your clock |
|---|---|---|
| One day of payments | 24 hours | 24 minutes |
| Target window | 1 hour | 1 minute |
| Reference window | 6 hours | 6 minutes |
| dbt run | Every 5 hours | Every 5 minutes |

A dbt run needs real seconds to start, so it cannot follow every simulated minute. This is why verdicts come in two stages. Fast evidence gives a **preliminary** verdict, and dbt results later make it **final**. Every record must store event time, and log records must store wall-clock time as well.

## 7. How the core logic works

### 7.1 Step A: score drift

SAMM uses a target of about half a day and a reference of about 3 days. HI-Small covers only 10 days, and most of those are needed for training. So this project keeps the 1 to 6 proportion and uses 1 hour and 6 hours. Test other sizes in Stage 5 and report the effect.

```python
from collections import deque
import numpy as np

def make_edges(val_scores):
    """Bin edges from validation scores, with extra bins in the high tail."""
    q = np.r_[np.linspace(0, 0.95, 20), 0.98, 0.99, 0.995, 0.999]
    return np.unique(np.quantile(val_scores, q))[1:]

def jsd(p_counts, q_counts):
    """Jensen-Shannon divergence: 0 = identical, ln(2) = fully different."""
    p, q = p_counts / p_counts.sum(), q_counts / q_counts.sum()
    m = (p + q) / 2
    def kl(a):
        k = a > 0
        return float(np.sum(a[k] * np.log(a[k] / m[k])))
    return (kl(p) + kl(q)) / 2

class ScoreDrift:
    def __init__(self, edges, n_t, n_r, pct=95, history=2000, every=200, hold=5):
        self.edges, self.n_t, self.n_r = edges, n_t, n_r
        self.t, self.r = deque(), deque()
        bins = len(edges) + 1
        self.ct, self.cr = np.zeros(bins), np.zeros(bins)
        self.past = deque(maxlen=history)      # recent signal values
        self.pct, self.every, self.hold = pct, every, hold
        self.seen = self.above = 0

    def update(self, score):
        """Feed one score. Returns (signal, threshold, alarm) or None."""
        b = int(np.searchsorted(self.edges, score, side="right"))
        self.t.append(b); self.ct[b] += 1
        if len(self.t) > self.n_t:             # oldest target event -> reference
            old = self.t.popleft(); self.ct[old] -= 1
            self.r.append(old); self.cr[old] += 1
        if len(self.r) > self.n_r:             # oldest reference event leaves
            self.cr[self.r.popleft()] -= 1
        self.seen += 1
        if len(self.r) < self.n_r or self.seen % self.every:
            return None
        s = jsd(self.ct, self.cr)
        if len(self.past) < 100:               # warm-up: learn normal values
            self.past.append(s)
            return s, None, False
        limit = float(np.percentile(self.past, self.pct))
        self.above = self.above + 1 if s > limit else 0
        if self.above == 0:                    # learn only from calm periods
            self.past.append(s)
        return s, limit, self.above >= self.hold
```

Three choices here differ from the paper, and your report should say so:

- **Tail bins.** Nearly all scores are close to zero, so equal-width bins would hide a change in the small group of high scores. These bins are finer at the top.
- **A simpler limit.** The paper has its own streaming method, SPEAR. This version uses a rolling percentile. Build this first, then add SPEAR as an improvement.
- **A hold rule.** With a 95th percentile limit, about 5% of normal readings are above it by design. Requiring five in a row removes most of those false alarms.

> **What has been checked.** This code was run on made-up scores with a shift added part-way through. It raised repeated alarms after shifts of 2% and 30%, and only a few without one. That shows the code runs and reacts. It says nothing about results on the real dataset.

### 7.2 Step B: explain the change

Train a small gradient-boosted model to separate the two windows: label the reference 0 and the target 1. Then read its feature importance. Follow the paper's settings: 50 trees with a maximum depth of 5.

Before training, remove features that simply rise with time, such as running totals or the timestamp. Otherwise the model separates the windows by time alone and explains nothing.

### 7.3 Step C: collect evidence

For each window, the collector writes one evidence record. Ratios compare the window with the same hour on earlier days.

**Table 27.** Evidence record

| Field | Source | From | Points towards |
|---|---|---|---|
| `score_jsd` | Drift detector | V1 | Any change |
| `alert_rate_ratio` | Scorer | V1 | Attack, fault or release |
| `volume_ratio` | Kafka counts | V1 | Sales rush |
| `mix_jsd` | Payment format and currency | V1 | Fault or attack |
| `top_account_share` | Alerts by account | V1 | Attack |
| `invalid_rate` | Validator | V1 | Fault |
| `duplicate_rate` | Validator | V1 | Fault |
| `lag_ratio` | Kafka consumer lag | V1 | Fault, sometimes rush |
| `error_ratio` | Elasticsearch | V1 | Fault |
| `dbt_failed` | dbt run results | V1 | Fault or release |
| `release_recent` | Release history | V1 | Release, only as a suspect |
| `missing_signal` | Heartbeat check | V2 | Silent fault |
| `alerts_removed` | Replay on the older version | V2 | Release, confirmed |

Alert **rate** and alert **count** are different. In a sales rush the count rises but the rate stays about the same. In an attack, a fault or a bad release the rate itself can rise.

In version 1 the last two fields are always `null`, with the reason `not_built`. Unknown is never stored as zero. A recent release is shown to the user but cannot be confirmed yet.

### 7.4 Step D: open an incident

SAMM alone is not enough of a trigger. Duplicated events, for example, can leave the shape of the scores unchanged. Open an incident when any of these is true:

- the drift alarm fires;
- the alert count is more than twice its usual level for that hour;
- the invalid or duplicate rate goes above 1%;
- an expected signal is missing (version 2).

Join triggers that occur within one target window into the same incident. Close it after two calm windows.

### 7.5 Step E: name the cause

```mermaid
flowchart TD
    A[Incident opens] --> B{Release confirmed by replay<br/>or fault evidence?}
    B -->|yes| C{Are the alerts focused<br/>on a few accounts?}
    C -->|yes| D[Technical cause<br/>and possible attack]
    C -->|no| E[Pipeline fault<br/>or bad release]
    B -->|no| F{Has the alert rate risen<br/>and are few accounts involved?}
    F -->|yes| G[Attack]
    F -->|no| H{Is volume high<br/>with a normal alert rate?}
    H -->|yes| I[Sales rush]
    H -->|no| J[Undetermined]
```

*Figure 2. How a cause is chosen*

Build it in two versions. The first is the set of rules in Figure 2. The second is a small trained classifier, such as logistic regression or a shallow XGBoost model, using the same evidence. If the trained version cannot beat the rules, keep the rules, because they are easier to explain.

```python
FAULT = {"invalid_rate": 0.01, "duplicate_rate": 0.01, "lag_ratio": 3.0,
         "error_ratio": 3.0, "dbt_failed": 1, "missing_signal": 1}

def at_least(e, field, limit):
    """An unknown value (None) is never treated as a measured zero."""
    return e[field] is not None and e[field] >= limit

def decide(e):
    """Rule baseline. e is one evidence record; returns (verdict, reasons)."""
    fault = [k for k, limit in FAULT.items() if at_least(e, k, limit)]
    # A recent release is only a suspect. It is confirmed when replaying the
    # same events on the previous version removes most of the extra alerts.
    release = bool(e["release_recent"]) and at_least(e, "alerts_removed", 0.8)
    few_accounts = at_least(e, "top_account_share", 0.30)
    rate_up = at_least(e, "alert_rate_ratio", 2.0)

    if release or fault:
        cause = "bad_release" if release else "pipeline_fault"
        reasons = (["alerts_removed"] if release else []) + fault
        if few_accounts:                      # never hide attack evidence
            return cause + "_and_possible_attack", reasons + ["top_account_share"]
        return cause, reasons
    if rate_up and few_accounts:
        return "attack", ["alert_rate_ratio", "top_account_share"]
    known = e["alert_rate_ratio"] is not None and e["top_account_share"] is not None
    if (known and at_least(e, "volume_ratio", 1.5)
            and e["alert_rate_ratio"] < 1.5 and not few_accounts):
        return "sales_rush", ["volume_ratio"]
    return "undetermined", []
```

The limits in this code are starting guesses. Tune them on development incidents only.

> **The most important safety rule.** A technical cause must never cancel attack evidence. A smart attacker could cause errors on purpose to hide behind them. When both appear, the verdict says so and a human checks it.

### 7.6 Step F: test a suspect release (version 2)

A release just before a spike is suspicious, but timing alone proves nothing. So the system runs a **counterfactual replay**: it takes the same payments and scores them again with the previous version.

- If most of the extra alerts disappear, the release caused them.
- If the alerts stay, the release is innocent and the search goes on.

Only the suspect part is changed: the model, the settings or the feature code. Everything else stays the same, otherwise the result cannot be trusted.

### 7.7 Step G: find the failing step (version 2)

Build a graph of the platform. The nodes are topics, services, tables, dbt models and releases. The links come from OpenTelemetry traces and from the dbt manifest file. When an incident opens:

1. Start at the place where the symptom appears.
2. Walk backwards along the links.
3. Mark each node as normal, unusual or silent for that time window.
4. Rank the earliest unusual or silent nodes first, because problems flow downstream.

Silent nodes matter. A stopped service writes no errors, so a system that reads only errors will miss it.

### 7.8 Step H: propose a fix (version 3)

Fixes come from a fixed list of templates. This keeps them small, reviewable and testable.

**Table 28.** Repair list

| ID | For | Repair | How it is applied |
|---|---|---|---|
| H1 | Bad model | Return to the previous model version | Pull request |
| H2 | Bad dbt change or setting | Revert that commit | Pull request |
| H3 | Renamed field | Add a mapping from the new name to the old one | Pull request |
| H4 | Wrong unit | Add a conversion for the affected time range | Pull request |
| H5 | Duplicates | Turn on content-based duplicate removal | Pull request |
| H6 | Slow or stopped service | Restart it or add a copy | Approved workflow run |
| H7 | Any repaired fault | Score the affected payments again | Approved workflow run |

> **What the system must never do.** It must not block accounts, merge its own changes, delete data, or raise the alert limit to make alerts disappear. The fix bot may only edit the mapping, settings, dbt and model-version files.

### 7.9 Step I: the incident replay gate (version 3)

```mermaid
flowchart LR
    P[Replay pack] --> A[Replay without the fix]
    P --> B[Replay with the fix]
    A --> C{Four checks}
    B --> C
    O[All older packs] --> C
    C -->|all pass| M[Merge is allowed]
    C -->|any fail| X[Merge is blocked]
```

*Figure 3. The incident replay gate*

A replay pack is a small folder that can recreate an incident: the time window, the injector recipe and seed, the model and settings versions, and the expected verdict. It stores the recipe instead of the raw payments, which keeps it small and avoids sharing dataset rows.

```python
def gate(before, after, past_packs):
    """before/after: results of replaying the incident without and with the fix."""
    checks = {
        "problem_is_gone": after["false_alerts"] <= 1.2 * before["normal_alerts"],
        "attack_still_found": after["attack_recall"] >= before["attack_recall"],
        "no_data_lost": after["events_out"] == after["events_in"],
        "old_incidents_pass": all(p["verdict"] == p["expected"] for p in past_packs),
    }
    return all(checks.values()), checks
```

The second check is what makes this project different. A normal test asks "did the error go away?". This gate also asks "**would we still catch the attacker?**". The answer is available because the injector knows which payments belong to the attack.

When the original incident has no attack, the gate adds a standard attack to the replay. Every fix is therefore tested against at least one attack.

The workflow file starts like this:

```yaml
name: replay-gate
on:
  pull_request:
permissions:
  contents: read
jobs:
  replay:
    runs-on: ubuntu-latest
    timeout-minutes: 30
    steps:
      - uses: actions/checkout@v4        # pin to a full commit SHA
      - run: docker compose --profile replay up -d --wait
      - run: python -m evaluation.gate --incident "$INCIDENT" --all-past-packs
        env:
          INCIDENT: ${{ github.head_ref }}
      - if: always()
        uses: actions/upload-artifact@v4
        with:
          name: replay-report
          path: reports/
```

This is a starting sketch. The checkout and upload versions are examples, so look up the current ones. Make this check **required** in the branch rules, otherwise a failed gate can still be merged.

### 7.10 Step J: release a model carefully (version 3)

1. **Shadow:** the new model scores every payment, but its results are only recorded.
2. **10%:** accounts are chosen by a hash of the account ID, so one account always sees the same model.
3. **100%:** the change completes if drift, alert rate and errors stay within limits.

At any stage, a failed check returns traffic to the old model. This runs inside the scorer with a settings value, so it needs no extra tool.

### 7.11 Where an LLM may be used

An LLM is optional and may do one thing: turn a finished evidence record into a readable summary. It must not choose the cause, write a fix, run commands or read raw log text. Log text can be written by an attacker \[5\], so pass only numbers and fixed field names.

## 8. Epics and tasks

An epic is a large piece of work with one clear result. Hours are rough estimates, because no speed data exists for you yet. After Epic 2, compare actual hours with the plan and adjust the rest.

**Table 29.** Epic summary

| Epic | Name | Result | Release | Hours |
|---|---|---|---|---|
| E1 | Foundation | A repeatable setup and understood data | 1 | 14 |
| E2 | Fraud model | A reproduced offline baseline | 1 | 22 |
| E3 | Streaming | Payments flow and are scored live | 1 | 23 |
| E4 | Warehouse and ELT | Tested tables and stored test results | 1 | 16 |
| E5 | Drift detection | SAMM reproduced and studied | 1 | 22 |
| E6 | Observability | Logs from every service in one place | 1 | 15 |
| E7 | GitHub Actions delivery | Approved changes reach Kind by themselves | 1 | 26 |
| E8 | Incident injector | Known incidents on demand | 1 | 20 |
| E9 | Cause analysis | One verdict with reasons per incident | 1 | 30 |
| E10 | Console and on-call alerts | The right person knows and can see why | 1 | 28 |
| E11 | Browser tests and version 1 | A proven, published first version | 1 | 36 |
| E12 | Flink stream | Scoring that scales and recovers | 2 | 34 |
| E13 | Tracing and dependency graph | The failing step is named | 2 | 36 |
| E14 | Bad-release check | Releases are confirmed or cleared | 2 | 34 |
| E15 | Version 2 release | Version 2 measured and published | 2 | 16 |
| E16 | Replay gate | Harmful fixes cannot be merged | 3 | 30 |
| E17 | Fix bot | Tested repairs arrive as pull requests | 3 | 34 |
| E18 | Careful model release | A bad model stops at 10% | 3 | 16 |
| E19 | Chaos tests | Behaviour under real failures is known | 3 | 18 |
| E20 | Final evaluation and version 3 | A complete, published project | 3 | 32 |
|   | **Total** |   | **1 to 3** | **502** |

Each task has its files, steps and finish check in [AGENTS.md](AGENTS.md#8-tasks). Version 1 takes 252 hours, version 2 takes 120 and version 3 takes 130. The exit check of the matching stage in Section 9 shows when an epic is finished.

### 8.1 Version 1 tasks

**Table 30.** Version 1 tasks in order

| Task | Epic | Work | Hours | Needs |
|---|---|---|---|---|
| 1.1 | Foundation | Create both repositories, folders and Makefile | 3 | - |
| 1.2 | Foundation | Write Compose core profile | 4 | 1.1 |
| 1.3 | Foundation | Download and profile HI-Small | 4 | 1.1 |
| 1.4 | Foundation | Set up tests and first workflow | 3 | 1.1 |
| 2.1 | Fraud model | Build time split and basic features | 4 | 1.3 |
| 2.2 | Fraud model | Build graph window features | 9 | 2.1 |
| 2.3 | Fraud model | Train, tune and test XGBoost | 7 | 2.2 |
| 2.4 | Fraud model | Save model with version and settings | 2 | 2.3 |
| 3.1 | Streaming | Write replayer with speed control | 4 | 1.2 |
| 3.2 | Streaming | Write validator and dead-letter topic | 4 | 3.1 |
| 3.3 | Streaming | Write scorer with shared features | 8 | 2.4, 3.2 |
| 3.4 | Streaming | Write safe Postgres sink | 4 | 3.2 |
| 3.5 | Streaming | Load and failure tests | 3 | 3.3, 3.4 |
| 4.1 | Warehouse and ELT | Create schemas and dbt models | 6 | 3.4 |
| 4.2 | Warehouse and ELT | Add dbt data tests | 4 | 4.1 |
| 4.3 | Warehouse and ELT | Schedule with Airflow and store results | 6 | 4.2 |
| 5.1 | Drift detection | Build divergence and window detector | 6 | 2.4 |
| 5.2 | Drift detection | Build explanation model | 5 | 5.1 |
| 5.3 | Drift detection | Compare windows, add seasonal reference | 7 | 5.1 |
| 5.4 | Drift detection | Run detector as a live service | 4 | 3.3, 5.1 |
| 6.1 | Observability | Add JSON logging to all services | 4 | 3.3 |
| 6.2 | Observability | Set up Filebeat, Logstash, Elasticsearch | 7 | 6.1 |
| 6.3 | Observability | Build pipeline health dashboard | 4 | 6.2 |
| 7.1 | GitHub Actions delivery | Write test and build workflows | 7 | 1.4 |
| 7.2 | GitHub Actions delivery | Write Kubernetes settings for services | 8 | 3.5 |
| 7.3 | GitHub Actions delivery | Set up private runner and deploy workflow | 6 | 7.2 |
| 7.4 | GitHub Actions delivery | Add approval, rollback and release record | 5 | 7.1, 7.3 |
| 8.1 | Incident injector | Build injector core and truth table | 5 | 3.1 |
| 8.2 | Incident injector | Add attack and rush recipes | 7 | 8.1 |
| 8.3 | Incident injector | Add fault and mixed recipes | 8 | 8.1 |
| 9.1 | Cause analysis | Build evidence collector | 8 | 4.3, 5.2, 6.2 |
| 9.2 | Cause analysis | Build trigger and grouping | 5 | 9.1 |
| 9.3 | Cause analysis | Add rules and trained classifier | 8 | 8.3, 9.2 |
| 9.4 | Cause analysis | Add two verdict stages and first replay packs | 9 | 9.3 |
| 10.1 | Console and on-call alerts | Build console pages | 12 | 9.4 |
| 10.2 | Console and on-call alerts | Set up Jira Service Management teams and rules | 3 | - |
| 10.3 | Console and on-call alerts | Write alert queue and notifier | 7 | 9.4, 10.2 |
| 10.4 | Console and on-call alerts | Add status reading, watchdog and fake server | 6 | 10.3 |
| 11.1 | Browser tests and version 1 | Set up Playwright and main scenario | 8 | 10.4 |
| 11.2 | Browser tests and version 1 | Add scenarios S2 to S8 | 9 | 11.1 |
| 11.3 | Browser tests and version 1 | Connect tests to all workflows | 5 | 7.4, 11.1 |
| 11.4 | Browser tests and version 1 | Run evaluation and publish 1.0 | 14 | 9.4, 11.3 |

### 8.2 Version 2 tasks

**Table 31.** Version 2 tasks in order

| Task | Epic | Work | Hours | Needs |
|---|---|---|---|---|
| 12.1 | Flink stream | Learn Flink with a small job | 8 | 3.3 |
| 12.2 | Flink stream | Build two-sided features and join | 14 | 12.1 |
| 12.3 | Flink stream | Add checkpoints and safe output | 7 | 12.2 |
| 12.4 | Flink stream | Compare with Python and load test | 5 | 12.3 |
| 13.1 | Tracing and dependency graph | Add tracing to all services | 9 | 6.2 |
| 13.2 | Tracing and dependency graph | Build graph from traces and dbt | 10 | 13.1 |
| 13.3 | Tracing and dependency graph | Add heartbeats and silent-fault recipe | 7 | 13.2 |
| 13.4 | Tracing and dependency graph | Write and test step ranking | 10 | 13.3 |
| 14.1 | Bad-release check | Add releases to evidence and timeline | 6 | 7.4, 9.1 |
| 14.2 | Bad-release check | Build counterfactual replay | 14 | 9.4 |
| 14.3 | Bad-release check | Add release recipes D1 to D4 and M3 | 8 | 8.3 |
| 14.4 | Bad-release check | Test guilty and innocent releases | 6 | 14.2, 14.3 |
| 15.1 | Version 2 release | Run evaluation with four causes | 8 | 13.4, 14.4 |
| 15.2 | Version 2 release | Add S9 and S10, publish 2.0 | 8 | 15.1 |

### 8.3 Version 3 tasks

**Table 32.** Version 3 tasks in order

| Task | Epic | Work | Hours | Needs |
|---|---|---|---|---|
| 16.1 | Replay gate | Define pack format and export | 7 | 9.4 |
| 16.2 | Replay gate | Build slim replay profile | 6 | 16.1 |
| 16.3 | Replay gate | Write the four checks | 10 | 16.2 |
| 16.4 | Replay gate | Add workflow, report and bad-fix tests | 7 | 16.3 |
| 17.1 | Fix bot | Write repair templates H1 to H5 | 14 | 16.3 |
| 17.2 | Fix bot | Create GitHub App with small permissions | 5 | 7.4 |
| 17.3 | Fix bot | Write pull request and console repair page | 8 | 17.1, 17.2 |
| 17.4 | Fix bot | Add H6, H7 and rescoring | 7 | 17.3 |
| 18.1 | Careful model release | Add shadow scoring | 5 | 3.3 |
| 18.2 | Careful model release | Add account-based routing | 5 | 18.1 |
| 18.3 | Careful model release | Add automatic return and tests | 6 | 18.2 |
| 19.1 | Chaos tests | Install Chaos Mesh, write experiments | 8 | 7.3 |
| 19.2 | Chaos tests | Run experiments during attacks | 10 | 17.4, 19.1 |
| 20.1 | Final evaluation and version 3 | Freeze settings, run full evaluation | 12 | 17.4, 18.3 |
| 20.2 | Final evaluation and version 3 | Add S11 and S12 | 6 | 17.4 |
| 20.3 | Final evaluation and version 3 | Write README, report and demo | 12 | 20.1 |
| 20.4 | Final evaluation and version 3 | Publish 3.0 | 2 | 20.3 |

### 8.4 Definition of done

A task is finished only when all of these are true:

- the acceptance check passes;
- tests are written for new logic and all tests pass in GitHub Actions;
- the service logs in JSON with a `run_id`;
- the README or notes are updated;
- the change was merged through a pull request with a clear message.

## 9. Stage-by-stage building guide

Follow the stages in order. Do not start a stage until the exit check of the previous one passes. Stages 0 to 11 are version 1, 12 to 15 are version 2, and 16 to 20 are version 3. From Stage 2 onwards, epic numbers and stage numbers match.

### 9.1 Stage 0: prepare your machine

**You need:** Docker with Compose, Python 3, Git, `kubectl` and Kind. On Windows, use WSL2. Plan for 16 GB of memory in version 1 and 32 GB from version 2, with about 80 GB of free disk. With less memory, run one profile at a time or rent a cloud machine for the heavy tests.

**Table 33.** Rough memory plan

| Service | Memory | Profile |
|---|---|---|
| Kafka | 1 GB | core |
| PostgreSQL | 1 GB | core |
| Python services | 1.5 GB | core |
| Airflow and dbt | 2 GB | elt |
| Elasticsearch (1 GB heap) | 2 GB | logs |
| Logstash, Kibana, Filebeat | 2 GB | logs |
| Kind cluster for custom services | 2 GB | deploy |
| Flink (version 2) | 3 to 4 GB | stream |
| OpenTelemetry and Chaos Mesh | 1 to 2 GB | ops |
| Operating system and editor | 3 to 4 GB | always |

Those figures are planning estimates. Measure your own with `docker stats`. Keep Kafka, Postgres and ELK in Docker Compose, and put only your own services in Kind. That saves memory and avoids running databases in Kubernetes too early.

Create this folder structure:

```text
palamedes/                      (public repository)
  .github/workflows/            ci.yml  build.yml  e2e.yml  replay-gate.yml  promote.yml
  docker-compose.yml     .env.example     Makefile     README.md
  data/                  # downloaded files, ignored by Git
  palamedes/             # core library, no Kafka or database code
    features.py  model.py  samm.py  explain.py  evidence.py  decide.py
    graph.py  counterfactual.py  repair.py
  services/
    replayer/  validator/  scorer/  sink/  detector/  classifier/  notifier/  fixbot/
  console/               # web pages for incidents
  streaming/             # Flink job (version 2)
  injector/              # incident recipes
  packs/                 # replay packs, one folder per incident
  docs/                  # these documents
  adapters/  config/     # field mappings and settings the fix bot may edit
  warehouse/  dags/      # dbt project and Airflow
  elk/                   # Logstash pipeline, index templates, dashboards
  evaluation/            # offline runs, gate, metrics, plots
  tests/                 # unit, contract, database, integration, gate and load tests
  e2e/                   # Playwright tests and the fake alert server

palamedes-deploy/               (private repository)
  base/  overlays/local/        # Kubernetes settings
  .github/workflows/deploy.yml  # runs on your laptop
```

> **The design decision that saves the most time.** Keep all logic in the `palamedes` library with no Kafka or database calls. The live services, the offline evaluation and the replay gate then use the same code, and you can test hundreds of incidents without starting Docker.

**Exit check:** `docker compose --profile core up` starts, and you can send and read one test message.

### 9.2 Stage 1: understand the data

1. Download HI-Small from Kaggle: "IBM Transactions for Anti Money Laundering (AML)". Read its licence, the Community Data License Agreement.
2. Load the transaction file and check the row count, column types and empty values.
3. Plot transactions per hour and laundering per day.
4. Look at the last days closely. A later study describes this set as covering 18 days rather than 10 \[16\], so check for a thin tail and cut it if you find one.
5. Convert the file to Parquet, sorted by time.

**Exit check:** a short notebook with row counts, the two plots, and a written decision on the date cut-off.

### 9.3 Stage 2: reproduce the fraud model offline

1. Split by time: first 60% for training, next 20% for validation, last 20% for testing. Never shuffle, because that lets the model see the future.
2. Train XGBoost on basic columns only. Record F1 as a floor.
3. Add graph features: counts and amounts in and out per account over recent hours, number of distinct partners, and simple patterns such as fan-in, fan-out and short cycles.
4. The paper uses IBM's Graph Feature Preprocessor. Try the `snapml` package. If it will not install, use your own window features and say so in the report.
5. Choose the alert limit on validation data, then test once.

**Exit check:** F1 on the test part, compared with 63.23. If you are more than 5 points lower, check these in order: the time split, the graph features, then the alert limit.

> **Common trap.** Every feature must use only past transactions. If an account's total includes later payments, the score looks excellent and means nothing. Write a test that computes features for event N with and without the later events, and check that they match.

### 9.4 Stage 3: make it stream

1. Write the replayer: read Parquet in order and send to `tx.raw` at the chosen speed.
2. Write the validator: check the schema, count problems, and route events to `tx.valid` or `tx.dlq`.
3. Write the scorer: update features, score, and send to `tx.scored`.
4. Write the sink: insert into Postgres with `ON CONFLICT (event_id) DO NOTHING`, and commit the Kafka offset only after the database commit.
5. Count duplicates **before** dropping them, since the count is evidence.

**Exit check:** stream one day. Counts match, live scores equal offline scores for the same events, and killing the scorer mid-run loses nothing.

### 9.5 Stage 4: build the ELT layer

1. Create the schemas from Section 6.
2. Write the dbt models: staging, intermediate and marts.
3. Add tests: not null, unique, accepted values for currency and format, amounts above zero, and row counts per hour.
4. Create one Airflow job that runs `dbt build` and then stores `run_results.json` as evidence.
5. Break one value by hand and confirm that the right test fails.

**Exit check:** clean data passes every test, and the hand-broken value produces a stored failure.

### 9.6 Stage 5: reproduce SAMM

1. Start with the detector from Section 7 and add tests: identical windows give about 0, fully separate windows give the natural log of 2.
2. Run it offline over the validation and test days and plot the signal and the limit.
3. Add the explanation model and check which features it names.
4. Add the validation from the paper: remove the most suspicious events and confirm that the signal drops more than when random events are removed.
5. Compare window sizes, and add the "same hour on earlier days" reference.

**Exit check:** a plot with one injected shift that is clearly detected, plus a table of false alarms per day for each window size. **This is a good first stopping point.**

### 9.7 Stage 6: add ELK

1. Make every service write JSON logs with the same fields: `ts`, `event_time`, `service`, `level`, `run_id`, `event_type`, `message`.
2. Send them through Filebeat, Kafka and Logstash to Elasticsearch.
3. Define an index template so field types stay fixed, and delete old indices automatically.
4. Build two dashboards: pipeline health and incidents.
5. Write the query that returns the error count per service for a time window.

**Exit check:** one `run_id` search in Kibana shows a full run across all services.

### 9.8 Stage 7: deliver through GitHub Actions

1. Write `ci.yml`: code style, unit tests, dbt parse and a secret scan on every pull request.
2. Write `build.yml`: build one image per service, push it to the GitHub container registry, and record its digest.
3. Protect the main branch: require the checks and a pull request.
4. Create the private `palamedes-deploy` repository with Kustomize files for your services.
5. Install a self-hosted runner on your laptop and connect it **only** to the private repository.
6. Write `promote.yml`: a job tied to the "production" environment with you as reviewer. After approval it sends a `repository_dispatch` event to the deploy repository.
7. Write `deploy.yml`: set the new image digest, run `kubectl apply -k`, then `kubectl rollout status` and a short smoke test. If either fails, run `kubectl rollout undo`. The Playwright smoke test joins here in Stage 11.
8. Write one event to `ops.releases` at the end, for success and for failure.

Give each token the smallest set of permissions that works, and pin third-party actions to a full commit hash.

**Exit check:** a small change goes from pull request to Kind after one approval, and a deliberately broken image rolls back by itself.

### 9.9 Stage 8: build the incident injector

The injector changes the stream in a controlled way and records the truth in a separate table.

**Table 34.** Incident catalogue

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

Give each incident an easy, medium and hard strength. R3 is deliberately tricky, because a payday looks a lot like fan-out. D4 is a trap: a system that only looks at timing will blame the wrong thing.

**Exit check:** one command injects any version 1 incident, and the same seed creates exactly the same events.

### 9.10 Stage 9: name the cause

1. Write the evidence collector and the trigger logic, so that one incident gives one record.
2. Add the rule baseline, then train the small classifier on development incidents.
3. Store the preliminary verdict, then update it when dbt evidence arrives.
4. Save every development incident as a replay pack and run the packs in `ci.yml`. From now on a code change cannot quietly break an old verdict.

**Exit check:** all 16 version 1 incident types run from start to finish, and each gives one record with reasons.

### 9.11 Stage 10: build the console and on-call alerts

1. Build the three version 1 console pages: incidents, incident detail and system.
2. Create a free Jira Service Management site, two teams, one schedule and one escalation rule for each team.
3. Create an API integration and store its key in `.env`. Never commit it.
4. Write the alert queue and the notifier with create and close.
5. Read the alert status and show who accepted it in the console.
6. Write a fake alert server for tests. It accepts the same requests and stores them.
7. Write the watchdog script.

**Exit check:** an injected attack sends one P1 alert to your phone, the link opens the correct page on your laptop, and ignoring it triggers the escalation. The link will not open on a phone, because the console runs only on your laptop. The alert text must therefore make sense by itself. With the alert service blocked, incidents still open and the alert arrives later.

### 9.12 Stage 11: test the whole flow and release version 1

1. Install Playwright for Python with pytest. Test in Chromium only.
2. Write the first test: steps 1 to 7 and 13 from Section 6, "One incident from start to finish".
3. Add the other version 1 scenarios from Section 11.
4. Add the tests to the workflows, as shown in the next table.
5. Turn on traces for failed tests and upload them as workflow files.
6. Add the smoke test to `deploy.yml`, so that a broken page triggers a rollback.
7. Run the version 1 evaluation, write the README, record a short demo and tag 1.0.

**Table 35.** Which tests run where

| When | Machine | What runs | Time limit |
|---|---|---|---|
| Every pull request | GitHub | Unit tests, and console tests with prepared data | 10 minutes |
| Every merge | GitHub | Main scenario without ELK, using the fake alert server | 20 minutes |
| After each deployment | Your laptop | Smoke test: pages open, version is correct, Kibana answers | 3 minutes |
| Every night | Your laptop | All scenarios with ELK and Kibana | 60 minutes |
| Once a week | Your laptop | One real alert through Jira Service Management | Manual look |

This is the main scenario as a test:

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

> **What has been checked.** The alert code and this test were run together in a real browser against a small fake console and alert server, and passed. Three repeated sends gave one stored alert. That proves the samples work together. It does not prove the full system, which is not built yet.

**Never test against the real alert service on every change.** You would use up the free message limit and train yourself to ignore alerts.

**Exit check:** one command runs the main scenario from injection to closed alert. Breaking the console on purpose stops the release.

### 9.13 Stage 12: move the stream to Flink

1. Write the job: read `tx.valid`, send each payment to its sender and its receiver, compute features for both, join by event ID, then score.
2. Use event time with watermarks, and send very late events to a side output.
3. Turn on checkpoints and use a transactional Kafka sink.
4. Run the Python and Flink versions side by side and compare scores for the same events.

PyFlink keeps the project in one language. If it is too slow in the load test, write only the feature step in Java.

**Exit check:** scores match the Python version within a small tolerance, and killing a task manager neither loses nor repeats a score.

### 9.14 Stage 13: trace and map the platform

1. Add OpenTelemetry to every service and pass the trace ID in Kafka headers.
2. Send traces to Elasticsearch, so that logs and traces share one store.
3. Build the graph from traces, topics and the dbt manifest file.
4. Add a heartbeat for each node: how much output is expected in this hour?
5. Write the ranking from Section 7, Step G.

Sample traces during fast replays. Tracing every payment at 1,400 a second will fill your disk.

**Exit check:** for five hand-picked faults, the correct step is in the top three, including one silent service.

### 9.15 Stage 14: confirm bad releases

1. Read `ops.releases` into the evidence record and the timeline.
2. Keep the previous version of the model, settings and feature code available.
3. Write the counterfactual replay as a library function, then call it when `release_recent` is true.
4. Add incidents D1 to D4 and M3.

**Exit check:** D1 to D3 are confirmed as release problems, and D4 is not.

### 9.16 Stage 15: evaluate and release version 2

Repeat the version 1 evaluation with four causes. Add the failing-step and release measures from Section 11. Then tag 2.0.

**Exit check:** the results table compares versions 1 and 2 on the same incidents.

### 9.17 Stage 16: build the replay gate

1. Define the pack format and a command that turns any incident into a pack.
2. Create a slim `replay` profile with Kafka, Postgres and your services. Leave out ELK, because GitHub's machine has only 14 GB of disk.
3. Write the four checks from Section 7, Step I.
4. Write `replay-gate.yml` and make it a required check.
5. Post the before-and-after result on the pull request, and show it on the console repair page.
6. Test the gate itself with bad fixes: raise the alert limit, drop the failing rows, ignore one account.

**Exit check:** all three bad fixes are blocked, and one good fix passes within 15 minutes.

### 9.18 Stage 17: propose fixes

1. Write the repair templates H1 to H5 as functions that return file changes.
2. Create a GitHub App for the fix bot. Let it create branches and pull requests, and nothing else.
3. Limit which files it may touch, and check this inside the gate as well.
4. Fill the pull request text from the evidence: the cause, the reasons, the failing step and the replay result.
5. Add H6 and H7 as workflows that wait for your approval.
6. Extend the main Playwright scenario with steps 8 to 12.

**Exit check:** a renamed field leads to a correct pull request without your help, and you only review and approve it.

### 9.19 Stage 18: release models carefully

Add shadow scoring, account-based 10% routing and automatic return to the old model, as described in Section 7, Step J.

**Exit check:** a good model reaches 100%, and a bad model never passes 10%.

### 9.20 Stage 19: break things on purpose

Install Chaos Mesh in Kind. Run three experiments, each during a running attack: kill a scorer, slow down the network between services, and fill the memory of one service. Record what the system saw, said and proposed.

**Exit check:** the attack is still reported in all three experiments, or you have written down exactly why it was missed.

### 9.21 Stage 20: final evaluation and release

1. Freeze all settings in Git, then run the full evaluation once.
2. Record a 5-minute demo: a renamed field during an attack, the verdict, the pull request, the gate, your approval and the recovery.
3. Write the README and a 6 to 8 page report in the shape of a paper.
4. Run a secret scan, tag 3.0 and publish. Do not upload the dataset itself. Link to it.

**Exit check:** a friend can start the project from the README without asking you anything.

## 10. Schedule and milestones

The plan assumes 9 hours a week and a start on Monday, 4 January 2027. If you start later, move every date by the same amount.

**Table 36.** Epics and target dates, before buffer

| Epic | Milestone | Hours | Weeks | Finish by |
|---|---|---|---|---|
| E1 | A repeatable setup and understood data | 14 | 1 to 2 | 17 Jan 2027 |
| E2 | A reproduced offline baseline | 22 | 2 to 4 | 31 Jan 2027 |
| E3 | Payments flow and are scored live | 23 | 5 to 7 | 21 Feb 2027 |
| E4 | Tested tables and stored test results | 16 | 7 to 9 | 7 Mar 2027 |
| E5 | SAMM reproduced and studied | 22 | 9 to 11 | 21 Mar 2027 |
| E6 | Logs from every service in one place | 15 | 11 to 13 | 4 Apr 2027 |
| E7 | Approved changes reach Kind by themselves | 26 | 13 to 16 | 25 Apr 2027 |
| E8 | Known incidents on demand | 20 | 16 to 18 | 9 May 2027 |
| E9 | One verdict with reasons per incident | 30 | 18 to 21 | 30 May 2027 |
| E10 | The right person knows and can see why | 28 | 21 to 24 | 20 Jun 2027 |
| E11 | **Version 1.0 published** | 36 | 25 to 28 | 18 Jul 2027 |
| E12 | Scoring that scales and recovers | 34 | 29 to 32 | 15 Aug 2027 |
| E13 | The failing step is named | 36 | 32 to 36 | 12 Sep 2027 |
| E14 | Releases are confirmed or cleared | 34 | 36 to 40 | 10 Oct 2027 |
| E15 | **Version 2.0 published** | 16 | 40 to 42 | 24 Oct 2027 |
| E16 | Harmful fixes cannot be merged | 30 | 42 to 45 | 14 Nov 2027 |
| E17 | Tested repairs arrive as pull requests | 34 | 45 to 49 | 12 Dec 2027 |
| E18 | A bad model stops at 10% | 16 | 49 to 51 | 26 Dec 2027 |
| E19 | Behaviour under real failures is known | 18 | 51 to 53 | 9 Jan 2028 |
| E20 | **Version 3.0 published** | 32 | 53 to 56 | 30 Jan 2028 |
|   | Buffer | 54 | 57 to 62 | 12 Mar 2028 |

```mermaid
gantt
    title Twenty epics at 9 hours a week
    dateFormat YYYY-MM-DD
    axisFormat %b %Y
    section Version 1 detect
    E1 Foundation :2027-01-04, 2027-01-15
    E2 Fraud model :2027-01-15, 2027-02-01
    E3 Streaming :2027-02-01, 2027-02-19
    E4 Warehouse and ELT :2027-02-19, 2027-03-03
    E5 Drift detection :2027-03-03, 2027-03-20
    E6 Observability :2027-03-20, 2027-04-01
    E7 GitHub Actions delivery :2027-04-01, 2027-04-21
    E8 Incident injector :2027-04-21, 2027-05-07
    E9 Cause analysis :2027-05-07, 2027-05-30
    E10 Console and on-call alerts :2027-05-30, 2027-06-21
    E11 Browser tests and version 1 :2027-06-21, 2027-07-19
    section Version 2 explain
    E12 Flink stream :2027-07-19, 2027-08-14
    E13 Tracing and dependency graph :2027-08-14, 2027-09-11
    E14 Bad-release check :2027-09-11, 2027-10-08
    E15 Version 2 release :2027-10-08, 2027-10-20
    section Version 3 heal
    E16 Replay gate :2027-10-20, 2027-11-13
    E17 Fix bot :2027-11-13, 2027-12-09
    E18 Careful model release :2027-12-09, 2027-12-22
    E19 Chaos tests :2027-12-22, 2028-01-05
    E20 Final evaluation and version 3 :2028-01-05, 2028-01-29
    section Buffer
    Buffer :2028-01-31, 2028-03-13
```

**Critical path:** model, streaming, SAMM, injector and cause analysis, then the release check, replay gate and fix bot. A delay in any of these moves the end date. Flink can be delayed without blocking version 3, because the shared library works without it.

### 10.1 If you have less time

**Table 37.** Smaller versions that are still complete

| Version | Stop after | What you can show |
|---|---|---|
| Small | Stage 5 | Two papers reproduced with live streaming and a tested warehouse |
| Medium | Stage 11 | Version 1: full diagnosis, on-call alerts, browser tests and automated delivery |
| Focused | Stages 11, 14, 16, 17 | Diagnosis, release check, gate and fix bot, without Flink or chaos tests |
| Full | Stage 20 | Everything |

The focused version is the best choice if time runs short. It keeps both research questions and drops the parts that only add scale.

## 11. Testing and evaluation plan

### 11.1 Software tests

**Table 38.** Test levels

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

### 11.2 Browser scenarios

**Table 39.** Playwright scenarios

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

Rules that keep these tests reliable:

- Wait for a visible result, never for a fixed number of seconds.
- Give every test its own incident and its own data.
- Use a fixed seed, so that a failure can be repeated.
- Do not hide an unstable test behind repeated retries. Allow one retry, and count it.

### 11.3 Experiment design

Run most incidents **offline** through the shared library, because it is fast and repeatable. Then run about 30 through the live system in each release to prove that both give the same answer.

**Table 40.** Incident sets

| Set | Size | Purpose |
|---|---|---|
| Development | About 50 per cause | Tune limits and train the classifier |
| Test | 100 per cause | Final result, used once per release |
| Unseen types | About 40 | Incident types never used in development |
| Mixed | About 60 | M1, M2 and M3, reported separately |
| Repair | About 100 technical incidents | Half of them during an attack, for version 3 |
| Quiet periods | All normal hours in the test days | False alarm rate |

With 100 incidents per cause, a measured 90% has a 95% confidence interval of about 83% to 94%. That is good enough to see a 10-point gain but too small for a 2-point claim.

Only a few quiet test days exist in this dataset, so many incidents share the same background traffic. Group results by background day when you compute intervals, otherwise they will look more certain than they are.

### 11.4 What to compare

**Table 41.** Systems compared

| ID | System | Question it answers |
|---|---|---|
| B1 | Simple rules on all evidence | Is a trained model needed at all? |
| B2 | Score evidence only | How far does the SAMM signal go by itself? |
| B3 | Pipeline evidence only | Are logs and tests enough alone? |
| B4 | All evidence, trained classifier | The version 1 system |
| B5 | B4 plus release and graph evidence | What does version 2 add? |
| B6 | "Blame the latest release" | Is the counterfactual replay worth its cost? |
| B7 | Fix accepted when the error stops | What does the attack check in the gate add? |

B2 uses the score fields plus the feature explanation. SAMM was not designed to name operational causes, so describe B2 as "a classifier built on SAMM evidence" and do not say that SAMM failed.

B7 answers the second research question. Give the same set of good and harmful fixes to an ordinary test and to the replay gate, then count how many harmful fixes each one accepts.

### 11.5 What to measure

- **Detection:** share of incidents found, median delay, false incidents per simulated day.
- **Cause:** precision, recall and F1 for each cause, macro F1, and the full confusion table.
- **Failing step:** how often the correct step is ranked first, and in the top three.
- **Safety:** share of attacks labelled as only technical, and attack recall before and after each fix.
- **Repair:** share of incidents with a passing fix, time to recovery, harmful fixes accepted.
- **Honesty:** how often the answer is "undetermined". Count it as wrong in the main score.
- **Cost:** memory, delay, events per second and gate minutes.

### 11.6 How to avoid fooling yourself

**Table 42.** Leaks to prevent

| Possible leak | Prevention |
|---|---|
| Injector writes "injected fault" to the logs | Injector logs go to a separate file that Filebeat does not read |
| The fix bot reads the injector recipe | Only the gate may open packs; the bot sees evidence only |
| Injected event IDs look different | Use the same ID format and random generator |
| Every release in the test data is guilty | Include innocent releases (D4) in every set |
| Limits tuned on the test set | Freeze the settings in Git before the test run |
| Repair templates written for the test incidents | Hold out some fault variants from template design |

A quick check: train a classifier with the cause labels shuffled. It should do no better than guessing. If it does better, something is leaking.

## 12. Risks

**Table 43.** Risk register (L = likelihood, I = impact)

| ID | Risk | L / I | Early sign | Response |
|---|---|---|---|---|
| R1 | Scope is too large for one person | High / High | A stage takes twice the plan | Switch to the focused version in Section 10 |
| R2 | Laptop runs out of memory | High / Medium | Containers restart | Use profiles, or rent a machine for heavy tests |
| R3 | F1 is far below the paper | Medium / High | More than 5 points lower at Stage 2 | Check split and features, then report the gap and continue |
| R4 | Injected incidents are too easy | Medium / High | Every system scores near 100% | Use hard strength, mixed and unseen types |
| R5 | Too many false alarms | Medium / High | More than 1 a day in Stage 5 | Longer hold, seasonal reference, larger windows |
| R6 | A fix hides an attack | Medium / High | Attack recall drops in replay | The gate blocks it; count every case |
| R7 | The gate is too slow or runs out of disk | Medium / Medium | Runs above 15 minutes | Smaller packs, fewer services, cached images |
| R8 | A token or runner is misused | Low / High | Unknown workflow runs | Two repositories, small permissions, pinned actions |
| R9 | Flink takes far longer than planned | High / Medium | No matching scores after 40 hours | Skip it and continue with the Python scorer |
| R10 | Too few days for quiet testing | High / Medium | Wide confidence intervals | Use HI-Medium for the final run |
| R11 | Browser tests become unreliable | Medium / Medium | More than 2% of runs need a retry | Fix or remove the test within a week |
| R12 | Alert provider changes its plan or API | Medium / Low | Failed weekly alert test | Switch the adapter to another tool |

Watch R1 first. It ends more personal projects than hard algorithms do.

## 13. Working method

**Weekly rhythm.** Choose tasks for the week, work, then spend 20 minutes on a review. Write three lines: what was finished, what is blocked, and actual against planned hours.

**Task board.** GitHub Projects with four columns is enough: Not started, In progress, Blocked, Done. Keep at most two tasks in progress.

**Table 44.** Status meaning

| Status | Meaning |
|---|---|
| On track | Milestone expected within 1 week of its date |
| At risk | 1 to 3 weeks late, or one Must requirement blocked |
| Off track | More than 3 weeks late. Choose a smaller version. |

**Changes.** New ideas go into a file called `ideas.md`, not into the current stage. At each release, ask three questions: does it help answer a research question, how many hours does it cost, and what will be dropped to make room?

**Decision log.** Record each important choice with the date, the options and the reason. This becomes half of your final report.

### 13.1 Security and data rules

- Use only public synthetic data. Never add real payment records.
- Keep passwords in `.env` locally and in GitHub secrets for workflows. Commit only `.env.example`.
- Never connect a self-hosted runner to the public repository.
- Do not run workflows with secrets on code from other people's pull requests.
- Bind database and Elasticsearch ports to `127.0.0.1`.
- Treat all log text as untrusted input, and escape it on console pages.
- Keep the console on `127.0.0.1`. It has no login in version 1.
- State clearly in the README that this is a research project and not a compliance product.

## 14. What the results will mean

Good results would show that pipeline and release evidence helps separate causes, and that a replay gate stops harmful repairs, **in this simulated setting and for these incident types**. They would not show that it works in a real bank. The payments are synthetic, and the incidents reflect what you imagined could go wrong.

The gate has a special limit. It knows the attack because the injector created it. A real company would not have that answer during an incident, and would have to replay known past attacks instead. Say this clearly in the report.

There is also a middle result to be ready for. If simple rules match the trained classifier, the message becomes "the evidence matters more than the algorithm". For a real team that is good news, because rules are easier to run and to explain.

### 14.1 Ideas for later

- Add Argo CD on top of `palamedes-deploy`.
- Move the deployment to OpenShift.
- Replace the rolling percentile with the paper's SPEAR method.
- Replay HI-Large over 97 days to study weekly patterns.

## 15. Your first week

**Table 45.** First-week checklist

| Step | Action | Result |
|---|---|---|
| 1 | Create the public repository and folder structure | First commit |
| 2 | Install Docker and write `.env.example` with pinned versions | Versions fixed |
| 3 | Start Kafka and Postgres with the core profile | Both running |
| 4 | Send and read one test message | Message seen |
| 5 | Add a first `ci.yml` that runs one test | Green check on GitHub |
| 6 | Download HI-Small, count rows and plot transactions per hour | First chart |
| 7 | Read the SAMM paper, method section only | Half a page of notes |

## References

1. E. Altman et al., "Realistic Synthetic Financial Transactions for Anti-Money Laundering Models," NeurIPS 2023. [arXiv:2306.16424](https://arxiv.org/abs/2306.16424)
2. F. Pinto, M. O. P. Sampaio and P. Bizarro, "Automatic Model Monitoring for Data Streams," 2019. [arXiv:1908.04240](https://arxiv.org/abs/1908.04240)
3. "Distinguishing Process Change, Instrument Fault and Data-Path Corruption in Streaming Telemetry," 2026. [arXiv:2610.18904](https://arxiv.org/abs/2610.18904)
4. "Agentic Self-Healing for Data and AI Pipelines," 2026. [arXiv:2608.01955](https://arxiv.org/abs/2608.01955)
5. "When AIOps Become 'AI Oops': Subverting LLM-driven IT Operations via Telemetry Manipulation," 2025. [arXiv:2508.06394](https://arxiv.org/abs/2508.06394)
6. "TriFleetRCA: On-Premise LLM Root Cause Analysis for Kubernetes," 2026. [arXiv:2609.23766](https://arxiv.org/abs/2609.23766)
7. Atlassian, Opsgenie pricing and end-of-sale notice. [atlassian.com](https://www.atlassian.com/software/opsgenie/pricing)
8. Report of the revised Opsgenie shutdown date, December 2026. [dev.to](https://dev.to/vvo/opsgenie-end-of-life-in-december-2027-and-the-alternatives-4nj6)
9. Atlassian, Service Collection pricing, including Jira Service Management. [atlassian.com](https://atlassian.com/software/jira/service-management/pricing?tab=cloud-new)
10. Playwright, "Auto-waiting." [playwright.dev](https://playwright.dev/docs/actionability)
11. Selenium, "Waiting Strategies." [selenium.dev](https://www.selenium.dev/documentation/webdriver/waits/)
12. GitHub, "GitHub-hosted runners reference." [docs.github.com](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)
13. GitHub, "Deployments and environments." [docs.github.com](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments)
14. GitHub, "Secure use reference." [docs.github.com](https://docs.github.com/en/actions/reference/security/secure-use)
15. GitHub, "GITHUB_TOKEN." [docs.github.com](https://docs.github.com/en/actions/concepts/security/github_token)
16. "Explainable and Trustworthy AI for Anti-Money Laundering," 2026. [arXiv:2609.37155](https://arxiv.org/abs/2609.37155)

*Reading note: read \[1\] and \[2\] in full before you start coding. The figures quoted here came from a reading aid that summarises pages, so confirm any number you plan to publish. Prices, limits and shutdown dates change, so check them again when you reach that stage.*

## Appendix A. Glossary

**Table 46.** Plain-language meanings

| Word | Meaning |
|---|---|
| Alert | A payment whose score is above the chosen limit |
| Canary release | Giving a new version to a small share of traffic first |
| Consumer lag | Messages waiting in Kafka that a service has not read yet |
| Counterfactual replay | Running the same events through an older version to see if the problem disappears |
| Dead-letter queue | A side topic for messages that failed a check |
| Digest | The exact fingerprint of a container image |
| Drift | A change in data or scores compared with an earlier period |
| ELK | Elasticsearch, Logstash and Kibana: tools to store, process and view logs |
| ELT | Extract, load, transform: store raw data first, then clean it inside the warehouse |
| Epic | A large piece of work with one clear result |
| Escalation | Passing an unanswered alert to the next person |
| F1 | One number that balances precision and recall |
| Fan-in, fan-out | Many accounts paying one account, or one paying many |
| Jensen-Shannon divergence | A measure of how different two distributions are, from 0 to about 0.693 |
| Kind | A small Kubernetes cluster that runs inside Docker |
| Label | The confirmed truth about a payment: laundering or not |
| Macro F1 | The average F1 over all causes, counting each cause equally |
| On-call | The person who must respond to alerts at that time |
| Playwright | A tool that controls a real browser to test web pages |
| Precision | Of the items flagged, the share that were truly bad |
| Pull request | A proposed change that is checked before it joins the main code |
| Recall | Of the truly bad items, the share that were flagged |
| Reference and target window | The earlier period and the newest period being compared |
| Replay gate | The check that decides if a fix may be merged |
| Replay | Sending stored data again as if it were arriving live |
| Runner | The machine that carries out a GitHub Actions workflow |
| Smoke test | A very short test that shows the basics work after a release |

## Appendix B. From problem to proof

**Table 47.** Traceability: each need links to requirements, epics and tests

| Need | Requirements | Epics | Proof |
|---|---|---|---|
| Notice change without labels | F5, F6, F9 | E5 | G2, G3 |
| Bring evidence together | F7, F11, F13, F18, N7 | E4, E6, E9 | Follow one incident by ID |
| Name the cause | F10, F16, F17, F19 | E9, E13, E14 | G4 to G8 |
| Reach the right person | F27 to F30, N10 | E10 | G12, scenarios S1 to S6 |
| Repair without hiding attacks | F20 to F22, F25, F26 | E16, E17 | G9, G10, S11, S12 |
| Release safely | F12, F23, F24, F31, N9 | E7, E11, E18 | G13, workflow tests |
| Trust the result | F8, N4, N5 | E8, E15, E20 | G11, shuffled-label check |
| Rely on the pipeline | F1 to F4, F14, F15, N1 to N3 | E1 to E4, E12, E19 | Failure and load tests |

