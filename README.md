<div align="center">
  <img src="assets/elements/palamedes-logo.jpg" alt="Palamedes logo" width="320">
  <h1>Palamedes</h1>
  <p><strong>A bad release can hide an attack. Look twice.</strong><br>A case study on fraud alerts, with synthetic payments only.</p>
  <p>
    <img alt="Python 3.15" src="https://img.shields.io/badge/Python-3.15-0E0C0C">
    <a href="LICENSE.md"><img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-C8151C"></a>
  </p>
  <p>
    <a href="https://palamedes-gules.vercel.app">Website</a> |
    <a href="#results-so-far">Results</a> |
    <a href="#built-on-their-work">Credits</a> |
    <a href="#run-it">Run it</a> |
    <a href="#limits">Limits</a>
  </p>
</div>

![Palamedes opening scene: a wrapped head, blindfolded in red](assets/previews/01-blindfold.jpg)

## The problem

Money launderers move payments through ten accounts. Most fraud alerts touch those accounts, so the system sees an attack. Then a bad fraud model goes live and flags ordinary payments too. The attack is still there, but it is now a small share of a much bigger pile. The share falls below the limit, and the system reports only "bad release".

Palamedes had this mistake. This project shows it, repairs it and tests the repair.

1. **Look twice.** Remove the alerts that the older model does not raise, then check the rest again.
2. **Look for linked alerts.** Alerts from one attack share accounts, so they hang together. Unrelated alerts do not. An attack counts only when more alerts are linked than on 99% of calm draws. Too few alerts means "unknown", never "no attack".
3. **Keep proof that lasts.** Sign the evidence with three methods built on different mathematics, two of them quantum-safe, so nobody can change it quietly later.
4. **Undo it while it runs.** The older model keeps judging silently after a release. When two people sign, the system goes back to it, after checking that no linked group of alerts would disappear.

## Results

| Test | Result | What it does not show |
|---|---|---|
| Bad release during an attack, on our simulator | 0 of 360 attacks reported before, 360 of 360 after. No wrong warnings in 90 hours without an attack. | The simulator uses fixed scores, so this checks the rule. It does not show how often the problem happens. |
| Five ways to tamper with the evidence | 1,000 of 1,000 attempts accepted without the seal, 0 with it | A cut at the end shows only against the last published fingerprint |
| Live repair with real Kafka and PostgreSQL | 50 of 50 tries ended as they should. The older model was back 1.0 to 1.3 seconds after the second signature. | The payments are made up. Two earlier runs failed and led to repairs ([all results](docs/results-v5.md)). |
| **IBM's HI-Small data, with a trained model** | With 50 extra false alerts in an hour, the old rule reported 43% of attacks. Looking twice reported 98%, with 0 wrong warnings in 32 quiet hours. | The model saw only 131 of 540 attacks well enough. Up to 50 extra alerts, a simpler check did as well. |

**[Read the case study (PDF)](site/palamedes-case-study.pdf)**. The same test with five other seeds reported 99% to 100% of attacks, against 17% to 32% for the old rule. Details and files: [version 4 results](docs/results-v4.md). Older results in this repository come from our own small sample and are marked that way.

## Built on their work

Palamedes builds on two published papers. We are trying to take them one small step further, and any mistakes here are ours.

- **AMLworld**, by Altman, Blanuša, von Niederhäusern, Egressy, Anghel and Atasu (IBM Research and ETH Zurich): [Realistic Synthetic Financial Transactions for Anti-Money Laundering Models](https://arxiv.org/abs/2306.16424), NeurIPS 2023. It gives us the payment data and the model result to repeat.
- **SAMM**, by Pinto, Sampaio and Bizarro (Feedzai): [Automatic Model Monitoring for Data Streams](https://arxiv.org/abs/1908.04240), 2019. It gives us a way to notice a change without waiting for labels.

Built by Vineet Sahoo with help from an AI assistant (Claude), which wrote much of the code and text. This is an independent student project. It is not affiliated with or endorsed by IBM, ETH Zurich or Feedzai. Licences, a patent note and the full list are in [credits](docs/CREDITS.md). What both teams have built over the years, and where this project fits, is in [related work](docs/RELATED_WORK.md).

## How it works

```mermaid
flowchart LR
  P[Payments] --> S[Fraud scores] --> A[Alerts]
  A --> C{What caused<br/>the jump?}
  L[Logs, data tests<br/>and releases] --> C
  C -->|bad release| R[Replay with<br/>the older model] --> T{Still focused on<br/>a few accounts?}
  T -->|yes| B[Bad release and<br/>possible attack]
  T -->|no| O[Bad release]
  B --> G[Two people sign]
  O --> G
  G --> U[Back to the<br/>older model]
  U --> E[Signed evidence]
```

The project also has a streaming pipeline (Kafka, PostgreSQL, dbt, Airflow, Elasticsearch), a console, a fix bot and a replay gate that blocks repairs which weaken attack detection. They are described in [architecture](docs/ARCHITECTURE.md). After a release, the live service runs both models side by side, so the second look works on live payments too.

## Run it

You need Python 3.15. You do not need Docker for anything in this section.

```sh
make setup        # once
make check        # style, types, unit, contract and gate tests, secret scan
make site-data    # the numbers on the website (needs the signing package, see below)
make console      # website and console at http://127.0.0.1:8080
```

Signing needs one more package: `pip install -e '.[sign]'`. To repeat the case study, including the IBM test, follow [repeat it yourself](docs/REPEAT.md).

The full pipeline starts with `cp .env.example .env` and `make up P=core`, and needs [Docker Desktop](https://www.docker.com/products/docker-desktop/) and a lot of memory.

## Where things are

| Folder | What is in it |
|---|---|
| `palamedes/` | The logic: evidence, decisions, second look (`concentration.py`), rollback (`rollback.py`) and signing (`seal.py`) |
| `evaluation/` | The case study experiment, tamper tests and result files |
| `console/`, `site/` | The website and the local console |
| `services/`, `streaming/`, `warehouse/`, `elk/`, `dags/` | The pipeline |
| `injector/`, `packs/` | Made-up incidents and replay packs |
| `tests/`, `e2e/`, `live/` | Tests, and the live repair with real containers |
| `docs/` | Requirements, architecture, security, design and results |

## Limits

- All data is synthetic. No real bank was involved.
- The attacks in the simulator are made up by us.
- The old rule is our own. We do not know how many banks use one like it.
- Linking alerts is not new. Our part is to test it against a bad release.
- Linked alerts can be honest. When both model versions flagged three or more customers of one busy account, looking twice warned wrongly in at least 91% of tries. A person has to check each warning.
- Attackers who share fewer accounts can avoid both the fraud model and the check.
- If the older model also misses an attack, looking twice cannot find it.
- A signature proves that a record did not change. It does not prove that the record was right.
- Signed logs are not new. Our addition is to sign the proof that a fix did not hide an attack.
- This is research. Do not use it for decisions about real customers.

## Licence

The code is under the [MIT licence](LICENSE.md). IBM's data has its own licence and is not stored here.
