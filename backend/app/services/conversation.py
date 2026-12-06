"""ConversationService (PRD §3.4~3.5, §9.2).

- 사용자 메시지를 저장하고 필요하면 AI 추출 후보를 만든다. 후보는 확인 전 사건 데이터에 반영되지 않는다.
- 원문 범위(source span)와 인용이 맞지 않는 후보는 버린다.
- 질문은 사건정보를 바꾸지 않는다. 검토된 근거 패키지가 없으면 답변을 보류한다.
"""
from __future__ import annotations

import re

from ..domain import fields as F
from ..domain.errors import ApiError, not_found, revision_conflict
from ..domain.util import dumps, loads, new_id, now_utc
from ..inference import extract as X
from ..inference.base import Candidate, InferenceAdapter
from ..repositories.db import Database
from . import cases as case_svc

MAX_TEXT = 8000
_DUMMY = "00000000-0000-4000-8000-000000000000"


def _add_message(db: Database, case_id: str, step: int, role: str, mtype: str, payload: dict, request_id: str | None) -> dict:
    mid = new_id()
    ts = now_utc()
    db.x("INSERT INTO chat_messages(id, case_id, step, role, type, payload_json, request_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
         (mid, case_id, step, role, mtype, dumps(payload), request_id, ts))
    return {"id": mid, "case_id": case_id, "step": step, "role": role, "type": mtype, "payload": payload,
            "request_id": request_id, "created_at": ts}


def list_messages(db: Database, case_id: str, step: int | None = None, limit: int = 200) -> list[dict]:
    rows = db.q("SELECT * FROM chat_messages WHERE case_id = ? ORDER BY rowid", (case_id,))
    out = []
    for r in rows:
        if step and r["step"] != step:
            continue
        payload = loads(r["payload_json"])
        if r["type"] == "candidate_review":
            cs = db.q1("SELECT status FROM candidate_sets WHERE id = ?", (payload["candidate_set_id"],))
            payload["status"] = cs["status"] if cs else "stale"
            fields = db.q("SELECT id, disposition FROM candidate_fields WHERE candidate_set_id = ?", (payload["candidate_set_id"],))
            disp = {f["id"]: f["disposition"] for f in fields}
            for f in payload["fields"]:
                f["disposition"] = disp.get(f["id"], "pending")
        # 대화 엔진의 새 메시지 종류(applied·advice·notice·step_done)는 기존 저장 종류에 kind로 담는다(표 재작성 없이).
        out.append({"id": r["id"], "case_id": r["case_id"], "step": r["step"], "role": r["role"], "type": payload.get("kind") or r["type"],
                    "payload": payload, "request_id": r["request_id"], "created_at": r["created_at"]})
    return out[-limit:]


def _context(case: dict) -> dict:
    acts = []
    for a in case["acts"]:
        d = a["fields"].get("date_exact")
        acts.append({"id": a["id"], "date": d["value"] if d and d["knowledge_state"] == "known" else None})
    return {"acts": acts}


_HYPOTHETICAL = re.compile(r"^\s*(만약|가령|예를 들어|예컨대|만일)")


def _dates_in(quote: str, text: str | None = None, start: int = 0) -> list[str]:
    """인용문 안의 날짜(YYYY-MM-DD). 연도를 생략한 날짜는 원문 전체에서 추출기와 같은 방식으로 연도를 정한다.
    일만 있는 정정(예: '12일')은 '--12'로 돌려준다."""
    if text is not None:
        out = [h.value for h in X.find_dates(text) if start <= h.start and h.end <= start + len(quote)]
    else:
        out = [h.value for h in X.find_dates(quote)]
    if not out:
        out = [f"--{int(m.group(1)):02d}" for m in re.finditer(r"(?<![\d월.])(\d{1,2})\s*일", quote)]
    return out


_NEW = re.compile(r"^/(acts|parties|materials|awards|members|votes)/\+(\d*)/")


def _concrete(path: str) -> str:
    """'/parties/+2/alias' 같은 새 객체 경로를 검증용 임시 UUID 경로로 바꾼다."""
    return _NEW.sub(lambda m: f"/{m.group(1)}/{_DUMMY}/", path)


