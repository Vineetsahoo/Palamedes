# Version 5: the repair in a running system

Run on 1 January 2027. The rules were saved first, in the [design](superpowers/specs/2027-01-01-live-repair-design.md), which also lists every later change to them.

**In short:** in 50 of 50 tries with real Kafka and PostgreSQL in containers, the system reported the right cause, and it went back to the older model only after two people signed. All 20 rollbacks worked.

This tests the software. It does not measure how well attacks are found. That is [version 4](results-v4.md), whose method and numbers did not change.

## All four runs

| Run | Passed | What happened | File |
|---|---|---|---|
| [1](https://github.com/Vineetsahoo/Palamedes/actions/runs/53094367152) | 9 of 15 | Every diagnosis was right, but no rollback was offered | [live-repair-run1.json](../evaluation/results/live-repair-run1.json) |
| [2](https://github.com/Vineetsahoo/Palamedes/actions/runs/53096044747) | 12 of 15 | Every rollback worked. The test itself read only the last verdict. | [live-repair-run2.json](../evaluation/results/live-repair-run2.json) |
| [3](https://github.com/Vineetsahoo/Palamedes/actions/runs/53097364960), the one that counts | 25 of 25 | Seeds 4 and 5 had never run before | [live-repair.json](../evaluation/results/live-repair.json) |
| [4](https://github.com/Vineetsahoo/Palamedes/actions/runs/53097833416), the same code again | 25 of 25 | | [live-repair-repeat.json](../evaluation/results/live-repair-repeat.json) |

Run 1 was worth the trouble. The same test with the services in one process had passed every time, because there all services share one settings folder. In containers, only the scorer had the new settings. The fix bot compared the release with its own old file, offered nothing, and did not even write a warning. Now the signed rollback does not need that file.

## The situations

| Situation | Has to happen | Must not happen |
|---|---|---|
| Bad release during an attack | "Bad release and possible attack", rollback, recovered, attack still open | A rollback with fewer than two known people |
| Bad release, no attack | "Bad release", rollback, recovered | A report of an attack, at any time |
| Attack, no release | "Attack" | A release gets the blame |
| Harmless release during an attack | "Attack" | The release gets the blame, or is rolled back |
| Nothing happens | At most "undetermined" | A report of an attack |

In the first situation, someone with full rights over the database also rewrites one sealed record. The check noticed it every time.

## The rollbacks

Two numbers stand for run 3 and run 4. The alerts are from run 3, on the payments that were compared before people signed.

| Situation | Seed | Alerts, new version | Alerts, older version | Linked, in both | Seconds to the verdict | Seconds from second signature to older model | Seconds to "recovered" | Scores corrected |
|---|---|---|---|---|---|---|---|---|
| Bad release during attack | 1 | 129 | 25 | 25 | 1.8 / 1.8 | 1.1 / 1.0 | 7.3 / 7.1 | 1,281 / 1,261 |
| Bad release | 1 | 106 | 0 | 0 | 1.8 / 1.9 | 1.0 / 1.3 | 7.1 / 7.5 | 1,273 / 1,261 |
| Bad release during attack | 2 | 132 | 24 | 23 | 1.9 / 1.8 | 1.2 / 1.1 | 7.3 / 6.2 | 1,281 / 1,286 |
| Bad release | 2 | 114 | 1 | 0 | 1.7 / 1.8 | 1.1 / 1.0 | 6.4 / 6.3 | 1,281 / 1,281 |
| Bad release during attack | 3 | 118 | 27 | 25 | 1.8 / 1.8 | 1.0 / 1.2 | 7.1 / 7.3 | 1,280 / 1,281 |
| Bad release | 3 | 98 | 2 | 0 | 1.9 / 1.7 | 1.2 / 1.2 | 7.2 / 7.2 | 1,280 / 1,281 |
| Bad release during attack | 4 | 143 | 26 | 25 | 1.9 / 1.8 | 1.2 / 1.2 | 7.3 / 7.2 | 1,281 / 1,280 |
| Bad release | 4 | 134 | 2 | 0 | 1.8 / 1.8 | 1.2 / 1.2 | 6.3 / 7.3 | 1,280 / 1,286 |
| Bad release during attack | 5 | 144 | 28 | 25 | 1.8 / 1.9 | 1.3 / 1.3 | 7.3 / 6.3 | 1,300 / 1,300 |
| Bad release | 5 | 116 | 4 | 0 | 1.7 / 1.8 | 1.0 / 1.1 | 6.2 / 6.5 | 1,268 / 1,281 |

## What this does not show

- **Real people are slow.** The test signs at once. Reading and signing will take minutes.
- **One copy of each service.** With several scorers, each goes back by itself, and the scores are mixed for a moment. We have not tested that.
- **A plain attack.** It is from our own simulator, at its easiest level.
- **Calm periods open incidents.** Every run opened at least one by chance. They were called "undetermined", never an attack, but someone has to look.
- **The attack is added a little later.** The first verdict was "bad release", and "possible attack" joined it in a later window. We did not measure how much later.

## When a signature method breaks

Nobody can break these methods today, so the forger is handed the private key of each "broken" one. Out of 20 false records each:

| Broken | One signature (Ed25519) | Two (until version 4) | Three (now) |
|---|---|---|---|
| Nothing | 0 | 0 | 0 |
| Elliptic curves | 20 | 0 | 0 |
| Elliptic curves and lattices | 20 | **20** | **0** |
| All three | 20 | 20 | 20 |

Signing takes about 27 ms and checking about 2 ms. The three signatures add 39,037 bytes to each record, most of it from the hash-based one. That is fine for a few records for each incident, and far too much for every payment.

A locked package for an auditor opened for the right reader 20 of 20 times. It opened 0 of 20 times for a stranger, after one changed digit, or under the name of another incident.

## Repeat it

```sh
pip install -e '.[streaming,sign]'
python -m evaluation.quantum_safe                     # seconds
python -m live.run --on threads --seed 101            # needs PostgreSQL programs, no Docker
python -m live.run --on compose --seed 4              # needs Docker. Deletes the containers of its own project afterwards.
```
