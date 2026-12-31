# Python scorer and a simulation of the Flink job (Task 12.4)

> **No Flink cluster has run this.** `TwoSidedFlinkSimulator` is ordinary Python that follows the same steps, so its speed says nothing about Flink. The job in `streaming/job.py` is an outline without sources or sinks, and its image has an older Python that cannot load this project's code.

Measured on `655` chronological synthetic events (`A1`, `medium`, `seed=42`, 1 simulated hour) using the shared `xgb-hi-small-v1.0` model.

| Engine | Events | Total time (ms) | Throughput (events/sec) | Max score difference |
|---|---:|---:|---:|---:|
| Python streaming scorer (`score_stream`) | 655 | 227.00 | 2,885 | baseline |
| Python simulation of the two-sided job (`TwoSidedFlinkSimulator`) | 655 | 185.56 | 3,530 | `5e-07` |

## Decision

- Score parity passes within `5e-07` floating-point tolerance.
- Feature extraction throughput benchmark (`tests/load/test_throughput.py`) exceeds the `1,500 events/sec` N1 target on a single local process.
- The scorer (`services/scorer/`) and the simulation (`streaming/job.py`) share `palamedes.features` and `palamedes.model`, keeping the `stream` Compose profile optional when running on constrained 16 GB hosts.
