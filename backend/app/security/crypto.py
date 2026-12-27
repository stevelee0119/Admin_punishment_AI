"""검증된 라이브러리(cryptography, argon2-cffi)만 사용하는 암호 기본 요소 (PRD §12.2).

자체 암호 알고리즘을 구현하지 않는다.
"""
from __future__ import annotations

import base64
import hashlib
import os
from dataclasses import dataclass

from argon2.low_level import Type, hash_secret_raw
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

# 초기 시험값. 실제 PC에서 지연·메모리를 측정한 뒤 manifest에 고정한다(검증 대기).
ARGON2_DEFAULTS = {"memory_kib": 64 * 1024, "time_cost": 3, "parallelism": 1}


@dataclass(frozen=True)
class KdfParams:
    salt: bytes
    memory_kib: int
    time_cost: int
    parallelism: int

    def to_json(self) -> dict:
        return {
            "alg": "argon2id",
            "salt": b64e(self.salt),
            "memory_kib": self.memory_kib,
            "time_cost": self.time_cost,
            "parallelism": self.parallelism,
        }

    @staticmethod
    def from_json(d: dict) -> "KdfParams":
        if d.get("alg") != "argon2id":
            raise ValueError("unsupported kdf")
        return KdfParams(b64d(d["salt"]), int(d["memory_kib"]), int(d["time_cost"]), int(d["parallelism"]))

    @staticmethod
    def new(memory_kib: int | None = None, time_cost: int | None = None) -> "KdfParams":
        return KdfParams(
            os.urandom(16),
            memory_kib or ARGON2_DEFAULTS["memory_kib"],
            time_cost or ARGON2_DEFAULTS["time_cost"],
            ARGON2_DEFAULTS["parallelism"],
        )


def b64e(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


def b64d(s: str) -> bytes:
    return base64.b64decode(s.encode("ascii"), validate=True)


def derive_kek(secret: str, params: KdfParams) -> bytes:
    return hash_secret_raw(
        secret=secret.encode("utf-8"),
        salt=params.salt,
        time_cost=params.time_cost,
        memory_cost=params.memory_kib,
        parallelism=params.parallelism,
        hash_len=32,
        type=Type.ID,
    )


def hkdf(key: bytes, info: str, length: int = 32) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=None, info=info.encode("utf-8")).derive(key)


def seal(key: bytes, plaintext: bytes, aad: bytes) -> dict:
    nonce = os.urandom(12)  # 매 암호화마다 새 nonce
    ct = AESGCM(key).encrypt(nonce, plaintext, aad)
    return {"nonce": b64e(nonce), "ct": b64e(ct)}


def open_sealed(key: bytes, sealed: dict, aad: bytes) -> bytes:
    return AESGCM(key).decrypt(b64d(sealed["nonce"]), b64d(sealed["ct"]), aad)


def seal_bytes(key: bytes, plaintext: bytes, aad: bytes) -> bytes:
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, plaintext, aad)


def open_bytes(key: bytes, blob: bytes, aad: bytes) -> bytes:
    return AESGCM(key).decrypt(blob[:12], blob[12:], aad)


# --- 예전 저장소의 복구키(256비트 난수 + 체크섬 2바이트를 base32로 적은 것). 새로 만들지는 않는다(2026-12-05 본인 확인 질문으로 바꿈) ---


def normalize_recovery_key(text: str) -> str:
    """입력 형식 검증. 체크섬이 맞지 않으면 ValueError."""
    compact = "".join(ch for ch in text.upper() if ch.isalnum())
    padded = compact + "=" * (-len(compact) % 8)
    try:
        data = base64.b32decode(padded)
    except Exception as exc:  # noqa: BLE001
        raise ValueError("recovery key format") from exc
    if len(data) != 34 or hashlib.sha256(data[:32]).digest()[:2] != data[32:]:
        raise ValueError("recovery key checksum")
    return compact
