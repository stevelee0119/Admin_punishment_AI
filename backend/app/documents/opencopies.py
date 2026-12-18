"""한글로 연 사본(데이터 폴더의 hangul-open, 암호화 밖) 정리(2026-12-17 사용자 결정).

'한글에서 수정'을 누를 때마다 계급·성명이 든 사본이 쌓이고 지워지지 않았다. 이제 아래 때에 지운다.
- 사건을 삭제할 때: 그 사건의 사본 전부(삭제 미리보기에서 알린다).
- 사건을 종결할 때, 잠금을 풀 때: 저장소에 이미 같은 내용이 있는 사본만.

지우지 않는 것:
- 한글에서 열려 있는 파일(Windows가 삭제를 막음). 삭제한 사건의 것은 정리 목록에 적어 두고 다음에 다시 지운다.
- 고쳐 저장했지만 아직 반영하지 않은 사본. 사건이 그대로면 다시 지켜보아 사건 화면을 열 때 반영한다.
- 앱이 만들지 않은 파일(사용자가 한글에서 다른 이름으로 이 폴더에 저장한 것 등). 앱이 연 기록(document_exports)에 있는 이름만 다룬다.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path

from ..domain.util import now_utc
from ..repositories.db import Database
from ..services import cases as case_svc

CAPABILITY = "open-copy"  # document_exports.export_capability_id: 한글로 연 사본의 표지
JOURNAL = "hangul-cleanup.json"
log = logging.getLogger("da")


def _unlink(p: Path) -> bool:
    """지웠거나 이미 없으면 True. 다른 프로그램(한글)이 열고 있으면 False."""
    try:
        p.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def names_of_case(db: Database, case_id: str) -> list[str]:
    return [r["file_name"] for r in db.q(
        "SELECT DISTINCT e.file_name FROM document_exports e JOIN document_versions dv ON dv.id = e.version_id "
        "JOIN documents d ON d.id = dv.document_id WHERE d.case_id = ? AND e.export_capability_id = ?", (case_id, CAPABILITY))]


# --- 사건 삭제: 정리 목록(journal) ---
def _read_journal(data_dir: Path) -> list[dict]:
    try:
        return [e for e in json.loads((data_dir / JOURNAL).read_text("utf-8")) if isinstance(e, dict) and e.get("name")]
    except (OSError, ValueError):
        return []


def _write_journal(data_dir: Path, entries: list[dict]) -> None:
    jp = data_dir / JOURNAL
    if not entries:
        jp.unlink(missing_ok=True)
        return
    tmp = jp.with_suffix(".tmp")
    tmp.write_text(json.dumps(entries, ensure_ascii=False), "utf-8")
    os.replace(tmp, jp)


def pending(data_dir: Path) -> int:
    return len(_read_journal(data_dir))


def plan_delete(db: Database, data_dir: Path, open_dir: Path, case_ids: list[str]) -> None:
    """삭제 트랜잭션 안에서 부른다: 지울 사본을 정리 목록에 적는다(트랜잭션이 취소되면 finish_delete가 건너뛴다)."""
    add = [{"name": n, "case_id": cid, "at": now_utc()} for cid in case_ids for n in names_of_case(db, cid) if (open_dir / n).exists()]
    if add:
        _write_journal(data_dir, _read_journal(data_dir) + add)


def finish_delete(db: Database, data_dir: Path, open_dir: Path) -> dict:
    """정리 목록의 사본을 지운다. 사건이 아직 있거나(삭제가 취소됨) 같은 이름으로 다른 사건의 사본을 새로 만들었으면 지우지 않는다."""
    removed, left = 0, []
    entries = _read_journal(data_dir)
    for e in entries:
        p = open_dir / Path(e["name"]).name
        if not p.exists() or db.q1("SELECT 1 FROM cases WHERE id = ?", (e.get("case_id"),)):
            continue
        if db.q1("SELECT 1 FROM document_exports WHERE file_name = ? AND export_capability_id = ? AND exported_at > ?",
                 (p.name, CAPABILITY, e.get("at") or "")):
            continue
        if _unlink(p):
            removed += 1
        else:
            left.append(e)
    if entries:
        _write_journal(data_dir, left)
    return {"removed": removed, "pending": len(left)}


# --- 종결·잠금 해제: 이미 저장된 내용과 같은 사본 정리 ---
def _same_as_stored(db: Database, case_id: str, data: bytes) -> bool:
    return db.q1("SELECT 1 FROM document_versions dv JOIN documents d ON d.id = dv.document_id WHERE d.case_id = ? AND dv.digest = ?",
                 (case_id, hashlib.sha256(data).hexdigest())) is not None


def _baseline(db: Database, case: dict, row) -> str | None:
    """앱을 다시 켠 뒤 이 사본을 견줄 판. 사건이나 문서가 그 뒤 바뀌었으면 None(오래된 사본으로 새 내용을 덮지 않음)."""
    from .service import hangul_version  # noqa: PLC0415
    doc = db.q1("SELECT d.type_id, dv.id, dv.case_revision FROM documents d JOIN document_versions dv ON dv.id = d.latest_version_id "
                "WHERE d.id = (SELECT document_id FROM document_versions WHERE id = ?)", (row["version_id"],))
    if doc is None or case["lifecycle"] != "active" or doc["case_revision"] != case["revision"]:
        return None
    if doc["id"] != row["version_id"] and hangul_version(db, case, doc["type_id"]) is None:
        return None
    return doc["id"]


def sweep(db: Database, blobs_dir: Path, blob_key: bytes, open_dir: Path, watch: dict[str, dict], case_id: str | None = None) -> int:
    """저장소에 같은 내용이 있는 사본을 지우고, 반영하지 않은 저장이 있는 사본은 watch에 넣어 다시 지켜본다."""
    from .service import import_hangul  # noqa: PLC0415
    if not open_dir.is_dir():
        return 0
    removed = 0
    for p in sorted(open_dir.glob("*.hwpx")):
        # 지운 뒤 같은 날 같은 이름을 다시 쓸 수 있어 가장 나중 기록이 이 파일의 것이다
        row = db.q1("SELECT e.version_id, d.case_id FROM document_exports e JOIN document_versions dv ON dv.id = e.version_id "
                    "JOIN documents d ON d.id = dv.document_id WHERE e.file_name = ? AND e.export_capability_id = ? "
                    "ORDER BY e.exported_at DESC, e.rowid DESC LIMIT 1", (p.name, CAPABILITY))
        if row is None or (case_id and row["case_id"] != case_id):
            continue
        try:
            mtime = p.stat().st_mtime_ns
            data = p.read_bytes()
            done = _same_as_stored(db, row["case_id"], data)
            if not done:
                case = case_svc.get_case(db, row["case_id"])
                base = (watch.get(str(p)) or {}).get("version_id") or _baseline(db, case, row)
                # 한글이 내용 변화 없이 다시 저장한 파일도 지운다(글자가 같으면 changed가 False)
                done = not import_hangul(db, blobs_dir, blob_key, case, base or row["version_id"], data)["changed"]
                if not done and base and str(p) not in watch:
                    watch[str(p)] = {"case_id": row["case_id"], "version_id": base, "mtime": None}
        except Exception as exc:  # noqa: BLE001 — 읽지 못하는 사본은 남긴다(잠금 해제·종결을 막지 않음)
            log.info("한글 사본 확인 실패: %s", type(exc).__name__)
            continue
        if done and p.stat().st_mtime_ns == mtime and _unlink(p):
            watch.pop(str(p), None)
            removed += 1
    return removed