def _valid_candidate(text: str, c: Candidate) -> bool:
    """AI 후보 검증(어댑터와 무관하게 서버에서 결정적으로 적용, PRD §9.2).
    1) 인용문이 원문의 해당 위치와 정확히 일치  2) 필드 형식 검증
    3) 값이 인용문에 근거: 글자 필드는 값이 인용문 안에 그대로 있어야 하고, 날짜는 인용문의 날짜와 같아야 한다."""
    if not (0 <= c.source_start < c.source_end <= len(text)) or text[c.source_start:c.source_end] != c.source_quote:
        return False
    try:
        ref = F.parse_path(_concrete(c.path))
        F.validate_value(ref, c.value, "known")
    except ApiError:
        return False
    key = ref.spec.key
    quote = c.source_quote
    if ref.spec.type == "date":
        ds = _dates_in(quote, text, c.source_start)
        return any(d == c.value or (d.startswith("--") and c.value.endswith(d[1:])) for d in ds)
    if key == "date_mode":
        n = len([d for d in _dates_in(quote, text, c.source_start) if not d.startswith("--")])
        return (c.value == "exact" and n >= 1) or (c.value == "range" and n >= 2) or c.value in ("free_text", "unknown")
    if ref.spec.type == "datetime":
        from ..inference import extract as X  # noqa: PLC0415
        return any(X.iso_dt(m) == c.value for m in X._DT.finditer(quote))  # noqa: SLF001
    if ref.spec.type == "int":
        return re.search(r"(?<!\d)" + re.escape(c.value) + r"(?!\d)", quote) is not None
    if ref.spec.type == "enum":
        return True  # 선택지는 서버가 원문 구절의 키워드로 정한 값이다(extract.normalize)
    if key in ("rank", "rank_at_act"):
        from ..domain import ranks as _ranks  # noqa: PLC0415
        # 계급은 원문 구절의 계급을 저장 형태로 바꾼 값('상병' → '상등병', '(임) 중령' → '(임)중령')이면 근거가 있다
        if _ranks.find(quote) == c.value:
            return True
    return c.value.strip() in quote


_GUIDE_ID = re.compile(r"^s\d{2}_[a-z_]{1,30}$")


