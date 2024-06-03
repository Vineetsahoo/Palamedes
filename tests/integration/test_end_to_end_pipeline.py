"""Integration tests: full offline-to-live score equivalence, B1-B7 runner, and FastAPI console."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from console.app import create_app
from evaluation.eval_runner import run_b1_to_b7_evaluation
from evaluation.train import train_and_save_model
from injector.mixed import inject_incident
from palamedes.model import CanaryConfig, score_stream
from palamedes.schema import AdapterConfig, validate_and_adapt_event
from services.scorer.handler import ScorerProcessor
from services.validator.handler import ValidatorProcessor


def test_live_scorer_matches_offline_scores_and_counts(tmp_path: Path) -> None:
    model, _ = train_and_save_model(model_dir=tmp_path / "models", seed=42)
    batch = inject_incident("A1", severity="medium", seed=7, log_path=None)

    validator = ValidatorProcessor(AdapterConfig(accepted_schema_versions=(1,)))
    scorer = ScorerProcessor(
        active_model=model,
        canary_config=CanaryConfig(active_version=model.metadata.model_version),
    )

    valid_events = []
    live_scores = []
    for raw in batch.events:
        topic, payload = validator.process_one(raw)
        if topic == "tx.valid":
            res = validate_and_adapt_event(
                payload, AdapterConfig(accepted_schema_versions=(1,)), batch.truth.started_at
            )
            assert res.event is not None
            valid_events.append(res.event)
            live_scores.extend(scorer.score_event(res.event))

    offline_scores = score_stream(valid_events, model)
    assert len(live_scores) == len(valid_events) == len(offline_scores)
    assert [round(float(x["score"]), 6) for x in live_scores] == [
        round(x.score, 6) for x in offline_scores
    ]


def test_b1_to_b7_and_shuffled_label_check() -> None:
    res = run_b1_to_b7_evaluation(seed_base=100)
    assert res["b5_full_classifier_macro_f1"] >= res["b2_score_only_macro_f1"]
    assert res["shuffled_label_macro_f1"] < 0.45
    assert res["b7_good_fix_passed"] is True
    assert res["b7_bad_fix_blocked"] is True


def test_console_api_and_pages_work() -> None:
    client = TestClient(create_app())
    assert client.get("/healthz").status_code == 200
    assert client.get("/").status_code == 200
    assert client.get("/incidents").status_code == 200
    assert client.get("/incidents/inc-m1-seed7").status_code == 200
    assert client.get("/incidents/inc-m1-seed7/repair").status_code == 200
    assert client.get("/system").status_code == 200

    sim = client.post("/api/simulate", json={"incident_type": "M1", "seed": 9, "es_down": True})
    assert sim.status_code == 200
    assert sim.json()["verdict"] == "pipeline_fault_and_possible_attack"
