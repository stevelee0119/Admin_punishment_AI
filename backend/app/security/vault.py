"""키 봉투(vault-header.json) 관리 (PRD §12.1~12.2).

- root DEK(256비트)를 비밀번호 KEK와 복구키 KEK로 각각 감싼다.
- 비밀번호 확인은 AES-GCM 인증 태그 검증으로만 한다. 평문/단순 해시 비밀번호를 저장하지 않는다.
- 복구키 원문은 저장하지 않는다.
- 비밀번호 변경·복구는 DEK 재암호화 없이 봉투를 원자적으로 교체한다.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from cryptography.exceptions import InvalidTag

from . import crypto

FORMAT_VERSION = 1
_AAD_PW = b"da-vault-v1|password"
_AAD_RK = b"da-vault-v1|recovery"


class VaultError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class SetupResult:
    dek: bytes
    recovery_key: str


class VaultHeader:
    def __init__(self, path: Path, kdf_overrides: dict | None = None):
        self.path = path
        self._kdf_overrides = kdf_overrides or {}

    def exists(self) -> bool:
        return self.path.exists()

    def _read(self) -> dict:
        data = json.loads(self.path.read_text("utf-8"))
        if data.get("format_version") != FORMAT_VERSION:
            raise VaultError("VAULT_UNSUPPORTED", "지원하지 않는 저장소 형식입니다.")
        return data

    def _write_atomic(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.path)

    def _wrap(self, secret: str, dek: bytes, aad: bytes) -> dict:
        params = crypto.KdfParams.new(**self._kdf_overrides)
        kek = crypto.derive_kek(secret, params)
        return {"kdf": params.to_json(), "wrapped": crypto.seal(kek, dek, aad)}

    @staticmethod
    def _unwrap(secret: str, env: dict, aad: bytes) -> bytes:
        params = crypto.KdfParams.from_json(env["kdf"])
        kek = crypto.derive_kek(secret, params)
        return crypto.open_sealed(kek, env["wrapped"], aad)

    def setup(self, password: str) -> SetupResult:
        if self.exists():
            raise VaultError("ALREADY_SETUP", "이미 최초 설정이 완료되었습니다.")
        dek = os.urandom(32)
        rk = crypto.new_recovery_key()
        self._write_atomic(
            {
                "format_version": FORMAT_VERSION,
                "password_envelope": self._wrap(password, dek, _AAD_PW),
                "recovery_envelope": self._wrap(crypto.normalize_recovery_key(rk), dek, _AAD_RK),
            }
        )
        return SetupResult(dek=dek, recovery_key=rk)

    def unlock(self, password: str) -> bytes:
        data = self._read()
        try:
            return self._unwrap(password, data["password_envelope"], _AAD_PW)
        except InvalidTag as exc:
            raise VaultError("WRONG_PASSWORD", "비밀번호가 맞지 않습니다. 다시 입력해 주세요.") from exc

    def change_password(self, current: str, new: str) -> None:
        dek = self.unlock(current)
        data = self._read()
        data["password_envelope"] = self._wrap(new, dek, _AAD_PW)
        self._write_atomic(data)

    def recover(self, recovery_key: str, new_password: str) -> SetupResult:
        try:
            rk = crypto.normalize_recovery_key(recovery_key)
        except ValueError as exc:
            raise VaultError("RECOVERY_KEY_FORMAT", "복구키 형식이 맞지 않습니다.") from exc
        data = self._read()
        try:
            dek = self._unwrap(rk, data["recovery_envelope"], _AAD_RK)
        except InvalidTag as exc:
            raise VaultError("WRONG_RECOVERY_KEY", "복구키가 맞지 않습니다.") from exc
        new_rk = crypto.new_recovery_key()  # 재설정 시 새 복구키 발급(회전)
        data["password_envelope"] = self._wrap(new_password, dek, _AAD_PW)
        data["recovery_envelope"] = self._wrap(crypto.normalize_recovery_key(new_rk), dek, _AAD_RK)
        self._write_atomic(data)
        return SetupResult(dek=dek, recovery_key=new_rk)

    def envelopes(self) -> dict:
        """백업 컨테이너에 포함할 봉투(평문 사건정보 없음)."""
        d = self._read()
        return {"password_envelope": d["password_envelope"], "recovery_envelope": d["recovery_envelope"]}


def derive_subkeys(dek: bytes) -> dict[str, bytes]:
    return {
        "db": crypto.hkdf(dek, "da/db/v1"),
        "blob": crypto.hkdf(dek, "da/blob/v1"),
        "backup_wrap": crypto.hkdf(dek, "da/backup-wrap/v1"),
    }