def post_message(db: Database, case: dict, step: int, text: str, mode: str, adapter: InferenceAdapter,
                 request_id: str, guide_item: str | None = None) -> list[dict]:
    if not isinstance(text, str) or not text.strip():
        raise ApiError(422, "EMPTY_MESSAGE", "내용을 입력해 주세요.")
    if len(text) > MAX_TEXT:
        raise ApiError(422, "MESSAGE_TOO_LONG", f"한 번에 {MAX_TEXT:,}자까지 입력할 수 있습니다. 나누어 입력해 주세요.")
    if mode not in ("auto", "question", "facts"):
        raise ApiError(400, "BAD_MODE", "mode가 올바르지 않습니다.")
    if guide_item is not None and (not isinstance(guide_item, str) or not _GUIDE_ID.match(guide_item)):
        raise ApiError(400, "BAD_GUIDE_ITEM", "질문 식별자가 올바르지 않습니다.")
    cid = case["id"]
    out: list[dict] = []
    # 같은 요청에서 나온 메시지는 사용자가 답하던 질문(guide_item) 아래에 이어서 보이도록 표시한다.
    tag = {"guide_item": guide_item} if guide_item else {}

    def add(db_, cid_, step_, role, mtype, payload, rid):
        return _add_message(db_, cid_, step_, role, mtype, {**payload, **tag}, rid)
    with db.tx():
        user_msg = add(db, cid, step, "user", "user_text", {"text": text}, request_id)
        out.append(user_msg)
        st = adapter.status()
        if _HYPOTHETICAL.match(text) and mode == "auto":
            mode = "question"  # 가정 문장은 대상자 사실로 저장하지 않는다(AT-05). 모델 판단과 무관하게 적용.
        ex, kind, build_id, follow_up, ai_note = _run_extraction(text, case, guide_item, adapter, st)
        if ai_note:
            out.append(add(db, cid, step, "system", "system_notice", ai_note, request_id))
        # 질문으로 분류된 입력은 사건정보를 바꾸지 않는다. 사용자가 '사건정보 입력'을 고른 경우만 예외.
        wants_facts = mode == "facts" or (mode == "auto" and ex.intent != "question")
        wants_question = mode in ("auto", "question")
        if ex.question_text is None and ex.intent in ("question", "mixed"):
            ex.question_text = text
        valid = [c for c in ex.candidates if _valid_candidate(text, c)] if wants_facts else []
        if valid:
            cs_id = new_id()
            db.x("INSERT INTO candidate_sets(id, case_id, message_id, base_revision, status, model_build_id, created_at) "
                 "VALUES (?, ?, ?, ?, 'pending', ?, ?)", (cs_id, cid, user_msg["id"], case["revision"], build_id, now_utc()))
            fields = []
            for c in valid:
                old = case_svc.get_value(case, c.path) if not _NEW.match(c.path) else None
                fid = new_id()
                db.x("INSERT INTO candidate_fields(id, candidate_set_id, field_path, old_value_json, proposed_value_json, source_span_json) "
                     "VALUES (?, ?, ?, ?, ?, ?)",
                     (fid, cs_id, c.path, dumps(old["value"] if old else None), dumps(c.value),
                      dumps({"start": c.source_start, "end": c.source_end, "quote": c.source_quote})))
                fields.append({"id": fid, "path": c.path, "label": _label(c.path), "old_value": old["value"] if old else None,
                               "proposed_value": c.value, "source_quote": c.source_quote})
            out.append(add(db, cid, step, "assistant", "candidate_review", {
                "candidate_set_id": cs_id, "base_revision": case["revision"], "model_kind": kind, "model_build_id": build_id,
                "fields": fields, "unanswered_fields": ex.unanswered_fields,
                "text": "입력하신 문장에서 읽은 값이 맞나요?",
                "notice": "확인한 값만 사건 정보에 반영됩니다. 반영 전까지 기존 값은 바뀌지 않습니다."}, request_id))
        if valid and follow_up:
            out.append(add(db, cid, step, "assistant", "question", {"text": follow_up}, request_id))
        if ex.clarification:
            out.append(add(db, cid, step, "assistant", "question", {"text": ex.clarification}, request_id))
        if wants_question and ex.question_text and _procedure_q(db, ex.question_text):
            # 절차 질문(무엇을 해야 하나요·어떤 서류가 필요한가요)은 단계 절차 안내로 답한다. 법적 판단을 하지 않는다.
            from . import procedure  # noqa: PLC0415
            b = procedure.briefing(case, step)
            out.append(add(db, cid, step, "assistant", "answer", {
                "status": "guided", "question": ex.question_text,
                "text": b["purpose"] + " 지금 할 일을 정리했어요.",
                "tasks": b["tasks"],
                "basis_note": "업무 절차 안내입니다. 기한·적법 여부 판단은 하지 않습니다."}, request_id))
        elif wants_question and ex.question_text:
            # 법무 검토를 마친 근거·답변 규칙이 아직 없다. 법적 결론을 생성하지 않고 보류하되,
            # 검색으로 찾은 '검토 전 원문' 조문을 함께 보여준다(PRD §9.4-8, 인용은 서버가 원문에서 조립).
            related = _related_articles(db, ex.question_text)
            out.append(add(db, cid, step, "assistant", "answer", {
                "status": "withheld", "question": ex.question_text,
                "text": "확인할 근거가 부족합니다. 법무 검토를 마친 근거가 없어 답변을 보류합니다."
                        + (" 관련될 수 있는 조문 원문을 아래에 표시합니다." if related else ""),
                "related_articles": related,
                "basis_note": "답변은 현재 확정된 사건정보 기준입니다. 후보를 반영한 뒤 다시 질문할 수 있습니다."}, request_id))
        if not valid and not ex.clarification and not ex.question_text:
            out.append(add(db, cid, step, "assistant", "question", {
                "text": "사건정보로 반영할 값을 찾지 못했습니다. 사건정보 입력인지 일반 질문인지 선택하거나, 입력 카드로 직접 입력해 주세요.",
                "choices": ["facts", "question"]}, request_id))
    return out


