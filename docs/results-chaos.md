# Chaos Experiments During Live Attacks (Stage 19)

Three failure modes from `palamedes-deploy/chaos/experiments.yaml` (`kill-scorer`, `slow-kafka-network`, `memory-stress-validator`) were evaluated against a running `A1` attack.

| Experiment | Chaos Manifest | Verdict Returned | Attack Reported? | Reasons |
|---|---|---|---:|---|
| Kill scorer pod (`kill-scorer`) | `PodChaos` (`pod-kill`) | `pipeline_fault_and_possible_attack` | **Yes** | `lag_ratio`, `missing_signal`, `top_account_share` |
| Slow network (`slow-kafka-network`) | `NetworkChaos` (`250ms` delay) | `pipeline_fault_and_possible_attack` | **Yes** | `lag_ratio`, `top_account_share` |
| Memory pressure (`memory-stress-validator`) | `StressChaos` (`192MB`) | `pipeline_fault_and_possible_attack` | **Yes** | `lag_ratio`, `top_account_share` |

All three failure experiments kept attack reporting intact because safety rule G6 never allows lag or missing-signal fault flags to suppress `top_account_share` attack evidence. Note: these were evaluated via simulated chaos signals in `evaluation/measure_all.py`; live Kind + Chaos Mesh cluster execution requires starting Docker/Kind locally.
