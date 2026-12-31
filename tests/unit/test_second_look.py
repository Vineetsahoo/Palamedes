"""The second look: an attack must stay visible when a bad release floods the alert queue."""

from __future__ import annotations

import random
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from evaluation.pack import ReplayPack, evaluate_pack_offline
from palamedes.concentration import MIN_ALERTS, account_share, chance_limit, second_look
from palamedes.counterfactual import run_counterfactual_replay
from palamedes.decide import decide
from palamedes.evidence import RawWindowSignals, build_evidence_record
from palamedes.model import FraudModel
from palamedes.schema import AdapterConfig

T0 = datetime(2022, 9, 6, 10, 0, tzinfo=UTC)
ATTACK = [("hub", f"mule{i}") for i in range(40)]


def spread(n: int, seed: int = 1) -> list[tuple[str, str]]:
    """Alerts between accounts that almost never repeat."""
    rng = random.Random(seed)
    return [(f"a{rng.random()}", f"b{rng.random()}") for _ in range(n)]


def release_signals(**overrides: object) -> RawWindowSignals:
    base: dict[str, object] = {
        "window_start": T0,
        "window_end": T0 + timedelta(hours=1),
        "score_jsd": 0.2,
        "alerts_count": 600,
        "payments_count": 1000,
        "normal_alert_rate": 0.01,
        "normal_volume": 1000.0,
        "mix_jsd": 0.01,
        "top_10_accounts_alerts": 40,
        "invalid_count": 0,
        "duplicate_count": 0,
        "total_raw_count": 1000,
        "current_lag": 10.0,
        "normal_lag": 10.0,
        "error_count": 10,
        "normal_error_count": 10.0,
        "dbt_failed": 0,
        "release_recent": 1,
        "missing_signal": 0,
        "alerts_removed": 0.95,
        "source_failures": {},
    }
    return RawWindowSignals(**{**base, **overrides})  # type: ignore[arg-type]


def test_few_random_alerts_look_concentrated_by_chance() -> None:
    assert account_share(spread(10)) == 0.5  # above the 30% limit with no attack at all
    assert account_share(spread(200)) < 0.1


def test_an_alert_that_touches_two_top_accounts_counts_once() -> None:
    assert account_share([("a", "b")] * 20) == 1.0


def test_chance_limit_grows_when_there_are_fewer_alerts() -> None:
    calm = spread(300)
    assert chance_limit(calm, 10) > chance_limit(calm, 100)
    assert chance_limit(calm, 40, seed=3) == chance_limit(calm, 40, seed=3)


@pytest.mark.parametrize("count", [6, 8, 10])
def test_a_small_attack_can_be_seen(count: int) -> None:
    """Small attacks matter: at one real hour the model may raise only a handful of alerts."""
    assert second_look(ATTACK[:count], spread(300)).attack is True
    assert second_look(spread(count, seed=4), spread(300)).attack is not True


def test_a_chain_of_payments_counts_as_linked() -> None:
    chain = [(f"c{i}", f"c{i + 1}") for i in range(12)]
    look = second_look([*chain, *spread(12)], spread(300))
    assert look.share_left == 0.5
    assert look.attack is True


def test_ordinary_bursts_in_the_past_are_not_an_attack() -> None:
    """A shop that is paid ten times in a row on calm days may be paid ten times today."""
    calm = [a for i in range(30) for a in ([(f"p{i}-{j}", f"shop{i}") for j in range(10)])]
    assert second_look([(f"x{j}", "shop") for j in range(10)], calm).attack is not True


def test_more_alerts_than_history_is_unknown() -> None:
    assert second_look(ATTACK, spread(20)).attack is None


def test_random_alerts_rarely_pass_the_chance_check() -> None:
    calm = spread(300)
    wrong = sum(second_look(spread(25, seed=s), calm).attack is True for s in range(100, 300))
    assert wrong <= 10  # at most 5% of 200 quiet windows


def test_an_attack_passes_the_chance_check() -> None:
    assert second_look(ATTACK, spread(300)).attack is True