def _procedure_q(db, text: str) -> bool:
    """지금 단계에서 할 일만 묻는 말(단계 할 일 목록으로 답함). 주제가 있는 질문은 근거 검색으로 보낸다(procedure.is_overview_question)."""
    from .procedure import is_overview_question  # noqa: PLC0415
    legal = re.search(r"시효|기한|며칠|적법|위법|양정|처분 수위|몇 일", text)
    return is_overview_question(db, text) and not legal


_QUESTION = re.compile(r"\?|나요|까요|인가요|습니까|어떻게|되나요|뭔가요")


def _context_for(case: dict, text: str) -> dict:
    ctx = _context(case)
    acts = case["acts"]
    m = re.search(r"행위\s*(\d+)", text)
    if m:
        hit = next((a for a in acts if a["position"] == int(m.group(1))), None)
        ctx["target_act"] = hit["id"] if hit else None
    elif len(acts) == 1:
        ctx["target_act"] = acts[0]["id"]
    victims = [p for p in case["parties"] if ((p["fields"].get("relation") or {}).get("value")) == "피해자"]
    named = [p for p in victims if ((p["fields"].get("alias") or {}).get("value") or "\0") in text]
    ctx["target_victim"] = (named or victims)[0]["id"] if (len(named) == 1 or len(victims) == 1) else None
    return ctx


def _run_extraction(text: str, case: dict, guide_item: str | None, adapter: InferenceAdapter, st):
    """질문별 추출: 1차 규칙 + 2차 Kanana. (Extraction, 표시용 종류, build_id, 후속 질문, 알림)"""
    from ..inference import extract as X  # noqa: PLC0415
    from ..inference.base import Extraction  # noqa: PLC0415

    spec = X.SPECS.get(guide_item or "")
    q = _QUESTION.search(text)
    if spec is None:
        # 질문 맥락이 없으면 일반 추출(기존 어댑터)로 처리한다.
        if not st.available:
            return Extraction("question" if q else "ambiguous", question_text=text if q else None), "none", "none", None, {
                "level": "info", "code": "AI_UNAVAILABLE", "text": "AI 모델을 사용할 수 없어 자동 정리를 하지 않았습니다. 질문 아래 입력 카드로 직접 입력해 주세요."}
        try:
            return adapter.extract(text, _context(case)), st.kind, st.build_id, None, None
        except Exception:  # noqa: BLE001
            return Extraction("ambiguous"), st.kind, st.build_id, None, {
                "level": "warning", "code": "AI_FAILED", "text": "자동 정리에 실패했습니다. 입력 카드로 직접 입력해 계속할 수 있습니다."}
    ctx = _context_for(case, text)
    rule = X.rule_extract(text, spec, ctx)
    llm: list = []
    note = None
    used_llm = False
    if spec.id not in X.WHOLE_TEXT and st.kind == "kanana" and st.available and hasattr(adapter, "_llm"):
        from ..inference.kanana import extract_items  # noqa: PLC0415
        guide_text = next((it["text"] for it in _guide_texts(case, spec.id)), spec.id)
        try:
            items = extract_items(adapter, X.prompt_for(spec, guide_text), X.llm_schema(spec), text)
            llm = X.from_llm_items(text, spec, items, ctx)
            used_llm = True
        except Exception:  # noqa: BLE001 — 모델 실패 시 규칙 결과와 직접 입력으로 계속
            note = {"level": "warning", "code": "AI_FAILED", "text": "AI 정리에 실패해 규칙으로 찾은 값만 보여 드립니다. 입력 카드로 직접 입력할 수도 있어요."}
    cands = X.merge(rule, llm)
    # 행위 일자를 찾았으면 '단일일' 일자 모드도 같은 원문으로 후보에 넣는다.
    for c in list(cands):
        if c.path.endswith("/date_exact") and "/+" in c.path:
            mode_path = c.path.rsplit("/", 1)[0] + "/date_mode"
            if not any(x.path == mode_path for x in cands):
                cands.append(Candidate(mode_path, "exact", c.source_quote, c.source_start, c.source_end))
    have = _known_leaves(case, spec.id)
    missing = X.missing_required(spec, cands, have)
    follow = spec.follow_up.format(missing="·".join(missing)) if (missing and spec.follow_up and cands) else None
    is_question = bool(q) and not cands
    intent = "question" if is_question else ("mixed" if q else "facts")
    kind = ("kanana" if used_llm else "rule") if cands else st.kind
    build = st.build_id if used_llm else "rules-1"
    if not st.available and spec.id not in X.WHOLE_TEXT and not note:
        note = None  # 규칙 추출만으로 계속(알림은 후보 카드의 표시로 대신)
    return Extraction(intent, cands, missing, None, text if q else None), kind, build, follow, note


