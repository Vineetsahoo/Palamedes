"""Signed evidence: every change to a sealed record, approval or model must show."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from palamedes.seal import (
    approve,
    canonical,
    check_approvals,
    check_chain,
    check_file,
    load_keys,
    load_people,
    load_public,
    seal_file,
    seal_record,
)

pytest.importorskip(
    "cryptography.hazmat.primitives.asymmetric.mldsa",
    reason="signing needs the optional 'sign' packages",
    exc_type=ImportError,
)

from palamedes.seal import new_keys

BODY = {"verdict": "bad_release_and_possible_attack", "alerts": 655, "share_left": 1.0}


@pytest.fixture(scope="module")
def keys():  # type: ignore[no-untyped-def]
    return new_keys(), new_keys()


@pytest.fixture
def chain(keys):  # type: ignore[no-untyped-def]
    records: list[dict[str, object]] = []
    for i in range(5):
        records.append(
            seal_record({**BODY, "number": i}, records[-1] if records else None, keys[0])
        )
    return records


def test_an_untouched_chain_has_no_problems(chain, keys) -> None:  # type: ignore[no-untyped-def]
    assert check_chain(chain, keys[0].public) == []


def test_key_order_does_not_change_the_seal() -> None:
    assert canonical({"a": 1, "b": 2}) == canonical({"b": 2, "a": 1})
    with pytest.raises(ValueError):
        canonical({"a": float("nan")})


@pytest.mark.parametrize("attack", ["edit", "delete", "swap", "reseal"])
def test_changes_show(attack: str, chain, keys) -> None:  # type: ignore[no-untyped-def]
    bad = copy.deepcopy(chain)
    if attack == "edit":
        bad[1]["body"]["alerts"] = 5
    elif attack == "delete":
        del bad[2]
    elif attack == "swap":
        bad[1], bad[2] = bad[2], bad[1]
    else:  # an attacker writes a new record with a key of their own
        bad[4] = seal_record({**BODY, "alerts": 5}, bad[3], keys[1])
    assert check_chain(bad, keys[0].public)


def test_a_cut_end_shows_only_against_the_published_fingerprint(chain, keys) -> None:  # type: ignore[no-untyped-def]
    published = str(chain[-1]["fingerprint"])
    assert check_chain(chain[:-1], keys[0].public) == []
    assert check_chain(chain[:-1], keys[0].public, published=published)


@pytest.mark.parametrize("method", ["ed25519", "ml-dsa-65", "slh-dsa-sha2-192f"])
def test_every_signature_is_needed(method: str, chain, keys) -> None:  # type: ignore[no-untyped-def]
    for change in ("remove", "break"):
        bad = copy.deepcopy(chain)
        signatures = bad[0]["signatures"]
        if change == "remove":
            del signatures[method]
        else:
            signatures[method] = "00" * (len(signatures[method]) // 2)
        assert check_chain(bad, keys[0].public)


def test_a_fix_needs_two_different_people(keys) -> None:  # type: ignore[no-untyped-def]
    first, second = keys
    people = [first.public, second.public]
    fix = "f" * 64
    assert check_approvals(fix, [approve(fix, first), approve(fix, second)], people)
    assert not check_approvals(fix, [approve(fix, first)], people)
    assert not check_approvals(fix, [approve(fix, first), approve(fix, first)], people)
    assert not check_approvals("e" * 64, [approve(fix, first), approve(fix, second)], people)
    assert not check_approvals(fix, [approve(fix, first), approve(fix, new_keys())], people)
    assert not check_approvals(
        fix, [approve(fix, first), approve(fix, first)], [first.public, first.public]
    )


def test_an_approval_cannot_be_used_as_a_record_or_a_model(tmp_path: Path, keys) -> None:  # type: ignore[no-untyped-def]
    model = tmp_path / "m.json"
    model.write_text("model", encoding="utf-8")
    seal = seal_file(model, keys[0])
    assert check_file(model, seal, keys[0].public)
    assert not check_file(model, approve(str(seal["sha256"]), keys[0]), keys[0].public)


def test_a_swapped_model_is_refused(tmp_path: Path, keys) -> None:  # type: ignore[no-untyped-def]
    model = tmp_path / "m.json"
    model.write_text("model", encoding="utf-8")
    seal = seal_file(model, keys[0])
    model.write_text("other model", encoding="utf-8")
    assert not check_file(model, seal, keys[0].public)


def test_a_record_in_an_older_format_is_refused(chain, keys) -> None:  # type: ignore[no-untyped-def]
    """Otherwise an attacker could fall back to the format with fewer signatures."""
    bad = copy.deepcopy(chain)
    del bad[0]["signatures"]["slh-dsa-sha2-192f"]
    bad[0]["version"] = 1
    assert check_chain(bad, keys[0].public)


def test_keys_survive_a_file_and_are_never_replaced(tmp_path: Path, keys) -> None:  # type: ignore[no-untyped-def]
    private, public = tmp_path / "a.key", tmp_path / "people/a.json"
    keys[0].save(private)
    keys[0].public.save(public)
    assert private.stat().st_mode & 0o077 == 0
    again = load_keys(private)
    assert again.public == load_public(public) == keys[0].public
    assert check_chain([seal_record(BODY, None, again)], keys[0].public) == []
    with pytest.raises(FileExistsError):
        keys[1].save(private)
    assert load_people(tmp_path / "people") == [keys[0].public]
    assert load_people(tmp_path / "nobody") == []


def test_private_keys_do_not_show_in_logs(keys) -> None:  # type: ignore[no-untyped-def]
    assert repr(keys[0]) == f"Keys({keys[0].public.name})"
