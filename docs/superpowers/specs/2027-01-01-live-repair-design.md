# Live repair: design and test rules

*Saved on 1 January 2027, before the code and before any live test.*

**Goal.** Close the loop in the running system. A bad release floods the alerts while an attack runs. The system must notice it, still report the attack, propose the rollback, roll back after two people sign, correct the wrong scores, and prove every step later.

Until now looking twice worked offline and in the simulator only.

## Steps

| # | Step | Who does it | What can stop it |
|---|---|---|---|
| 1 | The older version stays loaded after a release and judges every payment silently | Scorer | No older version set: the signal is reported as missing |
| 2 | Compare both versions, keep alerts that both raise, check whether they are linked | Classifier | Fewer than five alerts left: unknown, never "no attack" |
| 3 | Write the exact fix: which release, from which version, to which version | Fix bot | It may only go back to the version named in the settings |
| 4 | Live check on the payments that the bad release scored | Repair service | False alerts remain, a linked group is lost, or a payment has no older score |
| 5 | Two different people sign that exact fix on their own computer | People | Unknown key, one person twice, or another fix |
| 6 | The scorer checks both signatures itself, then switches back without a restart | Scorer | Any invalid signature, another release, another version |
| 7 | Watch the next 500 payments | Repair service | Too many false alerts: marked "not recovered" and left to people |
| 8 | Store corrected scores as a new revision. The wrong ones stay. | Repair service | |
| 9 | Seal every step in the signed chain | Repair service | |

The pull request stays. It makes the change permanent after the quick rollback.

## Decisions

- **The older version judges live, not in a later replay.** It sees the same payments in the same order with the same features. A later replay has to rebuild that state. The cost is one more model call for each payment.
- **Its answer travels inside the score message.** One message holds both answers, so they can never be matched wrongly.
- **Second way to confirm a bad release.** `alerts_removed` asks for 80% of the extra alerts to vanish. A strong attack keeps its alerts, so that share drops and the release goes free. The live system also confirms a release when it at least doubles the alerts of the older version on the same payments, with five or more alerts of its own. The published experiment did not use either rule and does not change.
- **The scorer trusts signatures, not the message bus.** Anyone who can write to Kafka can send a rollback message. Without two valid signatures it does nothing. It can only go back to the version it already holds.
- **A signature covers one release.** It cannot be used again when the same version is released later under a new release name.
- **Nobody signs in the console.** It has no login. People sign with a command on their own computer, where the private key stays.
- **The seal key and the people's keys are separate.** The repair service holds the seal key. It can never approve.

## Parts

| Part | Change |
|---|---|
| `palamedes/rollback.py` | New. The fix, its fingerprint, and the live check. No input or output. |
| `palamedes/evidence.py`, `decide.py` | `release_growth`, shared sums |
| `services/scorer` | Older version, signed rollback, announces its release |
| `services/classifier` | Live second look, calm history |
| `services/fixbot` | H1 goes back to the named version, with its limit |
| `services/repairer` | New. Steps 4, 7, 8, 9 and passing on step 5. |
| `warehouse/migrations/0003_live_repair.sql` | Older answers, approvals, seals that cannot be edited |
| `scripts/keys.py`, `approve_fix.py`, `verify_seals.py` | Make keys, sign a fix, check the chain |
| Console | The repair, step by step, for stored incidents |
| `live/` | The live test with real Kafka and PostgreSQL |

## Rules for the live test

It runs on GitHub with the real containers, Kafka and PostgreSQL. The payments and the attack come from this project's own generator, not from IBM's data. So it shows that the system works as built. It says nothing new about how often attacks are hidden.

Five situations, each with seeds 1, 2 and 3, each in a fresh system:

| Situation | Must happen | Must not happen |
|---|---|---|
| Bad release during an attack | "bad release and possible attack", rollback after two signatures, recovered, scores corrected | Rollback with one signature or with an unknown key |
| Bad release, no attack | "bad release", rollback, recovered | A report of an attack |
| Attack, no release | "attack" | A rollback |
| Harmless release during an attack | "attack" | A rollback |
| Calm | Nothing | An incident |

Measured: the verdict, seconds from the first payment of the bad release to the incident, seconds from the second signature to the rollback, and payments scored in between. After the first situation one sealed record is changed directly in the database, and the check must notice it.

**Changed on 1 January 2027, after trial runs with seeds 101 to 107 and before the saved run:**

- Calm: an incident may open when the number of alerts jumps by chance. That is its job. But it has to be called "undetermined", never an attack, and nothing may be rolled back.
- The trial runs showed that the live system called seven unrelated alerts an attack, because few alerts always fit into ten accounts. The live classifier now checks in every window whether alerts are linked. When the check finds nothing, the share of ten accounts alone is no longer reported as an attack.
- One trial (seed 101) blamed a harmless release for one or two alerts. The live classifier now needs at least five alerts that only the new version raises.
- Signatures: a third one, built only on hash functions (SLH-DSA, FIPS 205). On 30 November 2026 a new quantum attack on the mathematics behind ML-DSA was published. It is far from practical. Ed25519 would break on a quantum computer anyway, so the two signatures we had could in theory fail together.

These changes concern the live services only. The method and the numbers of the final test (version 4) stay as they were.

**Changed after the first two runs with real containers (seeds 1 to 3):**

| Run | Passed | What was wrong |
|---|---|---|
| 1 ([53094367152](https://github.com/Vineetsahoo/Palamedes/actions/runs/53094367152)) | 9 of 15 | Every diagnosis was right, but no rollback was proposed. The fix bot compared the release with its own settings file, and only the scorer had the new one. The signed rollback no longer needs that file. In one case some calm payments were missing, because the test did not check that Kafka had taken them. It does now. |
| 2 ([53096044747](https://github.com/Vineetsahoo/Palamedes/actions/runs/53096044747)) | 12 of 15 | Every rollback worked. The test read only the last verdict, which becomes "attack" once the release is undone. It now reads every sealed verdict. That makes the other situations stricter: one wrong verdict at any time fails them. |

Because of these changes, seeds 1 to 3 are no longer unseen. The run that counts also uses seeds 4 and 5, which nobody had run before. It passed 25 of 25, and so did a second run of the same code. See [results](../../results-v5.md).

We report every run, also the failed ones. Settings may be tuned on seeds 101 and higher before the saved run.