def _guide_texts(case: dict, item_id: str):
    from . import guide as G  # noqa: PLC0415
    for st_items in G.GUIDE.values():
        for it in st_items["items"]:
            if it.id == item_id:
                yield {"text": it.text}


def _known_leaves(case: dict, item_id: str) -> set[str]:
    if item_id == "s01_subject":
        return {k for k, v in case["subject"].items() if v.get("knowledge_state") == "known"}
    if item_id == "s01_notice" or item_id[:3] in ("s05", "s06", "s07", "s08", "s09", "s10", "s04"):
        return {k for k, v in case["case_fields"].items() if v.get("knowledge_state") == "known"}
    return set()


# 검색어 후보 어휘. 질문 문장 전체를 검색식으로 쓰지 않고 업무 용어만 골라 리터럴 검색한다.
_VOCAB = ("시효", "출석통지", "고지", "징계위원회", "의결", "관할", "징계권자", "감경", "유예", "항고", "피해자",
          "부가금", "제척", "기피", "회피", "정족수", "처분서", "수령", "적법성", "군기교육", "근신", "휴가단축", "이송",
          "수사", "감사원", "중지", "열람", "의견서", "결과 통보", "보고", "파면", "해임", "직위해제", "강등", "견책",
          "감봉", "통계")


def _related_articles(db: Database, question: str, limit: int = 3) -> list[dict]:
    from ..retrieval import knowledge  # noqa: PLC0415

    terms = [v for v in _VOCAB if v in question]
    locator = knowledge._LOCATOR.search(question)  # noqa: SLF001
    queries = ([locator.group(0)] if locator else []) + terms
    seen, out = set(), []
    for q in queries:
        for r in knowledge.search(db, q, limit=50):  # 법령 원문 우선 정렬(아래)을 하기 전에 후보를 충분히 모은다
            if r["id"] not in seen:
                seen.add(r["id"])
                out.append(r)
    # 군인 사건 법령 원문을 먼저, 공무원 대상 편람·통계 참고자료는 뒤에 둔다.
    order = {"LAW_MPA": 0, "DEC_MDD": 1, "RUL_MDD": 2, "ADM_3084": 3, "ADM_2795": 4, "FORM_TEXT": 5,
             "REF_MPM_YEGYU225": 6, "REF_MPM2022": 7, "STAT_DISMISSAL": 8}
    out.sort(key=lambda r: order.get(r["doc_id"], 9))
    return out[:limit]


def _label(path: str) -> str:
    try:
        ref = F.parse_path(_concrete(path))
        m = _NEW.match(path)
        prefix = {"acts": "새 행위", "parties": "새 관련자", "materials": "새 자료", "awards": "새 상벌"}[m.group(1)] + (f" {m.group(2)}" if m and m.group(2) else "") + " · " if m else ""
        return prefix + ref.spec.label
    except ApiError:
        return path


