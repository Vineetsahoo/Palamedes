"""Signed evidence: a chain of records that shows every later change.

Each record holds the fingerprint of the one before it and three signatures, built on different
mathematics: Ed25519 (elliptic curves, in use everywhere), ML-DSA-65 (lattices, FIPS 204) and
SLH-DSA (only hash functions, FIPS 205). All must be valid, so a forger has to break all three.
A quantum computer would break the first, so the other two are there for that day.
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
SLH_DSA = "slh-dsa-sha2-192f"
METHODS = (ED25519, ML_DSA, SLH_DSA)
VERSION = 2  # part of every signed message, so a signature from version 1 cannot be reused

Record = dict[str, Any]


@dataclass(frozen=True)
class PublicKeys:
    """What everyone may know. Used to check, never to sign."""

    ed25519: bytes
    ml_dsa_65: bytes
    slh_dsa: bytes

    @property
    def name(self) -> str:
        """A short name made from the keys, so nobody can choose it freely."""
        return hashlib.sha256(self.ed25519 + self.ml_dsa_65 + self.slh_dsa).hexdigest()[:16]

    def save(self, path: Path) -> None:
        keys = (self.ed25519, self.ml_dsa_65, self.slh_dsa)
        text = json.dumps(dict(zip(METHODS, (k.hex() for k in keys), strict=True)), indent=2)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n", encoding="utf-8")


@dataclass(frozen=True)
class Keys:
    """One person's private keys. Never print or commit them."""

    _ed: Any
    _ml: Any
    _slh: bytes
    public: PublicKeys

    def sign(self, purpose: str, data: bytes) -> dict[str, str]:
        from pqcrypto.sign import slh_dsa_sha2_192f

        message = _message(purpose, data)
        return {
            ED25519: self._ed.sign(message).hex(),
            ML_DSA: self._ml.sign(message).hex(),
            SLH_DSA: slh_dsa_sha2_192f.sign(self._slh, message).hex(),
        }

    def save(self, path: Path) -> None:
        """Write the private keys to a new file that only its owner can read."""
        text = json.dumps(
            {
                ED25519: self._ed.private_bytes_raw().hex(),
                ML_DSA: self._ml.private_bytes_raw().hex(),
                SLH_DSA: {"private": self._slh.hex(), "public": self.public.slh_dsa.hex()},
            }
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        # Never replace a key, because old seals could not be checked any more.
        path.touch(mode=0o600, exist_ok=False)
        path.write_text(text, encoding="utf-8")

    def __repr__(self) -> str:
        return f"Keys({self.public.name})"


def new_keys() -> Keys:
    """Make all three key pairs. Needs the optional 'sign' packages."""
    from cryptography.hazmat.primitives.asymmetric import ed25519, mldsa
    from pqcrypto.sign import slh_dsa_sha2_192f

    hash_public, hash_private = slh_dsa_sha2_192f.keygen()
    return _keys(
        ed25519.Ed25519PrivateKey.generate(),
        mldsa.MLDSA65PrivateKey.generate(),
        hash_private,
        hash_public,
    )


def _keys(ed: Any, ml: Any, slh: bytes, slh_public: bytes) -> Keys:
    public = PublicKeys(
        ed.public_key().public_bytes_raw(), ml.public_key().public_bytes_raw(), slh_public
    )
    return Keys(ed, ml, slh, public)


def load_keys(path: Path) -> Keys:
    """Read one person's private keys."""
    from cryptography.hazmat.primitives.asymmetric import ed25519, mldsa

    raw = json.loads(path.read_text(encoding="utf-8"))
    return _keys(
        ed25519.Ed25519PrivateKey.from_private_bytes(bytes.fromhex(raw[ED25519])),
        mldsa.MLDSA65PrivateKey.from_seed_bytes(bytes.fromhex(raw[ML_DSA])),
        bytes.fromhex(raw[SLH_DSA]["private"]),
        bytes.fromhex(raw[SLH_DSA]["public"]),
    )


def load_public(path: Path) -> PublicKeys:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return PublicKeys(*(bytes.fromhex(raw[method]) for method in METHODS))


def load_people(folder: Path) -> list[PublicKeys]:
    """Everyone who may approve a fix. An empty folder means that nobody can."""
    return [load_public(path) for path in sorted(folder.glob("*.json"))]


def _message(purpose: str, data: bytes) -> bytes:
    """Bind a signature to its use, so an approval can never pass as a record."""
    return f"palamedes/{VERSION}/{purpose}\n".encode() + data


def valid_methods(
    purpose: str, data: bytes, signatures: Mapping[str, object], public: PublicKeys
) -> set[str]:
    """Which of the three signatures are good. Only the tests and the demonstration ask for this."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric import ed25519, mldsa
    from pqcrypto.sign import slh_dsa_sha2_192f

    message = _message(purpose, data)

    def _hash_based(signature: bytes) -> None:
        slh_dsa_sha2_192f.verify(public.slh_dsa, message, signature)

    def _lattice(signature: bytes) -> None:
        mldsa.MLDSA65PublicKey.from_public_bytes(public.ml_dsa_65).verify(signature, message)

    def _curve(signature: bytes) -> None:
        ed25519.Ed25519PublicKey.from_public_bytes(public.ed25519).verify(signature, message)

    good = set()
    for method, check in ((ED25519, _curve), (ML_DSA, _lattice), (SLH_DSA, _hash_based)):
        try:
            check(bytes.fromhex(str(signatures.get(method))))
        except InvalidSignature, ValueError:  # the hash-based check raises a kind of ValueError
            continue
        good.add(method)
    return good


def _valid(purpose: str, data: bytes, signatures: object, public: PublicKeys) -> bool:
    """All three signatures, no fewer and no others."""
    if not isinstance(signatures, Mapping) or set(signatures) != set(METHODS):
        return False
    return valid_methods(purpose, data, signatures, public) == set(METHODS)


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


def sign_content(content: Mapping[str, Any], keys: Keys) -> Record:
    """Sign content that leaves the bank, so that its reader knows who sent it."""
    return {
        "content": dict(content),
        "signed_by": keys.public.name,
        "signatures": keys.sign("content", canonical(dict(content))),
    }


def check_content(signed: Mapping[str, Any], people: Sequence[PublicKeys]) -> bool:
    """True when one of these people signed exactly this content."""
    return any(
        _valid("content", canonical(signed.get("content")), signed.get("signatures"), person)
        for person in people
        if person.name == signed.get("signed_by")
    )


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
