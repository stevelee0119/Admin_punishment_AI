"""화면으로 보내는 메시지 만들기: 저장·조문 연결·질문(추천·예시)·유의사항·규정 질문 답변·반영 알림."""
from __future__ import annotations

from ..domain.casefields import act_day
from .. import logs
from ..domain.util import loads
from ..repositories.db import Database
from ..retrieval import answer, asof, cite, knowledge, notes, precedents, relies, rerank, semantic, terms
from ..services import allegation as A_, advice, procedure
from ..services.conversation import _add_message, _procedure_q, _related_articles
from . import ahead as AH, charges as CH, copy as C, duty as DU, place as P, plan, questions as QS, recommend as RC
from .engine_base import _CITE_TYPES, _STORE_AS
from .engine_ctx import _RECOMMENDER, _RECOMMEND_LATER, _act, _act_label, _rec_shown, _rec_sig
from .engine_interp import _act_days
from .engine_msgs import _WORD, _example, _preview, _show
from .questions.step2 import _duty_options
from .engine_public import _shown_changes
from .engine_slots import _charge_options
from .engine_slots import charge_sig
from . import cells
from . import directedit as DE


def law_changed(db: Database, payload: dict, slot: str | None = None) -> list[str]:
    """이 안내·질문이 기대는 조문 가운데 글이 바뀐 것의 이름. 글에 적힌 조문, 함께 보이는 원문, 그 질문의 유의사항 근거를 본다."""
    if not relies.changed(db):
        return []
    said = cite.places(" ".join(str(payload.get(k) or "") for k in ("title", "text", "why")))
    shown = [str(s.get("id")) for s in payload.get("sources") or [] if isinstance(s, dict)]
    gi = (QS.of(slot).guide or QS.of(slot).advice) if slot else None
    behind = [i for a in advice.ADVICE if gi and a.guide_item == gi for i in a.source_ids]
    return relies.names(db, relies.lapsed(db, [*said, *shown, *behind]))


def _msg(db: Database, case: dict, step: int, role: str, mtype: str, payload: dict, rid) -> dict:
    if role == "assistant" and mtype in _CITE_TYPES and "refs" not in payload:
        # 문장 속 조문 표기를 눌러 볼 수 있게 조문 ID를 붙인다(이미 sources로 보여 주는 조문은 빼고, 2026-12-05 사용자 요청)
        shown = {s.get("id") for s in payload.get("sources") or [] if isinstance(s, dict)}
        found = [r for r in cite.refs(db, str(payload.get("text") or ""), str(payload.get("why") or "")) if r["id"] not in shown]
        if found:
            payload = {**payload, "refs": found}
    if role == "assistant" and mtype in _CITE_TYPES and (gone := law_changed(db, payload, payload.get("slot") if mtype == "question" else None)):
        payload = {**payload, "law_changed": gone}  # 프로그램의 글은 바뀌기 전 조문에 맞춘 것이라고 함께 알린다(2027-01-02)
    if mtype in _STORE_AS:
        m = _add_message(db, case["id"], step, role, _STORE_AS[mtype], {**payload, "kind": mtype}, rid)
        return {**m, "type": mtype}
    return _add_message(db, case["id"], step, role, mtype, payload, rid)


def _rec_prompt(db, case, a: dict, kind: str):
    """이 일의 추천 AI 호출 입력(지시문·입력 글·형식·출력 한도). 입력 글이 없으면 None(AI를 부르지 않는 경우)."""
    f = a["fields"]
    if kind == "duty":
        hint = cells.val(f, "specific") or cells.val(f, "content")
        return RC.duty_prompt(db, hint, cells.val(f, "date_exact") or cells.val(f, "date_start")) if hint else None
    text = RC.charge_text(a)
    return RC.charge_prompt(text, CH.subject_class(case)) if text else None


def recommend_jobs(db, case) -> list[tuple]:
    """2단계에서 앞으로 물을 추천 호출(묻는 순서: 일마다 의무 조항 → 징계건명). 이미 정한 칸·이미 보인 목록은 뺀다."""
    jobs = []
    for a in sorted(case.get("acts", []), key=lambda x: x.get("position") or 0):
        f = a["fields"]
        for kind, field in (("duty", "duty_basis"), ("charge", "charge_category")):
            if cells.val(f, field):
                continue
            pr = _rec_prompt(db, case, a, kind)
            if pr:
                jobs.append(pr)
    return jobs


def plan_ahead(db, case, recommender) -> None:
    """뒤에서 미리 돌릴 추천 호출을 정한다(미리 계산을 지원하는 추천 AI일 때만, 사건 정보는 메모리에만)."""
    if recommender is None or not hasattr(recommender, "plan"):
        return
    try:
        recommender.plan(recommend_jobs(db, case))
    except Exception as exc:  # noqa: BLE001 — 미리 계산은 보조 기능
        logs.once("추천 미리 계산 준비 실패", exc)


