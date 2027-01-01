"""A locked package: evidence for one reader outside the bank, for example an auditor.

Someone can copy an encrypted file today and open it in ten years with a quantum computer. So the
lock uses two methods together, ML-KEM-1024 (FIPS 203) and the elliptic curve P-384. Both have to
break before the file opens. The mixing of the two is done by the library (HPKE, RFC 9180), not here.

Locking hides the content. It does not say who made it, so the records inside carry their seals.
This module does no input or output except for files that the caller names.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

METHOD = "hpke/mlkem1024-p384/hkdf-sha384/aes-256-gcm"
CURVE, ML_KEM = "p384", "ml-kem-1024"


def _suite() -> Any:
    from cryptography.hazmat.primitives import hpke

    return hpke.Suite(hpke.KEM.MLKEM1024_P384, hpke.KDF.HKDF_SHA384, hpke.AEAD.AES_256_GCM)


def _info(purpose: str) -> bytes:
    return f"palamedes/package/{purpose}".encode()


@dataclass(frozen=True)
class ReaderPublic:
    """What the sender needs to lock a package for this reader."""

    p384: str  # PEM
    ml_kem_1024: bytes

    def as_dict(self) -> dict[str, str]:
        return {CURVE: self.p384, ML_KEM: self.ml_kem_1024.hex()}


def read_public(raw: Mapping[str, str]) -> ReaderPublic:
    return ReaderPublic(raw[CURVE], bytes.fromhex(raw[ML_KEM]))


@dataclass(frozen=True)
class Reader:
    """The reader's private keys. Never print or commit them."""

    _ec: Any
    _ml: Any

    @property
    def public(self) -> ReaderPublic:
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

        pem = self._ec.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
        return ReaderPublic(pem.decode(), self._ml.public_key().public_bytes_raw())

    def save(self, path: Path) -> None:
        """Write the private keys to a new file that only its owner can read."""
        from cryptography.hazmat.primitives.serialization import (
            Encoding,
            NoEncryption,
            PrivateFormat,
        )

        pem = self._ec.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
        text = json.dumps({CURVE: pem.decode(), ML_KEM: self._ml.private_bytes_raw().hex()})
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch(mode=0o600, exist_ok=False)
        path.write_text(text, encoding="utf-8")

    def __repr__(self) -> str:
        return "Reader(private keys hidden)"


def new_reader() -> Reader:
    from cryptography.hazmat.primitives.asymmetric import ec, mlkem

    return Reader(ec.generate_private_key(ec.SECP384R1()), mlkem.MLKEM1024PrivateKey.generate())


def load_reader(path: Path) -> Reader:
    from cryptography.hazmat.primitives.asymmetric import mlkem
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    raw = json.loads(path.read_text(encoding="utf-8"))
    return Reader(
        load_pem_private_key(raw[CURVE].encode(), password=None),
        mlkem.MLKEM1024PrivateKey.from_seed_bytes(bytes.fromhex(raw[ML_KEM])),
    )


def lock(content: bytes, reader: ReaderPublic, purpose: str) -> dict[str, str]:
    """Lock the content for one reader and one purpose, for example one incident."""
    from cryptography.hazmat.primitives import hpke
    from cryptography.hazmat.primitives.asymmetric import ec, mlkem
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    curve_key = load_pem_public_key(reader.p384.encode())
    if not isinstance(curve_key, ec.EllipticCurvePublicKey):
        raise TypeError("The reader's first key must be a P-384 key")

    public = hpke.MLKEM1024P384PublicKey(
        mlkem.MLKEM1024PublicKey.from_public_bytes(reader.ml_kem_1024),
        curve_key,
    )
    locked = _suite().encrypt(content, public, info=_info(purpose))
    return {"method": METHOD, "purpose": purpose, "locked": locked.hex()}


def unlock(package: Mapping[str, str], reader: Reader, purpose: str) -> bytes:
    """Open a package. Raises ValueError when it is not for this reader or was changed."""
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives import hpke

    if package.get("method") != METHOD:
        raise ValueError("The package cannot be opened: unknown method")
    private = hpke.MLKEM1024P384PrivateKey(reader._ml, reader._ec)
    try:
        content: bytes = _suite().decrypt(
            bytes.fromhex(package["locked"]), private, info=_info(purpose)
        )
    except (InvalidTag, ValueError, KeyError) as exc:
        raise ValueError("The package cannot be opened: wrong reader, or changed") from exc
    return content
