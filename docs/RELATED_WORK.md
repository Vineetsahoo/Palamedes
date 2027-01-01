# What IBM and Feedzai have built, and where Palamedes fits

Written on 1 January 2027 from their public papers and pages. It is a reading list with notes, not a full literature review. Neither company took part in this project.

## The short version

Both teams have worked for years on two of the three questions below. The third is where Palamedes tries to add something small.

| Question | IBM Research | Feedzai | Palamedes |
|---|---|---|---|
| Who launders money? | Graph models and synthetic data | Graph models and alert ranking | Uses IBM's data. Does not try to catch more. |
| Did something change in a live model? | Not the focus of the papers we read | SAMM, feature monitoring | Uses SAMM's idea, then asks for the cause |
| How do you undo a bad change without hiding an attack? | STRATUS undoes changes in cloud systems | MUSE updates models smoothly. Its paper does not describe going back. | **This is our part:** go back to the older model, and first show that no linked group of alerts disappears |

## IBM Research

| Year | Work | What it does | How Palamedes relates to it |
|---|---|---|---|
| 2023 | [AMLworld](https://arxiv.org/abs/2306.16424) | A virtual world of payments in which every laundering payment is known | Our test data and attack patterns |
| 2024 | [Graph Feature Preprocessor](https://arxiv.org/abs/2402.08593) | Finds laundering shapes in payment networks in real time, as input for tree models | We compare our model with its published scores. Their features would let our model see more attacks. |
| 2024 | [Provably powerful graph networks for directed multigraphs](https://arxiv.org/abs/2306.11586) | Graph networks that can find these shapes | Not used. It needs more computing power than this project has. |
| 2023 | [Privacy-preserving federated learning for finance](https://research.ibm.com/blog/privacy-preserving-federated-learning-finance) | Banks and a payment network train one model together without showing each other their data | Our locked package is much simpler: one bank hands one incident to one reader |
| 2025 | [ITBench](https://arxiv.org/abs/2502.05352) | Tests how well AI agents solve real IT incidents | Our live test has the same spirit: known faults in a running system, and a written pass mark |
| 2025 | [STRATUS](https://research.ibm.com/publications/stratus-a-multi-agent-system-for-autonomous-reliability-engineering-of-modern-clouds), with the University of Illinois | Agents that repair cloud systems. Every action must be undoable, and a repair that makes things worse is undone. | Closest to our repair. They measure the health of the system. We add one more question: does the repair hide an attack? And people sign, not agents. |
| 2024 | [ML-KEM and ML-DSA](https://research.ibm.com/blog/nist-pqc-standards) | Two of the first three quantum-safe standards, developed by IBM researchers with partners | We use both |
| 2026 | [Note on a new attack on lattices](https://research.ibm.com/blog/anthropic-pqc-security) | Explains why the standards still hold, and advises being able to change methods and mixing different mathematics | The reason for our third signature |

## Feedzai

| Year | Work | What it does | How Palamedes relates to it |
|---|---|---|---|
| 2019 | [SAMM](https://arxiv.org/abs/1908.04240) | Notices sudden changes in a live fraud model without labels, and writes a report. The paper names a hot sale, a fraud attack and a data problem as possible causes. | Our starting point. We build the step after the alarm: which cause, and what to do |
| 2020 | [ARMS](https://research.feedzai.com/publication/arms-automated-rules-management-system-for-fraud-detection/) | Chooses which fraud rules should stay active, because rules get worse over time | Close in spirit. Our repair is narrower: it can only return to the version before |
| 2021 | [Alert ranking with graphs](https://arxiv.org/abs/2112.07508) | Ranks money-laundering alerts with links between accounts. Reports about 80% fewer false alerts while keeping over 90% of true ones. | It used links between accounts before us |
| 2021 | [GuiltyWalker](https://research.feedzai.com/wp-content/uploads/2022/08/Oliveira_GuiltyWalker_KDD-MLF2021.pdf) | Measures how close an account is to known criminals | Not used. It needs labels, which a bank does not have on the day of a release. |
| 2022 | [LaundroGraph](https://arxiv.org/abs/2210.14360) | Learns normal behaviour of customers without labels | A possible answer to our weakness with busy accounts |
| 2022 | [Lightweight feature monitoring](https://arxiv.org/abs/2207.08640) | Watches every input of a model for drift | Could tell us earlier that an input has the wrong unit |
| 2026 | [MUSE](https://arxiv.org/abs/2602.11776) | Runs a new model silently beside the live one, then promotes it. Maps scores so that alert numbers stay steady. | **The closest to our live part.** In MUSE the old model is retired after the switch. We keep it running silently for a while after the switch. Score mapping did as well as our method when we added the check for linked alerts. |
| 2026 | [Decluttered graphs for money laundering](https://research.feedzai.com/publications/) | Shows analysts the path of the money, clearly | A better way to show a linked group than our list |

## How each team may look at Palamedes

Useful before a conversation. The answers are honest, also where they are weak.

**A fraud researcher at Feedzai**

| Likely question | Answer |
|---|---|
| MUSE keeps the alert rate steady. Why is this needed? | Where scores are mapped well, a flood may never happen. Our test agrees. The check for linked alerts was still needed on top. |
| Is 30% in ten accounts a rule that anyone uses? | It is ours. We do not know how many banks use one like it. That is the first thing we would ask. |
| What about a shop with many customers? | The check warns wrongly there, in 91% to 100% of tries. A person has to look. |

**A graph or AML researcher at IBM**

| Likely question | Answer |
|---|---|
| Your model is weak. | Yes. It saw 131 of 540 attack attempts well enough. We study what a release hides, not what a model misses. |
| Why not graph features? | They are the next step. They would give more attacks to test with. |

**Someone who works on agents for operations**

| Likely question | Answer |
|---|---|
| Is this an AI agent? | No. Every step is a fixed rule that can be read. It proposes, and two people sign. |
| What if the repair is wrong? | It can only go back to the version that ran before. After 500 payments it checks itself and says when it did not help. |

**A cryptographer**

| Likely question | Answer |
|---|---|
| Did you write any cryptography? | No. We call libraries. One of them (`pqcrypto`) is marked beta and has had no audit that we know of. Because all three signatures must be valid, it can fail without making a forgery easier. |
| Why three signatures? | They rest on different mathematics. See [security](SECURITY.md#signed-evidence). |
| Where is quantum computing in this? | Nowhere. We protect against it and do not use it. We found no measured gain for this problem. |

## What we looked at and left out

| Idea | Why not |
|---|---|
| Quantum computers for finding fraud | No gain that we could measure here, and it would be for show |
| Quantum key distribution | Needs special hardware. The website explains it with a small simulation and says so. |
| Banks comparing account lists without showing them ("private set intersection") | The right next step for laundering across banks. The [BIS project Aurora](https://www.bis.org/project/aurora) studies such tools. A quantum-safe version is still research, and writing one ourselves would be unsafe. |
| Computing on encrypted data | IBM has strong tools for it. Our problem sits inside one bank, so nothing has to stay hidden during the computation. |