def _rec_wait(db, case, q: cells.Question) -> float:
    """이 추천 질문을 보이기까지 걸릴 예상 시간(초). 보인 목록이 있거나 AI를 부르지 않으면 0."""
    ai = _RECOMMENDER.get()
    if ai is None or not hasattr(ai, "estimate") or not q.act_id or q.slot not in C.RECOMMENDING:
        return 0.0
    a = _act(case, q.act_id)
    if not a:
        return 0.0
    f = a["fields"]
    if q.slot == "duty":
        sig = _rec_sig(cells.val(f, "charge_category"), cells.val(f, "date_exact") or cells.val(f, "date_start"),
                       cells.val(f, "specific") or cells.val(f, "content"))
    else:
        sig = charge_sig(case, f)
    if _rec_shown(db, case["id"], q.act_id, q.slot, sig) is not None:
        return 0.0
    pr = _rec_prompt(db, case, a, q.slot)
    return ai.estimate(pr[0], pr[1], pr[3]) if pr else 0.0


def _offer_duties(db, case, q: cells.Question, payload: dict, lead: str) -> None:
    """의무 조항 질문에 군인복무기본법 의무 조문 원문으로 만든 후보를 싣는다(번호로 고름, 2026-12-03 사용자 요청)."""
    recs = _duty_options(db, case, q.act_id, ask=True)
    if recs:
        # 후보마다 'AI 추천 · 확인 필요'를 붙이지 않는다 — 모든 후보가 추천이고 모두 확인이 필요하다(2026-12-12 사용자 지정)
        listing = "\n".join(f"{i}. {r['label']}" for i, r in enumerate(recs, start=1))
        # 여러 일이면 어느 일의 의무 조항인지 한 문장으로('첫 번째 일(12. 1. 오후 3시경 행정반에서 발생)에 대한 의무 조항을 추천해 볼게요.')
        act = q.text.split("에 대해 여쭤볼게요. ")[0] if "에 대해 여쭤볼게요. " in q.text else ""
        payload["text"] = lead + (C.DUTY_RECOMMEND_ACT.format(act=act, options=listing) if act
                                  else C.DUTY_RECOMMEND.format(options=listing))
        payload["suggestion"] = recs[0]["text"]
        payload["duty_options"] = recs
        payload["sources"] = knowledge.get_articles(db, list(dict.fromkeys(i for r in recs for i in r["articles"])), exact=True)
    a = _act(case, q.act_id)
    day = act_day(a)
    shown = {s["id"] for s in payload.get("sources") or []}
    arts = [x for x in DU.reference_articles(db, day) if x["id"] not in shown]  # 추천 밖의 의무 규정도 눌러 볼 수 있게(2026-12-06)
    if not arts:
        return
    payload["refs"] = arts
    if recs:
        locs = [x["article_locator"] for x in arts]
        payload["text"] += "\n" + C.DUTY_MORE.format(example="제22조" if "제22조" in locs else locs[0])
    else:  # 맞는 조문을 찾지 못하면 의무 규정 전체(제20조~전쟁법 준수의 의무)를 눌러 볼 수 있게 붙인다(2026-12-05 사용자 요청)
        payload["text"] += " " + C.DUTY_REFERENCE.format(first=arts[0]["title"], last=arts[-1]["title"], last_loc=arts[-1]["article_locator"])


def _offer_charges(db, case, q: cells.Question, payload: dict) -> None:
    """징계건명 질문에 추천 건명을 싣는다."""
    recs = _charge_options(db, case, _act(case, q.act_id), ask=True)
    payload["recommendations"] = recs
    # AI가 고른 후보에는 'AI 추천 · 확인 필요'를 붙이지 않는다 — 모든 추천이 확인이 필요한 추천이다(2026-12-14 사용자 지정,
    # 의무 조항 12-12와 같음). 규칙이 밝힌 까닭은 그대로 보인다.
    payload["text"] += " " + " / ".join(f"{i}. {r['category']}" + ("" if r.get("ai") else f" — {r['reason']}")
                                       for i, r in enumerate(recs, start=1))
    warn = next((r["warning"] for r in recs if r.get("warning")), None)  # 규칙 첫째 후보의 경고(AI 후보가 앞에 와도)
    if warn:
        payload["warning"] = warn


