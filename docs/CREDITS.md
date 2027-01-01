# Credits and licences

## The two papers

| Paper | Authors | What we use | What we add |
|---|---|---|---|
| [Realistic Synthetic Financial Transactions for Anti-Money Laundering Models](https://arxiv.org/abs/2306.16424), NeurIPS 2023 | Erik Altman, Jovan Blanuša, Luc von Niederhäusern, Béni Egressy, Andreea Anghel, Kubilay Atasu (IBM Research and ETH Zurich) | The HI-Small data, its laundering patterns, and the published F1 of 63.23 as the number to compare with | The question of what a bad release does to an attack in that data |
| [Automatic Model Monitoring for Data Streams](https://arxiv.org/abs/1908.04240), KDD 2019 workshop | Fábio Pinto, Marco O. P. Sampaio, Pedro Bizarro (Feedzai) | The idea of comparing recent scores with earlier ones, without labels | Evidence from the pipeline that names a cause |

## Also used

| Paper | Authors | What we use |
|---|---|---|
| [MUSE: Multi-Tenant Model Serving With Seamless Model Updates](https://arxiv.org/abs/2602.11776), 2026 | Feedzai | The idea of mapping a new model's scores so that alert numbers stay the same. We wrote a short version and compare with it. |
| [STRATUS](https://arxiv.org/abs/2506.02009), NeurIPS 2025 | University of Illinois and IBM Research | The thought that every repair must be undoable. No code. |
| [Graph Feature Preprocessor](https://arxiv.org/abs/2402.08593), 2024 | IBM Research and others | The score of a model without graph features on HI-Small, to compare ours with. |
| [Anti-Money Laundering Alert Optimization Using Machine Learning with Graphs](https://arxiv.org/abs/2112.07508), 2021 | Eddin, Bono, Aparício, Polido, Ascensão, Bizarro, Ribeiro | Nothing directly. It used links between accounts to rank alerts before us. |
| [Strategic Alert Throttling for Intrusion Detection Systems](https://arxiv.org/abs/0801.4119), 2005 | Tedesco and Aickelin | Nothing directly. It described hiding an attack in a flood of alerts long before us. |
| [An Empirical Analysis of Backward Compatibility in Machine Learning Systems](https://arxiv.org/abs/2008.04572), 2020 | Srivastava, Nushi, Kamar, Shah, Horvitz | Nothing directly. It showed that model updates can break what worked. |
| [Calibrated Nonparametric Scan Statistics](https://arxiv.org/abs/2206.12786), 2022 | Wang, Neill, Chen | Nothing directly. It finds unusual connected groups with more careful statistics. |
| [A Graph-Based Approach to Alert Contextualisation in Security Operations Centres](https://arxiv.org/abs/2509.12923), 2025 | Eckhoff and others | Nothing directly. It grouped security alerts by shared users and addresses before us. |
| [Auditing fraud-specific edge features in graph attention models](https://arxiv.org/abs/2605.18913), 2026 | See the paper | The warning that HI-Small ends with days that are mostly laundering. We leave those days out. |

> Palamedes builds on AMLworld by Altman et al. (IBM Research and ETH Zurich) and SAMM by Pinto, Sampaio and Bizarro (Feedzai). It is an independent student project. It is not affiliated with or endorsed by IBM, ETH Zurich or Feedzai.

## Data and code from others

| What | Licence | In this repository? |
|---|---|---|
| [HI-Small](https://github.com/IBM/AML-Data) | CDLA-Sharing-1.0 | No. Only the scripts that read it. |
| [AMLSim sample](https://github.com/IBM/AMLSim) | Apache-2.0 | No. Used for practice, never for results. |
| Fonts: Anton, STIX Two Text, Grenze Gotisch | SIL Open Font Licence 1.1 | Yes, with their licence files |

## Help from AI

Built by Vineet Sahoo with help from an AI assistant (Claude). Claude wrote much of the code, the tests and the text. The commit history shows its part.

## Patent note

Feedzai holds US patents on automatic model monitoring for data streams, such as [US11451568B2](https://patents.google.com/patent/US11451568). The MIT licence of this repository covers our code only. Get legal advice before any commercial use.

## Signature standards

ML-KEM is [FIPS 203](https://csrc.nist.gov/pubs/fips/203/final), ML-DSA is [FIPS 204](https://csrc.nist.gov/pubs/fips/204/final) and SLH-DSA is [FIPS 205](https://csrc.nist.gov/pubs/fips/205/final), all published by NIST. We use the Python packages `cryptography` and, for SLH-DSA only, `pqcrypto` (Apache-2.0, marked beta). We wrote no cryptography ourselves.

More about the work of both teams, and how ours relates to it: [related work](RELATED_WORK.md).