@pytest.mark.parametrize("count", [0, MIN_ALERTS - 1])
def test_too_few_alerts_is_unknown_and_never_no(count: int) -> None:
    look = second_look(ATTACK[:count], spread(300))
    assert look.attack is None
    assert look.alerts_left == count


def test_no_calm_history_is_unknown() -> None:
    assert second_look(ATTACK, []).attack is None


def test_a_bad_release_no_longer_hides_the_attack() -> None:
    look = second_look(ATTACK, spread(300))
    verdict, reasons = decide(build_evidence_record(release_signals(second_look=look)))
    assert verdict == "bad_release_and_possible_attack"
    assert "share_left" in reasons


def test_a_bad_release_alone_stays_a_bad_release() -> None:
    look = second_look(spread(25, seed=9), spread(300))
    verdict, _ = decide(build_evidence_record(release_signals(second_look=look)))
    assert verdict == "bad_release"


def test_a_missing_second_look_is_said_openly() -> None:
    evidence = build_evidence_record(release_signals())
    assert evidence.share_left is None
    assert evidence.unavailable["share_left"] == "no_second_look"
    few = build_evidence_record(release_signals(second_look=second_look(ATTACK[:2], spread(50))))
    assert few.alerts_left == 2
    assert few.unavailable["share_left"] == "too_few_alerts_to_tell"


def test_the_second_look_only_adds_warnings() -> None:
    """A first look that already sees the attack is never cancelled by the second."""
    look = second_look(spread(25, seed=9), spread(300))
    evidence = build_evidence_record(release_signals(top_10_accounts_alerts=400, second_look=look))
    assert decide(evidence)[0] == "bad_release_and_possible_attack"


def _pack(incident_type: str, severity: str, seed: int, expected: str) -> ReplayPack:
    return ReplayPack(
        pack_id="t",
        incident_type=incident_type,
        severity=severity,
        seed=seed,
        started_at=T0.isoformat(),
        duration_minutes=60,
        model_version="xgb-hi-small-v1.0",
        expected_verdict=expected,
        has_attack=incident_type == "M3",
    )


@pytest.mark.parametrize("severity", ["easy", "medium", "hard"])
@pytest.mark.parametrize("attack", ["A1", "A2", "A3", "A4"])
def test_m3_reports_both_causes(severity: str, attack: str) -> None:
    pack = replace(
        _pack("M3", severity, 7, "bad_release_and_possible_attack"), attack_variant=attack
    )
    result = evaluate_pack_offline(pack, AdapterConfig(accepted_schema_versions=(1,)))
    assert result["verdict"] == "bad_release_and_possible_attack"


@pytest.mark.parametrize("seed", range(5))
def test_d1_does_not_invent_an_attack(seed: int) -> None:
    pack = _pack("D1", "medium", seed, "bad_release")
    result = evaluate_pack_offline(pack, AdapterConfig(accepted_schema_versions=(1,)))
    assert result["verdict"] == "bad_release"


def test_replay_returns_the_alerts_that_both_versions_raise(
    small_model: FraudModel, raw_payments: list[dict[str, object]]
) -> None:
    adapter = AdapterConfig(accepted_schema_versions=(1,))
    same = run_counterfactual_replay(
        raw_payments, adapter, adapter, small_model, small_model, 0.0, 0.0
    )
    assert len(same.kept_alert_accounts) == len(raw_payments)
    none_left = run_counterfactual_replay(
        raw_payments, adapter, adapter, small_model, small_model, 0.0, 1.1
    )
    assert none_left.kept_alert_accounts == ()
    assert none_left.alerts_removed == 1.0


def test_the_console_shows_the_second_look() -> None:
    from pathlib import Path

    from console.store import PalamedesConsoleStore

    store = PalamedesConsoleStore(repo_root=Path(__file__).resolve().parents[2])
    view = store.simulate_incident("M3")
    rows = {row.key: row for row in view.evidence_rows}
    assert view.possible_attack
    assert rows["share_left"].now_display == "100%"
    quiet = {row.key: row for row in store.simulate_incident("D1").evidence_rows}
    assert quiet["share_left"].is_missing
