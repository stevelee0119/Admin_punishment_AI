"""프로세스 전역 상태: 잠금·세션·열린 vault (PRD §5.2, §12.1).

프로세스 토큰(main↔backend)과 사용자 로그인 세션은 서로 다르다.
"""
from __future__ import annotations

import json
import logging
import secrets
import threading
import time
from dataclasses import dataclass, field

from .. import logs
from ..backup import recovery
from ..backup import service as backup_svc
from ..config import Settings
from ..domain.errors import ApiError, locked
from ..domain.util import load_json, replace_synced
from ..repositories.db import Database, is_damaged
from ..security.vault import VaultError, VaultHeader, derive_subkeys
from datetime import datetime, timedelta, timezone
from pathlib import Path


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
        self._migrate_backup: dict | None = None
        self._damage: str | None = None  # 열어 본 뒤에 안 이상(파일만 봐서는 모르는 것)
        self._answers_file = settings.data_dir / "answer-attempts.json"
        self._reset_tokens: dict[str, tuple[bytes, float]] = {}

    def _forget_answers(self) -> None:
        self._note_answers(0, 0.0)
        self._reset_tokens: dict[str, tuple[bytes, float]] = {}

    # 본인 확인 답 실패 횟수 제한(2026-12-05): 5번 틀리면 5분 기다린다. 껐다 켜서 다시 세지 못하게 파일에 둔다(사건 정보 없음).
    def _answers(self) -> tuple[int, float]:
        d = load_json(self._answers_file, dict)[0] or {}
        fails, until = d.get("fails"), d.get("blocked_until")
        return (fails if isinstance(fails, int) else 0), (until if isinstance(until, (int, float)) else 0.0)

    def _note_answers(self, fails: int, blocked_until: float) -> None:
        if fails or blocked_until:
            replace_synced(self._answers_file, json.dumps({"fails": fails, "blocked_until": blocked_until}))
        else:
            self._answers_file.unlink(missing_ok=True)

    # --- 상태 조회 ---
    def status(self) -> dict:
        self._expire_if_idle()
        return {
            "setup_done": self.header.exists(),
            "unlocked": self._open is not None,
            "recovery_method": self.header.recovery_method(),
            "vault": self.vault(),
            "profile": self.settings.profile,
            "auto_lock_minutes": self.settings.auto_lock_minutes,
        }

    # --- 저장소의 이상(2027-01-02) ---
    @property
    def db_path(self) -> Path:
        return self.settings.vault_dir / "cases.db"

    def damage(self) -> str | None:
        """지금 저장소의 이상. 열려 있는 동안에는 쓰다가 알게 된 것만 본다."""
        if self._damage or self._open:
            return self._damage
        return recovery.condition(self.header, self.db_path, self.settings.backups_dir)

    def vault(self) -> dict:
        code = self.damage()
        return {"state": "damaged", "code": code} if code else {"state": "ok" if self.header.exists() else "new"}

    def can_recover(self) -> bool:
        """로그인 전에 복구 기능을 써도 되는가: 저장소가 깨졌거나 아직 아무것도 없을 때만."""
        return self.vault()["state"] != "ok"

    def note_damage(self, exc: BaseException) -> bool:
        """쓰다가 난 오류가 저장소 파일이 깨진 탓이면 기억한다(화면이 복구를 안내한다)."""
        if not is_damaged(exc):
            return False
        self._damage = self._damage or "pages_damaged"
        return True

    def reopen(self, password: str) -> str:
        """여는 파일만 깨졌을 때: 백업에 든 봉투로 지금 저장소를 다시 연다."""
        with self._attempt:
            try:
                dek = recovery.reopen(self.header, self.db_path, self.settings.backups_dir, password)
            except ApiError as e:
                if e.status == 401:
                    self._slow_down()
                raise
            return self._open_vault(dek)

    def restore(self, staged: dict) -> tuple[dict | None, dict]:
        """검사한 백업으로 바꾼다. 지금 자료는 먼저 안전 백업한다(깨져서 백업할 수 없거나 아직 없으면 건너뛴다 — 있던 파일은 옆에 남는다)."""
        ov, safety = self._open, None
        if ov:
            try:
                safety = backup_svc.backup_and_prune(ov.db, self.header, ov.keys, self.settings.blobs_dir, self.settings.backups_dir, "pre_restore")
            except Exception as exc:
                if not is_damaged(exc):
                    raise
        self.lock()  # 복원 중 일반 변경 금지: DB를 닫고 세션을 끝낸다
        res = backup_svc.commit_restore(self.settings.data_dir, staged)
        self._damage = None
        return safety, res

    def start_over(self) -> str:
        """남은 파일을 옆으로 옮기고 처음 상태로 만든다. 열려 있거나 멀쩡한 저장소에는 하지 않는다."""
        with self._attempt:
            if self._open or self.vault()["state"] != "damaged":
                raise ApiError(409, "VAULT_IN_USE", "저장소가 열려 있거나 멀쩡해서 새로 시작할 수 없어요.")
            folder = recovery.start_over(self.settings.data_dir)
            self._damage = None
            return folder

    def _slow_down(self) -> None:
        """틀린 비밀번호 뒤의 지연. 자료 파기·영구 잠금은 없다(PRD §12.1)."""
        self._failed_attempts += 1
        time.sleep(min(0.25 * self._failed_attempts, 3.0))

    # --- 잠금/해제 ---
    def _open_vault(self, dek: bytes, *, new: bool = False) -> str:
        keys = derive_subkeys(dek)
        self._migrate_backup = None
        if not new and self.damage() == "db_missing":  # 그대로 열면 빈 저장소를 새로 만들어 사건이 모두 사라진 것처럼 보인다
            raise recovery.damaged()
        try:
            db = Database(self.db_path, keys["db"], lambda d, *_: self._backup_before_migrate(d, keys))
        except Exception as exc:
            if is_damaged(exc):
                self._damage = "db_damaged"
                raise recovery.damaged() from exc
            raise
        self._damage = None
        self.header.settle()
        _prune_idempotency(db)
        sid = secrets.token_urlsafe(32)
        with self._lock:
            if self._open:
                self._open.db.close()
            self._open = OpenVault(db=db, keys=keys, session_id=sid)
        return sid

    def _pre_update_backup(self, db: Database, keys: dict[str, bytes]) -> dict:
        return backup_svc.backup_and_prune(db, self.header, keys, self.settings.blobs_dir, self.settings.backups_dir, "pre_update")

    def safety_backup(self, ov: OpenVault) -> dict:
        """자료를 바꾸기 전 안전 백업. 이번에 열면서 구조를 바꾸기 전 백업을 만들었으면 그것을 함께 쓴다
        (안전 백업은 하나만 남기므로 새로 만들면 구조를 바꾸기 전 백업이 지워진다)."""
        return self._migrate_backup or self._pre_update_backup(ov.db, ov.keys)

    def _backup_before_migrate(self, db: Database, keys: dict[str, bytes]) -> None:
        """새 판이 저장소 구조를 바꾸기 직전의 안전 백업(2027-01-02 자동 업데이트 설계 6절). 못 만들면 바꾸지 않고 열지 않는다."""
        try:
            self._migrate_backup = self._pre_update_backup(db, keys)
        except Exception as exc:  # noqa: BLE001 — 어떤 까닭이든 백업 없이 구조를 바꾸지 않는다
            if is_damaged(exc):
                raise  # 디스크 공간 문제가 아니라 저장소가 깨진 것이다(_open_vault가 복구로 안내한다)
            logs.once("구조를 바꾸기 전 백업 실패", exc)
            raise ApiError(507, "PRE_UPDATE_BACKUP_FAILED", "새 판에 맞게 자료를 바꾸기 전에 백업하지 못해 열지 않았어요. "
                           "자료는 그대로 있어요. 디스크에 빈 공간이 있는지 확인하고 다시 열어 주세요.") from exc

    def setup(self, password: str, questions=None) -> str:
        _check_password_policy(password)
        if self.damage():  # 남은 자료가 있는데 처음부터 시작하면 그 자료를 여는 파일을 덮어쓴다
            raise recovery.damaged()
        try:
            res = self.header.setup(password, questions)
        except VaultError as e:
            raise ApiError(409 if e.code == "ALREADY_SETUP" else 422, e.code, e.message) from e
        return self._open_vault(res.dek, new=True)

    def unlock(self, password: str) -> str:
        with self._attempt:
            return self._unlock(password)

    def _unlock(self, password: str) -> str:
        if not self.header.exists():
            raise recovery.damaged() if self.damage() else ApiError(400, "SETUP_REQUIRED", "최초 설정이 필요합니다.")
        try:
            dek = self.header.unlock(password)
        except VaultError as e:
            self._slow_down()
            raise ApiError(401, e.code, e.message) from e
        self._failed_attempts = 0
        self._forget_answers()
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
        with self._lock:
            fails, until = self._answers()
            wait = min(int(until - time.time()) + 1, self.QA_WAIT_SECONDS)  # PC 시각을 뒤로 돌려도 정한 시간보다 오래 막지 않는다
            if until and wait > 0:
                raise ApiError(429, "TOO_MANY_ATTEMPTS", f"답을 여러 번 틀렸습니다. {max(1, round(wait / 60))}분 뒤에 다시 해 주세요.",
                               details={"retry_after_seconds": wait})
        try:
            dek = self.header.verify_answers(answers)
        except VaultError as e:
            with self._lock:
                fails = self._answers()[0] + 1
                left = self.QA_MAX_FAILS - fails
                self._note_answers(fails, 0.0) if left > 0 else self._note_answers(0, time.time() + self.QA_WAIT_SECONDS)
            code = 404 if e.code == "QUESTIONS_NOT_SET" else 401
            msg = e.message if left > 0 or code == 404 else "답을 여러 번 틀렸습니다. 5분 뒤에 다시 해 주세요."
            raise ApiError(code, e.code, msg, details={"attempts_left": max(0, left)}) from e
        with self._lock:
            self._note_answers(0, 0.0)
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

    def current_db(self) -> Database | None:
        """열려 있으면 지금 DB(잠그기 직전 정리용)."""
        with self._lock:
            return self._open.db if self._open else None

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


