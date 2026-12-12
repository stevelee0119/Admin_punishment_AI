"""프로세스 전역 상태: 잠금·세션·열린 vault (PRD §5.2, §12.1).

프로세스 토큰(main↔backend)과 사용자 로그인 세션은 서로 다르다.
"""
from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass, field

from ..config import Settings
from ..domain.errors import ApiError, locked
from ..repositories.db import Database
from ..security.vault import VaultError, VaultHeader, derive_subkeys


@dataclass
class OpenVault:
    db: Database
    keys: dict[str, bytes]
    session_id: str
    last_activity: float = field(default_factory=time.monotonic)
    # 30분 자동 백업의 기준 시각(잠금 해제 또는 마지막 자동 백업, 2026-12-04 사용자 결정)
    backup_since: float = field(default_factory=time.monotonic)


class AppState:
    def __init__(self, settings: Settings, kdf_overrides: dict | None = None):
        self.settings = settings
        self.header = VaultHeader(settings.data_dir / "vault-header.json", kdf_overrides)
        self._open: OpenVault | None = None
        self._lock = threading.RLock()
        # 비밀번호 확인은 작업 스레드에서 돈다(2026-12-12 감사 T1). 시도를 하나씩만 받아 실패 지연이 겹치지 않게 한다.
        self._attempt = threading.Lock()
        self._failed_attempts = 0
        # 본인 확인 답 실패 횟수 제한(메모리, 2026-12-05): 5번 틀리면 5분 기다린다.
        self._qa_fails = 0
        self._qa_blocked_until = 0.0
        self._reset_tokens: dict[str, tuple[bytes, float]] = {}

    # --- 상태 조회 ---
    def status(self) -> dict:
        self._expire_if_idle()
        return {
            "setup_done": self.header.exists(),
            "unlocked": self._open is not None,
            "recovery_method": self.header.recovery_method(),
            "profile": self.settings.profile,
            "auto_lock_minutes": self.settings.auto_lock_minutes,
        }

    # --- 잠금/해제 ---
    def _open_vault(self, dek: bytes) -> str:
        keys = derive_subkeys(dek)
        db = Database(self.settings.vault_dir / "cases.db", keys["db"])
        sid = secrets.token_urlsafe(32)
        with self._lock:
            if self._open:
                self._open.db.close()
            self._open = OpenVault(db=db, keys=keys, session_id=sid)
        return sid

    def setup(self, password: str, questions=None) -> str:
        _check_password_policy(password)
        try:
            res = self.header.setup(password, questions)
        except VaultError as e:
            raise ApiError(409 if e.code == "ALREADY_SETUP" else 422, e.code, e.message) from e
        return self._open_vault(res.dek)

    def unlock(self, password: str) -> str:
        with self._attempt:
            return self._unlock(password)

    def _unlock(self, password: str) -> str:
        if not self.header.exists():
            raise ApiError(400, "SETUP_REQUIRED", "최초 설정이 필요합니다.")
        try:
            dek = self.header.unlock(password)
        except VaultError as e:
            # 실패 시 지연만 적용. 자료 파기·영구 잠금 없음(PRD §12.1).
            self._failed_attempts += 1
            time.sleep(min(0.25 * self._failed_attempts, 3.0))
            raise ApiError(401, e.code, e.message) from e
        self._failed_attempts = 0
        # 본인 확인 답 실패 횟수 제한(메모리, 2026-12-05): 5번 틀리면 5분 기다린다.
        self._qa_fails = 0
        self._qa_blocked_until = 0.0
        self._reset_tokens: dict[str, tuple[bytes, float]] = {}
        return self._open_vault(dek)

    def recover(self, recovery_key: str, new_password: str) -> str:
        """예전 저장소(복구키)용. 새 복구키는 만들지 않는다."""
        with self._attempt:
            return self._recover(recovery_key, new_password)

    def _recover(self, recovery_key: str, new_password: str) -> str:
        _check_password_policy(new_password)
        try:
            res = self.header.recover(recovery_key, new_password)
        except VaultError as e:
            time.sleep(0.5)
            raise ApiError(401, e.code, e.message) from e
        return self._open_vault(res.dek)

    # --- 본인 확인 질문으로 비밀번호 초기화(2026-12-05 사용자 결정) ---
    QA_MAX_FAILS = 5
    QA_WAIT_SECONDS = 300
    RESET_TOKEN_SECONDS = 600

    def recovery_questions(self) -> list[str]:
        if not self.header.exists():
            raise ApiError(400, "SETUP_REQUIRED", "최초 설정이 필요합니다.")
        qs = self.header.questions()
        if not qs:
            raise ApiError(404, "QUESTIONS_NOT_SET", "본인 확인 질문이 등록되어 있지 않습니다.")
        return qs

    def verify_answers(self, answers) -> str:
        """답이 맞으면 짧게 쓰는 초기화 표(메모리에만 둠)를 돌려준다. 비밀번호는 아직 바꾸지 않는다."""
        now = time.monotonic()
        with self._lock:
            if now < self._qa_blocked_until:
                wait = int(self._qa_blocked_until - now) + 1
                raise ApiError(429, "TOO_MANY_ATTEMPTS", f"답을 여러 번 틀렸습니다. {max(1, round(wait / 60))}분 뒤에 다시 해 주세요.",
                               details={"retry_after_seconds": wait})
        try:
            dek = self.header.verify_answers(answers)
        except VaultError as e:
            with self._lock:
                self._qa_fails += 1
                left = self.QA_MAX_FAILS - self._qa_fails
                if left <= 0:
                    self._qa_fails = 0
                    self._qa_blocked_until = time.monotonic() + self.QA_WAIT_SECONDS
            code = 404 if e.code == "QUESTIONS_NOT_SET" else 401
            msg = e.message if left > 0 or code == 404 else "답을 여러 번 틀렸습니다. 5분 뒤에 다시 해 주세요."
            raise ApiError(code, e.code, msg, details={"attempts_left": max(0, left)}) from e
        with self._lock:
            self._qa_fails = 0
            self._reset_tokens = {k: v for k, v in self._reset_tokens.items() if v[1] > time.monotonic()}
            tok = secrets.token_urlsafe(32)
            self._reset_tokens[tok] = (dek, time.monotonic() + self.RESET_TOKEN_SECONDS)
        return tok

    def reset_password(self, token: str, new_password: str) -> str:
        _check_password_policy(new_password)
        with self._lock:
            item = self._reset_tokens.get(str(token or ""))
            if not item or item[1] < time.monotonic():
                self._reset_tokens.pop(str(token or ""), None)
                raise ApiError(409, "RESET_TOKEN_EXPIRED", "본인 확인 시간이 지났습니다. 질문에 다시 답해 주세요.")
            self._reset_tokens.pop(str(token))
        dek = item[0]
        self.header.reset_password(dek, new_password)
        return self._open_vault(dek)

    def set_questions(self, current_password: str, items) -> None:
        try:
            self.header.set_questions(current_password, items)
        except VaultError as e:
            raise ApiError(401 if e.code == "WRONG_PASSWORD" else 422, e.code, e.message) from e

    def change_password(self, current: str, new: str) -> None:
        _check_password_policy(new)
        try:
            self.header.change_password(current, new)
        except VaultError as e:
            raise ApiError(401, e.code, e.message) from e

    def lock(self) -> None:
        with self._lock:
            if self._open:
                self._open.db.close()
                self._open.keys.clear()
            self._open = None

    def _expire_if_idle(self) -> None:
        with self._lock:
            if self._open and time.monotonic() - self._open.last_activity > self.settings.auto_lock_minutes * 60:
                self.lock()

    def require(self, session_id: str | None, touch: bool = True) -> OpenVault:
        """touch=False: 자동 백업 확인처럼 사용자가 하지 않은 요청은 자동 잠금 시간을 늘리지 않는다."""
        self._expire_if_idle()
        with self._lock:
            ov = self._open
            if ov is None or not session_id or not secrets.compare_digest(session_id, ov.session_id):
                raise locked()
            if touch:
                ov.last_activity = time.monotonic()
            return ov


def _check_password_policy(pw: str) -> None:
    # 구현 기본값: 12자 이상 안내, 공백 포함 문구 허용(PRD §12.1).
    if not isinstance(pw, str) or len(pw) < 12:
        raise ApiError(422, "PASSWORD_TOO_SHORT", "비밀번호는 12자 이상으로 정해 주세요. 띄어쓰기를 포함한 문구도 사용할 수 있습니다.",
                       field_errors=[{"path": "password"}])
    if len(pw) > 256:
        raise ApiError(422, "PASSWORD_TOO_LONG", "비밀번호가 너무 깁니다.", field_errors=[{"path": "password"}])