def _question_msg(db, case, step, q: cells.Question, rid, lead: str = "", extra: dict | None = None) -> dict:
    if (_RECOMMEND_LATER.get() and q.slot in C.RECOMMENDING and q.act_id
            and _rec_wait(db, case, q) >= AH.SHOW_WAIT_AT):
        # 추천에 3초 이상 걸릴 것 같으면 질문 대신 알림을 먼저 보내고, 화면이 기다림 화면을 보이며 /recommend 요청으로 질문을 받는다
        return _msg(db, case, step, "assistant", "notice", {
            "text": C.RECOMMENDING[q.slot], "recommend": "pending", "slot": q.slot, "act_id": q.act_id, "act_label": _act_label(case, q.act_id),
            "q_text": q.text, "q_why": q.why, "lead": lead, "expect_seconds": round(_rec_wait(db, case, q))}, rid)
    payload = {"slot": q.slot, "text": lead + q.text, "why": q.why, "act_id": q.act_id, "example": _example(case, q.slot), **(extra or {})}
    if q.slot == "duty" and q.act_id:
        _offer_duties(db, case, q, payload, lead)
    if q.slot == "charge" and q.act_id:
        _offer_charges(db, case, q, payload)
    return _msg(db, case, step, "assistant", "question", payload, rid)


def _advice_msgs(db, case, step, slot, st, rid, only_any: bool = False) -> list[dict]:
    gi = QS.of(slot).guide or QS.of(slot).advice
    shown = set(st.get("shown", []))
    out = []
    pool = advice.for_step(case, step)
    if step == 6 and gi in ("s06_members", "s06_gender"):  # 5단계를 건너뛰어 6단계에서 위원을 물을 때도 위원 구성 조언(5단계)을 함께
        pool = pool + advice.for_step(case, 5)
    for a in pool:
        # guide_item '*': 조건이 맞게 되는 첫 순간에 한 번(예: 성폭력 건명을 정한 뒤 피해자 권리 안내, 2026-12-06)
        if (a["guide_item"] == "*" or (a["guide_item"] == gi and not only_any)) and a["id"] not in shown:
            shown.add(a["id"])
            out.append(_msg(db, case, step, "assistant", "advice", {
                "title": a["title"], "text": a["text"], "level": a["level"],
                "sources": knowledge.get_articles(db, a["source_ids"])}, rid))
    st["shown"] = sorted(shown)
    return out


def gap_text(case: dict, gap: dict, text: str) -> str:
    """직접 고친 문장에서 찾지 못한 값 안내·물음."""
    a = _act(case, gap["act_id"]) or case["acts"][0]
    values, rule = DE.shown(gap["left"]), DE.rule(case, a, a["fields"])
    return text.format(nth=f"{a['position']}항", values=values, eul=A_.josa(values.rstrip("’"), "을/를")[-1],
                       sentence=cells.val(a["fields"], "act_sentence") or "", rule=rule)


def _current(case: dict, step: int, st: dict) -> cells.Question | None:
    pend = st.get("pending") or {}
    if pend.get("need") in ("year", "time"):
        return cells.Question("when", C.ASK[pend["need"]], None, pend.get("act_id"))
    if pend.get("need") in ("dt_year", "dt_time"):  # 5~10단계 날짜·시간 되묻기
        return cells.Question(pend["slot"], C.ASK["time" if pend["need"] == "dt_time" else pend.get("ask") or "year"])
    if pend.get("need") == "recusal_check":  # 6단계: 훈령 제30조 원문을 보여 주고 해당 호를 되묻는 중
        return cells.Question("recusal", C.ASK["recusal_check"])
    if pend.get("need") == "which_act":
        return cells.Question("which_act", C.ASK["which_act"])
    if pend.get("need") == "confirm_place":  # 근거 없이 고른 다른 칸을 넣기 전에 되묻는 중(2026-12-06 P2)
        return cells.Question("confirm_place", P.confirm_text(pend.get("placed") or []))
    if pend.get("need") == "sentence_gap":  # 직접 고친 문장에서 옛 값을 찾지 못해 묻는 중(2027-01-01)
        return cells.Question("sentence_gap", gap_text(case, pend["gaps"][0], C.SENTENCE_GAP), None, pend["gaps"][0]["act_id"])
    if st.get("correcting"):
        return cells.Question("correction", C.ASK["correction"])
    return plan.next_question(case, step, st)


def _named(c: dict) -> dict:
    """고르는 값('request', ['harassment'])에는 화면에 보일 우리말 이름을 함께 준다."""
    chosen = c["new"] if isinstance(c["new"], list) else [c["new"]]
    return {**c, "shown": _show(c["new"])} if chosen and all(str(x) in _WORD for x in chosen) else c


def _applied_msg(db, case, step, text: str, changes: list[dict], u, rid) -> dict:
    """반영 알림: 바뀐 값·되돌릴 메시지·(1~4단계) 혐의사실 문장 미리 보기."""
    payload = {"text": text, "changes": [_named(c) for c in _shown_changes(changes, step)], "undo_message_id": u["id"]}
    pv = _preview(case, changes) if step <= 4 else None
    if pv:
        payload.update(preview=pv, preview_head=C.PREVIEW)
    return _msg(db, case, step, "assistant", "applied", payload, rid)


