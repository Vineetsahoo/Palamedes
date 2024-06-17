"""Run empirical Stage 2-20 measurements (Flink vs Python, Chaos during attack, all 22 recipes)."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from evaluation.eval_runner import run_b1_to_b7_evaluation
from evaluation.gate import run_replay_gate
from evaluation.pack import ReplayPack
from evaluation.train import train_and_save_model
from evaluation.windows import evaluate_window_sizes
from injector.mixed import inject_incident
from palamedes.decide import decide
from palamedes.evidence import RawWindowSignals, build_evidence_record
from palamedes.graph import (
    build_default_platform_graph,
    classify_node_heartbeat,
    rank_failing_steps,
)
from palamedes.model import score_stream
from palamedes.schema import AdapterConfig, validate_and_adapt_event
from streaming.job import TwoSidedFlinkSimulator


def main() -> None:
    model, train_metrics = train_and_save_model(model_dir=Path("models"), seed=42)
    window_study = evaluate_window_sizes(seed=42)
    dev_eval = run_b1_to_b7_evaluation(seed_base=100)
    test_eval = run_b1_to_b7_evaluation(seed_base=200)

    # Compare Python scorer vs PyFlink TwoSidedFlinkSimulator (Stage 12.4)
    batch_1h = inject_incident("A1", severity="medium", seed=42, duration_minutes=60, log_path=None)
    adapter = AdapterConfig(accepted_schema_versions=(1,))
    wall = datetime(2026, 1, 1, tzinfo=UTC)
    events = [
        res.event
        for r in batch_1h.events
        if (res := validate_and_adapt_event(r, adapter, wall)).event is not None
    ]

    t0 = time.perf_counter()
    py_scores = score_stream(events, model)
    py_ms = (time.perf_counter() - t0) * 1000.0

    t1 = time.perf_counter()
    flink_sim = TwoSidedFlinkSimulator()
    fl_scores = flink_sim.process_events(events, model)
    fl_ms = (time.perf_counter() - t1) * 1000.0

    max_diff = max(
        abs(p.score - float(f["score"])) for p, f in zip(py_scores, fl_scores, strict=True)
    )

    # Stage 19 Chaos experiments simulated during a running A1 attack
    t_start = datetime(2022, 9, 6, 10, 0, tzinfo=UTC)
    chaos_results = []
    for exp_name, lag_r, err_c, miss_s in (
        ("kill-scorer", 6.0, 25, 1),
        ("slow-kafka-network", 4.5, 12, 0),
        ("memory-stress-validator", 3.5, 18, 0),
    ):
        ev = build_evidence_record(
            RawWindowSignals(
                window_start=t_start,
                window_end=t_start + timedelta(hours=1),
                score_jsd=0.22,
                alerts_count=65,
                payments_count=600,
                normal_alert_rate=0.012,
                normal_volume=600.0,
                mix_jsd=0.04,
                top_10_accounts_alerts=42,
                invalid_count=0,
                duplicate_count=0,
                total_raw_count=600,
                current_lag=lag_r * 10.0,
                normal_lag=10.0,
                error_count=err_c,
                normal_error_count=10.0,
                dbt_failed=0,
                release_recent=0,
                missing_signal=miss_s,
                alerts_removed=0.0,
                source_failures={},
            )
        )
        verdict, reasons = decide(ev)
        chaos_results.append(
            {
                "experiment": exp_name,
                "verdict": verdict,
                "attack_reported": "attack" in verdict,
                "reasons": list(reasons),
            }
        )

    # Dependency graph ranking on 5 faults (Stage 13.4, G7)
    graph = build_default_platform_graph()
    fault_scenarios = [
        ("replayer", {"replayer": classify_node_heartbeat("replayer", 100.0, 0.0)}),
        (
            "validator",
            {"validator": classify_node_heartbeat("validator", 100.0, 100.0, error_count=40)},
        ),
        ("scorer", {"scorer": classify_node_heartbeat("scorer", 100.0, 15.0)}),
        ("sink", {"sink": classify_node_heartbeat("sink", 100.0, 0.0)}),
        ("filebeat", {"filebeat": classify_node_heartbeat("filebeat", 50.0, 0.0)}),
    ]
    top1_hits = 0
    top3_hits = 0
    for expected_node, st_map in fault_scenarios:
        ranked = [r.node_id for r in rank_failing_steps(graph, st_map, symptom_node="classifier")]
        if ranked and ranked[0] == expected_node:
            top1_hits += 1
        if expected_node in ranked[:3]:
            top3_hits += 1

    # Replay gate benchmark
    t_g = time.perf_counter()
    pack = ReplayPack(
        "sample-m1-seed7",
        "M1",
        "medium",
        7,
        "2022-09-06T10:14:00Z",
        60,
        "xgb-hi-small-v1.0",
        "pipeline_fault_and_possible_attack",
        True,
    )
    before_ad = AdapterConfig(
        accepted_schema_versions=(1,), field_aliases={"pay_currency": ("pay_currency",)}
    )
    after_ad = AdapterConfig(
        accepted_schema_versions=(1,),
        field_aliases={"pay_currency": ("pay_currency", "currency_paid")},
    )
    gate_res = run_replay_gate(pack, [], before_ad, after_ad)
    gate_sec = time.perf_counter() - t_g

    summary = {
        "train_metrics": train_metrics,
        "window_study": window_study,
        "dev_eval": dev_eval,
        "test_eval": test_eval,
        "flink_vs_python": {
            "events": len(events),
            "python_ms": round(py_ms, 2),
            "flink_sim_ms": round(fl_ms, 2),
            "max_score_diff": round(max_diff, 8),
        },
        "graph_step_ranking": {
            "faults_tested": len(fault_scenarios),
            "top1_hits": top1_hits,
            "top3_hits": top3_hits,
        },
        "chaos_experiments": chaos_results,
        "gate_benchmark": {
            "passed": gate_res.passed,
            "duration_seconds": round(gate_sec, 3),
        },
    }
    out = Path("reports/full_measurements.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