def confirm(db: Database, case_id: str, cs_id: str, body: dict) -> dict:
    accepted = body.get("accepted_field_ids") or []
    edited = body.get("edited_values") or {}
    if not isinstance(accepted, list) or not accepted:
        raise ApiError(422, "NO_FIELDS", "반영할 값을 하나 이상 선택해 주세요.")
    with db.tx():
        case_svc.assert_revision(db, case_id, body.get("expected_revision"))
        cs = db.q1("SELECT * FROM candidate_sets WHERE id = ? AND case_id = ?", (cs_id, case_id))
        if cs is None:
            raise not_found("후보")
        if cs["status"] != "pending":
            raise ApiError(409, "CANDIDATE_NOT_PENDING", "이미 처리된 후보입니다.")
        case = case_svc.get_case(db, case_id)
        rows = {r["id"]: r for r in db.q("SELECT * FROM candidate_fields WHERE candidate_set_id = ?", (cs_id,))}
        if any(fid not in rows for fid in accepted):
            raise ApiError(400, "UNKNOWN_FIELD", "알 수 없는 후보 항목입니다.")
        # 후보 생성 이후 같은 필드가 바뀌었으면 오래된 카드로 보고 새 확인을 요청한다.
        for fid in accepted:
            r = rows[fid]
            if _NEW.match(r["field_path"]):
                continue
            cur = case_svc.get_value(case, r["field_path"])
            if (cur["value"] if cur else None) != loads(r["old_value_json"]):
                db.x("UPDATE candidate_sets SET status = 'stale' WHERE id = ?", (cs_id,))
                raise ApiError(409, "CANDIDATE_STALE", "후보를 만든 뒤 사건정보가 바뀌었습니다. 다시 입력해 주세요.")
        created: dict[str, str] = {}  # '/parties/+2' → 새 엔티티 ID (같은 번호는 같은 새 객체)
        kinds = {"acts": "act", "parties": "related_party", "materials": "material", "awards": "award"}
        changes = []
        for fid in accepted:
            r = rows[fid]
            path = r["field_path"]
            m = _NEW.match(path)
            if m:
                key = m.group(0)
                if key not in created:
                    created[key] = case_svc._insert_entity(db, case_id, kinds[m.group(1)])  # noqa: SLF001 — 같은 트랜잭션
                path = path.replace(key, f"/{m.group(1)}/{created[key]}/")
            value = edited.get(fid, loads(r["proposed_value_json"]))
            changes.append({"path": path, "value": value, "knowledge_state": "known"})
        steps = case_svc.apply_changes(db, case_id, changes, source_message_id=cs["message_id"])
        rev = case_svc.bump_revision(db, case_id)
        case_svc._mark_steps_review(db, case_id, steps)  # noqa: SLF001
        case_svc._mark_documents_review(db, case_id)  # noqa: SLF001
        for fid, r in rows.items():
            disp = ("edited" if fid in edited else "accepted") if fid in accepted else "rejected"
            db.x("UPDATE candidate_fields SET disposition = ? WHERE id = ?", (disp, fid))
        db.x("UPDATE candidate_sets SET status = 'accepted' WHERE id = ?", (cs_id,))
        msg = db.q1("SELECT step, payload_json FROM chat_messages WHERE id = ?", (cs["message_id"],))
        tag = {k: v for k, v in (loads(msg["payload_json"]) or {}).items() if k == "guide_item"} if msg else {}
        _add_message(db, case_id, msg["step"] if msg else case["current_step"], "system", "system_notice",
                     {"level": "success", "code": "CANDIDATE_APPLIED", "text": f"선택한 값 {len(accepted)}개를 사건 정보에 반영했습니다.", **tag}, None)
    return {"case_revision": rev}


def reject(db: Database, case_id: str, cs_id: str) -> dict:
    with db.tx():
        cs = db.q1("SELECT * FROM candidate_sets WHERE id = ? AND case_id = ?", (cs_id, case_id))
        if cs is None:
            raise not_found("후보")
        if cs["status"] != "pending":
            raise ApiError(409, "CANDIDATE_NOT_PENDING", "이미 처리된 후보입니다.")
        db.x("UPDATE candidate_sets SET status = 'rejected' WHERE id = ?", (cs_id,))
        db.x("UPDATE candidate_fields SET disposition = 'rejected' WHERE candidate_set_id = ?", (cs_id,))
    return {"status": "rejected"}
