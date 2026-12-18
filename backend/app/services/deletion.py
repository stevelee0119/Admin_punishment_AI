"""사건 삭제 (PRD §12.6 — 종결과 분리된 별도 명시적 동작).

- 미리보기: 사건명·영향 범위·과거 백업·내보낸 파일 안내와 짧은 유효기간의 토큰.
- 실행: 토큰 + expected_revision + 확인 문구('<내부번호> 삭제')가 모두 맞아야 한다.
- 현재 활성 vault의 사건·대화·후보·문서·예외·이벤트·AI 설명 평가 기록·사건 전용 blob만 지운다. 공통 자료는 유지한다.
- blob 파일은 DB 커밋 뒤 정리 journal로 지운다(중간에 실패해도 다음 잠금 해제 때 이어서 정리).
- 한글로 연 사본(hangul-open)도 지운다. 한글에서 열려 있으면 닫은 뒤 다음 잠금·잠금 해제 때 지운다(2026-12-17).
- 과거 백업·내보낸 HWPX는 지우지 않는다. 삭제 직전 숨은 자동 백업을 하지 않는다.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from pathlib import Path

from ..domain.errors import ApiError, revision_conflict
from ..config import OPEN_COPIES
from ..documents import opencopies
from ..repositories.db import Database
from . import cases as case_svc

log = logging.getLogger("da")
_TOKENS: dict[str, dict] = {}
JOURNAL = "blob-cleanup.json"
OPEN_COPY_NOTICE = ("‘한글에서 수정’으로 연 사본도 지웁니다. 따로 보관할 문서는 먼저 저장(내보내기)해 두고, 한글에서 열어 둔 문서는 닫아 주세요.")


def _blob_ids(db: Database, case_id: str) -> list[str]:
    return [r["blob_id"] for r in db.q(
        "SELECT dv.blob_id FROM document_versions dv JOIN documents d ON d.id = dv.document_id WHERE d.case_id = ?", (case_id,))]


def preview(db: Database, case_id: str) -> dict:
    c = case_svc.get_case(db, case_id)
    n = lambda sql: db.q1(sql, (case_id,))["n"]  # noqa: E731
    counts = {
        "messages": n("SELECT count(*) AS n FROM chat_messages WHERE case_id = ?"),
        "documents": n("SELECT count(*) AS n FROM documents WHERE case_id = ?"),
        "document_versions": n("SELECT count(*) AS n FROM document_versions dv JOIN documents d ON d.id = dv.document_id WHERE d.case_id = ?"),
        "exceptions": n("SELECT count(*) AS n FROM exception_records WHERE case_id = ?"),
        "events": n("SELECT count(*) AS n FROM case_events WHERE case_id = ?"),
        "facts": n("SELECT count(*) AS n FROM case_facts WHERE case_id = ?"),
    }
    token = secrets.token_urlsafe(24)
    _TOKENS[token] = {"case_id": case_id, "revision": c["revision"], "expires": time.time() + 600}
    return {"case_id": case_id, "title": c["title"], "internal_number": c["internal_number"], "lifecycle": c["lifecycle"],
            "counts": counts, "preview_token": token, "confirm_text": f"{c['internal_number']} 삭제", "expires_in": 600,
            "notices": ["현재 앱 저장소에서 이 사건의 대화·확인 후보·문서 생성본·예외 기록·이벤트·AI 설명 평가 기록을 지웁니다. 공통 규칙·서식·다른 사건은 그대로입니다.",
                        OPEN_COPY_NOTICE,
                        "이미 만든 자동·수동 백업, 복원할 때 30일 동안 보관하는 이전 자료, 내보낸 HWPX 파일은 지우지 않습니다. 백업을 복원하면 이 사건이 다시 나타날 수 있습니다.",
                        "모든 저장장치에서 복구할 수 없게 지우는 기능이 아닙니다.",
                        "필요하면 삭제 전에 문서나 백업을 직접 내보내 두세요. 앱은 삭제 직전에 따로 백업하지 않습니다."]}


def delete(db: Database, data_dir: Path, blobs_dir: Path, case_id: str, body: dict) -> dict:
    tok = _TOKENS.get(str(body.get("preview_token", "")))
    if not tok or tok["case_id"] != case_id or tok["expires"] < time.time():
        raise ApiError(409, "DELETION_PREVIEW_EXPIRED", "삭제 범위를 다시 확인해 주세요.")
    with db.tx():
        row = db.q1("SELECT * FROM cases WHERE id = ?", (case_id,))
        if row is None:
            raise ApiError(404, "NOT_FOUND", "사건을 찾을 수 없습니다.")
        if row["revision"] != body.get("expected_revision") or row["revision"] != tok["revision"]:
            raise revision_conflict()
        want = f"{row['internal_number']} 삭제"
        if not hmac.compare_digest(str(body.get("confirm_text", "")).strip().encode(), want.encode()):
            raise ApiError(422, "CONFIRM_TEXT_MISMATCH", f"확인 문구 ‘{want}’를 정확히 입력해 주세요.", field_errors=[{"path": "confirm_text"}])
        blobs = _blob_ids(db, case_id)
        rels = [r["relative_path"] for b in blobs for r in db.q("SELECT relative_path FROM managed_blobs WHERE id = ?", (b,))]
        _write_journal(data_dir, rels)
        opencopies.plan_delete(db, data_dir, data_dir / OPEN_COPIES, [case_id])
        db.x("DELETE FROM document_exports WHERE version_id IN (SELECT dv.id FROM document_versions dv JOIN documents d ON d.id = dv.document_id WHERE d.case_id = ?)", (case_id,))
        db.x("DELETE FROM exception_records WHERE case_id = ?", (case_id,))
        db.x("DELETE FROM workflow_transitions WHERE case_id = ?", (case_id,))
        db.x("DELETE FROM cases WHERE id = ?", (case_id,))
        for b in blobs:
            db.x("DELETE FROM managed_blobs WHERE id = ?", (b,))
    _TOKENS.pop(str(body.get("preview_token")), None)
    removed = cleanup_blobs(db, data_dir, blobs_dir)
    copies = _clean_copies(db, data_dir)
    return {"deleted": True, "case_id": case_id, "blob_files_removed": removed, "open_copies": copies,
            "notice": "현재 저장소에서 삭제했습니다. 과거 백업과 내보낸 파일은 그대로 있습니다." + _pending_note(copies)}


def _clean_copies(db: Database, data_dir: Path) -> dict:
    """삭제가 끝난 뒤의 정리. 여기서 실패해도 삭제는 이미 끝났으므로 오류로 돌려주지 않는다(정리 목록이 남아 다음에 다시 지운다)."""
    try:
        copies = opencopies.finish_delete(db, data_dir, data_dir / OPEN_COPIES)
        db.compact()
        return copies
    except Exception:  # noqa: BLE001
        log.exception("삭제 뒤 정리 실패")
        return {"removed": 0, "pending": opencopies.pending(data_dir)}


def _pending_note(copies: dict) -> str:
    n = copies["pending"]
    return f" 한글에서 열려 있는 사본 {n}개는 한글을 닫은 뒤 프로그램을 잠그거나 다시 열 때 지웁니다." if n else ""


MAX_BATCH = 200


def _ids(raw) -> list[str]:
    ids = [str(x) for x in (raw or []) if isinstance(x, str) and x]
    if not ids:
        raise ApiError(422, "NO_CASES", "삭제할 사건을 하나 이상 선택해 주세요.")
    if len(ids) > MAX_BATCH:
        raise ApiError(422, "TOO_MANY_CASES", f"한 번에 {MAX_BATCH}건까지 삭제할 수 있습니다.")
    return list(dict.fromkeys(ids))


def batch_confirm_text(n: int) -> str:
    return f"사건 {n}건 삭제"


def preview_many(db: Database, case_ids) -> dict:
    """여러 사건 일괄 삭제 미리보기(2026-12-04 사용자 요청): 고른 사건 목록·합계와 한 번의 확인 문구('사건 N건 삭제')."""
    ids = _ids(case_ids)
    items, total = [], {}
    for cid in ids:
        p = preview(db, cid)
        _TOKENS.pop(p["preview_token"], None)  # 사건별 토큰은 쓰지 않는다
        items.append({k: p[k] for k in ("case_id", "title", "internal_number", "lifecycle", "counts")})
        for k, v in p["counts"].items():
            total[k] = total.get(k, 0) + v
    revs = {r["id"]: r["revision"] for cid in ids for r in db.q("SELECT id, revision FROM cases WHERE id = ?", (cid,))}
    token = secrets.token_urlsafe(24)
    _TOKENS[token] = {"case_ids": ids, "revisions": revs, "expires": time.time() + 600}
    return {"cases": items, "counts": total, "preview_token": token, "confirm_text": batch_confirm_text(len(ids)), "expires_in": 600,
            "notices": ["고른 사건의 대화·확인 후보·문서 생성본·예외 기록·이벤트·AI 설명 평가 기록을 현재 앱 저장소에서 지웁니다. 공통 규칙·서식·고르지 않은 사건은 그대로입니다.",
                        OPEN_COPY_NOTICE,
                        "이미 만든 백업, 복원할 때 30일 동안 보관하는 이전 자료, 내보낸 HWPX 파일은 지우지 않습니다. 백업을 복원하면 삭제한 사건이 다시 나타날 수 있습니다.",
                        "모든 저장장치에서 복구할 수 없게 지우는 기능이 아닙니다."]}


def delete_many(db: Database, data_dir: Path, blobs_dir: Path, body: dict) -> dict:
    """일괄 삭제: 토큰·확인 문구가 맞고, 미리보기 뒤 바뀐 사건이 없을 때 한 트랜잭션으로 모두 지운다(하나라도 안 되면 하나도 지우지 않음)."""
    key = str(body.get("preview_token", ""))
    tok = _TOKENS.get(key)
    if not tok or "case_ids" not in tok or tok["expires"] < time.time():
        raise ApiError(409, "DELETION_PREVIEW_EXPIRED", "삭제 범위를 다시 확인해 주세요.")
    ids = tok["case_ids"]
    if sorted(_ids(body.get("case_ids"))) != sorted(ids):
        raise ApiError(409, "DELETION_PREVIEW_EXPIRED", "고른 사건이 바뀌었습니다. 삭제 범위를 다시 확인해 주세요.")
    want = batch_confirm_text(len(ids))
    if not hmac.compare_digest(str(body.get("confirm_text", "")).strip().encode(), want.encode()):
        raise ApiError(422, "CONFIRM_TEXT_MISMATCH", f"확인 문구 ‘{want}’를 정확히 입력해 주세요.", field_errors=[{"path": "confirm_text"}])
    expected = body.get("expected_revisions") or {}
    with db.tx():
        rels: list[str] = []
        blobs_all: list[str] = []
        for cid in ids:
            row = db.q1("SELECT * FROM cases WHERE id = ?", (cid,))
            if row is None:
                raise ApiError(404, "NOT_FOUND", "고른 사건 중 이미 없는 사건이 있습니다. 삭제 범위를 다시 확인해 주세요.")
            if row["revision"] != tok["revisions"].get(cid) or row["revision"] != expected.get(cid):
                raise revision_conflict()
            blobs = _blob_ids(db, cid)
            blobs_all += blobs
            rels += [r["relative_path"] for b in blobs for r in db.q("SELECT relative_path FROM managed_blobs WHERE id = ?", (b,))]
        _write_journal(data_dir, rels)
        opencopies.plan_delete(db, data_dir, data_dir / OPEN_COPIES, ids)
        for cid in ids:
            db.x("DELETE FROM document_exports WHERE version_id IN (SELECT dv.id FROM document_versions dv JOIN documents d ON d.id = dv.document_id WHERE d.case_id = ?)", (cid,))
            db.x("DELETE FROM exception_records WHERE case_id = ?", (cid,))
            db.x("DELETE FROM workflow_transitions WHERE case_id = ?", (cid,))
            db.x("DELETE FROM cases WHERE id = ?", (cid,))
        for b in blobs_all:
            db.x("DELETE FROM managed_blobs WHERE id = ?", (b,))
    _TOKENS.pop(key, None)
    removed = cleanup_blobs(db, data_dir, blobs_dir)
    copies = _clean_copies(db, data_dir)
    return {"deleted": len(ids), "case_ids": ids, "blob_files_removed": removed, "open_copies": copies,
            "notice": f"사건 {len(ids)}건을 현재 저장소에서 삭제했습니다. 과거 백업과 내보낸 파일은 그대로 있습니다." + _pending_note(copies)}


def _write_journal(data_dir: Path, rels: list[str]) -> None:
    jp = data_dir / JOURNAL
    pending = json.loads(jp.read_text("utf-8")) if jp.exists() else []
    tmp = jp.with_suffix(".tmp")
    tmp.write_text(json.dumps(sorted(set(pending + rels))), "utf-8")
    os.replace(tmp, jp)


def cleanup_blobs(db: Database, data_dir: Path, blobs_dir: Path) -> int:
    """정리 journal에 남은 blob 파일을 지운다. DB에 더 이상 기록이 없는 파일만 지운다
    (삭제 트랜잭션이 실패해 기록이 남아 있으면 파일도 남긴다)."""
    jp = data_dir / JOURNAL
    if not jp.exists():
        return 0
    n = 0
    for rel in json.loads(jp.read_text("utf-8")):
        p = blobs_dir / rel
        if db.q1("SELECT 1 FROM managed_blobs WHERE relative_path = ?", (rel,)):
            continue
        if p.parent == blobs_dir and p.exists():
            p.unlink()
            n += 1
    jp.unlink(missing_ok=True)
    return n


def digest(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()