def _prev_question(db, case_id: str) -> str | None:
    """바로 앞의 규정 질문(최근 메시지 8개 안). 그사이 다른 답(사실 입력)이 끼어 있어도 질문만 본다."""
    for r in db.q("SELECT payload_json FROM chat_messages WHERE case_id = ? ORDER BY rowid DESC LIMIT 8", (case_id,)):
        p = loads(r["payload_json"]) or {}
        if p.get("status") in ("cited", "withheld") and p.get("question"):
            # 사용자가 한 말 그대로 돌려준다(합친 검색어가 아님 → 이어 묻기가 계속 쌓이지 않음, 2026-12-02).
            # 앞 질문이 이어 묻기였으면 그 바탕 질문을 쓴다('징계시효는?' → '병사는요?' → '간부는요?'도 징계시효로 찾음).
            return (p.get("follow_up_of") if p.get("search_question") else None) or p["question"]
    return None


def _answer_msg(db, case, step, qtext, rid, can_summarize: bool = False, search_query: str = "") -> dict:
    def guided():
        b = procedure.briefing(case, step)
        return _msg(db, case, step, "assistant", "answer", {"status": "guided", "question": qtext, "text": b["purpose"] + " " + C.GUIDED,
                                                            "tasks": b["tasks"]}, rid)
    if _procedure_q(db, qtext):  # 지금 단계에서 할 일만 묻는 말. 주제가 있는 질문은 아래 근거 검색으로 간다(2026-12-06)
        return guided()
    prev = _prev_question(db, case["id"])
    joined = answer.follow_up(prev, qtext)  # 이어 묻기: 짧은 후속 질문은 앞 질문과 합쳐 찾는다
    days = _act_days(case)  # 행위를 평가하는 조문은 행위일의 글, 절차 조문은 지금 글(retrieval/asof.py). 여러 건이면 가장 이른 날로 찾고 다른 날의 글을 곁들인다
    on_date = days[0] if days else None
    # AI가 고른 핵심어(원문 구절)는 문장 앞에 붙여 무게를 더한다. 핵심어만으로 찾으면 문장의 다른 뜻('승인은 누가')을 잃는다(실측).
    query = joined or (f"{search_query} {qtext}" if search_query else qtext)
    # 의미 검색 모델이 있으면 혼합 검색, 재정렬 모델이 있으면 상위 후보를 다시 줄 세운다
    sources = answer.find_sources(db, query, on_date=on_date, semantic=semantic.get(), rerank=rerank.get())
    if search_query and not joined:
        joined = search_query
    if sources:  # 사용자가 확인한 해석 메모(조문 원문 아님)를 근거 끝에 붙인다(2026-12-02 사용자 요청)
        sources = sources + notes.for_sources(db, sources)
    extra = ({"search_question": joined, "follow_up_of": prev} if joined != search_query else {"search_question": joined, "search_keywords": True}) if joined else {}
    if any("as_of" in s for s in sources):
        extra["on_date"] = {"date": on_date, "several": len(days) > 1}
        asof.add_others(db, sources, days[1:])
    if sources:  # 근거 인용 답변(RAG 검색 단계). 답하는 문장 강조는 별도 요청(/messages/{id}/highlight)으로 만든다.
        # 참고 판례(사용자 제공 정리): 근거(sources)와 따로 두어 AI 강조·설명이 판례 요지를 원문처럼 쓰지 않게 한다.
        precs = precedents.for_question(db, f"{query} {qtext}", sources)
        if precs:
            extra["precedents"] = {"label": precedents.LABEL, "items": precs}
        # 법령 조문 없이 참고자료(교재)만 찾았으면 그렇게 밝힌다. 교재 글로도 AI 설명을 만든다(2026-12-09 사용자 결정) —
        # 문장 강조는 만들지 않고(/highlight가 건너뜀) 설명은 '참고자료 · 법령 아님' 표시와 함께 원문 발췌 위에 보인다.
        legal = any(not s.get("reference") for s in sources)
        return _msg(db, case, step, "assistant", "answer", {"status": "cited", "question": qtext, **extra,
                                                            "text": C.CITED if legal else C.REFERENCE_ONLY, "sources": sources,
                                                            "term_hints": terms.hints(qtext), **({} if legal else {"reference_only": True}),
                                                            "highlight": "pending" if can_summarize else "unavailable"}, rid)
    if procedure.is_procedure_question(qtext):  # 절차를 묻는 꼴인데 근거를 못 찾았으면 보류 대신 단계 할 일을 보여 준다
        return guided()
    return _msg(db, case, step, "assistant", "answer", {"status": "withheld", "question": qtext, **extra, "text": C.WITHHELD,
                                                        "related_articles": _related_articles(db, qtext),
                                                        "term_hints": terms.hints(qtext)}, rid)
