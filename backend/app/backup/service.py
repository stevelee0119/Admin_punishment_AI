"""BackupService — A단계 기술 시험 범위 (PRD §12.3~12.4).

구현: 일관된 DB 스냅샷 + 참조 blob을 묶어 난수 backup key로 암호화하고,
      backup key는 DEK에서 유도한 wrapping key로 감싼다. 컨테이너에 백업 시점 키 봉투를 함께 넣는다.
      복원 미리보기(inspect)는 당시 비밀번호 또는 복구키로 해제·무결성·DB 열기를 검증한다.
E 마일스톤: 자동 백업(보관 규칙은 아래 prune_previous), 수동 내보내기(임시 파일→무결성→최종 이름),
      복원 staging(inspect 단계에서 암호화된 상태 그대로 풀어 둠)·commit(안전 백업→journal→원자적 교체→검증→잠금).
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import re
import shutil
import struct
import tempfile
import time
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.exceptions import InvalidTag

from ..domain.errors import ApiError
from ..domain.util import new_id, now_utc
from ..repositories.db import Database
from ..security import crypto
from ..security.vault import _AAD_PW, _AAD_RK, VaultHeader, derive_subkeys, unwrap_questions  # noqa: PLC2701

log = logging.getLogger("da")
MAGIC = b"DABK"
FORMAT_VERSION = 1
APP_VERSION = "0.1.0-dev"


def file_name_for(created_at: str, backup_id: str) -> str:
    """파일명·목록에 사건명/이름을 넣지 않는다."""
    return f"backup-{created_at[:10]}-{backup_id[:8]}.dabk"


# 저장 기록(backup_history.kind)의 허용 값은 daily·manual·pre_update·pre_restore다(스키마 CHECK). 스키마를 바꾸면 옛 앱에서
# 새 백업을 복원할 수 없으므로 표를 고치지 않고 30분 자동 백업은 daily, 종료 시 백업은 manual로 기록한다.
_DB_KIND = {"auto": "daily", "exit": "manual"}


def create_backup(db: Database, header: VaultHeader, keys: dict[str, bytes], blobs_dir: Path, out_dir: Path, kind: str) -> dict:
    kind = _DB_KIND.get(kind, kind)
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out_dir) as td:
        snap = Path(td) / "cases.db"
        # 연결 잠금으로 이 프로세스의 쓰기를 잠시 멈추고 일관된 스냅샷과 blob 목록을 확보한다.
        # (ATTACH는 트랜잭션 안에서 할 수 없으므로 tx() 대신 잠금을 쓴다. 백엔드가 유일한 쓰기 주체다.)
        with db._lock:  # noqa: SLF001
            db.backup_to(snap, keys["db"])
            blobs = [r["relative_path"] for r in db.q("SELECT relative_path FROM managed_blobs")]
            schema = db.schema_version
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(snap, "vault/cases.db")
            for rel in blobs:
                zf.write(blobs_dir / rel, f"vault/blobs/{rel}")
        payload_plain = buf.getvalue()
    backup_key = os.urandom(32)
    bid = new_id()
    hdr = {
        "format_version": FORMAT_VERSION, "backup_id": bid, "kind": kind, "created_at": now_utc(),
        "app_version": APP_VERSION, "schema_version": schema,
        "envelopes": header.envelopes(),
        "wrapped_backup_key": crypto.seal(keys["backup_wrap"], backup_key, b"da-backup-key|" + bid.encode()),
    }
    hdr_bytes = json.dumps(hdr, ensure_ascii=False, sort_keys=True).encode("utf-8")
    aad = b"da-backup-v1|" + hashlib.sha256(hdr_bytes).digest()  # 헤더 변조 검출
    payload = crypto.seal_bytes(backup_key, payload_plain, aad)
    data = MAGIC + struct.pack(">I", len(hdr_bytes)) + hdr_bytes + payload
    digest = hashlib.sha256(data).hexdigest()
    name = file_name_for(hdr["created_at"], bid)
    final = out_dir / name
    tmp = out_dir / (name + ".partial")
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        _verify_written(tmp, digest, keys)
        os.replace(tmp, final)
    except BaseException:  # 읽지 못하는 새 백업은 남기지 않는다(이전 백업은 아직 지우지 않았음)
        tmp.unlink(missing_ok=True)
        raise
    db.x("INSERT INTO backup_history(id, created_at, kind, format_version, app_version, schema_version, digest, verified_state) "
         "VALUES (?, ?, ?, ?, ?, ?, ?, 'verified')", (bid, hdr["created_at"], kind, FORMAT_VERSION, APP_VERSION, schema, digest))
    return {"backup_id": bid, "file_name": name, "path": str(final), "size": len(data), "digest": digest}


def _verify_written(path: Path, digest: str, keys: dict[str, bytes]) -> None:
    """저장한 파일을 다시 읽어 복원할 때와 같은 검사(풀기·저장소 열기·무결성)를 한다(2026-12-31 사용자 결정)."""
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ApiError(500, "BACKUP_VERIFY_FAILED", "저장한 백업 파일이 만든 내용과 달라요. 이전 백업은 그대로 두었어요.")
    try:
        _check_contents(data, keys)
    except Exception as exc:  # noqa: BLE001 — 어떤 까닭이든 열리지 않는 백업은 쓰지 않는다
        raise ApiError(500, "BACKUP_VERIFY_FAILED", "새 백업을 다시 열어 보니 읽을 수 없어요. 이전 백업은 그대로 두었어요.") from exc


def _parse(data: bytes) -> tuple[dict, bytes, int]:
    if data[:4] != MAGIC or len(data) < 8:
        raise ApiError(422, "BACKUP_FORMAT", "백업 파일 형식이 아닙니다.")
    (hlen,) = struct.unpack(">I", data[4:8])
    if hlen > 1_000_000 or 8 + hlen > len(data):
        raise ApiError(422, "BACKUP_FORMAT", "백업 파일이 손상되었습니다.")
    hdr_bytes = data[8 : 8 + hlen]
    try:
        hdr = json.loads(hdr_bytes)
    except ValueError as exc:
        raise ApiError(422, "BACKUP_FORMAT", "백업 파일이 손상되었습니다.") from exc
    return hdr, hdr_bytes, hlen


# 백업 보관(2026-12-31 사용자 결정 — 12-04 '하나만'을 대신함): 일상 백업(자동·수동·종료 시)은 가장 새 것과 앞선 날(PC 날짜)의
# 가장 새 것 하나를 남긴다(오늘 잘못 지우거나 고친 뒤 백업해도 되돌릴 것이 있게). 안전 백업(업데이트 전·복원 전)은 종류별 하나만
# (복원 전 안전 백업을 30분 자동 백업이 지우면 복원을 되돌릴 수 없으므로 따로 둔다).
ROUTINE_KINDS = ("auto", "manual", "exit", "daily")
AUTO_INTERVAL_SECONDS = 30 * 60
FINGERPRINT_KEY = "backup.fingerprint"


def prune_previous(db: Database, out_dir: Path, keep_id: str, kind: str) -> int:
    """새 백업(keep_id)이 끝난 뒤 같은 묶음의 이전 백업을 지운다(일상 백업은 앞선 날의 것 하나를 남김). 파일을 못 지우면 기록도 남긴다."""
    group = ROUTINE_KINDS if kind in ROUTINE_KINDS else (kind,)
    marks = ",".join("?" * len(group))
    old = db.q(f"SELECT id, created_at FROM backup_history WHERE kind IN ({marks}) AND id != ? ORDER BY created_at DESC", (*group, keep_id))
    if kind in ROUTINE_KINDS:
        today = _local_day(db.q1("SELECT created_at FROM backup_history WHERE id = ?", (keep_id,))["created_at"])
        earlier = next((r["id"] for r in old if _local_day(r["created_at"]) < today
                        and (out_dir / file_name_for(r["created_at"], r["id"])).exists()), None)
        old = [r for r in old if r["id"] != earlier]
    n = 0
    for r in old:
        try:
            (out_dir / file_name_for(r["created_at"], r["id"])).unlink(missing_ok=True)
        except OSError:
            continue
        db.x("DELETE FROM backup_history WHERE id = ?", (r["id"],))
        n += 1
    return n


def _local_day(created_at: str):
    return datetime.fromisoformat(created_at).astimezone().date()


def fingerprint(db: Database) -> str:
    """마지막 백업 뒤 바뀐 내용이 있는지 가늠하는 값(사건·대화·사실·문서·설정·검토 메모·자료 패키지)."""
    parts = []
    for sql in ("SELECT count(*), coalesce(sum(revision), 0) FROM cases",
                "SELECT count(*), coalesce(max(rowid), 0) FROM chat_messages",
                "SELECT count(*), coalesce(max(rowid), 0) FROM fact_history",
                "SELECT count(*), coalesce(max(rowid), 0) FROM document_versions",
                "SELECT count(*), coalesce(max(rowid), 0) FROM case_events",
                "SELECT count(*), coalesce(max(rowid), 0) FROM exception_records",
                "SELECT count(*), coalesce(max(rowid), 0) FROM interpretation_notes",
                "SELECT count(*), coalesce(max(rowid), 0) FROM ai_feedback",
                "SELECT count(*), coalesce(max(rowid), 0) FROM content_packages"):
        try:
            parts.append(tuple(db.q1(sql)))
        except Exception:  # noqa: BLE001 — 없는 표(옛 스키마)는 건너뛴다
            parts.append(None)
    sett = [(r["key"], r["value_json"]) for r in db.q("SELECT key, value_json FROM settings WHERE key NOT LIKE 'backup.%' ORDER BY key")]
    return hashlib.sha256(json.dumps([parts, sett], ensure_ascii=False, default=str).encode()).hexdigest()


# 백업 상태 알림(2026-12-17 점검 10번). 설정 표의 'backup.*' 값은 바뀐 내용 비교(fingerprint)에 들어가지 않는다.
FAILED_KEY = "backup.failed_at"       # 마지막 백업이 실패한 때. 다음에 성공하면 지운다
EXPORTED_KEY = "backup.exported_at"   # 다른 저장장치로 내보낸 마지막 때
EXPORT_REMIND_DAYS = 30


def _get(db: Database, key: str):
    r = db.q1("SELECT value_json FROM settings WHERE key = ?", (key,))
    return json.loads(r["value_json"]) if r else None


def _set(db: Database, key: str, value) -> None:
    db.x("INSERT INTO settings(key, value_json) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
         (key, json.dumps(value, ensure_ascii=False)))


def health(db: Database) -> dict:
    """화면 알림용: 마지막 실패한 때(없으면 None), 외부 보관이 필요한지. 사건이 하나도 없으면 권하지 않는다."""
    exported = _get(db, EXPORTED_KEY)
    first = db.q1("SELECT min(created_at) AS t FROM cases")["t"]
    since = max(filter(None, (exported, first)), default=None) if first else None
    limit = (datetime.now(timezone.utc) - timedelta(days=EXPORT_REMIND_DAYS)).isoformat(timespec="milliseconds")
    return {"failed_at": _get(db, FAILED_KEY), "exported_at": exported, "export_due": bool(since and since < limit)}


def has_changes(db: Database) -> bool:
    return _get(db, FINGERPRINT_KEY) != fingerprint(db)


def backup_and_prune(db: Database, header: VaultHeader, keys: dict[str, bytes], blobs_dir: Path, out_dir: Path, kind: str) -> dict:
    """백업을 만들고(다시 읽어 확인한 뒤에만) 이전 백업을 정리한다. 일상 백업이면 '바뀐 내용 없음' 표시를 남긴다."""
    try:
        res = create_backup(db, header, keys, blobs_dir, out_dir, kind)
    except Exception:
        _set(db, FAILED_KEY, now_utc())
        raise
    db.x("DELETE FROM settings WHERE key = ?", (FAILED_KEY,))
    res["removed_previous"] = prune_previous(db, out_dir, res["backup_id"], kind)
    if kind in ROUTINE_KINDS:
        _set(db, FINGERPRINT_KEY, fingerprint(db))
    return res


def auto_backup_if_due(db: Database, header: VaultHeader, keys: dict[str, bytes], blobs_dir: Path, out_dir: Path,
                       since: float, now: float) -> dict:
    """잠금되지 않고 30분 넘게 계속 쓰면 한 번씩 백업(2026-12-04 사용자 결정). since는 잠금 해제 또는 마지막 자동 백업 시각.
    바뀐 내용이 없으면 만들지 않는다. 실패해도 예외를 올리지 않는다(사건 입력은 계속)."""
    if now - since < AUTO_INTERVAL_SECONDS:
        return {"ok": True, "skipped": "not_due", "due_in": int(AUTO_INTERVAL_SECONDS - (now - since))}
    if not has_changes(db):
        return {"ok": True, "skipped": "no_changes"}
    try:
        res = backup_and_prune(db, header, keys, blobs_dir, out_dir, "auto")
    except Exception as exc:  # noqa: BLE001 — 자동 백업 실패로 사용을 막지 않는다(화면에 알리고 다음 확인 때 다시 한다)
        log.error("자동 백업 실패: %s", type(exc).__name__)
        return {"ok": False}
    return {"ok": True, **{k: res[k] for k in ("backup_id", "file_name", "removed_previous")}}


def export_backup(db: Database, backups_dir: Path, backup_id: str, dest_dir: Path) -> dict:
    """수동 내보내기(§12.4): 임시 파일에 쓰고 해시를 확인한 뒤 최종 이름으로 바꾼다. 기존 파일을 덮어쓰지 않는다."""
    row = db.q1("SELECT * FROM backup_history WHERE id = ?", (backup_id,))
    if row is None:
        raise ApiError(404, "NOT_FOUND", "백업을 찾을 수 없습니다.")
    src = backups_dir / file_name_for(row["created_at"], row["id"])
    if not src.exists():
        raise ApiError(404, "BACKUP_FILE_MISSING", "백업 파일이 없습니다.")
    data = src.read_bytes()
    if hashlib.sha256(data).hexdigest() != row["digest"]:
        raise ApiError(422, "BACKUP_TAMPERED", "백업 파일의 무결성 확인에 실패했습니다.")
    dest_dir.mkdir(parents=True, exist_ok=True)
    name, i = src.name, 2
    while (dest_dir / name).exists():
        name = f"{src.stem}({i}){src.suffix}"
        i += 1
    tmp = dest_dir / (name + ".partial")
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    if hashlib.sha256(tmp.read_bytes()).hexdigest() != row["digest"]:
        tmp.unlink(missing_ok=True)
        raise ApiError(500, "EXPORT_VERIFY_FAILED", "내보낸 파일 확인에 실패했습니다. 다시 시도해 주세요.")
    os.replace(tmp, dest_dir / name)
    _set(db, EXPORTED_KEY, now_utc())
    return {"file_name": name, "path": str(dest_dir / name), "size": len(data),
            "notice": "내보낸 백업은 앱이 자동으로 지우지 않습니다. 같은 디스크 백업은 디스크 고장 대비 별도 보관을 대신하지 않습니다."}


def stage_restore(path: Path, staging_root: Path, *, password: str | None = None, recovery_key: str | None = None,
                  answers: list | None = None) -> dict:
    """복원 미리보기와 staging 준비. 풀어 둔 DB·blob은 백업 당시 키로 암호화된 상태 그대로다(평문 없음)."""
    info = inspect_backup(path, password=password, recovery_key=recovery_key, answers=answers)
    data = path.read_bytes()
    hdr, hdr_bytes, hlen = _parse(data)
    dek = _unwrap_any(hdr, password, recovery_key, answers)
    keys = derive_subkeys(dek)
    bkey = crypto.open_sealed(keys["backup_wrap"], hdr["wrapped_backup_key"], b"da-backup-key|" + hdr["backup_id"].encode())
    plain = crypto.open_bytes(bkey, data[8 + hlen :], b"da-backup-v1|" + hashlib.sha256(hdr_bytes).digest())
    token = new_id()
    stage = staging_root / token
    stage.mkdir(parents=True)
    zf = zipfile.ZipFile(io.BytesIO(plain))
    names = zf.namelist()
    if len(names) != len(set(names)) or len(names) > 100_000:
        shutil.rmtree(stage, ignore_errors=True)
        raise ApiError(422, "BACKUP_TAMPERED", "백업 내용 목록이 올바르지 않습니다.")
    total = 0
    inventory = {}
    for n in names:
        if n.startswith("/") or ".." in n.split("/") or not n.startswith("vault/"):
            shutil.rmtree(stage, ignore_errors=True)
            raise ApiError(422, "BACKUP_TAMPERED", "백업 내용 경로가 올바르지 않습니다.")
        total += zf.getinfo(n).file_size
        if total > 20 * 1024**3:
            shutil.rmtree(stage, ignore_errors=True)
            raise ApiError(422, "BACKUP_TOO_LARGE", "백업 내용이 너무 큽니다.")
        zf.extract(n, stage)
        inventory[n] = hashlib.sha256((stage / n).read_bytes()).hexdigest()
    return {**info, "inspect_token": token, "staging": str(stage), "inventory": inventory, "envelopes": hdr["envelopes"],
            "expires": time.time() + 900}


def _unwrap_any(hdr: dict, password, recovery_key, answers=None) -> bytes:
    """백업 당시 비밀번호·본인 확인 답·(예전 백업) 복구키 중 하나로 DEK를 연다. 틀리면 InvalidTag/ValueError/KeyError."""
    env = hdr["envelopes"]
    if password is not None:
        return VaultHeader._unwrap(password, env["password_envelope"], _AAD_PW)  # noqa: SLF001
    if answers is not None:
        return unwrap_questions(env["questions_envelope"], env["questions"], answers)
    return VaultHeader._unwrap(crypto.normalize_recovery_key(recovery_key), env["recovery_envelope"], _AAD_RK)  # noqa: SLF001


JOURNAL = "restore-journal.json"
STAGING = "restore-staging"


def _journal_write(data_dir: Path, j: dict) -> None:
    tmp = data_dir / (JOURNAL + ".tmp")
    tmp.write_text(json.dumps(j, ensure_ascii=False), "utf-8")
    os.replace(tmp, data_dir / JOURNAL)


def commit_restore(data_dir: Path, staged: dict) -> dict:
    """vault 디렉터리 원자적 교체(§12.4). 호출 전에 현재 자료의 안전 백업을 만들고 DB를 닫아야 한다.
    journal: prepared → old_saved → new_installed → verified. 실패하면 이전 vault로 되돌린다."""
    ts = time.strftime("%Y%m%d%H%M%S")
    vault, header = data_dir / "vault", data_dir / "vault-header.json"
    old_vault, old_header = data_dir / f"vault.old-{ts}", data_dir / f"vault-header.old-{ts}.json"
    stage = Path(staged["staging"])
    j = {"state": "prepared", "old_vault": old_vault.name, "old_header": old_header.name, "staging": str(stage), "at": now_utc()}
    _journal_write(data_dir, j)
    try:
        os.replace(vault, old_vault)
        shutil.copy2(header, old_header)
        j["state"] = "old_saved"
        _journal_write(data_dir, j)
        os.replace(stage / "vault", vault)
        hdr_tmp = header.with_suffix(".restore.tmp")
        hdr_tmp.write_text(json.dumps({"format_version": 1, **staged["envelopes"]}, ensure_ascii=False, indent=2), "utf-8")
        os.replace(hdr_tmp, header)
        j["state"] = "new_installed"
        _journal_write(data_dir, j)
        for n, h in staged["inventory"].items():
            if hashlib.sha256((data_dir / n).read_bytes()).hexdigest() != h:
                raise ApiError(500, "RESTORE_VERIFY_FAILED", "복원한 파일 확인에 실패했습니다.")
        j["state"] = "verified"
        _journal_write(data_dir, j)
    except Exception:
        rollback_restore(data_dir)
        raise
    (data_dir / JOURNAL).unlink(missing_ok=True)
    clear_staging(data_dir)
    return {"restored": True, "previous_vault": old_vault.name,
            "notice": f"복원을 마쳤습니다. 백업 당시 비밀번호로 다시 잠금 해제해 주세요. 이전 자료는 {OLD_VAULT_DAYS}일 동안 보관한 뒤 지웁니다."}


OLD_VAULT_DAYS = 30  # 복원 때 남긴 이전 자료를 보관하는 기간(2026-12-17 사용자 결정)
_OLD_VAULT = re.compile(r"^vault\.old-(\d{14})$")


def prune_old_vaults(data_dir: Path, now: float | None = None) -> int:
    """복원한 지 30일이 지난 이전 자료(vault.old-*)와 그 봉투를 지운다. 복원이 진행 중이면(저널 있음) 지우지 않는다.
    폴더가 다 지워진 뒤에 봉투를 지운다(한글·백신이 잡고 있어 남으면 다음 잠금 해제 때 다시)."""
    if (data_dir / JOURNAL).exists():
        return 0
    n = 0
    for p in data_dir.glob("vault.old-*"):
        m = _OLD_VAULT.match(p.name)
        if not m:
            continue
        try:
            at = time.mktime(time.strptime(m.group(1), "%Y%m%d%H%M%S"))
        except (ValueError, OverflowError):
            continue
        if (now or time.time()) - at < OLD_VAULT_DAYS * 86400:
            continue
        shutil.rmtree(p, ignore_errors=True)
        if not p.exists():
            (data_dir / f"vault-header.old-{m.group(1)}.json").unlink(missing_ok=True)
            n += 1
    return n


def clear_staging(data_dir: Path, keep: set[str] | None = None) -> None:
    """복원 검사 때 풀어 둔 폴더를 지운다(keep: 아직 쓸 수 있는 검사 토큰)."""
    root = data_dir / STAGING
    if root.is_dir():
        for p in root.iterdir():
            if p.name not in (keep or ()):
                shutil.rmtree(p, ignore_errors=True)


def rollback_restore(data_dir: Path) -> bool:
    """중단된 복원을 되돌린다(시작 시에도 호출). verified 전 상태면 이전 vault·봉투로 복귀한다."""
    jp = data_dir / JOURNAL
    if not jp.exists():
        return False
    j = json.loads(jp.read_text("utf-8"))
    if j["state"] == "verified":
        jp.unlink(missing_ok=True)
        return False
    old_vault, old_header = data_dir / j["old_vault"], data_dir / j["old_header"]
    if old_vault.exists():
        if (data_dir / "vault").exists():
            shutil.rmtree(data_dir / "vault", ignore_errors=True)
        os.replace(old_vault, data_dir / "vault")
    if old_header.exists():
        os.replace(old_header, data_dir / "vault-header.json")
    jp.unlink(missing_ok=True)
    return True


def inspect_backup(path: Path, *, password: str | None = None, recovery_key: str | None = None, answers: list | None = None) -> dict:
    data = path.read_bytes()
    hdr, hdr_bytes, hlen = _parse(data)
    if hdr.get("format_version") != FORMAT_VERSION:
        raise ApiError(422, "BACKUP_UNSUPPORTED", "지원하지 않는 백업 형식입니다.")
    if password is None and recovery_key is None and answers is None:
        raise ApiError(400, "SECRET_REQUIRED", "백업 당시 비밀번호 또는 본인 확인 답이 필요합니다.")
    env = hdr.get("envelopes", {})
    if answers is not None and not env.get("questions_envelope"):
        raise ApiError(422, "BACKUP_NO_QUESTIONS", "이 백업에는 본인 확인 질문이 없습니다. 백업 당시 비밀번호(또는 당시 복구키)로 열어 주세요.")
    if recovery_key is not None and not env.get("recovery_envelope"):
        raise ApiError(422, "BACKUP_NO_RECOVERY_KEY", "이 백업에는 복구키가 없습니다. 백업 당시 비밀번호나 본인 확인 답으로 열어 주세요.")
    try:
        dek = _unwrap_any(hdr, password, recovery_key, answers)
    except (InvalidTag, ValueError) as exc:
        if answers is not None:  # 백업 당시 질문이 지금과 다를 수 있어 질문을 함께 돌려준다(질문 글은 헤더 평문)
            raise ApiError(401, "BACKUP_SECRET_WRONG", "백업 당시 본인 확인 답이 맞지 않습니다.",
                           details={"questions": list(env.get("questions") or [])}) from exc
        raise ApiError(401, "BACKUP_SECRET_WRONG", "백업 당시 비밀번호 또는 복구키가 맞지 않습니다.") from exc
    return _check_contents(data, derive_subkeys(dek))


def _check_contents(data: bytes, keys: dict[str, bytes]) -> dict:
    """백업 내용을 풀어 경로·저장소 무결성을 확인하고 요약을 돌려준다(복원 미리보기와 새 백업 확인이 함께 씀)."""
    hdr, hdr_bytes, hlen = _parse(data)
    try:
        bkey = crypto.open_sealed(keys["backup_wrap"], hdr["wrapped_backup_key"], b"da-backup-key|" + hdr["backup_id"].encode())
        aad = b"da-backup-v1|" + hashlib.sha256(hdr_bytes).digest()
        plain = crypto.open_bytes(bkey, data[8 + hlen :], aad)
    except InvalidTag as exc:
        raise ApiError(422, "BACKUP_TAMPERED", "백업 파일의 무결성 확인에 실패했습니다. 현재 자료는 바뀌지 않았습니다.") from exc
    with tempfile.TemporaryDirectory() as td:
        zf = zipfile.ZipFile(io.BytesIO(plain))
        for n in zf.namelist():
            if n.startswith("/") or ".." in n.split("/"):
                raise ApiError(422, "BACKUP_TAMPERED", "백업 내용 경로가 올바르지 않습니다.")
        zf.extract("vault/cases.db", td)
        restored = Database(Path(td) / "vault/cases.db", keys["db"])
        try:
            ok = restored.q1("PRAGMA integrity_check")[0] == "ok"
            fk_ok = not restored.q("PRAGMA foreign_key_check")
            count = restored.q1("SELECT count(*) AS n FROM cases")["n"]
            schema = restored.schema_version
        finally:
            restored.close()
    if not (ok and fk_ok):
        raise ApiError(422, "BACKUP_DB_INVALID", "백업 안의 저장소 검사에 실패했습니다. 현재 자료는 바뀌지 않았습니다.")
    return {"backup_id": hdr["backup_id"], "created_at": hdr["created_at"], "app_version": hdr["app_version"],
            "schema_version": schema, "case_count": count, "integrity_ok": ok,
            "blob_count": sum(1 for n in zf.namelist() if n.startswith("vault/blobs/")),
            "notice": "복원하면 이후 삭제한 사건이 다시 나타날 수 있습니다."}
