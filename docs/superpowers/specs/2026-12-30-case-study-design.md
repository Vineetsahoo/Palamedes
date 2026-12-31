# Palamedes version 4: detailed design

Written 30 December 2026 for Vineet Sahoo, sole maker. Status: approved on 31 December 2026, before any test in section 4 was run. The final test ran once on 31 December 2026: [results](../../results-v4.md).

Version 4 tests one claim on IBM's data: a bad software release can hide a laundering attack that the system had already caught. It repairs that, signs the evidence, and tells the story in a case study, one web page and a LinkedIn post.

## 1. What the code shows today

Reading the code for this design turned up four facts that shape everything below.

1. **The replay test does not use the fraud model.** `evaluation/pack.py` gives each payment a fixed score, such as 0.88 for an attack. A bad model is also a fixed number. The old results test the rules, not the detection.
2. **"Look twice" would fail in its simple form.** When few alerts are left, ten accounts always hold a big share of them. In a check with random alerts and no attack, the share was 50% with 10 alerts, 25% with 20 and 10% with 50. The 30% limit would shout "possible attack" at almost every quiet hour. The repair needs a chance check (section 4).
3. **IBM's GitHub sample is only good for practice.** It marks accounts as laundering, not payments. It has no currency, payment type or clock time. The real tests need HI-Small.
4. **Two parts count account share in different ways.** The live collector counts alerts that touch the top ten accounts. The replay test adds up both ends of each alert, so it can count one alert twice. Both must use the collector's way.

## 2. Limits for the laptop

| Limit | Value |
| --- | --- |
| Docker, Kafka, Elasticsearch, Airflow, Flink | Not started at all |
| Memory for any one command | Under 2 GB |
| Processor | 2 threads (`nthread=2`) |
| Longest single command | 10 minutes, with a progress line and a saved result |
| Disk | About 1 GB, with the HI-Small file |
| New packages | One: `cryptography`, only for signing |

These limits are realistic. In a test on a 2-core machine, the project's own feature step handled 500,000 payments in 7 seconds with 233 MB of memory. Training on 500,000 rows of random numbers took 4 seconds. Reading the real file will add to that.

The full HI-Small run (5 million payments) is one optional step. It can run in the cloud, or once on the laptop while plugged in.

## 3. The data

### Practice data: IBM's AMLSim sample

120,558 payments, already public on IBM's GitHub under Apache-2.0. Use it to check that loading, windows and charts work. No result from it appears in the case study.

### Real data: five banks from HI-Small

We do not cut random rows or random accounts. We take **the full view of five banks**. A real bank also sees only its own payments, so this is small and realistic at once.

