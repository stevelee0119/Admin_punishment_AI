"""BackupService — A단계 기술 시험 범위 (PRD §12.3~12.4).

구현: 일관된 DB 스냅샷 + 참조 blob을 묶어 난수 backup key로 암호화하고,
      backup key는 DEK에서 유도한 wrapping key로 감싼다. 컨테이너에 백업 시점 키 봉투를 함께 넣는다.
      복원 미리보기(inspect)는 당시 비밀번호 또는 복구키로 해제·무결성·DB 열기를 검증한다.
E 마일스톤: 하루 첫 잠금 해제 후 자동 백업(최근 7개 순환, 성공 후에만 삭제), 수동 내보내기(임시 파일→무결성→최종 이름),
      복원 staging(inspect 단계에서 암호화된 상태 그대로 풀어 둠)·commit(안전 백업→journal→원자적 교체→검증→잠금).
"""
from __future__ import annotations

import hashlib
import io
import shutil
import time
import json
import os
import struct
import tempfile
import zipfile
from pathlib import Path

from cryptography.exceptions import InvalidTag

from ..domain.errors import ApiError
from ..domain.util import new_id, now_utc
from ..repositories.db import Database
from ..security import crypto
from ..security.vault import _AAD_PW, _AAD_RK, VaultHeader, derive_subkeys  # noqa: PLC2701

MAGIC = b"DABK"
FORMAT_VERSION = 1
APP_VERSION = "0.1.0-dev"


def file_name_for(created_at: str, backup_id: str) -> str:
    """파일명·목록에 사건명/이름을 넣지 않는다."""
    return f"backup-{created_at[:10]}-{backup_id[:8]}.dabk"


def create_backup(db: Database, header: VaultHeader, keys: dict[str, bytes], blobs_dir: Path, out_dir: Path, kind: str) -> dict:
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
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, final)
    db.x("INSERT INTO backup_history(id, created_at, kind, format_version, app_version, schema_version, digest, verified_state) "
         "VALUES (?, ?, ?, ?, ?, ?, ?, 'unverified')", (bid, hdr["created_at"], kind, FORMAT_VERSION, APP_VERSION, schema, digest))
    return {"backup_id": bid, "file_name": name, "path": str(final), "size": len(data), "digest": digest}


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


DAILY_KEEP = 7


def daily_backup_if_needed(db: Database, header: VaultHeader, keys: dict[str, bytes], blobs_dir: Path, out_dir: Path) -> dict | None:
    """사용하는 날 첫 잠금 해제 후 자동 백업(§12.3). 성공한 뒤에만 오래된 일상 백업을 지운다.
    실패해도 예외를 올리지 않는다(사건 입력은 계속). 수동·안전 백업은 순환 대상이 아니다."""
    today = now_utc()[:10]
    if db.q1("SELECT 1 FROM backup_history WHERE kind = 'daily' AND substr(created_at, 1, 10) = ?", (today,)):
        return None
    try:
        res = create_backup(db, header, keys, blobs_dir, out_dir, "daily")
    except Exception:  # noqa: BLE001 — 자동 백업 실패로 사용을 막지 않는다
        return {"ok": False}
    old = db.q("SELECT id, created_at FROM backup_history WHERE kind = 'daily' ORDER BY created_at DESC")[DAILY_KEEP:]
    for r in old:
        f = out_dir / file_name_for(r["created_at"], r["id"])
        try:
            f.unlink(missing_ok=True)
            db.x("DELETE FROM backup_history WHERE id = ?", (r["id"],))
        except OSError:
            pass
    return {"ok": True, **res}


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
    return {"file_name": name, "path": str(dest_dir / name), "size": len(data),
            "notice": "내보낸 백업은 앱이 자동으로 지우지 않습니다. 같은 디스크 백업은 디스크 고장 대비 별도 보관을 대신하지 않습니다."}


def stage_restore(path: Path, staging_root: Path, *, password: str | None = None, recovery_key: str | None = None) -> dict:
    """복원 미리보기와 staging 준비. 풀어 둔 DB·blob은 백업 당시 키로 암호화된 상태 그대로다(평문 없음)."""
    info = inspect_backup(path, password=password, recovery_key=recovery_key)
    data = path.read_bytes()
    hdr, hdr_bytes, hlen = _parse(data)
    dek = _unwrap_any(hdr, password, recovery_key)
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


def _unwrap_any(hdr: dict, password, recovery_key) -> bytes:
    if password is not None:
        return VaultHeader._unwrap(password, hdr["envelopes"]["password_envelope"], _AAD_PW)  # noqa: SLF001
    return VaultHeader._unwrap(crypto.normalize_recovery_key(recovery_key), hdr["envelopes"]["recovery_envelope"], _AAD_RK)  # noqa: SLF001


JOURNAL = "restore-journal.json"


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
    shutil.rmtree(stage, ignore_errors=True)
    return {"restored": True, "previous_vault": old_vault.name,
            "notice": "복원을 마쳤습니다. 백업 당시 비밀번호로 다시 잠금 해제해 주세요. 이전 자료는 보관해 두었습니다."}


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


def inspect_backup(path: Path, *, password: str | None = None, recovery_key: str | None = None) -> dict:
    data = path.read_bytes()
    hdr, hdr_bytes, hlen = _parse(data)
    if hdr.get("format_version") != FORMAT_VERSION:
        raise ApiError(422, "BACKUP_UNSUPPORTED", "지원하지 않는 백업 형식입니다.")
    try:
        if password is not None:
            dek = VaultHeader._unwrap(password, hdr["envelopes"]["password_envelope"], _AAD_PW)  # noqa: SLF001
        elif recovery_key is not None:
            dek = VaultHeader._unwrap(crypto.normalize_recovery_key(recovery_key), hdr["envelopes"]["recovery_envelope"], _AAD_RK)  # noqa: SLF001
        else:
            raise ApiError(400, "SECRET_REQUIRED", "백업 당시 비밀번호 또는 복구키가 필요합니다.")
    except (InvalidTag, ValueError) as exc:
        raise ApiError(401, "BACKUP_SECRET_WRONG", "백업 당시 비밀번호 또는 복구키가 맞지 않습니다.") from exc
    keys = derive_subkeys(dek)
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
