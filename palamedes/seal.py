"""Signed evidence: a chain of records that shows every later change.

Each record holds the fingerprint of the one before it and two signatures: ML-DSA-65
(quantum-safe, FIPS 204) and Ed25519. Both must be valid, so breaking one is not enough.
A seal proves that a record did not change. It does not prove that the record was right.

This module does no input or output except for files that the caller names.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ED25519 = "ed25519"
ML_DSA = "ml-dsa-65"
VERSION = 1

Record = dict[str, Any]


@dataclass(frozen=True)
class PublicKeys:
    """What everyone may know. Used to check, never to sign."""

    ed25519: bytes
    ml_dsa_65: bytes

    @property
    def name(self) -> str:
        """A short name made from the keys, so nobody can choose it freely."""
        return hashlib.sha256(self.ed25519 + self.ml_dsa_65).hexdigest()[:16]

    def save(self, path: Path) -> None:
        text = json.dumps({ED25519: self.ed25519.hex(), ML_DSA: self.ml_dsa_65.hex()}, indent=2)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n", encoding="utf-8")


@dataclass(frozen=True)
class Keys:
    """One person's private keys. Never print or commit them."""

    _ed: Any
    _ml: Any
    public: PublicKeys

    def sign(self, purpose: str, data: bytes) -> dict[str, str]:
        message = _message(purpose, data)
        return {ED25519: self._ed.sign(message).hex(), ML_DSA: self._ml.sign(message).hex()}

    def save(self, path: Path) -> None:
        """Write the private keys to a new file that only its owner can read."""
        text = json.dumps(
            {
                ED25519: self._ed.private_bytes_raw().hex(),
                ML_DSA: self._ml.private_bytes_raw().hex(),
            }
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        # Never replace a key, because old seals could not be checked any more.
        path.touch(mode=0o600, exist_ok=False)
        path.write_text(text, encoding="utf-8")

    def __repr__(self) -> str:
        return f"Keys({self.public.name})"


def new_keys() -> Keys:
    """Make both key pairs. Needs the optional 'sign' packages."""
    from cryptography.hazmat.primitives.asymmetric import ed25519, mldsa

    return _keys(ed25519.Ed25519PrivateKey.generate(), mldsa.MLDSA65PrivateKey.generate())


def _keys(ed: Any, ml: Any) -> Keys:
    public = PublicKeys(ed.public_key().public_bytes_raw(), ml.public_key().public_bytes_raw())
    return Keys(ed, ml, public)


def load_keys(path: Path) -> Keys:
    """Read one person's private keys."""
    from cryptography.hazmat.primitives.asymmetric import ed25519, mldsa

    raw = json.loads(path.read_text(encoding="utf-8"))
    return _keys(
        ed25519.Ed25519PrivateKey.from_private_bytes(bytes.fromhex(raw[ED25519])),
        mldsa.MLDSA65PrivateKey.from_seed_bytes(bytes.fromhex(raw[ML_DSA])),
    )


def load_public(path: Path) -> PublicKeys:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return PublicKeys(bytes.fromhex(raw[ED25519]), bytes.fromhex(raw[ML_DSA]))


def load_people(folder: Path) -> list[PublicKeys]:
    """Everyone who may approve a fix. An empty folder means that nobody can."""
    return [load_public(path) for path in sorted(folder.glob("*.json"))]


def _message(purpose: str, data: bytes) -> bytes:
    """Bind a signature to its use, so an approval can never pass as a record."""
    return f"palamedes/{VERSION}/{purpose}\n".encode() + data


def _valid(purpose: str, data: bytes, signatures: object, public: PublicKeys) -> bool:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric import ed25519, mldsa

    if not isinstance(signatures, Mapping) or set(signatures) != {ED25519, ML_DSA}:
        return False
    message = _message(purpose, data)
    try:
        ed25519.Ed25519PublicKey.from_public_bytes(public.ed25519).verify(
            bytes.fromhex(str(signatures[ED25519])), message
        )
        mldsa.MLDSA65PublicKey.from_public_bytes(public.ml_dsa_65).verify(
            bytes.fromhex(str(signatures[ML_DSA])), message
        )
    except InvalidSignature, ValueError:
        return False
    return True


def canonical(value: object) -> bytes:
    """One fixed way to write a value, so the same content always gives the same fingerprint."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode()


def _fingerprint(body: object, previous: object) -> str:
    return hashlib.sha256(canonical({"body": body, "previous": previous})).hexdigest()


def seal_record(body: Mapping[str, Any], previous: Record | None, keys: Keys) -> Record:
    """Add one record to the chain."""
    before = previous["fingerprint"] if previous else None
    fingerprint = _fingerprint(dict(body), before)
    return {
        "body": dict(body),
        "previous": before,
        "fingerprint": fingerprint,
        "signed_by": keys.public.name,
        "signatures": keys.sign("record", fingerprint.encode()),
    }


def check_chain(
    records: Sequence[Record], public: PublicKeys, published: str | None = None
) -> list[str]:
    """List every problem. An empty list means that nothing changed.

    A cut end cannot be seen from the chain alone. Pass the last published fingerprint.
    """
    problems: list[str] = []
    before: object = None
    for i, record in enumerate(records):
        fingerprint = _fingerprint(record.get("body"), record.get("previous"))
        if record.get("fingerprint") != fingerprint:
            problems.append(f"record {i}: the content changed")
        elif not _valid("record", fingerprint.encode(), record.get("signatures"), public):
            problems.append(f"record {i}: a signature is missing or wrong")
        if record.get("previous") != before:
            problems.append(f"record {i}: the record before it is not the original one")
        before = record.get("fingerprint")
    if published is not None and published not in {r.get("fingerprint") for r in records}:
        problems.append("the last published record is missing")
    return problems


def approve(fix_fingerprint: str, keys: Keys) -> Record:
    """One person approves one exact fix."""
    return {
        "signed_by": keys.public.name,
        "signatures": keys.sign("approval", fix_fingerprint.encode()),
    }


def check_approvals(
    fix_fingerprint: str,
    approvals: Sequence[Record],
    people: Sequence[PublicKeys],
    needed: int = 2,
) -> bool:
    """True when enough different, known people approved this exact fix."""
    known = {p.name: p for p in people}
    agreed = {
        name
        for approval in approvals
        if (name := str(approval.get("signed_by"))) in known
        and _valid("approval", fix_fingerprint.encode(), approval.get("signatures"), known[name])
    }
    return len(agreed) >= needed


def _file_sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def seal_file(path: Path, keys: Keys) -> Record:
    """Sign a model file."""
    digest = _file_sha256(path)
    return {
        "sha256": digest,
        "signed_by": keys.public.name,
        "signatures": keys.sign("file", digest.encode()),
    }


def check_file(path: Path, seal: Record, public: PublicKeys) -> bool:
    """True when the file is exactly the signed one. Call it before loading a model."""
    return _valid("file", _file_sha256(path).encode(), seal.get("signatures"), public)
