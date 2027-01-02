"""키 봉투(vault-header.json) 관리 (PRD §12.1~12.2).

- root DEK(256비트)를 비밀번호 KEK와 본인 확인 답 KEK로 각각 감싼다(2026-12-05 사용자 결정: 복구키 대신 본인 확인 질문).
  예전 저장소·백업의 복구키 봉투(recovery_envelope)는 읽기만 계속 지원한다.
- 본인 확인 질문 글은 평문으로 두고(잠금 화면에서 보여 줌), 답은 저장하지 않는다. 답을 정규화해 이어 붙인 값으로 KEK를 만든다.
- 비밀번호 확인은 AES-GCM 인증 태그 검증으로만 한다. 평문/단순 해시 비밀번호를 저장하지 않는다.
- 복구키 원문은 저장하지 않는다.
- 비밀번호 변경·복구는 DEK 재암호화 없이 봉투를 원자적으로 교체한다.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from cryptography.exceptions import InvalidTag

from ..domain.util import replace_synced
from . import crypto

FORMAT_VERSION = 1
_AAD_PW = b"da-vault-v1|password"
_AAD_RK = b"da-vault-v1|recovery"
_AAD_QA = b"da-vault-v1|questions|"
QUESTION_COUNT = 3
MIN_ANSWER_CHARS = 2


class VaultError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class SetupResult:
    dek: bytes
    recovery_key: str | None = None


def normalize_answer(text: str) -> str:
    """대소문자·전각/반각·띄어쓰기 차이는 같은 답으로 본다."""
    t = unicodedata.normalize("NFKC", str(text or ""))
    return re.sub(r"\s+", "", t).casefold()


def check_questions(items) -> tuple[list[str], list[str]]:
    """[{question, answer}] 3개 → (질문 글, 정규화한 답). 형식이 틀리면 VaultError."""
    if not isinstance(items, list) or len(items) != QUESTION_COUNT:
        raise VaultError("QUESTIONS_REQUIRED", f"본인 확인 질문 {QUESTION_COUNT}개와 답을 모두 정해 주세요.")
    qs, ans = [], []
    for it in items:
        q = " ".join(str((it or {}).get("question", "")).split())
        a = normalize_answer((it or {}).get("answer", ""))
        if not q or len(q) > 100:
            raise VaultError("QUESTION_INVALID", "질문을 1~100자로 적어 주세요.")
        if len(a) < MIN_ANSWER_CHARS or len(a) > 100:
            raise VaultError("ANSWER_TOO_SHORT", f"답은 띄어쓰기를 빼고 {MIN_ANSWER_CHARS}자 이상으로 적어 주세요.")
        qs.append(q)
        ans.append(a)
    if len(set(qs)) != len(qs):
        raise VaultError("QUESTION_DUPLICATE", "서로 다른 질문 3개를 골라 주세요.")
    if len(set(ans)) != len(ans):
        raise VaultError("ANSWER_DUPLICATE", "질문마다 다른 답을 적어 주세요.")
    return qs, ans


def _qa_secret(answers: list[str]) -> str:
    return "\x1f".join(answers)


def _qa_aad(questions: list[str]) -> bytes:
    # 질문 글을 봉투에 묶는다: 헤더의 질문 글만 바꿔 다른 답을 받게 할 수 없다.
    return _AAD_QA + hashlib.sha256(json.dumps(questions, ensure_ascii=False).encode()).digest()


def unwrap_questions(env: dict, questions: list[str], answers) -> bytes:
    """본인 확인 답으로 DEK를 연다. 답 개수·형식이 틀리거나 맞지 않으면 InvalidTag/ValueError."""
    if not isinstance(answers, list) or len(answers) != len(questions):
        raise ValueError("answers")
    return VaultHeader._unwrap(_qa_secret([normalize_answer(a) for a in answers]), env, _qa_aad(questions))  # noqa: SLF001


class VaultHeader:
    def __init__(self, path: Path, kdf_overrides: dict | None = None):
        self.path = path
        self._kdf_overrides = kdf_overrides or {}

    def exists(self) -> bool:
        return self._load() is not None

    @property
    def copy_path(self) -> Path:
        """같은 내용의 사본. 원본이 깨지면 이것으로 되살린다(봉투가 없으면 저장소를 열 방법이 없다)."""
        return self.path.with_name("vault-header.copy.json")

    def _load(self) -> dict | None:
        """원본, 못 읽으면 사본. 둘 다 없거나 깨졌으면 None."""
        for p in (self.path, self.copy_path):
            try:
                d = json.loads(p.read_bytes().decode("utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(d, dict) and isinstance(d.get("format_version"), int) and isinstance(d.get("password_envelope"), dict):
                return d
        return None

    def _read(self) -> dict:
        data = self._load()
        if data is None:
            raise VaultError("VAULT_DAMAGED", "저장소를 여는 파일이 없거나 깨졌습니다.")
        if data["format_version"] != FORMAT_VERSION:
            raise VaultError("VAULT_UNSUPPORTED", "지원하지 않는 저장소 형식입니다.")
        return data

    def settle(self) -> None:
        """원본과 사본을 같게 맞춘다(사본이 없던 예전 저장소, 한쪽만 깨진 저장소). 저장소가 열린 것을 확인한 뒤 부른다."""
        data = self._read()
        body = self._body(data)
        for p in (self.path, self.copy_path):
            if not p.exists() or p.read_bytes() != body:
                replace_synced(p, body)

    def install(self, envelopes: dict) -> None:
        """백업에 든 봉투로 바꾼다."""
        self._write_atomic({"format_version": FORMAT_VERSION, **envelopes})

    @staticmethod
    def _body(data: dict) -> bytes:
        return json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")

    def _write_atomic(self, data: dict) -> None:
        for p in (self.path, self.copy_path):
            replace_synced(p, self._body(data))

    def _wrap(self, secret: str, dek: bytes, aad: bytes) -> dict:
        params = crypto.KdfParams.new(**self._kdf_overrides)
        kek = crypto.derive_kek(secret, params)
        return {"kdf": params.to_json(), "wrapped": crypto.seal(kek, dek, aad)}

    @staticmethod
    def _unwrap(secret: str, env: dict, aad: bytes) -> bytes:
        params = crypto.KdfParams.from_json(env["kdf"])
        kek = crypto.derive_kek(secret, params)
        return crypto.open_sealed(kek, env["wrapped"], aad)

    def setup(self, password: str, questions=None) -> SetupResult:
        """복구키는 만들지 않는다. 질문이 없으면(개발·평가 스크립트) 비밀번호 봉투만 두고, 화면이 질문 등록을 요구한다."""
        if self.exists():
            raise VaultError("ALREADY_SETUP", "이미 최초 설정이 완료되었습니다.")
        qa = check_questions(questions) if questions is not None else None
        dek = os.urandom(32)
        data = {"format_version": FORMAT_VERSION, "password_envelope": self._wrap(password, dek, _AAD_PW)}
        if qa:
            data.update(self._qa_fields(dek, *qa))
        self._write_atomic(data)
        return SetupResult(dek=dek)

    def _qa_fields(self, dek: bytes, questions: list[str], answers: list[str]) -> dict:
        return {"questions": questions, "questions_envelope": self._wrap(_qa_secret(answers), dek, _qa_aad(questions))}

    def recovery_method(self) -> str:
        if not self.exists():
            return "none"
        d = self._read()
        return "questions" if d.get("questions_envelope") else "recovery_key" if d.get("recovery_envelope") else "none"

    def questions(self) -> list[str]:
        return list(self._read().get("questions") or []) if self.exists() else []

    def verify_answers(self, answers) -> bytes:
        d = self._read()
        if not d.get("questions_envelope"):
            raise VaultError("QUESTIONS_NOT_SET", "본인 확인 질문이 등록되어 있지 않습니다.")
        try:
            return unwrap_questions(d["questions_envelope"], d["questions"], answers)
        except (InvalidTag, ValueError) as exc:
            raise VaultError("WRONG_ANSWERS", "답이 맞지 않습니다. 띄어쓰기는 상관없지만 글자는 등록할 때와 같아야 해요.") from exc

    def reset_password(self, dek: bytes, new_password: str) -> None:
        """본인 확인으로 연 DEK로 비밀번호 봉투만 바꾼다(DEK 재암호화 없음)."""
        data = self._read()
        data["password_envelope"] = self._wrap(new_password, dek, _AAD_PW)
        self._write_atomic(data)

    def set_questions(self, current_password: str, items) -> None:
        """질문을 새로 정한다. 예전 복구키 봉투는 지운다(이전 백업에는 남아 그 백업은 당시 복구키로 열 수 있음)."""
        dek = self.unlock(current_password)
        qa = check_questions(items)
        data = self._read()
        data.update(self._qa_fields(dek, *qa))
        data.pop("recovery_envelope", None)
        self._write_atomic(data)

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
        """예전 저장소용: 복구키로 비밀번호를 다시 정한다. 새 복구키는 만들지 않는다(본인 확인 질문 등록을 안내)."""
        try:
            rk = crypto.normalize_recovery_key(recovery_key)
        except ValueError as exc:
            raise VaultError("RECOVERY_KEY_FORMAT", "복구키 형식이 맞지 않습니다.") from exc
        data = self._read()
        if not data.get("recovery_envelope"):
            raise VaultError("RECOVERY_KEY_NOT_SET", "이 저장소에는 복구키가 없습니다. 본인 확인 질문으로 초기화해 주세요.")
        try:
            dek = self._unwrap(rk, data["recovery_envelope"], _AAD_RK)
        except InvalidTag as exc:
            raise VaultError("WRONG_RECOVERY_KEY", "복구키가 맞지 않습니다.") from exc
        data["password_envelope"] = self._wrap(new_password, dek, _AAD_PW)
        self._write_atomic(data)
        return SetupResult(dek=dek)

    def envelopes(self) -> dict:
        """백업 컨테이너에 포함할 봉투(평문 사건정보 없음)."""
        d = self._read()
        return {k: d[k] for k in ("password_envelope", "recovery_envelope", "questions", "questions_envelope") if k in d}


def derive_subkeys(dek: bytes) -> dict[str, bytes]:
    return {
        "db": crypto.hkdf(dek, "da/db/v1"),
        "blob": crypto.hkdf(dek, "da/blob/v1"),
        "backup_wrap": crypto.hkdf(dek, "da/backup-wrap/v1"),
    }
