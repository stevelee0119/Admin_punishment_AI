"""검토된 해석 메모(2026-12-02 사용자 요청).

AI가 조문 단서를 다르게 읽는 오류를, 사용자(법무 담당)가 확인한 해석으로 바로잡아 명확하게 답하게 한다.
- 메모 두 곳: 자료 패키지 `packages/content/interpretations/notes.json`(배포 때 함께 감), 이 PC의 암호화 DB `interpretation_notes`(사용자가 화면에서 저장).
- 근거로 찾은 조문 id가 메모의 article_ids에 있으면 그 메모를 근거 목록 끝에 '검토된 해석'으로 붙인다(조문 원문이 아님을 표시).
  문장 강조·AI 설명은 이 메모도 근거로 쓴다(설명 검사도 메모 글을 근거로 본다).
"""
from __future__ import annotations

import json
import uuid

from ..domain.util import dumps, loads, now_utc
from ..repositories.db import Database
from ..resources import content_root

DOC_ID = "NOTE"
MAX_NOTES = 2


def package_notes() -> list[dict]:
    p = content_root() / "interpretations" / "notes.json"
    if not p.is_file():
        return []
    return [{**n, "active": True, "kind": "package"} for n in json.loads(p.read_text("utf-8")).get("notes", [])]


def user_notes(db: Database, include_inactive: bool = False) -> list[dict]:
    rows = db.q("SELECT * FROM interpretation_notes ORDER BY created_at DESC")
    return [{"id": r["id"], "article_ids": loads(r["article_ids_json"]), "title": r["title"], "text": r["text"], "origin": r["origin"],
             "active": bool(r["active"]), "kind": "user", "created_at": r["created_at"]}
            for r in rows if include_inactive or r["active"]]


def all_notes(db: Database, include_inactive: bool = False) -> list[dict]:
    return user_notes(db, include_inactive) + package_notes()


def as_source(n: dict) -> dict:
    return {"id": n["id"], "doc_id": DOC_ID, "document_name": "검토된 해석", "article_locator": n["title"], "title": "",
            "chapter": None, "review_state": "user_confirmed", "quotes": [n["text"]], "origin": n.get("origin", ""), "note": True,
            # 알려진 오독 표현(정규식). AI 설명이 이 표현을 쓰면 검증이 필요한 설명으로 돌린다(explainer.check).
            "misreadings": list(n.get("misreadings") or [])}


def for_sources(db: Database, sources: list[dict]) -> list[dict]:
    """찾은 근거 조문에 걸린 메모(사용자 메모 먼저, 최대 MAX_NOTES개)."""
    ids = {s.get("id") for s in sources if s.get("doc_id") != DOC_ID}
    out = [as_source(n) for n in all_notes(db) if ids & set(n.get("article_ids") or [])]
    return out[:MAX_NOTES]


def add(db: Database, article_ids: list[str], title: str, text: str, origin: str) -> dict:
    nid = "UNOTE-" + uuid.uuid4().hex[:10]
    db.x("INSERT INTO interpretation_notes(id, article_ids_json, title, text, origin, active, created_at) VALUES (?,?,?,?,?,1,?)",
         (nid, dumps(article_ids), title.strip()[:120], text.strip()[:2000], origin[:200], now_utc()))
    return next(n for n in user_notes(db) if n["id"] == nid)


def set_active(db: Database, note_id: str, active: bool) -> None:
    db.x("UPDATE interpretation_notes SET active = ? WHERE id = ?", (1 if active else 0, note_id))


def add_feedback(db: Database, case_id: str, message_id: str, question: str, explanation: str, verdict: str, note: str | None,
                 article_ids: list[str]) -> dict:
    fid = "FB-" + uuid.uuid4().hex[:10]
    db.x("INSERT INTO ai_feedback(id, case_id, message_id, question, explanation, verdict, note, article_ids_json, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
         (fid, case_id, message_id, question[:500], explanation[:2000], verdict, (note or "")[:2000] or None, dumps(article_ids), now_utc()))
    return {"id": fid, "verdict": verdict, "note": note or None}


def list_feedback(db: Database, limit: int = 200) -> list[dict]:
    rows = db.q("SELECT f.*, c.internal_number FROM ai_feedback f LEFT JOIN cases c ON c.id = f.case_id ORDER BY f.created_at DESC LIMIT ?", (limit,))
    return [{"id": r["id"], "case_internal_number": r["internal_number"], "question": r["question"], "explanation": r["explanation"],
             "verdict": r["verdict"], "note": r["note"], "article_ids": loads(r["article_ids_json"]), "created_at": r["created_at"]} for r in rows]