IDEMPOTENCY_KEEP_HOURS = 24


def _prune_idempotency(db) -> None:
    """같은 요청을 다시 보낼 때 앞 응답을 돌려주는 기록(idempotency_keys)은 재시도 동안만 쓴다. 하루 지난 것은 잠금 해제 때 지운다
    (지우지 않아 백업과 DB가 계속 커지던 것, 2026-12-15 외부 감사). 실패해도 잠금 해제는 계속한다."""
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=IDEMPOTENCY_KEEP_HOURS)).isoformat(timespec="milliseconds")
    try:
        db.x("DELETE FROM idempotency_keys WHERE created_at < ?", (cutoff,))
    except Exception as exc:  # noqa: BLE001
        logs.once("지난 요청 기록 정리 실패", exc, logging.INFO)
    # 화면의 일반 점검('general')은 사건이 바뀔 때마다 평가 기록을 남기지만 다시 읽지 않는다. 하루 지났고 예외 진행 기록·단계 상태가
    # 가리키지 않는 것만 지운다(단계 이동 평가 'transition'은 그대로, 결과 행은 함께 지워짐).
    try:
        db.x("DELETE FROM rule_evaluations WHERE purpose = 'general' AND evaluated_at < ? "
             "AND id NOT IN (SELECT evaluation_id FROM exception_records) "
             "AND id NOT IN (SELECT last_evaluation_id FROM case_step_states WHERE last_evaluation_id IS NOT NULL)", (cutoff,))
    except Exception as exc:  # noqa: BLE001
        logs.once("지난 점검 기록 정리 실패", exc, logging.INFO)
