# Credits and licences

## The two papers

| Paper | Authors | What we use | What we add |
|---|---|---|---|
| [Realistic Synthetic Financial Transactions for Anti-Money Laundering Models](https://arxiv.org/abs/2306.16424), NeurIPS 2023 | Erik Altman, Jovan Blanuša, Luc von Niederhäusern, Béni Egressy, Andreea Anghel, Kubilay Atasu (IBM Research and ETH Zurich) | The HI-Small data, its laundering patterns, and the published F1 of 63.23 as the number to compare with | The question of what a bad release does to an attack in that data |
| [Automatic Model Monitoring for Data Streams](https://arxiv.org/abs/1908.04240), KDD 2019 workshop | Fábio Pinto, Marco O. P. Sampaio, Pedro Bizarro (Feedzai) | The idea of comparing recent scores with earlier ones, without labels | Evidence from the pipeline that names a cause |

> Palamedes builds on AMLworld by Altman et al. (IBM Research and ETH Zurich) and SAMM by Pinto, Sampaio and Bizarro (Feedzai). It is an independent student project. It is not affiliated with or endorsed by IBM, ETH Zurich or Feedzai.

## Data and code from others

| What | Licence | In this repository? |
|---|---|---|
| [HI-Small](https://github.com/IBM/AML-Data) | CDLA-Sharing-1.0 | No. Only the scripts that read it. |
| [AMLSim sample](https://github.com/IBM/AMLSim) | Apache-2.0 | No. Used for practice, never for results. |
| Fonts: Anton, STIX Two Text, Grenze Gotisch | SIL Open Font Licence 1.1 | Yes, with their licence files |

## Patent note

Feedzai holds US patents on automatic model monitoring for data streams, such as [US11451568B2](https://patents.google.com/patent/US11451568). The MIT licence of this repository covers our code only. Get legal advice before any commercial use.

## Signature standards

ML-DSA is [FIPS 204](https://csrc.nist.gov/pubs/fips/204/final), published by NIST. We use the implementation in the Python package `cryptography`, and wrote no cryptography ourselves.