- **Which banks:** list every bank with 50,000 to 150,000 payments, shuffle with seed 7, take the first five with at least 30 laundering payments. If fewer than five qualify, widen the range and write that down.
- **What we keep:** every payment where either side is at that bank, in time order.
- **Split by time:** first 60% to train, next 20% to practise, last 20% to test. The test part is opened once.
- **No tail:** payments after 10 September 2022 are left out of training, practice and test. That tail has 1,108 payments, and 57 to 73% of them are laundering, against about 0.1% overall, so a test on it is trivial ([arXiv 2605.18913](https://arxiv.org/abs/2605.18913)). *Added on 31 December 2026, before any run.*
- **Normal hours only:** hours with less than half the usual volume, or with 5 or more laundering payments of their own, are not used as background.
- **Patterns:** a pattern belongs to the part in which it starts. It may end later. *Added on 31 December 2026, before any run.*
- **Check on arrival:** SHA-256 fingerprint, row count of 5,078,345, column names and pattern names. Stop if anything differs.

The data stays in `data/`, which git ignores. The repo holds only the script.

### Making an attack hour

1. Take one of IBM's own laundering patterns with at least 8 payments.
2. Take one normal hour from one of the five banks, plus the 6 hours before it.
3. Replay the pattern inside that hour. Keep the order, amounts and accounts, and squeeze only the clock times.

IBM's patterns run over days, so squeezing them is our change. The case study says so.

## 4. The experiment

> Changed by [section 4b](#4b-what-the-practice-days-changed-31-december-2026). The five-bank test was only run on its practice days.

### The question

When a bad release adds false alerts, does the system still report the attack that is there?

### Two kinds of bad release

| Release | How we make it | Why |
| --- | --- | --- |
| Alert limit set too low | Lower the limit until there are 0, 1, 2, 3, 5 or 10 false alerts per real one | Gives a clean curve |
| Model trained on damaged data | Train the same model with amounts in the wrong unit | Shows it with a natural mistake |

Both use real model scores. Nothing is set from the answer key.

### Ways to decide

| | Method | In plain words |
| --- | --- | --- |
| A | Today's rule | Do ten accounts hold 30% of all alerts? |
| B | Lower limit | Same, with the best limit found on the practice days |
| C | Look twice | Remove alerts the older model does not raise, then use the 30% rule |
| D | Chance check | Is the share higher than chance would give for this many alerts? |
| E | **Look twice and chance check** | Remove those alerts first, then do the chance check |
| G | Score mapping | Move the new version's limit until it raises as many alerts as usual, then use the 30% rule |

**Why G was added** *(31 December 2026, before any run)*. Feedzai's [MUSE](https://arxiv.org/abs/2602.11776) maps the scores of a new model to a fixed scale, so its alert numbers stay the same after an update. Then a bad release may cause no spike at all. That is the first thing a reader from Feedzai would ask about. Our version is a short copy of the idea, not their system. It undoes a loosened limit completely. With the damaged model the question stays open: alert numbers look normal, but is the attack still among them?

SAMM is shown beside them as context. It says that something changed, and was never meant to say which cause, so it is not scored as a loser.

The application reports a possible attack when A **or** E finds one, so that a repair never removes a warning we have today. That combined rule is reported as a sixth line, F, with the same limit on wrong warnings.

**The chance check.** Draw the same number of alerts from that bank's calm hours, 1,000 times. Flag the attack only if today's share is above 99% of those draws. With fewer than 5 alerts left, answer "too few to tell", never "no attack".

### Size

Up to 40 patterns for testing, 5 per type, each at six false-alert levels. Every attack hour has a twin hour with the same release and no attack. With the damaged model added, that is about 560 hours. The practice days use the same recipe with other patterns.

### What we measure

- **Hidden attacks:** attack hours where the answer never mentions an attack.
- **Wrong warnings:** twin hours where the answer mentions one anyway.
- **Extra work:** extra alerts per hour, turned into analyst hours with a formula the reader can change.

Hours where the good model raised fewer than 5 alerts on the attack are counted separately. There the model missed it, and nothing was hidden. Every rate gets a 95% range, and the five banks are also shown one by one.

### Pass marks, fixed now

- E still reports the attack in at least 90% of hours with 5 false alerts per real one.
- E gives a wrong warning in at most 10% of twin hours.
- E beats B by at least 10 points on one of these, and is not worse on the other by more than 2.

### If it does not pass

| What happens | The story becomes |
| --- | --- |
| Attacks are rarely hidden | "I expected attacks to be hidden. On IBM's data they mostly were not." |
| B or D is as good as E | "A fixed 30% limit is a trap, and the fix is simple." |
| E gives too many wrong warnings | "Looking twice helps, but here is its price." |
| G is as good as E | "Feedzai's score mapping prevents this. Looking twice is for banks that do not have it." |

All of these can be posted. We do not change the pass marks after seeing the results.

### Test 1, the comparison with IBM

Train once on all of HI-Small with the project's features and report F1 beside IBM's 63.23. Report it twice: with the tail, as IBM's split has it, and without. Within 5 points counts as close. If the full run is skipped, the case study quotes 63.23 as IBM's result and says we did not repeat it.

## 4b. What the practice days changed (31 December 2026)

The practice days exist to find problems before the test days are opened. They found three.

| Found on the practice days | Change |
| --- | --- |
| The five banks are too small. The model raised 5 or more alerts in only 4 attack hours, and the second look reported none of them. | The main test now uses the whole network, all 5 million payments, as a company that serves many banks would see it. |
| "Ten accounts hold 30% of the alerts" is true in most quiet hours, because a normal hour has about 13 alerts. | The second look now asks how many alerts are **linked** through shared accounts. A hub, a chain and a cycle each form one group. Unrelated alerts do not. |
| Draws of single alerts from the past ignore that ordinary alerts can come in bursts. | Chance is measured on alerts that followed each other on calm days. |

The change was made after four practice runs: one on five banks and three on the network. Several measures were tried on them (top ten accounts, busiest account, linked alerts, each against two kinds of chance), so the practice numbers are too kind to the method. Only the test days count.

### The final test

- **Data:** all payments up to 10 September 2022, in time order. 60% to train, 20% to practise, 20% to test. The last days are scored once, only for the comparison with IBM's split.
- **Attack hours:** every IBM pattern that starts in the test days and has at least 6 payments, replayed inside 10 different hours. If the model raises fewer than 5 alerts on it, the attack counts as missed by the model and is reported separately. Nothing was hidden there.
- **Quiet hours:** every full hour with at least half the usual volume, with laundering taken out by its label.
- **Untouched hours:** the same hours as they are, to see how often each method warns in normal life.
- **Releases:** a loosened limit that adds 0, 10, 25, 50, 100, 200 or 400 false alerts in the hour, and the model trained on amounts in the wrong unit.
- **Methods:** eight, listed in `METHODS` in `evaluation/network.py`. Ours is `twice_linked`.
- **Ranges** are given for patterns, not hours, because one pattern in ten hours is not ten independent attacks.

### Pass marks, fixed before the test days

Read at 50 extra false alerts in the hour:

- `twice_linked` reports the attack in at least 90% of the attack hours.
- `twice_linked` warns wrongly in at most 10% of the quiet hours.
- `twice_linked` beats `lower_limit` by at least 10 points on one of these, and is not worse on the other by more than 2.

These are the marks from section 4. Only the place where they are read moved, from "5 false per real one" to "50 extra in the hour".

If `linked` does as well without a replay, or score mapping prevents the problem, the case study says so.

## 5. Changes to the application

The parts stay as they are. No service, database table or Kafka topic changes in this release.

| File | Change |
| --- | --- |
| `evaluation/ibm_data.py` (new) | Read HI-Small, its patterns file and the AMLSim sample |
| `evaluation/five_banks.py` (new) | Pick the banks and save one small Parquet file each |
| `evaluation/hidden_attack.py` (new) | Run section 4 and save one row per hour to CSV |
| `palamedes/concentration.py` (new) | Account share, chance check and "too few to tell". Pure functions, no files or network |
| `palamedes/counterfactual.py` | Also return which alerts the older version still raises |
| `palamedes/schema.py` | Three optional evidence fields: alerts left, share left, share expected by chance |
| `palamedes/decide.py` | After a confirmed bad release, report a possible attack if either look finds one |
| `evaluation/pack.py` | Count account share the collector's way |
| `evaluation/eval_runner.py` | Rename its output "rule checks", so nobody reads 100% as a result |
| `palamedes/seal.py` (new) | Hash chain, signing and checking (section 6) |

Two safety rules stay: a technical cause never hides an attack, and unknown never becomes zero.

**Tests to write first**

- M3 at medium level reports both the bad release and the possible attack. This fails today.
- A bad release with no attack does not report one.
- Four alerts left gives "too few to tell".
- The same seed gives the same CSV, byte for byte.
- No evidence value is read from the answer key.

## 6. Signed evidence

### What gets signed

One record per incident: the evidence, the verdict, which model files were compared (by fingerprint), the replay result, who approved, and the fingerprint of the record before it. That last part makes a chain, so a removed or swapped record shows.

### How

- **Two signatures on each record:** ML-DSA-65, the quantum-safe one, and Ed25519, the common one today. Both must be valid.
- **Two approvals for a fix,** with two separate keys. As sole maker you hold both in the demo, and the case study says a bank would give them to two people.
- **Model files** are signed too, and checked before loading.
- **Private keys** stay in a `.keys/` folder, which step 10 adds to `.gitignore` first. Only public keys go in the repo.
- **The newest fingerprint** is printed in the GitHub release, so we cannot quietly rewrite our own history.

### Tamper tests, protection off and then on

1. Change one number in an old record.
2. Delete a record from the middle.
3. Swap two records.
4. Approve a harmful fix with one stolen key.
5. Replace the model file.

Deleting the newest records is caught only by comparing with the fingerprint in the GitHub release. We say that too.

### Known risk

`cryptography` 51.0.1 failed to load on the test version of Python 3.15 used here, and worked on 3.13. Check it on your Python 3.15.0 first. If it fails, sign with the OpenSSL command line (version 3.5 or later), which needs no package.

### The quantum demo

A 60-line Python script shows quantum key exchange (BB84): about 0% errors with nobody listening, about 25% with a listener. It needs no package. It is a teaching box, not part of the system. Qiskit, ML-KEM and SLH-DSA wait for a later version.

## 7. The website

One page, about three minutes to read, in the current red, black, bone and blue. No new library. It removes far more code than it adds.

| | Section | Words on screen | Picture and movement |
| --- | --- | --- | --- |
| 1 | Opening | "A bad release can hide an attack." One line on what Palamedes is. | Blindfolded head, as now |
| 2 | The hidden attack | "The attack is still there. You just can't see it." | Slider adds false alerts until the red dots are lost. Real numbers from the results file |
| 3 | Look twice | "Remove the noise. Check again." | The noise falls away and the red dots return |
| 4 | Proof that lasts | "Change one word and the seal breaks." | One record. The visitor edits a word and the seal cracks |
| 5 | Built on their work | Both papers, both teams, links, and the "not endorsed" line | Plain text on bone |
| 6 | Read more | Case study PDF, code, limits | Three links |

- **Phone first:** one column from 360 px, slider at least 44 px tall, no sideways scrolling.
- **For everyone:** works with a keyboard, with reduced motion and with JavaScript off. Then the slider becomes a small table.
- **Removed:** seven scenes, the wireframe, the 13 incident steps, the scenario form, `scripts/record_scenarios.py` and `site/scenarios.json`. The artwork stays in `assets/`.
- **Not published:** the console, as before.
- Section 2 is built only after the results exist. It never shows invented numbers.

## 8. The case study document

A4 portrait, about 10 pages, made from one HTML file and saved as a PDF from the browser. No new tool.

**Look**

- **Colours:** bone `#EFE6DA` for the page, ink `#0E0C0C` for text, red `#C8151C` only for the attack, blue `#1C22E6` only for our repair.
- **Type:** Anton for titles, STIX Two Text for reading at 11 pt. Grenze Gotisch only for the words "Look twice" on the cover.
- **Layout:** one text column with a side margin for short notes. Body pages stay calm, and only the cover uses a full scene.

**The four pictures**

1. **Timeline of the morning.** Hours across, alerts up, four short labels. Marked "invented example".
2. **The main chart.** False alerts per real one across, attacks still reported up. Method A in red, E in blue, B to D in thin ink lines, each named on the line, with the 95% range shaded.
3. **Before and after.** The same alerts twice, as dots. Attack dots are red in both.
4. **The signed record.** One record, its two signatures and its link to the one before.

**The cost box in chapter 2.** Extra alerts, times minutes per alert, times cost per hour. We give the formula and one example marked as an example. The Starling and TD Bank fines are quoted as published, and we do not claim Palamedes would have prevented them.

The chapter list, the reader table and the five other documents are in the plan.

## 9. LinkedIn

- The PDF attached to the post, with the finding on page 1 and the main chart by page 3.
- One picture for sharing: the main chart, readable on a phone, with "synthetic data" written on it.
- Post text as drafted in the plan, with the brackets filled from the results file.
- IBM Research and Feedzai tagged once each. No emails for now.

## 10. Steps for Claude Code

One step per session, each on its own branch with a pull request that you merge. Start a fresh session for each one, so it stays fast.

| Step | Do | Done when |
| --- | --- | --- |
| 1 | Save this design and the pass marks in the repo | Merged before any test runs |
| 2 | `ibm_data.py` with the AMLSim sample | 120,558 payments and 20,000 accounts load |
| 3 | HI-Small checks and `five_banks.py`. **You** put the file in `data/` and run the command | Five Parquet files, and a one-page data note |
| 4 | Train on the five banks | Scores saved, whatever they are |
| 5 | `concentration.py` and its tests | The random-alert check gives few wrong warnings |
| 6 | Second look in `counterfactual.py` and `decide.py` | M3 reports both causes |
| 7 | `hidden_attack.py` on the practice days | Settings chosen and written down |
| 8 | **You** run it once on the test days | CSV and main chart saved |
| 9 | **Stop.** Read the results together | You choose the story |
| 10 | `seal.py` and the five tamper tests | Off and on results saved |
| 11 | Optional: full HI-Small run | F1 beside 63.23 |
| 12 | Results report, data note, corrected README | Every number links to a file |
| 13 | Case study PDF and the other documents | You approve the text |
| 14 | One-page website | Works on a phone and with a keyboard |
| 15 | Secret scan of the whole history, then you make the repo public | Links open while signed out |
| 16 | You post | |

**Text to start each session**

```
Read docs/AGENTS.md and docs/superpowers/specs/2026-12-30-case-study-design.md.
Do only step N. Do not start Docker. Use at most 2 threads and 2 GB of memory.
Never run the test days yourself. Write the test first. Show me the result and what you did not run. Stop there.
```

## 11. What your approval covers

`docs/AGENTS.md` says to ask first about these. Approving this design approves them:

- adding the `cryptography` package, for signing only
- the changes and new files in `evaluation/` listed in section 5
- three optional fields in the evidence record, kept out of the database for now
- a new decision rule after a confirmed bad release
- removing the website parts named in section 7, with their tests and script
- marking the old results as rule checks

Not included, and still to be asked: changes to `evaluation/gate.py`, `packs/`, the workflows or the limits in `config/`.

## 12. Limits we will state

- The data is synthetic. No real bank was involved.
- The attacks are IBM's patterns, squeezed into one hour by us.
- Five mid-size banks, not all of them. A very large bank may behave differently.
- If the older model also misses the attack, looking twice cannot find it.
- Signatures prove that a record did not change. They do not prove that it was right.
- Signed logs are not new. Signing the proof that a fix did not hide an attack is our addition.
