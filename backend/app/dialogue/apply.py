"""바로 반영·말로 고치기·되돌리기(사용자 결정 2026-11-30).

- 사용자의 답에서 읽은 값은 확인 없이 반영한다. 단, 원문 근거 검증(conversation._valid_candidate)을 통과한 값만.
- 같은 칸을 다른 값으로 다시 말하면 새 값으로 덮어쓰고, 이전 값을 알려 준다(변경 이력 fact_history).
- 되돌리기는 그 답이 바꾼 칸을 이전 값으로 돌린다. 그 뒤에 같은 칸이 다시 바뀌었으면 되돌리지 않는다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..domain import fields as F
from ..domain.errors import ApiError, not_found
from ..domain.util import dumps, loads, new_id, now_utc
from ..inference.base import Candidate
from ..repositories.db import Database
from ..services import cases as case_svc
from . import directedit as DE
from . import trace as TR

_NEW = re.compile(r"^/(acts|parties|materials|awards|members|votes)/\+(\d*)/")
_KIND = {"acts": "act", "parties": "related_party", "materials": "material", "awards": "award", "members": "member", "votes": "vote"}
_CORRECTION = re.compile(r"고칠게|고치고\s*싶|고쳐\s*주|수정할게|수정하고\s*싶|수정해\s*주|틀렸|잘못\s*(?:말|적|들어|입력)|바꿀게|바꾸고\s*싶|정정")


# 값이 온 길(2027-01-01 저장 경로 통합). 저장 함수를 부르는 곳마다 하나를 밝힌다 — 부르는 곳의 목록은 시험 test_save_gate_0101.py에 있고,
# 거기 없는 곳에서 부르면 시험이 실패한다. 새 길을 내기 전에 이미 있는 길로 보낼 수 있는지 먼저 본다.
SOURCES = {
    "rule": "담당자의 말을 규칙만으로 읽은 값",
    "ai": "담당자의 말을 AI가 함께 읽은 턴의 값(코드 검사를 거침)",
    "confirm": "되물은 것에 담당자가 고르거나 확인한 값",
    "skip": "세 번 물어도 답이 없어 '모름'으로 둔 칸",
    "auto": "프로그램이 정한 값(징계부가금 자동 판단·같은 건명 묶기)",
    "polish": "AI가 정리한 혐의사실 문장(코드 검사를 거침)",
    "settings": "설정(부대 정보)에서 가져온 값",
    "hangul": "한글에서 고쳐 저장한 문서에서 읽은 값",
    "test": "시험·평가 도구",
}


def said() -> str:
    """담당자의 말에서 읽은 값의 출처: 이 턴에 모델을 불렀으면 'ai', 아니면 'rule'."""
    return "ai" if TR.ai_used() else "rule"


def _from(source: str, n: int) -> None:
    if source not in SOURCES:
        raise ValueError(f"값의 출처를 모르겠어요: {source}")
    TR.saved(source, n)


@dataclass
class Applied:
    changes: list[dict] = field(default_factory=list)  # {"path","label","old","new"}
    created: list[str] = field(default_factory=list)   # 새로 만든 행위·관련자 경로(/acts/<id>)
    revision: int = 0
    gaps: list[dict] = field(default_factory=list)      # 직접 고친 문장에서 옛 값을 찾지 못한 것(directedit.sync_items)


def is_correction_request(text: str) -> bool:
    return bool(_CORRECTION.search(text or ""))


def _label(path: str) -> str:
    try:
        return F.parse_path(path).spec.label
    except ApiError:
        return path


def _history(db: Database, case_id: str, path: str, old, old_state, new, new_state, message_id: str) -> None:
    seq = db.q1("SELECT coalesce(max(seq), 0) AS n FROM fact_history WHERE case_id = ?", (case_id,))["n"] + 1
    db.x("INSERT INTO fact_history(id, case_id, path, old_value_json, old_state, new_value_json, new_state, message_id, created_at, seq) "
         "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
         (new_id(), case_id, path, None if old is None else dumps(old), old_state, None if new is None else dumps(new), new_state,
          message_id, now_utc(), seq))


def _unset(db: Database, case_id: str, path: str, old, old_state, message_id: str) -> None:
    """칸을 비우고 이력을 남긴다."""
    ref = F.parse_path(path)
    db.x("DELETE FROM case_facts WHERE case_id = ? AND scope = ? AND entity_id = ? AND field_key = ?",
         (case_id, ref.scope, ref.entity_id, ref.spec.key))
    _history(db, case_id, path, old, old_state, None, "unset", message_id)


def _shelve(db: Database, case_id: str, path: str, on: bool = True) -> None:
    """행위·위원 등 항목 하나를 보관하거나(지운 것으로 봄) 되살린다."""
    db.x("UPDATE case_entities SET archived_at = ? WHERE id = ? AND case_id = ?", (now_utc() if on else None, path.rsplit("/", 1)[1], case_id))


def apply_now(db: Database, case: dict, candidates: list[Candidate], text: str, message_id: str) -> Applied:
    from ..services.conversation import _valid_candidate  # noqa: PLC0415 — 원문 근거 검증은 우회하지 않는다
    seen: set[str] = set()
    valid = []
    for c in candidates:
        if c.path in seen or not _valid_candidate(text, c):
            continue
        seen.add(c.path)
        valid.append(c)
    return apply_values(db, case, [{"path": c.path, "value": c.value, "knowledge_state": "known"} for c in valid], message_id, source=said())


def apply_values(db: Database, case: dict, items: list[dict], message_id: str, source: str = "test") -> Applied:
    """정해진 값을 사건 정보에 넣는다. items: {path, value, knowledge_state}.
    source: 값이 온 길(SOURCES).
    값이 말에 근거하는지는 부르는 쪽이 이미 확인한 것이다(AI가 고른 값: place.verify·change·_valid_candidate 등) — 여기서는 보지 않는다.
    담당자가 직접 고친 혐의사실 문장이 있으면 바뀐 사실에 맞춘다(directedit: 어느 길로 고쳐 말해도 같게)."""
    out = Applied(revision=case["revision"])
    if not items:
        return out
    _from(source, len(items))
    items, out.gaps = DE.sync_items(case, items)
    case_id = case["id"]
    with db.tx():
        case_svc.assert_revision(db, case_id, case["revision"])
        created: dict[str, str] = {}
        changes, report = [], []
        for it in items:
            path = it["path"]
            if it.get("archive"):  # 항목 빼기('/members/<id>': 위원 수를 줄여 말함, 2026-12-07) — 되돌리기로 다시 살린다
                _shelve(db, case_id, path)
                _history(db, case_id, path, None, "active", None, "archived", message_id)
                report.append({"path": path, "label": "위원", "old": None, "new": None, "archived": True, "total": it.get("total")})
                continue
            m = _NEW.match(path)
            old = None
            if m:
                key = m.group(0)
                if key not in created:
                    eid = case_svc._insert_entity(db, case_id, _KIND[m.group(1)])  # noqa: SLF001 — 같은 트랜잭션
                    created[key] = eid
                    _history(db, case_id, f"/{m.group(1)}/{eid}", None, None, None, "created", message_id)
                path = path.replace(key, f"/{m.group(1)}/{created[key]}/")
            else:
                cur = case_svc.get_value(case, path)
                old = cur.get("value") if cur else None
            ks = it.get("knowledge_state", "known")
            val = it.get("value")
            if isinstance(val, list):  # 같은 답에서 새로 만든 항목을 가리키는 값('/acts/+1/' → 그 행위 id, 관련자 linked_act_ids)
                val = [created.get(v, v) if isinstance(v, str) and _NEW.match(v) else v for v in val]
                it = {**it, "value": val}
            changes.append({"path": path, "value": it.get("value") if ks == "known" else None, "knowledge_state": ks})
            if path.endswith("/sentence_from"):
                continue  # 내부 기준값: 반영 알림에 보이지 않는다
            report.append({"path": path, "label": _label(path), "old": old,
                           "new": it.get("value") if ks == "known" else {"unknown": "모름", "explicitly_none": "없음", "not_applicable": "해당 없음"}[ks]})
        steps = case_svc.apply_changes(db, case_id, changes, source_message_id=message_id) if changes else {5}  # 위원만 뺀 경우: 위원은 5단계 항목
        out.revision = case_svc.bump_revision(db, case_id)
        case_svc._mark_steps_review(db, case_id, steps)  # noqa: SLF001
        case_svc._mark_documents_review(db, case_id)  # noqa: SLF001
        out.changes = report
        out.created = [f"/{k.split('/')[1]}/{v}" for k, v in created.items()]
    return out


def clear_values(db: Database, case: dict, paths: list[str], message_id: str, source: str = "test") -> Applied:
    """말로 ‘지워 주세요’: 칸을 비운다. 이전 값은 이력에 남아 되돌릴 수 있다."""
    _from(source, len(paths))
    out = Applied(revision=case["revision"])
    case_id = case["id"]
    with db.tx():
        case_svc.assert_revision(db, case_id, case["revision"])
        for path in paths:
            cur = case_svc.get_value(case, path)
            if not cur:
                continue
            _unset(db, case_id, path, cur.get("value"), cur.get("knowledge_state"), message_id)
            out.changes.append({"path": path, "label": _label(path), "old": cur.get("value"), "new": None})
        if out.changes:
            out.revision = case_svc.bump_revision(db, case_id)
            case_svc._mark_documents_review(db, case_id)  # noqa: SLF001
    return out


def archive_act(db: Database, case: dict, act_id: str, message_id: str, source: str = "test") -> int:
    """말로 ‘두 번째 일은 삭제해 줘’: 행위를 보관 처리한다(되돌리기로 다시 살릴 수 있음)."""
    _from(source, 1)
    with db.tx():
        case_svc.assert_revision(db, case["id"], case["revision"])
        _shelve(db, case["id"], f"/acts/{act_id}")
        _history(db, case["id"], f"/acts/{act_id}", None, "active", None, "archived", message_id)
        rev = case_svc.bump_revision(db, case["id"])
        case_svc._mark_documents_review(db, case["id"])  # noqa: SLF001
    return rev


def last_undoable(db: Database, case_id: str, step: int) -> str | None:
    """이 단계에서 반영 이력이 있고 아직 되돌리지 않은 마지막 사용자 메시지(말로 '취소해 주세요')."""
    r = db.q1("SELECT h.message_id AS mid FROM fact_history h JOIN chat_messages m ON m.id = h.message_id "
              "WHERE h.case_id = ? AND m.step = ? "  # 사용자 답, 또는 AI가 다듬어 넣은 알림(dialogue/polish)
              
              "AND NOT EXISTS (SELECT 1 FROM fact_history u WHERE u.case_id = h.case_id AND u.message_id = 'undo:' || h.message_id) "
              "ORDER BY h.seq DESC LIMIT 1", (case_id, step))
    return r["mid"] if r else None


def undo(db: Database, case_id: str, message_id: str, expected_revision: int) -> int:
    rows = db.q("SELECT * FROM fact_history WHERE case_id = ? AND message_id = ? ORDER BY seq", (case_id, message_id))
    if not rows:
        raise not_found("되돌릴 내용")
    with db.tx():
        case_svc.assert_revision(db, case_id, expected_revision)
        archived = [r["path"] for r in rows if r["new_state"] == "archived"]
        fields_ = [r for r in rows if r["new_state"] not in ("created", "archived")]
        for r in fields_:
            last = db.q1("SELECT seq FROM fact_history WHERE case_id = ? AND path = ? ORDER BY seq DESC LIMIT 1", (case_id, r["path"]))
            if last["seq"] != r["seq"]:
                raise ApiError(409, "UNDO_STALE", "그 뒤에 같은 내용이 다시 바뀌어 되돌릴 수 없어요.")
        created = [r["path"] for r in rows if r["new_state"] == "created"]
        top = max(r["seq"] for r in rows)
        for p in created:  # 새로 만든 일에 그 뒤 다른 답으로 내용이 더 쌓였으면 조용히 지우지 않는다(이미 되돌린 답과 되돌림 기록은 제외)
            if db.q1("SELECT 1 AS x FROM fact_history h WHERE h.case_id = ? AND h.seq > ? AND h.path LIKE ? AND (h.message_id IS NULL OR h.message_id NOT LIKE 'undo:%') "
                     "AND NOT EXISTS (SELECT 1 FROM fact_history u WHERE u.case_id = h.case_id AND u.message_id = 'undo:' || h.message_id) LIMIT 1",
                     (case_id, top, p + "/%")):
                raise ApiError(409, "UNDO_HAS_LATER", "그 뒤에 이 일에 대한 내용이 더 기록되어 되돌릴 수 없어요. 고칠 내용을 말로 알려 주세요.")
        tag = "undo:" + message_id
        restore = [{"path": r["path"], "value": loads(r["old_value_json"]) if r["old_value_json"] else None,
                    "knowledge_state": r["old_state"]} for r in fields_ if r["old_state"]]
        for r in fields_:
            if r["old_state"] is None and not any(r["path"].startswith(p + "/") for p in created):
                _unset(db, case_id, r["path"], loads(r["new_value_json"]), r["new_state"], tag)
        steps = case_svc.apply_changes(db, case_id, restore, source_message_id=tag) if restore else set()
        for p in created:
            _shelve(db, case_id, p)
        for p in archived:  # 말로 삭제한 행위를 다시 살린다
            _shelve(db, case_id, p, on=False)
            _history(db, case_id, p, None, "archived", None, "active", tag)
        rev = case_svc.bump_revision(db, case_id)
        case_svc._mark_steps_review(db, case_id, steps)  # noqa: SLF001
        case_svc._mark_documents_review(db, case_id)  # noqa: SLF001
    return rev
