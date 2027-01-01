"""대화 엔진(1~4단계): 단계 시작 안내 → 질문 → 문장 답을 바로 반영 → 유의사항 → 다음 질문 → 단계 마무리.

메시지 종류(payload에 화면용 text 포함): user_text · intro · question · applied · advice · answer · notice · step_done.
- 반영하지 않고 되묻는 경우: 어느 행위인지 모호(which_act), 연도 없음(year), 질문·가정 문장.
- 'AI가 고른 값'(extractor 후보)은 원문 근거 검증을 통과한 것만 쓴다. 규칙으로 정한 값(행위 나누기·연도 합치기·모름 등)은 사용자의 문장에서 직접 나온다.
- 법적 판단(시효·양정·적법성)은 하지 않는다.
"""
from __future__ import annotations

import re

from ..domain import fields as F
from ..domain import route
from ..domain.errors import ApiError
from ..inference.base import Candidate
from ..repositories.db import Database
from ..services import cases as case_svc
from ..services import consistency as CONS
from . import apply as A
from . import morph as MO  # noqa: E402
from . import charges as CH
from . import directedit as DE
from . import late, plan, when
from . import amend as AM
from . import early as EY
from . import edit as ED
from . import intent as I
from . import place as P
from . import revise as RV
from . import interpret as R
from . import shape as SH
from . import ahead as AH
from . import copy as C
from . import structure as SU
from . import trace as TR
from ..services import allegation as A_

# 나눈 조각(2026-12-15 구조 정리): 옮긴 이름을 그대로 다시 내보낸다(E.이름으로 쓰는 다른 모듈·시험 그대로).
from .engine_base import (  # noqa: F401
    Extractor,
    MAX_TEXT,
    _ACCEPT,
    _ADVICE_ONLY,
    _ALIAS,
    _CANCEL,
    _CITE_TYPES,
    _CLOSE_ASK,
    _CLOSE_REQ,
    _FACTS_MAX,
    _FACTS_REQ,
    _FIX,
    _HYPO,
    _HYPO_TAIL,
    _LABEL,
    _LABEL_PATH,
    _LEGACY,
    _NEG,
    _NO,
    _NUMBER_FREE_MAX,
    _OFFICIAL_NO,
    _ORD,
    _QUESTION,
    _RANK,
    _REQUEST,
    _SNAP_NO,
    _STORE_AS,
    _SURCHARGE_SAY,
    _TIMEWORD,
    _UNKNOWN,
    _UNKNOWN_MAX,
    _WHICH,
    _YES,
    _fresh,
    _save,
    _state,
)
from .engine_text import (  # noqa: F401
    _COLLOQ_TAIL,
    _CONNECTIVE_END,
    _OBJ_VERB_GO,
    _PAST_SYL,
    _RECORD_END,
    _SUBJECT_HEAD,
    _TAILS,
    _THEN_END,
    _adnominal_past,
    _close_verb_go,
    _content_of,
    _stem_past,
    clean,
    close_connective,
    formal,
    record_sentence,
)
from .engine_ctx import (  # noqa: F401
    _CHANGER,
    _CONJ_END,
    _DB,
    _DT_PHRASE,
    _KINDER,
    _LOCATOR,
    _ORD_KO,
    _POLISHER,
    _POLISH_LATER,
    _QUOTED,
    _RECOMMENDER,
    _RECOMMEND_LATER,
    _REC_WIDGET,
    _STRUCTURER,
    _TAIL_SUBJECT,
    _act,
    _act_clauses,
    _act_label,
    _comma_conj,
    _rec_keep,
    _rec_shown,
    _rec_sig,
    _says_act,
    _split_acts,
    _split_by_dates,
    _split_conj,
    _structured,
)
from .engine_read import (  # noqa: F401
    _ACT_TEXT_KEYS,
    _ADD_NB,
    _AGREE,
    _AGREE_MAX,
    _AI_KIND_NO,
    _ALIAS_CTX,
    _AMOUNT_TOPIC,
    _CHECKING,
    _CHG_STEM,
    _CORRECTS,
    _CREATES,
    _CTX_STOP,
    _DECL_END,
    _DONE_ADN,
    _DUTY,
    _FREE_SLOTS,
    _HEAD_JOSA,
    _HM,
    _LATE,
    _LATER_DO,
    _LIST_START,
    _LOC_DATE,
    _MONEY,
    _MOTIVE,
    _NOT_BUT,
    _NO_CHANGE,
    _ONE_FIELD,
    _PERSON_WORD,
    _PLACE_SAY,
    _PLACE_STOP,
    _Q_CONNECT,
    _Q_NOUN_AFTER,
    _Q_OPEN,
    _Q_PRED_END,
    _REASON_CLAUSE_MAX,
    _REASON_END,
    _REASON_IN,
    _REASON_MARK,
    _SAID_AFTER,
    _SAID_Q,
    _SHORT_YES,
    _STEM_JOSA,
    _TOLD_END,
    _TRAIL_INTERJ,
    _UNCHANGED_SAID,
    _UNCONFIRMED,
    _VAL_NAMES,
    _VERB_ADN,
    _VERB_HEAD,
    _VERB_PAST,
    _V_KEYS,
    _WORD2,
    _act_items,
    _act_part,
    _acts_lines,
    _acts_with,
    _added_phrase,
    _adn_stem,
    _ai_disagrees,
    _ai_kind_items,
    _amount_change,
    _ap,
    _at_act_items,
    _bare,
    _batchim,
    _change_ai_first,
    _change_by_ai,
    _change_items,
    _clause_start,
    _count,
    _defers_all,
    _defers_current,
    _eul,
    _eun,
    _facts_from_sentence,
    _find_value,
    _iga,
    _is_no,
    _is_unknown,
    _it,
    _keep_other_clauses,
    _left_values,
    _listed_date_items,
    _act_place,
    _loc,
    _nth,
    _partial_reply,
    _past_connective,
    _past_word,
    _place_change,
    _question_words,
    _reason_clause,
    _reason_not_person,
    _rule_covers,
    _says_unchanged,
    _short,
    _short_no,
    _slot_labels,
    _split_question,
    _strip_when,
    _unconfirmed_change,
    _undecided_all,
    _unread_reply,
    _verb_change,
    _victim_pref_items,
    _victim_request_items,
    _when_items,
    _with_sentence,
    normalize_input,
)
from .engine_slots import (  # noqa: F401
    VT_LABEL,
    _ALL_SAME,
    _AUTH_NO,
    _AUTH_REQ,
    _AUTH_WAIT,
    _AUTH_WARN,
    _BARE_NAME,
    _BARE_NUM,
    _BARE_NUMBER,
    _CHANGE_REQ,
    _COMIT,
    _COORD,
    _COUNTISH,
    _COUNT_WORD,
    _DOC,
    _DOC_END,
    _FILLER,
    _KOR_NUM,
    _LEAD_FILLER,
    _MATERIAL_ASK,
    _MATERIAL_SEEK,
    _MATERIAL_SEEK_ABOUT,
    _NOT_ADNOMINAL,
    _NOT_A_COUNT,
    _ONLY_COUNT,
    _OPEN_TYPE,
    _PERSON_ONLY,
    _PERSON_TOKEN,
    _PICK_ANY,
    _PRED_END,
    _SERVICE_NO,
    _SUR,
    _TRAIL_COUNT,
    _VIOLATION_FIX,
    _VT,
    _VT_WORD,
    _WILL_TAIL,
    _adnominal,
    _answer,
    _charge_items,
    _charge_options,
    _first_pick,
    _join_ok,
    _josa_ok,
    _material_asks,
    _material_date_items,
    _not_material_sentence,
    _rejected_at,
    _share_head,
    _tells_act,
    _unknown_items,
    _violation_types,
    _will_end,
    authority_choice,
    material_entries,
    strip_filler,
)
from .engine_msgs import (  # noqa: F401
    _CLOCK,
    _DUTY_NORM,
    _DUTY_REF,
    _HIDE,
    _ISO_DAY,
    _ITEM_PICK,
    _ORD_WORD,
    _PARTICLE_END,
    _PICK,
    _PRIOR_EXAMPLE,
    _WORD,
    _ack,
    _ack_value,
    _act_day,
    _act_hm,
    _ai_option_pick,
    _cite_duty_items,
    _cites,
    _dot_date,
    _duty_choices,
    _duty_cite_any,
    _duty_cited,
    _duty_options,
    _duty_pick,
    _duty_pick_any,
    _duty_statement,
    _example,
    _group_ack,
    _group_needed,
    _picks,
    _polish_targets,
    _preview,
    _show,
    _show_disp,
    _spoken,
    _with_ro,
    sort_acts_by_date,
)
from .engine_public import (  # noqa: F401
    ROUTE_FIELDS,
    _FREE_MAX,
    _HOUR,
    _REQ_TAIL,
    _SAY_A,
    _SAY_Q,
    _SHAPE_OF,
    _SUSPECT,
    _VERBATIM_SLOTS,
    _X_SPECS,
    _X_WHOLE,
    _drop_shadowed_date,
    _label,
    _label_items,
    _left_out,
    _place_dt,
    _place_step,
    _route_fits,
    _shown_changes,
)
from .engine_interp import (  # noqa: F401
    _rule_settles,
    PREV_MAX,
    _ADMIT,
    _ADMIT_ONLY,
    _AFTER_STEM,
    _ASK_END,
    _CODE,
    _DATE_KEY,
    _DAY_ONLY,
    _DETERMINER,
    _FACTS_SKIP,
    _FILL_CUE,
    _FIX_CUE,
    _FIX_REQ_END,
    _FIX_VERB,
    _FROM_OLD,
    _GEON,
    _HAS_VALUE,
    _INTEND,
    _KIND_WORDS,
    _LAST_WORD,
    _LEAD_IN,
    _LIGHT_HEAD,
    _NB_SPLIT,
    _NEW_ANCHOR,
    _NEW_EDGE,
    _NEW_END,
    _NOT_SO,
    _NTH_ACT,
    _NTH_NUM,
    _OLD_MARK,
    _OWN_WORDS,
    _READ_SKIP,
    _READ_SKIP_SLOTS,
    _REASK_FREE,
    _REASON_SENT,
    _REASON_WORDS,
    _REREAD_SLOTS,
    _SAID_BEFORE,
    _SEEK_END,
    _SWAP_SKIP,
    _TEXT_KINDS,
    _TOPIC,
    _TOPIC_AHEAD,
    _TOPIC_SAY,
    _act_date,
    _act_mentions,
    _act_parts,
    _act_words,
    _admits_only,
    _ai_dissents,
    _asks_form,
    _compound_head,
    _cond_holds,
    _cued,
    _decided_rest,
    _decides_later,
    _dt_merge,
    _dt_old_matches,
    _duty_read,
    _extra_items,
    _fact_words,
    _field_named,
    _fix_by_old_value,
    _fix_fields,
    _fix_items,
    _fix_reread,
    _fix_resolve,
    _fix_split,
    _fully_read,
    _with_unmarked,
    _guessed_fix,
    _inline_fixes,
    _intends,
    _known_path,
    _label_owners,
    _last_question,
    _member_resize,
    _names_other_field,
    _new_text,
    _no_fix,
    _np_mods,
    _old_part,
    _path_value,
    _place_label,
    _plain_answer,
    _prev_items,
    _prev_targets,
    _read_wanted,
    _reads_nothing,
    _rule_reads,
    _same_head,
    _says_unknown,
    _shown_question,
    _slot_label,
    _slot_paths,
    _sq,
    _takes_date,
    _topic_clauses,
    _topic_parts,
    _topic_reading,
    _unread_ask,
    _value_fixes,
    _verbatim_items,
    _vet,
    _without_old_side,
    _word_occurs,
    facts_sections,
)


def _msg(db: Database, case: dict, step: int, role: str, mtype: str, payload: dict, rid) -> dict:
    from ..services.conversation import _add_message  # noqa: PLC0415
    if role == "assistant" and mtype in _CITE_TYPES and "refs" not in payload:
        # 문장 속 조문 표기를 눌러 볼 수 있게 조문 ID를 붙인다(이미 sources로 보여 주는 조문은 빼고, 2026-12-05 사용자 요청)
        from ..retrieval import cite  # noqa: PLC0415
        shown = {s.get("id") for s in payload.get("sources") or [] if isinstance(s, dict)}
        found = [r for r in cite.refs(db, str(payload.get("text") or ""), str(payload.get("why") or "")) if r["id"] not in shown]
        if found:
            payload = {**payload, "refs": found}
    if mtype in _STORE_AS:
        m = _add_message(db, case["id"], step, role, _STORE_AS[mtype], {**payload, "kind": mtype}, rid)
        return {**m, "type": mtype}
    return _add_message(db, case["id"], step, role, mtype, payload, rid)


def _rec_prompt(db, case, a: dict, kind: str):
    """이 일의 추천 AI 호출 입력(지시문·입력 글·형식·출력 한도). 입력 글이 없으면 None(AI를 부르지 않는 경우)."""
    from . import recommend as RC  # noqa: PLC0415
    f = a["fields"]
    if kind == "duty":
        hint = plan.val(f, "specific") or plan.val(f, "content")
        return RC.duty_prompt(db, hint, plan.val(f, "date_exact") or plan.val(f, "date_start")) if hint else None
    text = RC.charge_text(a)
    return RC.charge_prompt(text, CH.subject_class(case)) if text else None


def recommend_jobs(db, case) -> list[tuple]:
    """2단계에서 앞으로 물을 추천 호출(묻는 순서: 일마다 의무 조항 → 징계건명). 이미 정한 칸·이미 보인 목록은 뺀다."""
    jobs = []
    for a in sorted(case.get("acts", []), key=lambda x: x.get("position") or 0):
        f = a["fields"]
        for kind, field in (("duty", "duty_basis"), ("charge", "charge_category")):
            if plan.val(f, field):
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
    except Exception:  # noqa: BLE001 — 미리 계산은 보조 기능
        pass


def _rec_wait(db, case, q: plan.Question) -> float:
    """이 추천 질문을 보이기까지 걸릴 예상 시간(초). 보인 목록이 있거나 AI를 부르지 않으면 0."""
    ai = _RECOMMENDER.get()
    if ai is None or not hasattr(ai, "estimate") or not q.act_id or q.slot not in ("duty", "charge"):
        return 0.0
    a = _act(case, q.act_id)
    if not a:
        return 0.0
    f = a["fields"]
    if q.slot == "duty":
        sig = _rec_sig(plan.val(f, "charge_category"), plan.val(f, "date_exact") or plan.val(f, "date_start"),
                       plan.val(f, "specific") or plan.val(f, "content"))
    else:
        sig = _rec_sig(*(plan.val(f, k) for k in ("content", "specific", "title", "on_duty", "location")),
                       CH.subject_class(case), plan.val(f, "duty_basis"))
    if _rec_shown(db, case["id"], q.act_id, q.slot, sig) is not None:
        return 0.0
    pr = _rec_prompt(db, case, a, q.slot)
    return ai.estimate(pr[0], pr[1], pr[3]) if pr else 0.0


def _question_msg(db, case, step, q: plan.Question, rid, lead: str = "", extra: dict | None = None) -> dict:
    if (_RECOMMEND_LATER.get() and q.slot in ("duty", "charge") and q.act_id
            and _rec_wait(db, case, q) >= AH.SHOW_WAIT_AT):
        # 추천에 3초 이상 걸릴 것 같으면 질문 대신 알림을 먼저 보내고, 화면이 기다림 화면을 보이며 /recommend 요청으로 질문을 받는다
        return _msg(db, case, step, "assistant", "notice", {
            "text": C.RECOMMENDING[q.slot], "recommend": "pending", "slot": q.slot, "act_id": q.act_id, "act_label": _act_label(case, q.act_id),
            "q_text": q.text, "q_why": q.why, "lead": lead, "expect_seconds": round(_rec_wait(db, case, q))}, rid)
    payload = {"slot": q.slot, "text": lead + q.text, "why": q.why, "act_id": q.act_id, "example": _example(case, q.slot), **(extra or {})}
    if q.slot == "duty" and q.act_id:  # 군인복무기본법 의무 조문 원문으로 만든 후보(번호로 고름, 2026-12-03 사용자 요청)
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
            from ..retrieval import knowledge  # noqa: PLC0415
            payload["sources"] = knowledge.get_articles(db, list(dict.fromkeys(i for r in recs for i in r["articles"])), exact=True)
            from . import duty as DU  # noqa: PLC0415
            a = _act(case, q.act_id)
            day = (plan.val(a["fields"], "date_exact") or plan.val(a["fields"], "date_start")) if a else None
            shown = {s_["id"] for s_ in payload["sources"]}
            arts = [x for x in DU.reference_articles(db, day) if x["id"] not in shown]  # 추천 밖의 의무 규정도 눌러 볼 수 있게(2026-12-06)
            if arts:
                payload["refs"] = arts
                locs = [x["article_locator"] for x in arts]
                payload["text"] += "\n" + C.DUTY_MORE.format(example="제22조" if "제22조" in locs else locs[0])
        else:  # 맞는 조문을 찾지 못하면 의무 규정 전체(제20조~전쟁법 준수의 의무)를 눌러 볼 수 있게 붙인다(2026-12-05 사용자 요청)
            from . import duty as DU  # noqa: PLC0415
            a = _act(case, q.act_id)
            day = (plan.val(a["fields"], "date_exact") or plan.val(a["fields"], "date_start")) if a else None
            arts = DU.reference_articles(db, day)
            if arts:
                payload["refs"] = arts
                payload["text"] += " " + C.DUTY_REFERENCE.format(first=arts[0]["title"], last=arts[-1]["title"], last_loc=arts[-1]["article_locator"])
    if q.slot == "charge" and q.act_id:
        a = _act(case, q.act_id)
        recs = _charge_options(db, case, a, ask=True)
        payload["recommendations"] = recs
        # AI가 고른 후보에는 'AI 추천 · 확인 필요'를 붙이지 않는다 — 모든 추천이 확인이 필요한 추천이다(2026-12-14 사용자 지정,
        # 의무 조항 12-12와 같음). 규칙이 밝힌 까닭은 그대로 보인다.
        payload["text"] += " " + " / ".join(f"{i}. {r['category']}" + ("" if r.get("ai") else f" — {r['reason']}")
                                           for i, r in enumerate(recs, start=1))
        warn = next((r["warning"] for r in recs if r.get("warning")), None)  # 규칙 첫째 후보의 경고(AI 후보가 앞에 와도)
        if warn:
            payload["warning"] = warn
    return _msg(db, case, step, "assistant", "question", payload, rid)


def _advice_msgs(db, case, step, slot, st, rid, only_any: bool = False) -> list[dict]:
    from ..retrieval import knowledge  # noqa: PLC0415
    from ..services import advice  # noqa: PLC0415
    gi = _LEGACY.get(slot) or _ADVICE_ONLY.get(slot)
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


def _step_done(db, case, step, rid) -> dict:
    from ..services import procedure  # noqa: PLC0415
    b = procedure.briefing(case, step)
    todo = [t["text"] for t in b["tasks"] if t["status"] in ("info", "todo")]
    missing = []
    for k, spec in F.FIELDS.items():
        scope, key = k.split("/")
        if spec.step != step:
            continue
        if scope == "subject" and (case["subject"].get(key) or {}).get("knowledge_state") == "unknown":
            missing.append(spec.label)
        elif scope == "case" and (case["case_fields"].get(key) or {}).get("knowledge_state") == "unknown":
            missing.append(spec.label)
        elif scope == "act":
            for a in case["acts"]:
                if (a["fields"].get(key) or {}).get("knowledge_state") == "unknown":
                    missing.append(f"{a['position']}번째 일의 {spec.label}")
    text = C.STEP_DONE.format(step=step)
    payload = {"text": text, "summary": b["purpose"], "todo": todo, "missing": missing}
    refs = procedure.done_refs(case, step)
    if refs:  # 정한 결과에 따른 조치의 근거 조문(누르면 원문, 2026-12-14 사용자 요청)
        from ..retrieval import knowledge  # noqa: PLC0415
        payload["sources"] = knowledge.get_articles(db, list(refs))
    return _msg(db, case, step, "assistant", "step_done", payload, rid)


def _group_acts(db, case, step, rid, group_for: str | None = None) -> tuple[list[dict], dict]:
    """같은 징계건명의 사실을 한 항으로 묶는다(사건 정보 allegation_grouped = yes, '취소해 주세요'로 되돌림).
    사실 문장은 바꾸지 않고 문서의 항 배치만 바꾼다(services/allegation.group_rows)."""
    from ..services import allegation as AL_  # noqa: PLC0415
    sh = AL_.shared_charges(case)
    if not sh:
        return [], case
    lines = "\n".join(f"‘{cat}’: " + ", ".join(f"{n}항" for n in nums) + " → 한 항(" + ", ".join(
        "가나다라마바사아자차카타파하"[i] for i in range(len(nums))) + ")" for cat, nums in sh.items())
    note = _msg(db, case, step, "assistant", "applied", {"text": C.GROUPED.format(lines=lines), "changes": [],
                                                          **({"group_for": group_for, "group_result": "grouped"} if group_for else {})}, rid)
    A.apply_values(db, case, [_it("/case/allegation_grouped", "yes")], note["id"], source="auto")
    return [note], _fresh(db, case["id"])


def group_now(db, case, step: int, notice_id: str, rid) -> list[dict]:
    """'정리하고 있어요' 알림(notice_id) 뒤의 별도 요청: 같은 징계건명의 사실을 묶고 단계 정리 메시지를 붙인다.
    같은 알림에 두 번 부르면 앞 결과를 그대로 쓴다."""
    from ..domain.util import loads  # noqa: PLC0415
    rows = db.q("SELECT * FROM chat_messages WHERE case_id = ? AND step = ? ORDER BY rowid", (case["id"], step))
    note = next((r for r in rows if r["id"] == notice_id), None)
    if note is None or (loads(note["payload_json"]) or {}).get("group") != "pending":
        raise ApiError(422, "NOT_GROUP_NOTICE", "정리를 기다리는 알림이 아니에요.")
    if any((loads(r["payload_json"]) or {}).get("group_for") == notice_id for r in rows):
        return []
    more, case = _group_acts(db, case, step, rid, group_for=notice_id)
    if not more:  # 그사이 건명이 바뀌어 묶을 것이 없어졌으면 그 사실만 알린다
        more = [_msg(db, case, step, "assistant", "notice", {"text": C.GROUP_NONE, "group_for": notice_id, "group_result": "none"}, rid)]
    return more + [_step_done(db, case, step, rid)]


def recommend_now(db, case, step: int, notice_id: str, rid, recommender) -> list[dict]:
    """'추천하고 있어요' 알림(notice_id) 뒤의 별도 요청: 추천 후보를 만들어 질문 메시지를 보낸다(2026-12-14).
    같은 알림에 두 번 부르면 앞 결과를 그대로 쓴다. AI가 없거나 실패하면 규칙 후보로 질문한다."""
    from ..domain.util import loads  # noqa: PLC0415
    rows = db.q("SELECT * FROM chat_messages WHERE case_id = ? AND step = ? ORDER BY rowid", (case["id"], step))
    note = next((r for r in rows if r["id"] == notice_id), None)
    p = (loads(note["payload_json"]) or {}) if note else {}
    if p.get("recommend") != "pending":
        raise ApiError(422, "NOT_RECOMMEND_NOTICE", "추천을 기다리는 알림이 아니에요.")
    if any((loads(r["payload_json"]) or {}).get("recommend_for") == notice_id for r in rows):
        return []
    tok, tok2 = _RECOMMENDER.set(recommender), _RECOMMEND_LATER.set(False)  # 여기서는 기다리지 않고 바로 추천한다
    try:
        q = plan.Question(p["slot"], p.get("q_text") or "", p.get("q_why"), p.get("act_id"))
        msg = _question_msg(db, case, step, q, rid, p.get("lead") or "", extra={"recommend_for": notice_id})
    finally:
        _RECOMMENDER.reset(tok)
        _RECOMMEND_LATER.reset(tok2)
    plan_ahead(db, case, recommender)  # 사용자가 이 질문에 답하는 동안 다음 추천을 미리 돌린다
    return [msg]


def polish_now(db, case, step: int, notice_id: str, rid, polisher) -> list[dict]:
    """'정리하고 있어요' 알림(notice_id) 뒤의 별도 요청: AI가 문장을 정리하고(검사 통과한 글만) 단계 정리 메시지를 붙인다.
    같은 알림에 두 번 부르면 앞의 결과를 그대로 돌려준다. AI가 없거나 고칠 곳이 없어도 단계 정리는 마친다."""
    from ..domain.util import loads  # noqa: PLC0415
    rows = db.q("SELECT * FROM chat_messages WHERE case_id = ? AND step = ? ORDER BY rowid", (case["id"], step))
    note = next((r for r in rows if r["id"] == notice_id), None)
    if note is None or (loads(note["payload_json"]) or {}).get("polish") != "pending":
        raise ApiError(422, "NOT_POLISH_NOTICE", "문장 정리를 기다리는 알림이 아니에요.")
    if any((loads(r["payload_json"]) or {}).get("polish_for") == notice_id for r in rows):
        return []  # 이미 정리함(화면은 메시지 목록을 다시 읽는다)
    tok = _POLISHER.set(polisher)
    reasons: list[str] = []
    try:
        more, case = _polish_acts(db, case, step, rid, polish_for=notice_id, reasons=reasons)
    finally:
        _POLISHER.reset(tok)
    if not more:
        # AI가 모든 문장을 '그대로'라고 답했으면 고칠 곳이 없는 것(화면이 캐릭터로 알림, 2026-12-14 사용자 요청).
        # 검사에 걸리거나 AI가 답하지 못해 처음 문장을 둔 경우와는 다르게 말한다.
        perfect = bool(reasons) and all(r == "그대로" for r in reasons)
        more = [_msg(db, case, step, "assistant", "notice", {"text": C.POLISH_PERFECT if perfect else C.POLISH_NONE, "polish_for": notice_id,
                                                              "polish_result": "perfect" if perfect else "kept"}, rid)]
    return more + [_step_done(db, case, step, rid)]


def _polish_acts(db, case, step, rid, polish_for: str | None = None, reasons: list | None = None,
                 stale_only: bool = False) -> tuple[list[dict], dict]:
    """1단계 마무리: 규칙이 만든 행위 문장을 AI가 다듬고 코드가 원문과 대조해(polish.check) 통과한 글만 넣는다(2026-12-09 사용자 요청).
    걸리면 규칙 문장 그대로. 다듬은 글은 알림으로 보이고 '취소해 주세요'로 되돌린다. 사용자가 직접 고친 문장은 건드리지 않는다."""
    ask = _POLISHER.get()
    if ask is None:
        return [], case
    from ..services import allegation as AL  # noqa: PLC0415
    from . import polish as PL  # noqa: PLC0415
    items, lines = [], []
    for n, a in enumerate(case["acts"], 1):
        rule = AL.rule_sentence(case, a)
        if not rule or plan.val(a["fields"], "polished_from") == rule:
            continue
        if stale_only and not plan.val(a["fields"], "polished_from"):
            continue  # 4단계: 1단계에서 다듬었는데 사실이 바뀐 일만 다시 다듬는다(다듬지 못했던 일은 같은 입력이라 다시 부르지 않음)
        new, why = PL.polish(rule, ask, AL.STYLE_TEXT)
        if reasons is not None:
            reasons.append(why or "다듬음")
        if why is None:
            items += [_it(f"/acts/{a['id']}/polished", new), _it(f"/acts/{a['id']}/polished_from", rule)]
            gone = PL.dropped(rule, new)
            lines.append(f"{n}항: {new}" + (C.POLISH_DROPPED.format(words=" / ".join(gone)) if gone else ""))
    if not items:
        return [], case
    note = _msg(db, case, step, "assistant", "applied", {"text": C.POLISHED.format(lines="\n".join(lines)), "changes": [],
                                                          **({"polish_for": polish_for, "ai_marked": True, "polish_result": "changed"} if polish_for else {})}, rid)
    A.apply_values(db, case, items, note["id"], source="polish")
    return [note], _fresh(db, case["id"])


def _finish(db, case, step, rid, polish: bool = False) -> list[dict]:
    """단계 마무리. 10단계는 종결(보관)을 버튼으로 하도록 안내한다(대본 5~10 §7 마무리, 종결은 말로 실행하지 않음).
    1단계는 마무리 안내 전에 행위를 일자 순으로 다시 번호 매긴다(sort_acts_by_date)."""
    out = []
    if step == 1:
        moved = sort_acts_by_date(db, case)
        if moved:
            case = _fresh(db, case["id"])
            order = ", ".join(f"{n}항 {_dot_date(_act_day(a))}" for n, a in enumerate(moved, 1))
            out.append(_msg(db, case, step, "assistant", "notice", {"text": C.ACTS_SORTED.format(order=order)}, rid))
        if polish and _POLISH_LATER.get() and _POLISHER.get() is not None and _polish_targets(case):
            # 화면이 '정리하고 있어요'를 먼저 보이고 /polish 요청으로 정리 → 결과(우측 노란 표시) → 단계 정리(2026-12-11 사용자 요청)
            out.append(_msg(db, case, step, "assistant", "notice", {"text": C.POLISHING, "polish": "pending", "count": len(_polish_targets(case))}, rid))
            return out
        if polish:
            more, case = _polish_acts(db, case, step, rid)
            out += more
    if step == 4 and polish and _POLISHER.get() is not None:
        # 4단계 '달라진 점'으로 사실이 바뀌면 1단계에서 다듬은 문장은 쓰지 않고 규칙 문장으로 돌아간다(allegation.compose_act).
        # 바뀐 일만 AI가 다시 다듬고 같은 검사(polish.check)를 거친다 — 다음 단계로 갈 때 확정되는 혐의사실이 1단계보다
        # 거칠어지지 않게(2026-12-15 외부 감사 P1). 걸리면 규칙 문장 그대로.
        more, case = _polish_acts(db, case, step, rid, stale_only=True)
        out += more
    if step == 2 and polish and _group_needed(case):
        # 같은 징계건명의 사실 묶기(2026-12-14 사용자 요청): 1단계 문장 정리와 같은 두 단계 — 화면이 '정리하고 있어요' 팝업을 보이고
        # /group 요청으로 묶은 뒤 결과 알림 → 단계 정리. API가 두 단계를 켜지 않으면(시험·예전 경로) 한 번에 처리한다.
        if _POLISH_LATER.get():
            sh = A_.shared_charges(case)
            out.append(_msg(db, case, step, "assistant", "notice", {"text": C.GROUPING, "group": "pending",
                                                                     "count": sum(len(v) for v in sh.values())}, rid))
            return out
        more, case = _group_acts(db, case, step, rid)
        out += more
    out.append(_step_done(db, case, step, rid))
    if step == 10 and case.get("lifecycle", "active") == "active":
        out.append(_msg(db, case, step, "assistant", "notice", {"text": C.CLOSE_BY_BUTTON}, rid))
    return out


def _tally_proposal(db, case, step, st, rid) -> list[dict]:
    """표결(의견별 표 수)에서 제14조제3항 방식으로 합의된 의견을 계산해 제안한다(사용자 결정 2026-12-02).
    법무 검토 전 규칙이므로 값을 쓰지 않고 '맞나요?'로 확인받는다(확인하거나 사용자가 말한 값만 의결 결과에 들어감).
    계산할 수 없으면(표 수 빠짐·과반수에 이르지 못함) 제안 없이 의결 결과를 묻는다."""
    from ..retrieval import knowledge  # noqa: PLC0415
    from ..services import committee  # noqa: PLC0415
    st.pop("proposal", None)
    try:
        calc = committee.calculate(db, case["id"])
    except ApiError:
        return []
    r = calc.get("result")
    if not r:
        return [_msg(db, case, step, "assistant", "notice", {"text": C.TALLY_NONE, "warnings": calc.get("warnings", [])}, rid)]
    order = " → ".join(f"{_show_disp(x['disposition'], x['period'])} {x['count']}표(누적 {x['cumulative']}표)" for x in calc["table"])
    warnings = list(calc.get("warnings", []))
    ab = st.pop("abstain", 0)
    if ab:  # 기권은 어느 의견에도 더하지 않고 출석위원 수(과반수 기준)에만 들어간다(2026-12-06 사용자 점검)
        order += f", 기권 {ab}표"
        if sum(x["count"] for x in calc["table"]) + ab == calc["base"]:
            warnings = [w for w in warnings if not w.startswith("표 수 합계(")]
    base = C.TALLY_BASE_PRESENT.format(n=calc["base"]) if not any("출석위원을 입력하지 않아" in w for w in calc["warnings"]) \
        else C.TALLY_BASE_VOTES.format(n=calc["base"])
    st["proposal"] = {"disposition": r["disposition"], "period": r.get("period")}
    return [_msg(db, case, step, "assistant", "notice", {
        "text": C.TALLY_PROPOSE.format(order=order, base=base, majority=calc["majority"], result=_show_disp(r["disposition"], r.get("period"))),
        "warnings": warnings, "sources": knowledge.get_articles(db, committee.SOURCE_IDS)}, rid)]


def _tally_diff(db, case, step, rid) -> list[dict]:
    from ..services import committee  # noqa: PLC0415
    dec, per = plan.val(case["case_fields"], "decision_disposition"), plan.val(case["case_fields"], "decision_period")
    if not dec:
        return []
    try:
        r = committee.calculate(db, case["id"]).get("result")
    except ApiError:
        return []
    if not r or (r["disposition"], r.get("period") or None) == (dec, per or None):
        return []
    show = lambda d, p: d + (f" {p}" if p else "")  # noqa: E731
    return [_msg(db, case, step, "assistant", "notice",
                 {"level": "warning", "text": C.TALLY_DIFF.format(said=show(dec, per), calc=show(r["disposition"], r.get("period")))}, rid)]


# ---------- 공개 함수 ----------
def start_step(db: Database, case: dict, step: int, rid, recommender=None, recommend_later: bool = False) -> list[dict]:
    _RECOMMENDER.set(recommender)
    _RECOMMEND_LATER.set(recommend_later)
    _DB.set(db)
    from ..services import procedure  # noqa: PLC0415
    st = _state(db, case["id"], step)
    if st.get("started"):
        # 이미 시작한 5단계라도 예전 규칙으로 자동으로 만든 위원회 이름('참모차 징계위원회')은 부대 정보 기준으로 고친다(2026-12-06)
        cf0 = case["case_fields"]
        fixable = step == 5 and plan.rec(cf0, "committee_name") and plan.rec(cf0, "authority_title")
        last = db.q1("SELECT id FROM chat_messages WHERE case_id = ? AND step = ? ORDER BY rowid DESC LIMIT 1", (case["id"], step)) if fixable else None
        fix = _prefill_from_settings(db, case, step, last["id"], rid) if last else None
        return [fix] if fix else []
    st["started"] = True
    b = procedure.briefing(case, step)
    out = [_msg(db, case, step, "assistant", "intro", {
        "text": C.INTRO_WARNING[step] if step in C.INTRO_WARNING and route.warning_path(case) else C.INTRO[step], "tasks_head": C.TASKS_HEAD, "tasks": [t["text"] for t in b["tasks"]], "note": C.DOC_NOTE}, rid)]
    pre = _prefill_from_settings(db, case, step, out[0]["id"], rid)
    if pre:
        out.append(pre)
        case = _fresh(db, case["id"])
    auto, case = _auto_surcharge(db, case, step, rid, out[0]["id"])
    out += auto
    q = plan.next_question(case, step, st)
    if q:
        if q.act_id:
            st["asked_acts"] = sorted(set(st.get("asked_acts", [])) | {q.act_id})
        out += _advice_msgs(db, case, step, q.slot, st, rid)  # 유의사항은 관련 질문과 함께(예: 일시 질문에 징계시효)
        out.append(_question_msg(db, case, step, q, rid))
    else:  # 이미 다 답한 단계를 열면 바로 마무리(10단계 종결 버튼 등이 보이게)
        st["done"] = True
        out += _finish(db, case, step, rid)
    _save(db, case["id"], step, st)
    return out


def _auto_surcharge(db, case: dict, step: int, rid, mid: str | None) -> tuple[list[dict], dict]:
    """징계부가금 대상 여부: 묻지 않고 혐의사실·징계건명의 금품·공금 낱말로 정해 반영을 알린다(2026-12-05 사용자 결정).
    2단계는 모든 행위의 징계건명이 정해진 뒤, 5단계는 아직 정하지 않았으면 바로."""
    if not mid or step not in (2, 5) or not case["acts"] or plan.rec(case["case_fields"], "surcharge_applicable"):
        return [], case
    if step == 2 and not all(plan.rec(a["fields"], "charge_category") for a in case["acts"]):
        return [], case
    value, word = plan.surcharge_guess(case)
    res = A.apply_values(db, case, [_it("/case/surcharge_applicable", value)], mid, source="auto")
    case = _fresh(db, case["id"])
    text = C.SURCHARGE_YES.format(word=word) if value == "yes" else C.SURCHARGE_NO
    return [_msg(db, case, step, "assistant", "applied", {"text": text, "changes": res.changes}, rid)], case


def _prefill_from_settings(db, case: dict, step: int, mid: str, rid) -> dict | None:
    """5단계: 설정(부대 정보)에 징계권자 직위가 있으면 묻지 않고 바로 적는다(사용자 결정 2026-12-02).
    위원회 이름은 직위에서 만든다(3대대장 → 3대대 징계위원회). 저장된 정보가 없으면 None(대화에서 묻는다)."""
    if step != 5:
        return None
    cf = case["case_fields"]
    if plan.rec(cf, "committee_name") and plan.rec(cf, "authority_title"):
        cur, auth = plan.val(cf, "committee_name"), plan.val(cf, "authority_title")
        from ..documents.service import settings_values  # noqa: PLC0415
        unit = (settings_values(db).get("unit.name") or "").strip() or None
        com = late.committee_of(auth, unit)
        # 예전 규칙으로 자동으로 만든 이름('참모총 징계위원회'·'참모차 징계위원회')은 부대 정보 기준 이름으로 바꾼다(2026-12-06 사용자 요청)
        if com and cur != com and late.auto_committee(cur, auth, unit):
            res = A.apply_values(db, case, [_it("/case/committee_name", com)], mid, source="settings")
            if res.changes:
                return _msg(db, _fresh(db, case["id"]), step, "assistant", "applied",
                            {"text": f"징계위원회 이름을 부대 정보에 맞춰 '{com}'(으)로 고쳤어요.", "changes": res.changes}, rid)
        return None
    from ..documents.service import settings_values  # noqa: PLC0415
    sv = settings_values(db)
    title = (sv.get("authority.title") or "").strip()
    if not title:
        return None
    items = []
    if not plan.rec(cf, "authority_title"):
        items.append(_it("/case/authority_title", title))
    com = late.committee_of(plan.val(cf, "authority_title") or title, (sv.get("unit.name") or "").strip() or None)
    if not plan.rec(cf, "committee_name") and com:
        items.append(_it("/case/committee_name", com))
    if not items:
        return None
    res = A.apply_values(db, case, items, mid, source="settings")
    st = {}
    return _msg(db, _fresh(db, case["id"]), step, "assistant", "applied",
                {"text": C.FROM_SETTINGS + " " + _ack(res.changes, [], st), "changes": res.changes}, rid)


def _current(case: dict, step: int, st: dict) -> plan.Question | None:
    pend = st.get("pending") or {}
    if pend.get("need") in ("year", "time"):
        return plan.Question("when", C.ASK[pend["need"]], None, pend.get("act_id"))
    if pend.get("need") in ("dt_year", "dt_time"):  # 5~10단계 날짜·시간 되묻기
        return plan.Question(pend["slot"], C.ASK["time" if pend["need"] == "dt_time" else pend.get("ask") or "year"])
    if pend.get("need") == "recusal_check":  # 6단계: 훈령 제30조 원문을 보여 주고 해당 호를 되묻는 중
        return plan.Question("recusal", C.ASK["recusal_check"])
    if pend.get("need") == "which_act":
        return plan.Question("which_act", C.ASK["which_act"])
    if pend.get("need") == "sentence_gap":  # 직접 고친 문장에서 옛 값을 찾지 못해 묻는 중(2027-01-01)
        return plan.Question("sentence_gap", _gap_text(case, pend["gaps"][0], C.SENTENCE_GAP), None, pend["gaps"][0]["act_id"])
    if pend.get("need") == "confirm_place":  # 근거 없이 고른 다른 칸을 넣기 전에 되묻는 중(2026-12-06 P2)
        return plan.Question("confirm_place", P.confirm_text(pend.get("placed") or []))
    if st.get("correcting"):
        return plan.Question("correction", C.ASK["correction"])
    return plan.next_question(case, step, st)


def handle(*args, **kw) -> list[dict]:
    """대화 한 턴. 결정 기록(dialogue/trace)이 켜져 있으면 이 턴의 갈림길·AI 호출을 모은다(기본 꺼짐, 도구·시험 전용)."""
    if not TR.on():
        return _handle(*args, **kw)
    with TR.collect() as t:
        try:
            return _handle(*args, **kw)
        finally:
            TR.emit(t)


def _handle(db: Database, case: dict, step: int, text: str, extractor: Extractor, rid, can_summarize: bool = False,
            router: "I.Router | None" = None, placer: "P.Placer | None" = None,
            reader: "R.Reader | None" = None, read_all: bool = False, read_wide: bool = False,
            structurer: "SU.Asker | None" = None, polisher=None, recommender=None, polish_later: bool = False,
            kinder=None, changer=None, locator=None, fixer=None) -> list[dict]:
    """reader(말 해석기, P3)가 있으면 의도 판별(router)·자리 고르기(placer) 대신 한 번의 해석을 함께 쓴다.
    read_all: 규칙이 확신하는 말도 모두 AI에게 먼저 보인다('AI 먼저' 방식, 비교 측정용)."""
    tn = _Turn(
        db=db, case=case, step=step, text=text, extractor=extractor, rid=rid, can_summarize=can_summarize,
        router=router, placer=placer, reader=reader, read_all=read_all, read_wide=read_wide, structurer=structurer,
        polisher=polisher, recommender=recommender, polish_later=polish_later, kinder=kinder, changer=changer, locator=locator, fixer=fixer)
    for stage in _TURN_STAGES:  # 단계마다: 이 턴을 끝냈으면 보낼 메시지, 아니면 None
        sent = stage(tn)
        if sent is not None:
            return sent
    raise AssertionError("턴 처리 단계가 끝맺지 않았어요")


class _Turn:
    """대화 한 턴의 상태: 단계 함수(_turn_*)가 차례로 읽고 고친다. 단계 사이에 건네는 값만 담는다(2026-12-15 구조 정리)."""

    def __init__(self, **kw):
        self.__dict__.update(kw)


def _turn_read(tn, _t: str = ""):
    if "rd" not in tn.read:
        ts = R.targets_for(tn.case, tn.step, tn.st, tn.cur, tn.said)
        from ..services.conversation import list_messages  # noqa: PLC0415
        turns = R.turns_of([m for m in list_messages(tn.db, tn.case["id"], tn.step, 6) if m["id"] != tn.u["id"]])
        tn.read["raw"] = tn.reader(tn.said, ts, turns)
        tn.read["rd"] = _vet(tn.read["raw"], ts)
    return tn.read["rd"]


def _turn_by_topic(tn) -> bool:
    """주제어로 다른 질문을 가리킨 문장을 그 질문의 규칙으로 읽는다. 남김없이 읽힌 문장만 옮기고 나머지는 지금 질문의 답으로 둔다."""
    if tn.structural or tn.fix_extra or _label(tn.ftext) or _FIX.match(_bare(tn.ftext)):
        return False
    import copy as _copy  # noqa: PLC0415
    got: list[dict] = []
    placed0: list[tuple[str, str]] = []
    keep: list[str] = []
    flags = set(tn.st.get("flags", []))
    dropped = False
    rest = tn.ftext
    acts = _act_parts(tn.case, tn.step, tn.st, tn.cur, tn.ftext)
    if acts:  # 다른 일을 가리킨 마디는 그 일의 같은 질문으로(남김없이 읽혀야), 읽지 못하면 넣지 않는다(지금 일에 넣지 않음)
        mine_segs: list[str] = []
        for seg, part, other in acts:
            if not other:
                mine_segs.append(seg)
                continue
            later = all(SH.defers(x) or SH.undecided(x) for x in SH.sentences(_bare(seg)) or [""])
            if part is not None and not later:  # '두 번째 일은 그 질문 나올 때 답할게요'는 그 일의 답이 아니다
                st_try = _copy.deepcopy(tn.st)
                its, pl, held0, loose0 = _extra_items(tn.db, tn.case, tn.step, st_try, tn.cur, [part], tn.said, tn.extractor, cued=True)
                have = {i["path"] for i in got}
                if its and held0 is None and not loose0 and not any(i["path"] in have for i in its):
                    got += its
                    placed0 += pl
                    flags |= set(st_try.get("flags", []))
                    continue
            dropped = True
        rest = " ".join(mine_segs)
    conds = {(q.slot, q.act_id): getattr(q, "cond", None) for q in R.upcoming(tn.case, tn.step, tn.st, tn.cur, _TOPIC_AHEAD)}
    parts = _topic_parts(tn.case, tn.step, tn.st, tn.cur, rest) or [(rest, None)]
    mine_text = " ".join(x for x, p in parts if p is None)
    for sent, part in parts:
        cond = conds.get((part.target.key, part.target.act_id)) if part is not None and part.target else None
        if cond is not None and not _cond_holds(tn.case, tn.st, tn.cur, mine_text, cond):
            part = None  # 갈림길 뒤 질문(불요구 사유 등)인데 그 쪽으로 정해지지 않았다: 넣지 않고 지금 질문의 답으로 둔다
        if part is not None and any(SH.undecided(x) or SH.defers(x) for x in SH.clauses(_bare(sent)) or [""]):
            # 다른 질문의 주제어 뒤가 '아직 모른다·나중에'('집행 여건은 아직 확인 못 했어요'): 그 질문의 값('지장 없음')으로
            # 넣지 않고 지금 질문의 답으로도 읽지 않는다(그 질문은 차례가 오면 묻는다, 2026-12-07 감사)
            dropped = True
            continue
        if part is not None:
            st_try = _copy.deepcopy(tn.st)  # 읽지 못한 문장이 단계 상태를 바꾸지 않게 사본으로 읽는다
            its, pl, held0, loose0 = _extra_items(tn.db, tn.case, tn.step, st_try, tn.cur, [part], tn.said, tn.extractor, cued=True)
            have = {i["path"] for i in got}
            if its and held0 is None and not loose0 and not any(i["path"] in have for i in its):
                got += its
                placed0 += pl
                flags |= set(st_try.get("flags", []))
                continue
        keep.append(sent)  # 가리킨 질문이 없거나 그 질문의 규칙이 읽지 못한 문장: 예전처럼 지금 질문의 규칙에 맡긴다
    if not got and not dropped:
        return False
    if flags != set(tn.st.get("flags", [])):
        tn.st["flags"] = sorted(flags)
    tn.extra, tn.ftext = (got, placed0, None, 0), " ".join(k for k in keep if k)
    return True


def _turn_begin(tn: _Turn):
    """말 검사·이번 턴의 AI 도구 연결·사용자 메시지 저장. 끝까지 처리했으면 보낼 메시지 목록을 돌려주고, 아니면 None(다음 단계로)."""
    if not isinstance(tn.text, str) or not tn.text.strip():
        raise ApiError(422, "EMPTY_MESSAGE", "내용을 입력해 주세요.")
    if len(tn.text) > MAX_TEXT:
        raise ApiError(422, "MESSAGE_TOO_LONG", f"한 번에 {MAX_TEXT:,}자까지 입력할 수 있어요. 나누어 입력해 주세요.")
    _POLISHER.set(tn.polisher)
    _KINDER.set(tn.kinder)
    _LOCATOR.set(tn.locator)
    _CHANGER.set(tn.changer)
    _POLISH_LATER.set(tn.polish_later)
    _RECOMMENDER.set(tn.recommender)
    _RECOMMEND_LATER.set(tn.polish_later)  # 화면이 두 단계 요청을 지원하면(polish_later와 같은 경로) 추천 기다림도 두 단계
    _DB.set(tn.db)
    TR.turn_began()
    tn.rev0 = tn.case["revision"]
    if tn.structurer is not None:  # 한 턴에 같은 말을 여러 번 읽어도(미리 보기 등) AI는 한 번만 부른다
        seen: dict[str, dict | None] = {}

        def _once(t: str, _ask=tn.structurer, _seen=seen):
            if t not in _seen:
                _seen[t] = _ask(t)
            return _seen[t]
        _STRUCTURER.set(_once)
    else:
        _STRUCTURER.set(None)
    tn.st = _state(tn.db, tn.case["id"], tn.step)
    tn.u = _msg(tn.db, tn.case, tn.step, "user", "user_text", {"text": tn.text}, tn.rid)
    tn.text = normalize_input(tn.text)  # 화면에는 원문, 해석에는 정규화한 글자
    tn.out = [tn.u]


def _turn_amend(tn: _Turn):
    """이미 답한 항목을 항목 이름으로 다시 말한 마디를 먼저 떼어 고친다(dialogue/amend, 모든 단계 공통). 남은 말이 없으면 이 턴을 끝낸다."""
    cur = _current(tn.case, tn.step, tn.st)
    if cur is not None and cur.slot in ("acts", "more_acts"):
        tn.text = AM.prose(tn.text) or tn.text  # 개조식('일시: … 장소: …')으로 적은 비위사실은 한 문장으로 이어 읽는다
    told_which = AM.answer(tn.case, tn.step, tn.st, tn.text, tn.extractor)  # 어느 것을 고칠지 되물은 것의 답
    am = told_which or AM.take(tn.case, tn.step, tn.st, cur, tn.text, tn.extractor, tn.fixer)
    if not am:
        tn.text = am.rest or tn.text
        return None
    if am.items:
        fresh_snap = bool(tn.case.get("allegation_snapshot") and tn.case["allegation_snapshot"]["is_current"])
        if tn.step == 4 and plan.rec(tn.case["case_fields"], "allegation_change") and any(i["path"].startswith("/acts/") for i in am.items):
            am.items.append(_it("/case/allegation_change", "changed"))  # 4단계에서 혐의사실을 고쳐 말함: 달라진 점이 있는 것이다
        res = A.apply_values(tn.db, tn.case, am.items, tn.u["id"], source="confirm" if told_which else A.said())
        tn.case = _fresh(tn.db, tn.case["id"])
        fixed = [c for c in res.changes if c["old"] not in (None, "") and c["old"] != c["new"] and not c["path"].endswith(_HIDE + ("/date_text",))]
        payload = {"text": _ack(res.changes, fixed, tn.st), "changes": _shown_changes(res.changes, tn.step), "undo_message_id": tn.u["id"]}
        pv = _preview(tn.case, res.changes) if tn.step <= 4 else None
        if pv:
            payload.update(preview=pv, preview_head=C.PREVIEW)
        tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "applied", payload, tn.rid))
        tn.out += _sentence_gap(tn.db, tn.case, tn.step, tn.st, res, tn.rid, ask=not (am.rest.strip() or am.ask))
        npn = late.notice_period_note(tn.case, {c["path"] for c in res.changes})
        if npn:
            from ..retrieval import knowledge  # noqa: PLC0415
            tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {**npn, "sources": knowledge.get_articles(tn.db, late.NOTICE_SOURCES)}, tn.rid))
        if fresh_snap and not tn.case["allegation_snapshot"]["is_current"]:
            tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {"level": "warning", "text": C.SNAPSHOT_STALE}, tn.rid))
    if am.placed:
        tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {"text": P.note(P.Placement(placed=am.placed))}, tn.rid))
    told = [C.AMEND_SAME.format(label=x) for x in am.same] + am.notes
    if told:
        tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {"text": _topic_josa(" ".join(told))}, tn.rid))
    if am.ask and not (am.rest.strip() and "cands" not in am.ask):  # 새 값을 묻는 말 뒤에 다른 질문이 이어지면 그 답을 새 값으로 받지 않는다(번호 고르기만 이어 받음)
        # 남은 말이 있으면 그 답까지 받고 나서 묻는 것이 아니라, 고칠 것부터 묻는다(남은 말은 다시 말하지 않게 먼저 처리)
        tn.st["amend"] = {k: v for k, v in am.ask.items() if k != "text"}  # 비었으면 다음 말은 항목 이름으로 다시 읽는다
    if am.rest.strip():
        tn.text = am.rest
        if am.ask:
            tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {"text": _topic_josa(am.ask["text"]) + ("" if "cands" in am.ask or "target" not in am.ask else C.AMEND_BY_NAME)}, tn.rid))
        return None
    if am.ask:
        tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "question", {"slot": "amend", "text": _topic_josa(am.ask["text"])}, tn.rid))
    else:
        nq = _current(tn.case, tn.step, tn.st)
        if nq:
            tn.out.append(_question_msg(tn.db, tn.case, tn.step, nq, tn.rid, lead=C.BACK_TO))
    _save(tn.db, tn.case["id"], tn.step, tn.st)
    return tn.out


def _gap_text(case: dict, gap: dict, text: str) -> str:
    """직접 고친 문장에서 찾지 못한 값 안내·물음."""
    a = _act(case, gap["act_id"]) or case["acts"][0]
    values, rule = DE.shown(gap["left"]), DE.rule(case, a, a["fields"])
    return text.format(nth=f"{a['position']}항", values=values, eul=A_.josa(values.rstrip("’"), "을/를")[-1],
                       sentence=plan.val(a["fields"], "act_sentence") or "", rule=rule)


def charge_note(db, case: dict, step: int, rid) -> list[dict]:
    """징계건명이 지금 계급의 표에 없으면 알린다(바꾸지 않는다)."""
    got = CONS.charge_mismatches(case)
    return [_msg(db, case, step, "assistant", "notice", {"level": "warning", "text": C.CHARGE_TABLE.format(items=" ".join(m["text"] for m in got))}, rid)] if got else []


def _sentence_gap(tn_db, case, step, st, res, rid, ask: bool) -> list[dict]:
    """반영한 뒤 함께 확인할 것. 직접 고친 문장에서 고칠 자리를 정하지 못했으면 다음 질문으로 묻고(다른 되묻기가 있으면 알림만),
    계급이 바뀌어 징계건명이 그 계급의 표(별표 7·8)에 없으면 알린다."""
    charge = charge_note(tn_db, case, step, rid) if any(c["path"] == "/subject/rank" for c in res.changes) else []
    if res.gaps and ask and not st.get("pending"):
        st["pending"] = {"need": "sentence_gap", "gaps": res.gaps}
        return charge
    return charge + [_msg(tn_db, case, step, "assistant", "notice", {"level": "warning", "text": _gap_text(case, g, C.SENTENCE_GAP_NOTE)}, rid) for g in res.gaps]


def _turn_gap(tn: _Turn):
    """'직접 고친 문장을 어떻게 할까요'의 답: 그대로 / 프로그램 문장 / 새 문장. 다른 말이면 문장은 두고 보통 말로 읽는다."""
    if (tn.st.get("pending") or {}).get("need") != "sentence_gap":
        return None
    gaps = tn.st.pop("pending")["gaps"]
    b, act_id = _bare(tn.text).strip(" .,!~"), gaps[0]["act_id"]
    path, src = _ap(act_id, "act_sentence"), _ap(act_id, "sentence_from")
    if re.fullmatch(r"1(?:번|번이요|번으로\s*\S+)?|(?:지금\s*(?:문장|글)\s*)?그대로(?:\s*\S+){0,2}", b):
        a = _act(tn.case, act_id)
        A.apply_values(tn.db, tn.case, [_it(src, DE.rule(tn.case, a, a["fields"]))], tn.u["id"], source="confirm")  # 확인한 것으로 적는다(작성 완료 때 다시 묻지 않게)
        tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {"text": C.SENTENCE_KEPT}, tn.rid))
    elif re.fullmatch(r"2(?:번|번이요|번으로\s*\S+)?|(?:사건\s*정보로\s*)?다시\s*만든\s*(?:문장|글)\S*(?:\s*\S+){0,2}", b):
        res = A.clear_values(tn.db, tn.case, [path, src], tn.u["id"], source="confirm")
        tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "applied", {"text": C.SENTENCE_RULE, "changes": res.changes[:1], "undo_message_id": tn.u["id"]}, tn.rid))
    elif re.match(r"(?:그럼에도\s*불구하고\s*)?징계혐의자는\s", tn.text.strip()):
        a = _act(tn.case, act_id)
        res = A.apply_values(tn.db, tn.case, [_it(path, tn.text.strip()), _it(src, DE.rule(tn.case, a, a["fields"]))], tn.u["id"], source="confirm")
        tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "applied", {"text": _ack(res.changes, [], tn.st), "changes": _shown_changes(res.changes, tn.step),
                                                                             "undo_message_id": tn.u["id"]}, tn.rid))
    else:
        return None
    tn.case = _fresh(tn.db, tn.case["id"])
    if gaps[1:]:
        tn.st["pending"] = {"need": "sentence_gap", "gaps": gaps[1:]}
    nq = _current(tn.case, tn.step, tn.st)
    if nq:
        tn.out.append(_question_msg(tn.db, tn.case, tn.step, nq, tn.rid, lead=C.BACK_TO))
    _save(tn.db, tn.case["id"], tn.step, tn.st)
    return tn.out


def _turn_other(tn: _Turn):
    """모른다고 한 것이 지금 물은 것이 아닌 말('위원 최소 인원이 몇 명인지 모르겠네'): '모름'으로 적고 넘어가지 않는다(2027-01-01).
    AI가 질문으로 읽으면 답을 찾아 보이고, 아니면(또는 AI가 없으면) 질문인지 답인지 묻는다."""
    if (not tn.ftext or tn.qtext or tn.force_answer or tn.confirm is not None or tn.st.get("pending")
            or tn.cur.slot in _FREE_SLOTS or tn.cur.slot in ("done", "change", "changes", "confirm_snapshot")):
        return None
    asked = _shown_question(tn.db, tn.case["id"], tn.cur) + " " + " ".join(_slot_labels(tn.cur, tn.case, tn.st)) + C.SLOT_NAME.get(tn.cur.slot, "")
    if not I.unknown_of_other(_bare(tn.ftext), asked):
        return None
    r = tn.router(tn.ftext, tn.cur.text, tn.step, ROUTE_FIELDS) if tn.router else None
    d = I.decide(r, I.known_values(tn.case), tn.ftext, ROUTE_FIELDS, asked, _route_fits)
    if d.kind == "question":
        tn.qtext, tn.ftext, tn.asked_q = tn.ftext, "", d.query
        return None
    tn.st["pending"] = {"need": "q_or_a", "text": tn.ftext}
    tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "question", {"slot": "q_or_a", "text": C.Q_OR_A.format(text=tn.ftext)}, tn.rid))
    _save(tn.db, tn.case["id"], tn.step, tn.st)
    return tn.out


def _unpass_unread(tn: _Turn) -> None:
    """5~10단계 읽기가 아무것도 얻지 못했는데 '물었음' 표시만 남겼으면 지운다 — 답도 저장도 없이 다음 질문으로 지나가지 않게(2027-01-01)."""
    b = _bare(tn.ftext or "")
    if (tn.by_rule and tn.cur.slot in late.SLOTS and not (tn.items or tn.cands or tn.follow or tn.st.get("after"))
            and not (_NO.search(b) or _is_unknown(b) or _is_no(b))):
        tn.st["flags"] = sorted(tn.flags_before)


def _topic_josa(text: str) -> str:
    """안내 글의 '은(는)·을(를)'을 앞 낱말에 맞춘다."""
    text = re.sub(r"(\S+?)을\(를\)", lambda m: A_.josa(m.group(1), "을/를"), text)
    text = re.sub(r"(\S)’\(이\)라고", lambda m: m.group(1) + "’" + ("이라고" if A_.josa(m.group(1), "이/가").endswith("이") else "라고"), text)
    text = re.sub(r"(\S)’\(으\)로", lambda m: m.group(1) + "’" + A_.josa(m.group(1), "으로/로")[1:], text)
    return re.sub(r"(\S+?)([’\"]?)은\(는\)", lambda m: m.group(1) + m.group(2) + A_.josa(m.group(1), "은/는")[len(m.group(1)):], text)


def _turn_commands(tn: _Turn):
    """명령: 취소·말로 고치기·정리 보기·종결 요청. 끝까지 처리했으면 보낼 메시지 목록을 돌려주고, 아니면 None(다음 단계로)."""
    if _CANCEL.match(_bare(tn.text)):
        return tn.out + _cancel(tn.db, tn.case, tn.step, tn.rid)
    done = _turn_amend(tn)
    if done is not None:
        return done
    cmd = ED.parse(_bare(tn.text), tn.step)
    if cmd is None or cmd.kind == "swap":
        cmd = ED.parse(tn.text, tn.step) if (cmd is None and _QUOTED.search(tn.text)) else cmd  # 따옴표로 묶은 구절 바꾸기
    if cmd and cmd.kind == "set" and (cmd.key == "act_sentence" or not cmd.value.strip()):
        cmd = ED.parse(tn.text, tn.step) or cmd  # 따옴표 속 문장이 곧 새 값인 경우(따옴표를 지우고 읽으면 값이 빈다)
    if cmd and cmd.kind == "set" and not cmd.value.strip():
        cmd = None
    if cmd and _member_resize(tn.case, tn.step, tn.text):
        cmd = None  # '위원을 3명으로 바꿔 줘'는 칸 고치기가 아니라 위원 수를 다시 말한 것(late.answer가 더하거나 뺀다, 2026-12-07)
    if cmd and tn.step >= 5 and cmd.scope == "act" and not AM.names_act(tn.text, tn.case):
        cmd = None  # 행위를 가리키지 않은 '시각·장소를 …로'는 비위사실을 바꾸지 않는다
    if cmd:
        tn.res = _edit(tn.db, tn.case, tn.step, tn.st, cmd, tn.text, tn.extractor, tn.u, tn.rid)
        if tn.res is not None:
            return tn.out + tn.res
    if len(_bare(tn.text).strip()) <= _FACTS_MAX and _FACTS_REQ.search(_bare(tn.text)):
        tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "facts", {"text": C.FACTS_HEAD, "sections": facts_sections(tn.case)}, tn.rid))
        tn.nq = _current(tn.case, tn.step, tn.st)
        if tn.nq:
            tn.out.append(_question_msg(tn.db, tn.case, tn.step, tn.nq, tn.rid))
        return tn.out
    if tn.step == 10 and len(_bare(tn.text).strip()) <= 30 and _CLOSE_REQ.search(tn.text) and _CLOSE_ASK.search(tn.text):
        tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {"text": C.CLOSE_BY_BUTTON}, tn.rid))  # 말로 종결하지 않음
        tn.nq = _current(tn.case, tn.step, tn.st)
        if tn.nq:
            tn.out.append(_question_msg(tn.db, tn.case, tn.step, tn.nq, tn.rid))
        return tn.out


def _label_elsewhere(ftext: str, cur: plan.Question, case: dict, st: dict):
    """'항목은 값' 꼴(_label). 다만 5~10단계에서 지금 묻는 칸과 이름이 같은 행위 항목이면 아니다 — 위원회 장소를 묻는 질문의
    '장소는 …'은 비위 장소가 아니라 지금 묻는 장소다(2027-01-01, 혐의사실이 바뀌던 결함)."""
    lab = _label(ftext)
    if lab and cur.slot in late.SLOTS and not _LABEL_PATH[lab.group(1)].startswith("/") \
            and any(lab.group(1) in x for x in _slot_labels(cur, case, st)):
        return None
    return lab


def _answers_anyway(case: dict, st: dict, cur: plan.Question, text: str) -> bool:
    """AI가 딴말로 표시했지만 답인 말: 규칙이 값을 읽는 답, 또는 '모름'으로 두고 넘어가는 답('나중에 알려 드릴게요' —
    AI가 없을 때와 같게, 2027-01-01)."""
    return _is_unknown(text) or _rule_reads(case, st, cur, text)


def _heard_part(before: str, st: dict) -> bool:
    """답의 일부를 알아듣고 남은 것을 되묻는 중인가(되묻기에 적어 둔 값이 이번 말로 달라짐: 월·일 → 연도 → 시각, 표결 합계).
    못 알아들은 것이 아니므로 같은 질문의 되풀이로 세지 않는다. 답인지 확인하는 되묻기는 알아들은 것이 아니다."""
    pend = st.get("pending") or {}
    return bool(pend) and pend.get("need") not in ("confirm_answer", "confirm_place", "q_or_a") and repr(pend) != before


def _note_skipped(st: dict, q: plan.Question) -> None:
    """'모름'으로 두고 넘어간 5~10단계 질문을 적어 둔다 — 나중에 '표결은 …'처럼 말하면 그 질문의 답으로 읽는다."""
    if q.slot in late.SLOTS:
        st["skipped"] = [*(s for s in st.get("skipped", []) if s != q.slot), q.slot]


def _back_to_skipped(tn: _Turn) -> None:
    """넘어간 질문을 주제어로 가리킨 말('표결은 근신 10일 3표, 견책 2표예요')이면 지금 질문을 그 질문으로 바꾼다(2027-01-01).
    주제어의 낱말이 그 질문의 칸 이름에 있고 지금 질문에는 없으며, 가리킨 질문이 하나일 때만."""
    m = _TOPIC.match(tn.ftext or "") if tn.st.get("skipped") else None
    if not m or tn.st.get("pending"):
        return
    own = "" if tn.cur.slot == "done" else tn.cur.text + " " + " ".join(_slot_labels(tn.cur, tn.case, tn.st))
    hit = [s for s in tn.st["skipped"] if s != tn.cur.slot and _cued(
        [C.SLOT_NAME[s]] if s in C.SLOT_NAME else _slot_labels(plan.Question(s, ""), tn.case, tn.st), m.group("topic"), own)]
    if len(hit) == 1:
        tn.cur, tn.ftext = plan.Question(hit[0], C.ASK[hit[0]]), m.group("rest")
        tn.st["skipped"] = [s for s in tn.st["skipped"] if s != hit[0]]


def _turn_pending(tn: _Turn):
    """되물음의 대답·숫자만 한 답·질문 문장 떼기·기다려 달라는 말. 끝까지 처리했으면 보낼 메시지 목록을 돌려주고, 아니면 None(다음 단계로)."""
    tn.force_answer = force_q = False
    tn.asked_q = ""  # 질문으로 읽은 말의 검색 핵심어(_turn_other)
    tn.st.pop("asked_shape", None)
    tn.pend0 = tn.st.get("pending") or {}
    tn.pend_was = repr(tn.pend0)  # 이 턴에 되묻기 값이 달라졌는지 견줄 글(_heard_part)
    tn.confirm: bool | None = None  # '…인가요?' 되묻기의 답: True 넣는다 / False 넣지 않는다 / None 다른 말(새 말로 받는다)
    if tn.pend0.get("need") == "confirm_place":
        tn.st.pop("pending", None)
        b0 = _bare(tn.text).strip(" .,!~")
        if len(b0) <= _AGREE_MAX:
            tn.confirm = False if _short_no(b0) else True if _AGREE.match(b0) else None
    if tn.pend0.get("need") == "confirm_answer":  # 'AI는 답이 아니라고 읽은 말을 그대로 적을까요?' 되물음에 대한 대답(2026-12-09)
        tn.st.pop("pending", None)
        b0 = _bare(tn.text).strip(" .,!~")
        if len(b0) <= _AGREE_MAX and _short_no(b0):
            tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {"text": C.ANSWER_DROPPED}, tn.rid))
            tn.nq = _current(tn.case, tn.step, tn.st)
            if tn.nq:
                tn.out.append(_question_msg(tn.db, tn.case, tn.step, tn.nq, tn.rid))
            _save(tn.db, tn.case["id"], tn.step, tn.st)
            return tn.out
        if len(b0) <= _AGREE_MAX and _AGREE.match(b0):
            tn.text, tn.force_answer = tn.pend0["text"], True
            tn.st["as_answer"] = True  # 사용자가 답이라고 확인했다: 묻는 꼴 검사 없이 읽는다(한 턴만)
    if tn.pend0.get("need") == "q_or_a":  # '질문인가요, 답인가요?' 되물음에 대한 대답
        tn.st.pop("pending", None)
        b0 = _bare(tn.text).strip()
        if _SAY_Q.match(b0):
            tn.text, force_q = tn.pend0["text"], True
        elif _SAY_A.match(b0):
            tn.text, tn.force_answer = tn.pend0["text"], True
    # 숫자만 한 답('14')은 물은 뜻(몇 시·몇 년도·몇 월 며칠·연도·날짜·시간)대로 읽고, 어떻게 읽었는지 알린다(2026-12-13 사용자 점검)
    tn.wide = None if (force_q or tn.force_answer) else when.expand_bare(tn.text, when.asked_kind(_last_question(tn.db, tn.case["id"], tn.step)))
    if tn.wide and not re.fullmatch(r"\s*\d{4}\s*[.!]?\s*", tn.text):  # '2026'은 뜻이 하나라 알리지 않는다
        ro = A_.josa(tn.wide, "으로/로")[len(tn.wide):]
        tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {"text": C.BARE_READ.format(said=tn.text.strip(), ro=f" → ‘{tn.wide}’{ro}")}, tn.rid))
    if tn.wide:
        tn.text = tn.wide
    tn.qtext, tn.ftext = (tn.text, "") if force_q else (None, tn.text) if tn.force_answer else _split_question(tn.text)
    tn.cur = _current(tn.case, tn.step, tn.st) or plan.Question("done", C.AFTER_DONE)  # 단계가 끝난 뒤에도 고쳐 말하기는 받는다
    _back_to_skipped(tn)
    if tn.cur.slot == "done" and tn.step == 4 and route.proposed_nonref(tn.case) and not plan.val(tn.case["case_fields"], "authority_referral") \
            and re.search(r"징계권자|지휘관|대대장|연대장|사단장|결정", tn.text or "") and authority_choice(tn.text) not in (None, "unknown"):
        tn.cur = plan.Question("authority_referral", C.ASK["authority_referral"])  # '아직' 뒤에 나중에 알려 준 징계권자 결정(2026-12-13)
    elif tn.cur.slot == "done" and tn.step == 4 and tn.case["acts"] and re.search(r"확정", tn.text or "") \
            and not re.search(r"확정\S*\s*(?:하지|말|않|안|전에|보류)|아직|나중", tn.text or ""):
        # '혐의사실을 확정할까요?'는 묻지 않지만(2026-12-13), 말로 '확정해 주세요'라고 하면 예전처럼 바로 확정한다
        tn.cur = plan.Question("confirm_snapshot", "")
    if tn.cur.act_id and C.AI_KIND_NOTE.split("‘")[0] in tn.cur.text and tn.ftext and (
            _short_no(tn.ftext) or _AI_KIND_NO.match(_bare(tn.ftext).strip())):
        # AI가 고른 유형으로 물은 질문에 '해당 없음'·'아니요': 그 유형을 물리고 그 유형의 빈칸은 묻지 않는다(감사 6.2-2)
        tn.a0 = _act(tn.case, tn.cur.act_id)
        label = "·".join(C.AI_KIND_LABEL[k] for k in plan.ai_kinds(tn.a0)) if tn.a0 else ""
        tn.note = _msg(tn.db, tn.case, tn.step, "assistant", "applied", {"text": C.AI_KIND_DROPPED.format(label=label), "changes": []}, tn.rid)
        A.apply_values(tn.db, tn.case, [_it(_ap(tn.cur.act_id, "kind_ai"), "-")], tn.note["id"], source="confirm")
        tn.case = _fresh(tn.db, tn.case["id"])
        tn.out.append(tn.note)
        tn.nq = _current(tn.case, tn.step, tn.st)
        if tn.nq:
            tn.out.append(_question_msg(tn.db, tn.case, tn.step, tn.nq, tn.rid))
        elif not tn.st.get("done"):
            tn.st["done"] = True
            tn.out += _finish(tn.db, tn.case, tn.step, tn.rid, polish=True)
        _save(tn.db, tn.case["id"], tn.step, tn.st)
        return tn.out
    if (2 <= tn.step <= 4 and tn.qtext and tn.ftext and not force_q and I.wonders(_bare(tn.qtext)) and tn.cur.slot in _ONE_FIELD
            and all(SH.defers(x) for x in SH.sentences(_bare(tn.ftext)))):
        # 스스로 묻고('…뭐가 맞는지 모르겠습니다') 나중에 답하겠다는 말: 프로그램에 묻는 말이 아니라 '아직 모름'(2026-12-06)
        tn.qtext, tn.ftext = None, tn.text
    if tn.ftext and not tn.force_answer and tn.confirm is None and (
            P.asks_wait(_bare(tn.ftext)) or (tn.cur.slot not in _FREE_SLOTS and tn.cur.slot != "done"  # 기다려 달라는 꼴(SH.waits)은 모든 단계(2026-12-14 감사: 1·7단계에서 '잠깐만요 … 확인해 볼게요'가 저장됨). '나중에'가 '모름' 답인 단계는 _defers_all이 가린다
                                          and (SH.waits(_bare(tn.ftext)) or _defers_all(tn.step, tn.cur.slot, tn.ftext)
                                               or (2 <= tn.step <= 4 and _defers_current(tn.case, tn.st, tn.cur, tn.ftext))
                                               or (2 <= tn.step <= 4 and (SH.trails_off(_bare(tn.ftext)) or SH.muses(_bare(tn.ftext))))))):
        # 기다려 달라는 말('잠깐만요', '자료 찾아보고 올게요')은 어느 질문에서도 저장하지 않는다(AI가 없어도, 2026-12-06)
        if tn.qtext:
            tn.out.append(_answer_msg(tn.db, tn.case, tn.step, tn.qtext, tn.rid, tn.can_summarize))
        if tn.cur.slot == "done":
            tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {"text": C.HOLD}, tn.rid))
        else:
            tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "question",
                            {"slot": tn.cur.slot, "text": C.HOLD + " " + tn.cur.text, "act_id": tn.cur.act_id}, tn.rid))
        _save(tn.db, tn.case["id"], tn.step, tn.st)
        return tn.out
    # 규칙이 확신하지 못한 말은 AI에게 의도를 묻는다(질문/답/다른 항목 고치기/애매). AI가 없거나 애매하면 되묻는다.


def _turn_interpret(tn: _Turn):
    """고쳐 말하기 떼기·주제어·AI 말 해석기·의도 판별. 끝까지 처리했으면 보낼 메시지 목록을 돌려주고, 아니면 None(다음 단계로)."""
    tn.routed: tuple[str, str] | None = None
    tn.used_router = False
    tn.search_q = tn.asked_q  # AI가 고른 핵심어(질문으로 판정된 말의 법령·규정 검색어)
    # ---- 말 해석기(P3): 이 턴의 말을 한 번만 읽어 의도 판별·자리 고르기에 함께 쓴다 ----
    tn.read: dict = {}
    # 답에 섞인 고쳐 말하기('…이요. 아 장소는 A가 아니라 B예요'): 이름표 낱말과 지금 값이 모두 맞는 문장만 떼어 고친다(AI 없이 규칙으로).
    tn.fix_extra: list[dict] = []
    if (tn.ftext and tn.confirm is None and not tn.force_answer and not tn.st.get("pending")
            and tn.cur.slot not in _FREE_SLOTS and tn.cur.slot not in ("changes", "change", "done")):
        fixed = SH.retract(tn.ftext)  # 같은 말 안의 즉시 정정('2번이요. 아 아니에요 1번으로 할게요'): 뒤 값을 쓴다(2026-12-25)
        if fixed:
            tn.ftext = fixed
    if (tn.ftext and tn.confirm is None and not tn.force_answer and not tn.st.get("pending") and tn.cur.slot not in _READ_SKIP_SLOTS
            and tn.cur.slot not in ("changes", "change") and _NOT_BUT.search(tn.ftext) and not _FIX.match(_bare(tn.ftext))
            # '항목은 값' 한 문장은 항목 고치기 규칙이 읽는다. 문장이 더 있으면 뒤 문장의 고쳐 말하기를 떼어 읽는다
            and (not _label(tn.ftext) or len([x for x in I._SENT.split(tn.ftext.strip()) if x.strip()]) > 1)):  # noqa: SLF001
        tn.ftext, tn.fix_extra = _inline_fixes(tn.case, tn.step, tn.st, tn.cur, tn.ftext)
    if (tn.ftext and tn.confirm is None and not tn.force_answer and not tn.st.get("pending")
            and (tn.cur.slot not in _READ_SKIP_SLOTS or tn.cur.slot == "confirm_snapshot")  # 확정 전에 앞 답을 고쳐 말한 말도(2026-12-07)
            and tn.cur.slot not in ("changes", "change") and _FIX_CUE.search(_bare(tn.ftext)) and not _FIX.match(_bare(tn.ftext))):
        # 답과 앞 답 고쳐 말하기가 섞인 말: 고쳐 말한 마디를 떼어 그 칸에(가릴 수 있을 때만, 2026-12-07).
        # 한 마디뿐인 말도 앞 칸을 고친 말이면('아까 비위 유형 없다고 했는데 갑질로 넣어 주세요') 지금 질문의 답으로 읽지 않는다(2026-12-07 감사)
        tn.ftext, more_fix = _value_fixes(tn.case, tn.step, tn.st, tn.cur, tn.ftext, prior=bool(tn.fix_extra), db=tn.db)
        tn.fix_extra += [x for x in more_fix if x["path"] not in {y["path"] for y in tn.fix_extra}]
        if more_fix and tn.ftext and (P.asks_wait(_bare(tn.ftext).strip(" ,")) or P.is_chatter(_bare(tn.ftext).strip(" ,"))):
            tn.ftext = ""  # 고쳐 말한 값을 떼고 남은 말이 '잠깐만요'뿐이면 지금 질문의 답이 아니다('확정하기 전에 …' — 확정으로 받지 않음)
    if (tn.step == 4 and tn.cur.slot not in ("changes", "change") and any(x["path"].startswith("/acts/") for x in tn.fix_extra)
            and plan.rec(tn.case["case_fields"], "allegation_change") and not any(x["path"] == "/case/allegation_change" for x in tn.fix_extra)):
        # 4단계에서 혐의사실(행위 칸)을 고쳐 말했다: 조사 뒤 달라진 점이 있는 것이다(혐의사실 해석기 경로와 같은 규칙)
        tn.fix_extra.append(_it("/case/allegation_change", "changed"))
    elif (tn.ftext and tn.cur.slot == "change" and tn.confirm is None and not tn.st.get("pending") and _FIX_CUE.search(_bare(tn.ftext))
          and len(_fix_split(tn.ftext)) > 1):
        # 달라진 점 질문에 다른 칸 고쳐 말하기가 섞인 말('…달라진 건 없습니다. 다만 신청일을 12월 4일로 잘못 적었는데 12월 3일로'):
        # 옛 값이 그대로 있는 행위 밖 칸만 뗀다. 행위 칸은 달라진 점 해석기가 읽는다.
        tn.ftext, more_fix = _value_fixes(tn.case, tn.step, tn.st, tn.cur, tn.ftext, fields_only=True, db=tn.db)
        tn.fix_extra += more_fix
    tn.said = tn.ftext  # 해석기가 읽는 말(질문 문장을 뗀 나머지). 아래에서 ftext를 좁혀도 원문 구절 검사는 이 말로 한다.


    tn.placer_fb = None
    tn.extra = None         # 지금 질문 밖의 자리(다른 빈 칸·곧 물을 질문·이미 입력된 값)로 간 조각: (항목, 알림, 되물을 것, 버린 수)
    tn.settled = False      # 해석기 결과로 이 말의 처리를 정했다(옛 의도 판별·자리 고르기를 다시 부르지 않는다)
    tn.answered = False     # 해석기가 지금 질문의 답으로 표시한 부분을 읽는 중(묻는 꼴만으로는 빼지 않는다)
    tn.hold = False         # 답도 질문도 아닌 말: 저장하지 않고 기다린다
    tn.lost = False         # 다른 자리 조각만 있었는데 넣을 수 있는 것이 없었다
    tn.structural = (tn.pend0.get("need") in _READ_SKIP or tn.cur.slot in _READ_SKIP_SLOTS or tn.confirm is not None or tn.force_answer
                  or bool(tn.st.get("pending")) or not tn.ftext or len(_bare(tn.ftext).strip()) < R.QUOTE_MIN)
    tn.ai_unknown = False   # 해석기가 '아직 모른다'로 읽은 말(꼴로 확인됨)
    blank = False        # 넓게 읽기로 AI를 불렀는데 쓸 조각이 없었다: 이 말은 AI가 없을 때와 똑같이 처리한다(되묻기로 빠지지 않게)
    topical = False      # 주제어 규칙으로 다른 질문의 답을 떼어 냈다(이 말은 AI 해석기에 다시 보이지 않는다)


    if (MO.on("q") and not tn.structural and not tn.fix_extra and tn.cur.slot not in _FREE_SLOTS
            and tn.cur.slot not in ("done", "changes", "change")):
        # v8 4.1 라(규칙 경로): 보류·유보 발화는 저장하지 않고 기다리고, 의문 부호 없는 질문은 질문으로 답한다
        b8 = _bare(tn.ftext).strip()
        s8 = [x for x in SH.sentences(b8) if x.strip()] or [b8]
        if all(MO.defers(x) for x in s8) and not _is_unknown(b8):  # '나중에 …'·'모르겠어요 …'는 예전 결정대로 '모름'으로 두고 넘어간다
            tn.settled, tn.hold, tn.ftext, tn.structural = True, True, "", True
        elif len(s8) == 1 and MO.asks(b8) and not MO.lead_clause(b8):
            # 묻는 마디 하나뿐인 말만 규칙이 바로 질문으로 답한다. 앞에 다른 마디가 있으면('피해자가 일병인데 진술권이 있는지 궁금해요')
            # 그 마디의 새 사실을 넣을지 AI 판정·코드 검사가 본다(2026-12-03 '질문 속 입력되지 않은 정보는 그 항목에')
            tn.settled, tn.structural = True, True
            tn.qtext, tn.ftext = " ".join(x for x in (tn.qtext, tn.ftext) if x), ""
    if not tn.read_all:  # 'AI 먼저' 방식에서는 AI가 읽지 못했을 때만 쓴다
        topical = _turn_by_topic(tn)
    if tn.reader is not None:
        tn.router = lambda t, question, step_, fields: R.route_of(_turn_read(tn, t), fields)  # noqa: E731
        tn.placer_fb = tn.placer if tn.read_wide else None  # 넓게 읽기: 해석기가 다른 칸 값을 얻지 못하면 예전 자리 고르기를 쓴다
        tn.placer = lambda t, question, keys: R.raw_placement(_turn_read(tn, t))  # noqa: E731
        full = _fully_read(tn.cur, tn.ftext)
        tn.wide = tn.read_wide and tn.cur.slot not in _FREE_SLOTS and tn.cur.slot != "done" and not _plain_answer(tn.ftext) and not full
        wanted = not tn.structural and not topical and (tn.read_all or _read_wanted(tn.case, tn.step, tn.st, tn.cur, tn.ftext))
        if (MO.on("g") and tn.wide and not wanted and not tn.structural and not topical
                and MO.utype(_bare(tn.ftext)) == "S" and not _FIX_CUE.search(_bare(tn.ftext)) and not _NOT_BUT.search(tn.ftext)
                and _rule_settles(tn.case, tn.st, tn.cur, tn.ftext)):
            # v8 사전 판단: 진술 종결이고 규칙이 값을 읽었고 다른 칸·정정 단서가 없으면 AI를 부르지 않는다.
            # 이 말은 AI가 없을 때와 똑같이 처리한다(끝맺음이 모호하다는 이유로 뒤에서 AI 판정을 다시 부르지 않는다)
            tn.wide, blank = False, True
        if not tn.structural and not topical and (wanted or tn.wide):
            tn.rd = _turn_read(tn)
            blank = not wanted and (tn.rd is None or not tn.rd.parts)
            if tn.read_all and (tn.rd is None or not tn.rd.parts):
                topical = _turn_by_topic(tn)
            if topical:
                pass
            elif tn.rd is not None and tn.rd.parts:
                asks = [p.quote for p in tn.rd.asks]
                if R.only_unknown(tn.rd) and tn.cur.slot != "acts" and (
                        (known0 := _says_unknown(tn.ftext)) or _decides_later(tn.ftext)) and (
                        not _rule_reads(tn.case, tn.st, tn.cur, tn.ftext) or not _rule_reads(tn.case, tn.st, tn.cur, _decided_rest(tn.ftext))):
                    # AI의 '아직 모름·미정' 표시는 꼴로 확인될 때만 쓴다: 모른다는 마디가 있으면 그 칸을 '모름'으로,
                    # 앞으로 정하겠다는 마디만 있으면('…는 조사 끝나고 정할게요') 저장하지 않고 기다린다.
                    # 규칙이 값을 읽는 말은, 모른다·정하겠다는 마디를 뺀 나머지에서 값이 읽히지 않을 때만
                    # ('어떤 자료를 넣을지는 … 정할게요' → '어떤 자료'). 나머지에서 값이 읽히면('진술서는 넣을 건데 나머지는 …') 규칙에 맡긴다.
                    # 꼴로 확인되지 않는 표시는 쓰지 않는다(AI가 없을 때와 같게).
                    tn.settled = True
                    if known0:
                        tn.ai_unknown = True
                    else:
                        tn.hold, tn.ftext = True, ""
                elif R.only_unknown(tn.rd):
                    blank = True  # 꼴로 확인되지 않은 '모름' 표시: AI가 읽지 못한 것과 같게 다룬다(AI 판정으로 되묻지 않는다)
                elif R.only_chat(tn.rd) and _answers_anyway(tn.case, tn.st, tn.cur, tn.ftext):
                    pass  # 딴말로 표시됐지만 지금 질문의 규칙이 값을 읽는 답('요구로 갈게요'): 아래에서 그 규칙이 읽는다
                elif R.only_chat(tn.rd):
                    tn.settled, tn.hold, tn.ftext = True, True, ""
                elif R.only_asks(tn.rd):
                    tn.settled, tn.search_q = True, ("" if tn.qtext else " ".join(tn.rd.keywords))
                    tn.qtext, tn.ftext = " ".join(x for x in (tn.qtext, tn.ftext) if x), ""
                elif tn.cur.slot in _FREE_SLOTS and tn.rd.answers and not asks:
                    pass  # 행위 서술은 날짜·장소·상대방을 함께 말하는 답이다: 나누지 않고 그 질문의 규칙이 통째로 읽는다
                elif (tn.rd.answers and not (tn.rd.others or tn.rd.fixes or asks or tn.rd.chats or tn.rd.unknowns)
                      and (mine0 := R.in_order([p.quote for p in tn.rd.answers], tn.said)) and mine0 != tn.said.strip()
                      and _reads_nothing(tn.case, tn.st, tn.cur, tn.ftext) and not _reads_nothing(tn.case, tn.st, tn.cur, mine0)):
                    # AI가 답으로 고른 부분만 읽으면 지금 질문의 규칙이 읽는 말('2번으로 할게요. (덧붙인 말)'): 그 부분으로 읽는다
                    tn.ftext, tn.answered = mine0, True
                elif tn.rd.others or tn.rd.fixes or asks or tn.rd.chats:
                    # 한 말에 여러 내용: 지금 질문의 답이 되는 부분만 지금 칸의 규칙으로 읽고, 나머지는 각자 자리로 보낸다.
                    # 다른 자리 조각은 근거(이름표 낱말·값 모양)가 있어야 넣는다. 근거 없는 조각이 있고 지금 질문의 답으로
                    # 표시된 부분이 없으면 말을 통째로 지금 칸의 규칙에 맡긴다(규칙이 읽으면 그 값, 못 읽으면 되묻는다).
                    tn.settled = True
                    tn.extra = _extra_items(tn.db, tn.case, tn.step, tn.st, tn.cur, tn.rd.others + tn.rd.fixes, tn.said, tn.extractor)
                    if asks:
                        if not tn.qtext:
                            tn.search_q = " ".join(tn.rd.keywords)
                        tn.qtext = " ".join(x for x in (tn.qtext, *asks) if x)
                    mine = _with_unmarked(tn.case, tn.st, tn.cur, tn.rd, tn.extra, tn.said)
                    if mine and not (tn.extra[0] or asks or tn.rd.chats or tn.rd.unknowns) and not _reads_nothing(tn.case, tn.st, tn.cur, tn.ftext):
                        # 답으로 표시한 부분 밖의 말을 어느 자리에도 넣지 못했다('피해자A 26.11.5 / 이가상 26.11.7'의 뒤쪽):
                        # 남은 말을 버리지 않고 통째로 지금 질문의 규칙이 읽는다(AI가 없을 때보다 덜 읽지 않게)
                        mine = tn.ftext
                    if mine or not (tn.extra[2] is not None or tn.extra[3]):
                        tn.ftext, tn.answered = mine, bool(mine)
                    elif asks:
                        tn.ftext = ""
                    else:
                        tn.answered = True  # 묻는 말로 표시된 조각이 없다: 값을 말한 것이므로 묻는 꼴만으로 빼지 않는다
    if tn.fix_extra:  # 떼어 낸 고쳐 말하기는 다른 자리 조각과 같은 길로 반영한다(알림은 '고쳤어요' 반영 메시지가 한다)
        tn.extra = (tn.fix_extra + (tn.extra[0] if tn.extra else []), tn.extra[1] if tn.extra else [], tn.extra[2] if tn.extra else None, tn.extra[3] if tn.extra else 0)
    if tn.settled:
        tn.used_router = True
    elif tn.ftext and tn.confirm is None and not tn.force_answer and not _label(tn.ftext) and not _FIX.match(_bare(tn.ftext)):
        # '확인할 점'(points) 답은 원래 '…는지' 꼴이다('교대자가 있었는지, 근무일지에 어떻게 적혀 있는지요').
        # AI가 있으면 끝맺음이 모호한 말을 모두 AI에게, 없으면 묻는 꼴이 뚜렷한 말만 되묻는다.
        if blank:
            tn.router = None
        uncertain = ((I.is_ambiguous if tn.router else I.likely_question)(_bare(tn.ftext))  # 인용한 말 속 물음·부탁은 보지 않는다
                     and not _is_unknown(tn.ftext) and not _fully_read(tn.cur, tn.ftext))
        if uncertain and tn.cur.slot == "change" and RV.read(tn.case, tn.ftext, _nth(tn.ftext)).items:
            uncertain = False  # 달라진 점: 해석기가 고칠 곳을 읽은 말('…에서 11월 5일로 바꿔야 해요')은 답이다(2026-12-07 감사)
        if uncertain and tn.cur.slot == "change" and _CHANGER.get() is not None:
            uncertain = False  # 달라진 점: 끝맺음이 모호하거나 묻는 꼴('…빼야 돼요')도 그 질문의 AI(판단 종류에 '질문'이 있음)가 읽는다
        # 행위(acts) 질문은 어떤 말이든 행위로 받으므로, 짧은 말은 AI에 한 번 확인한다(인적사항·질문이 행위로 저장되는 것 방지).
        free = tn.router is not None and ((tn.cur.slot in _FREE_SLOTS and len(_bare(tn.ftext).strip()) <= _FREE_MAX)
                                       or (tn.cur.slot in _VERBATIM_SLOTS and _SUSPECT.search(_bare(tn.ftext))))
        # 행위 질문: 비위사실을 말했는지는 그 질문의 해석기(구조 해석 AI)가 본다. 범용 의도 판별은 행위 문장 속
        # 장소·이름을 '다른 항목 정보'로 읽어 행위 답을 버렸다(실제 모델 실측 2026-12-07: 명사로 끝난 말·전해 들은 말).
        says_act = _says_act(tn.ftext) if tn.cur.slot == "acts" and not (tn.st.get("pending") or {}).get("need") else None
        if says_act is True:
            uncertain = free = False
        elif says_act is False:
            uncertain = True
        if uncertain or (tn.cur.slot == "done" and tn.router) or free:
            tn.r = tn.router(tn.ftext, "" if tn.cur.slot == "done" else tn.cur.text, tn.step, ROUTE_FIELDS) if tn.router else None
            tn.used_router = tn.router is not None
            # 판정은 코드가 한다: 사건 정보 없음·이미 입력된 정보 → 질문(핵심어 검색), 새 정보 → 입력(I.decide)
            tn.d = I.decide(tn.r, I.known_values(tn.case), tn.ftext, ROUTE_FIELDS, "" if tn.cur.slot == "done" else _shown_question(tn.db, tn.case["id"], tn.cur), _route_fits)
            if tn.d.kind == "question":
                if not tn.qtext:
                    tn.search_q = tn.d.query
                tn.qtext, tn.ftext = " ".join(x for x in (tn.qtext, tn.ftext) if x), ""
            elif tn.d.kind == "edit":
                tn.routed = (tn.d.field, tn.d.quote)
            elif uncertain and tn.d.kind == "ask":
                tn.st["pending"] = {"need": "q_or_a", "text": tn.ftext}
                if tn.qtext:
                    tn.out.append(_answer_msg(tn.db, tn.case, tn.step, tn.qtext, tn.rid, tn.can_summarize))
                tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "question", {"slot": "q_or_a", "text": C.Q_OR_A.format(text=tn.ftext)}, tn.rid))
                _save(tn.db, tn.case["id"], tn.step, tn.st)
                return tn.out


def _turn_slot(tn: _Turn):
    """지금 질문 칸의 규칙으로 읽기. 끝까지 처리했으면 보낼 메시지 목록을 돌려주고, 아니면 None(다음 단계로)."""
    tn.items: list[dict] = []
    tn.cands: list[Candidate] = []
    tn.follow = None
    tn.slot = tn.cur.slot
    tn.flags_before = set(tn.st.get("flags", []))
    tn.misfit: list[tuple[str, str, str]] = []  # 모양 검사(place.fits)에 걸려 넣지 않은 값
    tn.by_rule = False  # 지금 질문의 읽기 규칙이 이 말을 읽었다
    tn.pre_note = None  # 앞서 연도·시각이 빠졌던 다른 칸 일시를 이번 답으로 채웠다는 알림
    if tn.hold:
        tn.follow = C.HOLD + ("" if tn.cur.slot == "done" else " " + tn.cur.text)
    if tn.ftext:
        bare = _bare(tn.ftext)
        tn.pend = tn.st.get("pending") or {}
        lab_field = lab_value = None
        fix_items: list[dict] = []
        sm = _SURCHARGE_SAY.search(bare)
        sur_aside = None
        if sm and "?" not in bare and tn.confirm is None:
            # 지금 질문의 답에 덧붙인 징계부가금 말('2번으로 할게요. 징계부가금은 해당 없는 건입니다'): 그 문장만 떼어 고치고
            # 나머지는 지금 질문의 답으로 읽는다(전에는 말 전체가 고치기로 처리되어 답이 버려지고 같은 질문을 다시 물었다, 2026-12-08)
            sents0 = SH.sentences(tn.ftext)
            rest0 = " ".join(x for x in sents0 if not _SURCHARGE_SAY.search(_bare(x)))
            if rest0 and len(sents0) > 1 and not _reads_nothing(tn.case, tn.st, tn.cur, rest0):
                sur_aside = _it("/case/surcharge_applicable", "no" if sm.group(1) else "yes")
                tn.ftext, bare, sm = rest0, _bare(rest0), None
        fx = _FIX.match(bare)
        lab = _label_elsewhere(tn.ftext, tn.cur, tn.case, tn.st)
        # 달라진 점 질문: 행위 내용을 고쳐 말한 것은 혐의사실 해석기가 읽는다(값을 통째로 바꾸지 않고 문장 속 낱말을 고침)
        chg = tn.cur.slot == "change" and tn.confirm is None and not tn.pend.get("need")
        if chg and fx and (fx.group(1) in ("장소", "상대방") or RV.read(tn.case, tn.ftext, _nth(tn.ftext)).said
                           or _ADD_NB.search(RV._LEAD.sub("", tn.ftext.strip()))):  # 'A 말고 B도 …'는 더한 말(2026-12-13 실측)
            fx = None
        if fx and fx.group(1):
            lab_field, lab_value = fx.group(1), fx.group(3)
        elif fx:
            path = _find_value(tn.case, fx.group(2))
            if path:
                fix_items.append(_it(path, clean(fx.group(3))))
        elif lab and not A.is_correction_request(lab.group(2)) and not (chg and lab.group(1) in ("장소", "상대방")):  # 달라진 점의 '장소는 …'은 혐의사실 고치기로
            lab_field, lab_value = lab.group(1), lab.group(2)
        elif tn.routed:
            lab_field, lab_value = tn.routed
        if sm and not fix_items and "?" not in bare:  # 자동으로 정한 징계부가금 대상 여부를 말로 고친다(2026-12-05)
            fix_items.append(_it("/case/surcharge_applicable", "no" if sm.group(1) else "yes"))
        if sur_aside:
            tn.items.append(sur_aside)
        handled = False
        if tn.confirm is not None:
            if tn.confirm:  # 되물은 값을 넣는다(알림·되돌리기는 바로 넣을 때와 같다)
                tn.items += [_it(f"/case/{k}", v) for k, v in tn.pend0.get("items") or []]
                tn.pre_note = P.note(P.Placement(placed=[tuple(x) for x in tn.pend0.get("placed") or []]))
            else:
                tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {"text": C.PLACE_DROPPED}, tn.rid))
            handled = True
        elif tn.pend.get("need") == "place_dt" and not (lab_field or fix_items):
            got = _place_dt(tn.st, tn.pend, tn.ftext)
            if got is not None:
                tn.more, follow0, tn.pre_note = got
                tn.items += tn.more
                tn.follow = follow0 or tn.follow
                handled = True
        if handled:
            pass
        elif tn.cur.slot == "which_act":
            act = next((a for a in tn.case["acts"] if a["position"] == _nth(tn.ftext)), None)
            tn.st.pop("pending", None)
            if act:
                tn.items.append(_it(_ap(act["id"], tn.pend["field"]), tn.pend["value"], tn.pend.get("state", "known")))
                handled = True
            elif not (lab_field or fix_items):  # 모르거나 다른 말을 하면 되묻기를 끝낸다
                tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {"text": C.WHICH_DROPPED}, tn.rid))
                handled = True
        if handled:
            pass
        elif A.is_correction_request(tn.ftext) and not (lab_field or fix_items) and not chg and not _member_resize(tn.case, tn.step, tn.ftext):
            tn.st["correcting"] = True
            _save(tn.db, tn.case["id"], tn.step, tn.st)
            tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "question", {"slot": "correction", "text": C.ASK["correction"]}, tn.rid))
            return tn.out
        elif fix_items:
            tn.items += fix_items
            tn.st.pop("correcting", None)
            if tn.cur.slot == "change" and any(i["path"].startswith("/acts/") for i in fix_items):
                tn.items.append(_it("/case/allegation_change", "changed"))  # 달라진 점 질문에서 고친 행위 내용은 '변경 있음'
        elif lab_field:
            tn.st.pop("correcting", None)
            tn.more, tn.follow2, tn.slot2 = _label_items(tn.case, tn.cur, tn.ftext, lab_field, lab_value, tn.st)
            tn.items += tn.more
            if tn.follow2:
                tn.follow, tn.slot = tn.follow2, tn.slot2
        elif tn.cur.slot == "correction":
            # 고칠 내용은 '소속은 …'처럼 항목을 밝혀 말한 답만 받는다. 아니면 고치기를 끝내고 원래 질문으로 돌아간다.
            tn.st.pop("correcting", None)
            tn.cands = tn.extractor(tn.ftext, tn.case, "s01_subject")
            if not tn.cands:
                tn.nq = plan.next_question(tn.case, tn.step, tn.st)
                tn.follow = C.NOTHING + " " + (tn.nq.text if tn.nq else "")
                tn.cur = tn.nq or tn.cur
                tn.slot = tn.cur.slot
        elif tn.cur.slot == "done":
            close_req = tn.step == 10 and _CLOSE_REQ.search(bare)  # 종결은 말로 하지 않고 버튼으로(되돌리기 어려운 동작)
            tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {"text": C.CLOSE_BY_BUTTON if close_req else C.AFTER_DONE}, tn.rid))
        elif (tn.ai_unknown or _is_unknown(tn.ftext) or _undecided_all(tn.step, tn.cur.slot, tn.ftext, lambda c: not _reads_nothing(tn.case, tn.st, tn.cur, c))) and tn.cur.slot != "acts" and not (
                tn.cur.slot == "change" and (_unconfirmed_change(tn.ftext) or _CHANGER.get() is not None)) and (
                tn.cur.slot != "subject" or any(plan.rec(tn.case["subject"], k) for k in ("unit", "rank", "name"))):
            ua = _act(tn.case, tn.cur.act_id) if tn.cur.act_id else None
            if tn.cur.slot == "when" and tn.cur.act_id and (tn.pend.get("need") == "time" or (ua and plan.needs_time(ua["fields"]))):
                # '시간 모름' — 날짜는 그대로. 행위 문장에 때(오후·새벽 등)를 말했으면 '오후 시간불상'(2026-12-05 사용자 점검)
                dp = re.search(A_.DAYPART, " ".join(x for x in (plan.val(ua["fields"], "content"), plan.val(ua["fields"], "specific")) if x)) if ua else None
                tn.items.append(_it(_ap(tn.cur.act_id, "time_text"), f"{dp.group(0)} 시간불상" if dp else "시간불상"))
                unk, fl = [], []
            elif tn.cur.slot == "when" and tn.pend.get("need") == "year" and tn.cur.act_id and plan.val(
                    (_act(tn.case, tn.cur.act_id) or {"fields": {}})["fields"], "date_mode") == "free_text":
                unk, fl = [], []  # 연도를 모르면 들은 월·일·시간('12. 2.')을 원문대로 둔다(연도를 짐작하지 않음)
            elif tn.cur.slot in late.SLOTS:  # 5~10단계: 모르면 '모름'으로 두고 넘어간다(같은 질문 반복 방지)
                unk, fl = late.unknown(tn.cur.slot, tn.case, tn.st)
            else:
                unk, fl = _unknown_items(tn.cur, tn.case)
                if tn.cur.slot == "victim_prefs" and unk:
                    # 담당자가 권리를 알렸다는 사실은 피해자의 답을 모르는 것과 별개다('다 알렸는데 답이 아직 안 왔습니다'):
                    # 마지막(모른다는) 마디 앞에서 말한 고지 여부는 그대로 적는다(2026-12-07 3차 점검)
                    head = [c for x in SH.sentences(_bare(tn.ftext)) for c in SH.clauses(x)][:-1]
                    told = EY.victim_prefs(" ".join(head)).get("rights") if head else None
                    vpath = unk[0]["path"].rsplit("/", 1)[0] + "/rights_notified"
                    if told in ("yes", "no") and not any(i["path"] == vpath for i in unk):
                        unk = [_it(vpath, told)] + unk
            tn.items += unk
            tn.st["flags"] = sorted(set(tn.st.get("flags", [])) | set(fl))
            _note_skipped(tn.st, tn.cur)
            tn.st.pop("pending", None)
            if not unk and not tn.items and not fl:
                tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {"text": C.SKIPPED}, tn.rid))
        elif tn.cur.slot == "duty" and tn.cur.act_id and (tn.st.get("duty_item") or {}).get("act_id") == tn.cur.act_id and _ITEM_PICK.match(tn.ftext):
            # 조 번호만 말해 항·호를 되물은 뒤의 번호 답(2026-12-05): 고른 항·호의 원문으로 의무 문장을 만든다
            chs = tn.st.pop("duty_item")["choices"]
            idx = int(_ITEM_PICK.match(tn.ftext).group(1))
            sent = _duty_cited(tn.db, tn.case, tn.cur.act_id, chs[idx - 1]["cite"]) if 1 <= idx <= len(chs) else None
            if sent:
                tn.items.append(_it(_ap(tn.cur.act_id, "duty_basis"), sent))
        elif tn.cur.slot == "duty" and tn.cur.act_id and (chs := _duty_choices(tn.db, tn.case, tn.cur.act_id, tn.ftext)):
            # '제27조'처럼 호를 골라야 문장이 되는 조문은 짐작하지 않고 항·호를 번호로 묻는다(2026-12-05 사용자 요청)
            tn.st["duty_item"] = {"act_id": tn.cur.act_id, "choices": [{"cite": c["cite"]} for c in chs]}
            _save(tn.db, tn.case["id"], tn.step, tn.st)
            from . import duty as DU  # noqa: PLC0415
            tn.a0 = DU._article(tn.db, chs[0]["loc"], plan.val(_act(tn.case, tn.cur.act_id)["fields"], "date_exact") or plan.val(_act(tn.case, tn.cur.act_id)["fields"], "date_start"))
            listing = " / ".join(f"{i}. {c['cite']}({c['label']})" for i, c in enumerate(chs, start=1))
            tn.text = C.DUTY_ITEM.format(loc=chs[0]["loc"].split(":")[0], title=f"({tn.a0['title']})" if tn.a0 else "", options=listing)
            tn.payload = {"slot": "duty", "act_id": tn.cur.act_id, "text": tn.text}
            if tn.a0:
                from ..retrieval import knowledge  # noqa: PLC0415
                tn.payload["sources"] = knowledge.get_articles(tn.db, [tn.a0["id"]], exact=True)
            tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "question", tn.payload, tn.rid))
            return tn.out
        elif tn.cur.slot == "duty" and _duty_pick(tn.db, tn.case, tn.cur.act_id, tn.ftext):
            tn.items.append(_it(_ap(tn.cur.act_id, "duty_basis"), _duty_pick(tn.db, tn.case, tn.cur.act_id, tn.ftext)))
        elif tn.cur.slot == "duty" and tn.cur.act_id and _duty_cited(tn.db, tn.case, tn.cur.act_id, tn.ftext):
            # '군인복무기본법 제21조'처럼 조문 번호만 말하면 그 조문 원문으로 의무 문장을 만든다(2026-12-05 사용자 요청)
            tn.items.append(_it(_ap(tn.cur.act_id, "duty_basis"), _duty_cited(tn.db, tn.case, tn.cur.act_id, tn.ftext)))
        elif tn.cur.slot == "duty" and tn.cur.act_id and not _DUTY_NORM.search(tn.ftext) and _duty_pick_any(tn.db, tn.case, tn.cur.act_id, tn.ftext):
            # 문장 속 번호('…사적 제재 금지인 1번으로 가야 한대요')로 고른 추천 조항(2026-12-06)
            tn.items.append(_it(_ap(tn.cur.act_id, "duty_basis"), _duty_pick_any(tn.db, tn.case, tn.cur.act_id, tn.ftext)))
        elif tn.cur.slot == "duty" and tn.cur.act_id and not _DUTY_NORM.search(tn.ftext) and _duty_cite_any(tn.db, tn.case, tn.cur.act_id, tn.ftext):
            # 문장 속 조문 번호('…26조로 가라고 하시네요. 그걸로 해주세요')
            tn.items.append(_it(_ap(tn.cur.act_id, "duty_basis"), _duty_cite_any(tn.db, tn.case, tn.cur.act_id, tn.ftext)))
        elif tn.cur.slot == "duty" and tn.cur.act_id and not _DUTY_NORM.search(tn.ftext) and (picked := _ai_option_pick(tn.db, tn.case, tn.cur, tn.ftext)):
            # 규칙이 번호를 읽지 못한 고르는 말('첫 번째 추천 문장 그대로 써 주세요'): AI가 목록 번호를 읽고 코드가 검증(2026-12-14)
            tn.items.append(_it(_ap(tn.cur.act_id, "duty_basis"), picked))
        elif (tn.cur.slot == "duty" and tn.cur.act_id and not re.search(r"[‘'“\"][^’'”\"]{6,}[’'”\"]", tn.ftext) and not _duty_statement(tn.ftext)
              and not _BARE_NUMBER.fullmatch(tn.ftext)):  # 번호만 말한 답은 칸 읽기가 '추천 조항 없음'을 안내한다
            pass  # 고르는 말·딴말인데 번호도 조문도 읽지 못했다: 그대로 적지 않고 다시 묻는다
        else:
            from ..documents.service import settings_values, with_settings  # noqa: PLC0415
            ctx = with_settings(tn.case, settings_values(tn.db)) if tn.cur.slot == "committee" else tn.case  # 위원회 이름은 부대 정보 기준(2026-12-06)
            tn.by_rule = True
            tn.items, tn.cands, tn.follow, fl = _answer(tn.cur.slot, tn.cur, ctx, tn.ftext, tn.st, tn.extractor)
            tn.st["flags"] = sorted(set(tn.st.get("flags", [])) | set(fl))
            tn.st.pop("correcting", None)
            if tn.cur.slot in late.SLOTS:  # 말을 그대로 받는 칸에 날짜·질문·딴말·다른 칸 내용이 들어가지 않게(2026-12-05)
                items0 = tn.items
                tn.items, tn.misfit = P.drop_misfits(tn.items, tn.answered, tn.ftext)
                if (tn.misfit and tn.reader is not None and not tn.settled and not tn.answered and not tn.structural
                        and all(r == "question" for _k, _v, r in tn.misfit)):
                    # 묻는 꼴이라 뺀 답('…로 오시면 돼요'): 해석기가 지금 질문의 답으로만 표시하면(묻는 조각 없음) 답으로 받는다
                    tn.rd = _turn_read(tn)
                    if tn.rd is not None and tn.rd.answers and not tn.rd.asks and not tn.rd.chats:
                        tn.items, tn.misfit = P.drop_misfits(items0, True, tn.ftext)


def _turn_settle(tn: _Turn):
    """되묻기 판단·다른 자리 조각 합치기·자리 고르기·마지막 AI 확인. 끝까지 처리했으면 보낼 메시지 목록을 돌려주고, 아니면 None(다음 단계로)."""
    _unpass_unread(tn)
    tn.flagged = set(tn.st.get("flags", [])) - tn.flags_before  # 답으로 단계 상태가 바뀌었으면 못 알아들은 것이 아님
    tn.place_note = None
    tn.st.pop("as_answer", None)
    if (tn.st.pop("asked_shape", False) and not tn.items and not tn.cands and not tn.follow and tn.confirm is None and not tn.force_answer
            and not (tn.extra and tn.extra[0]) and not tn.st.get("pending")):
        # 자료 목록 칸에서 묻는 꼴뿐인 말('…넣으면 이름이 그대로 실리는 건 아니죠'): 저장하지 않고 답으로 적을지 되묻는다(2026-12-10 D4)
        tn.st["pending"] = {"need": "confirm_answer", "text": tn.text}
        tn.follow, tn.slot = C.ANSWER_CONFIRM.format(text=tn.ftext.strip()), "confirm_answer"
    if (tn.items and not tn.cands and not tn.follow and tn.confirm is None and not tn.force_answer and not tn.fix_extra and not (tn.extra and tn.extra[0])
            and not _label(tn.ftext) and tn.cur.slot not in _FREE_SLOTS and tn.cur.slot not in ("done", "confirm_snapshot") and not tn.st.get("pending")
            and _ai_dissents(tn.read.get("raw"), tn.ftext) and _verbatim_items(tn.items, tn.ftext)):
        # 규칙이 말을 그대로 값으로 넣으려는데 AI는 이 말에 지금 질문의 답이 없다고 읽었다: 넣기 전에 되묻는다(2026-12-09)
        tn.st["flags"] = sorted(tn.flags_before)
        tn.st["pending"] = {"need": "confirm_answer", "text": tn.text}
        tn.items, tn.follow, tn.slot = [], C.ANSWER_CONFIRM.format(text=tn.ftext.strip()), "confirm_answer"
    if tn.extra is not None:  # 해석기가 다른 자리로 고른 조각: 검증(원문·날짜·모양·근거)을 통과한 것만 넣고 알린다
        tn.more, placed, held, _loose = tn.extra
        rule_read = bool(tn.items or tn.cands or tn.follow or tn.flagged)
        # 지금 질문의 규칙이 곁들여 정한 칸(건의 → 서면경고 여부를 '말 없으면 없음'으로)보다, 그 칸을 주제로 따로 말한 문장
        # ('경고장은 줄 예정이에요')에서 읽은 값이 앞선다. 지금 질문 자체의 칸은 지금 질문의 규칙이 앞선다(2026-12-07 감사)
        try:
            own_paths = {i["path"] for i in R.slot_items(tn.cur, tn.case, tn.st)[0]}
        except Exception:  # noqa: BLE001
            own_paths = set()
        over = {i["path"] for i in tn.more} - own_paths
        tn.items = [i for i in tn.items if i["path"] not in over]
        tn.have = {i["path"] for i in tn.items}
        tn.more = [i for i in tn.more if i["path"] not in tn.have]
        tn.items += tn.more
        tn.items = _drop_shadowed_date(tn.cur, tn.items, placed)
        if placed and tn.more:
            tn.pre_note = P.note(P.Placement(placed=placed))
        if held is not None and not rule_read and not tn.st.get("pending"):  # 규칙이 지금 칸의 답으로 읽었으면 되묻지 않는다
            tn.st["pending"] = P.pending_of(held)
            tn.follow, tn.slot = P.confirm_text(tn.st["pending"]["placed"]), "confirm_place"
        tn.lost = not tn.more and not rule_read and not tn.follow and not tn.qtext
    if tn.step >= 5 and tn.ftext and not tn.qtext and tn.confirm is None and tn.cur.slot in late.SLOTS and not (tn.st.get("pending") or {}).get("need") == "confirm_place":
        tn.place_note, tn.follow, tn.qtext, tn.items = _place_step(tn.case, tn.step, tn.cur, tn.ftext, tn.items, tn.misfit, tn.follow, tn.qtext, None if tn.settled else tn.placer,
                                                        nothing=not tn.items and not tn.cands and not tn.follow and not tn.flagged
                                                        and not any(m["type"] == "notice" for m in tn.out), st=tn.st,
                                                        fallback=None if (tn.extra and tn.extra[0]) else tn.placer_fb)
        if (tn.st.get("pending") or {}).get("need") == "confirm_place":  # 근거 없이 고른 칸은 넣지 않고 되묻는다(P2)
            tn.follow, tn.slot = P.confirm_text(tn.st["pending"]["placed"]), "confirm_place"
    tn.place_note = tn.place_note or tn.pre_note
    if tn.misfit or tn.place_note or tn.confirm is not None:
        tn.used_router = True  # 자리 고르기로 처리했으면 '못 알아들었어요' 전 AI 재확인은 하지 않는다
    if (tn.router and not tn.used_router and tn.ftext and not tn.items and not tn.cands and not tn.follow and not tn.qtext and not tn.flagged
            and not any(m["type"] == "notice" for m in tn.out) and tn.cur.slot not in ("confirm_snapshot", "done", "which_act")):
        # '못 알아들었어요' 전에 AI로 한 번 더: 질문이면 답하고(저장 안 함), 다른 항목이면 그 항목에, 답이면 AI 추출로 다시 읽는다.
        tn.r = tn.router(tn.ftext, tn.cur.text, tn.step, ROUTE_FIELDS)
        tn.d = I.decide(tn.r, I.known_values(tn.case), tn.ftext, ROUTE_FIELDS, _shown_question(tn.db, tn.case["id"], tn.cur), _route_fits)
        if tn.d.kind == "question":
            tn.qtext, tn.search_q = tn.ftext, tn.d.query
        elif tn.d.kind == "edit":
            tn.more, tn.follow2, tn.slot2 = _label_items(tn.case, tn.cur, tn.ftext, tn.d.field, tn.d.quote, tn.st)
            tn.items += tn.more
            if tn.follow2:
                tn.follow, tn.slot = tn.follow2, tn.slot2
        elif tn.d.kind == "answer":
            spec = _LEGACY.get(tn.cur.slot)
            if spec and spec in _X_SPECS and spec not in _X_WHOLE:
                tn.cands = tn.extractor(tn.ftext, tn.case, spec)


def _source(tn: _Turn) -> str:
    """이 턴에 저장하는 값의 출처(apply.SOURCES): 되물은 것에 '네'라고 확인한 값이면 confirm."""
    return "confirm" if tn.confirm or tn.force_answer else A.said()


def _turn_apply(tn: _Turn):
    """반영과 반영 뒤 안내. 끝까지 처리했으면 보낼 메시지 목록을 돌려주고, 아니면 None(다음 단계로)."""
    # 반영
    if tn.cands:
        from ..services.conversation import _valid_candidate  # noqa: PLC0415
        tn.have = {i["path"] for i in tn.items}
        tn.items += [_it(c.path, c.value) for c in tn.cands if c.path not in tn.have and _valid_candidate(tn.ftext, c)]
    was_current = bool(tn.case.get("allegation_snapshot") and tn.case["allegation_snapshot"]["is_current"])
    after = tn.st.pop("after", None)  # 5~10단계 반영 뒤 덧붙일 안내(late가 정함)
    tn.items = AM.named_only(tn.items, tn.text, tn.case, tn.step)
    if tn.items:
        before_ids = [a["id"] for a in tn.case["acts"]]
        tn.items = _cite_duty_items(tn.db, tn.case, tn.items)
        tn.res = A.apply_values(tn.db, tn.case, tn.items, tn.u["id"], source=_source(tn))
        fixed = [c for c in tn.res.changes if c["old"] not in (None, "") and c["old"] != c["new"] and not c["path"].endswith(_HIDE + ("/date_text",))]
        tn.case = _fresh(tn.db, tn.case["id"])
        tn.pend = tn.st.get("pending") or {}
        if tn.pend.get("act_pos") and not tn.pend.get("act_id"):  # 새로 만든 행위(+N)의 실제 ID로 연도 되묻기를 잇는다
            new = [a for a in tn.case["acts"] if a["id"] not in before_ids]
            if len(new) >= tn.pend["act_pos"]:
                tn.pend["act_id"] = new[tn.pend["act_pos"] - 1]["id"]
        tn.payload = {"text": _ack(tn.res.changes, fixed, tn.st), "changes": _shown_changes(tn.res.changes, tn.step), "undo_message_id": tn.u["id"]}
        pv = _preview(tn.case, tn.res.changes) if tn.step <= 4 else None
        if pv:
            tn.payload.update(preview=pv, preview_head=C.PREVIEW)
        tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "applied", tn.payload, tn.rid))
        tn.out += _sentence_gap(tn.db, tn.case, tn.step, tn.st, tn.res, tn.rid, ask=not tn.follow)
        if tn.place_note:  # AI가 고른 다른 빈 칸에 넣었음을 알린다(되돌리기: '취소해 주세요')
            tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {"text": tn.place_note}, tn.rid))
        npn = late.notice_period_note(tn.case, {c["path"] for c in tn.res.changes}) if tn.step >= 5 else None
        if npn:  # 출석통지서 도달 기한 안내·경고(군인 징계령 제9조①, 사용자 결정 2026-12-05)
            from ..retrieval import knowledge  # noqa: PLC0415
            tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {**npn, "sources": knowledge.get_articles(tn.db, late.NOTICE_SOURCES)}, tn.rid))
        if tn.step >= 5 and any(c["path"] == "/case/notice_special" for c in tn.res.changes) and plan.val(tn.case["case_fields"], "notice_special"):
            from ..rules import deadlines as DL  # noqa: PLC0415
            if DL.attend_late(tn.case):  # 늦은 도달 + 특별한 사정 기록 → 경고 단계를 낮춘다(2026-12-13 사용자 요청)
                tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {"text": C.NOTICE_EXCUSED}, tn.rid))
        if was_current and tn.case.get("allegation_snapshot") and not tn.case["allegation_snapshot"]["is_current"]:
            tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {"level": "warning", "text": C.SNAPSHOT_STALE}, tn.rid))
        if after == "tally":  # 6단계 표결 반영 뒤: 군인 징계령 제14조제3항 방식으로 계산해 의결 결과를 '제안'하고 확인받는다
            tn.out += _tally_proposal(tn.db, tn.case, tn.step, tn.st, tn.rid)
        if after == "review_guide":  # 7단계 심사청구: 근거 조문 원문과 할 일 안내(청구서는 앱이 만들지 않음)
            from ..retrieval import knowledge  # noqa: PLC0415
            tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {"text": C.REVIEW_GUIDE,
                                                                     "sources": knowledge.get_articles(tn.db, ["LAW_MPA:제59조", "ADM_3084:제53조"])}, tn.rid))
        if "authority_pending" in tn.st.get("flags", []):  # 징계권자 결정 '아직': 단계를 바꾸지 않는다고 알린다(2026-12-13)
            tn.st["flags"] = [f for f in tn.st["flags"] if f != "authority_pending"]
            tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {"text": C.AUTHORITY_PENDING}, tn.rid))
        if after == "warning_withdrawn":  # 7단계 서면경고 철회(2026-12-13 사용자 요청): 경고장 없이 종결(보관)
            from ..retrieval import knowledge  # noqa: PLC0415
            tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {"text": C.WARNING_WITHDRAWN,
                                                                     "sources": knowledge.get_articles(tn.db, ["LAW_APA:제27조의2", "ADM_3084:제21조"])}, tn.rid))
        if after == "deferral_limit":  # 7단계 유예: 대상(장교·준사관·부사관의 근신·견책)이 아니면 조문과 함께 안내(2026-12-06)
            from ..retrieval import knowledge  # noqa: PLC0415
            tn.note = late.deferral_limit_note(tn.case)
            if tn.note:
                tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {"level": "warning", "procedural": True, "text": tn.note,
                                                                         "sources": knowledge.get_articles(tn.db, ["DEC_MDD:제21조"])}, tn.rid))
        if after == "gender_check":  # 성범죄·성희롱 사건: 피해자와 같은 성별 위원 3분의 1 이상(징계령 제5조③, 2026-12-06)
            from ..retrieval import knowledge  # noqa: PLC0415
            gnote = late.gender_composition_note(tn.case)
            if gnote:
                tn.note, bad = gnote
                tn.payload = {"level": "warning" if bad else "info", "text": tn.note, "sources": knowledge.get_articles(tn.db, ["DEC_MDD:제5조"])}
                if bad:
                    tn.payload.update({"procedural": True, "highlight": ["위원회 구성에 위법 소지"]})
                tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", tn.payload, tn.rid))
        if after == "recusal_advice":  # 6단계 제척 사유(훈령 제30조①)에 해당하는 위원 → 조문 원문과 함께 제외 안내(2026-12-05)
            from ..retrieval import knowledge  # noqa: PLC0415
            tn.note = tn.st.pop("recusal_note", "")
            tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {"level": "warning", "procedural": True, "text": tn.note,
                                                                     "highlight": late.recusal_highlights(tn.note),
                                                                     "sources": knowledge.get_articles(tn.db, ["ADM_3084:제30조", "LAW_MPA:제58조의3"])}, tn.rid))
        if after == "recusal_check":  # 제척 사유를 정하지 못한 답 → 조문 원문(훈령 제30조·군인사법 제58조의3)을 보여 주고 되묻는다
            from ..retrieval import knowledge  # noqa: PLC0415
            tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {"text": C.RECUSAL_CHECK_NOTE,
                                                                     "sources": knowledge.get_articles(tn.db, ["ADM_3084:제30조", "LAW_MPA:제58조의3"])}, tn.rid))
        if tn.step in (5, 6) and any(c["path"].endswith("/recusal") for c in tn.res.changes):
            short = late.recusal_shortfall(tn.case)  # 제척 등을 빼면 제5조 구성 인원에 못 미치는지(2026-12-05 사용자 요청)
            if short:
                from ..retrieval import knowledge  # noqa: PLC0415
                tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {"level": "warning", "procedural": True, "text": short,
                                                                         "highlight": [short.split(". ")[0]] if "못 미쳐요" in short else [],
                                                                         "sources": knowledge.get_articles(tn.db, late.MEMBER_SOURCES)}, tn.rid))
        if after == "change_note":  # 4단계 달라진 점: 이미 적힌 값이거나 문장을 바꾸지 못했음을 알린다
            tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {"text": tn.st.pop("change_note", "")}, tn.rid))
        if after == "tally_cmp":  # 의결 결과는 사용자가 말한 값 그대로. 참고 집계와 다르면 다르다고만 알린다(대본 5~10 §3)
            tn.out += _tally_diff(tn.db, tn.case, tn.step, tn.rid)
        if tn.slot and tn.slot != "done":
            tn.out += _advice_msgs(tn.db, tn.case, tn.step, tn.slot, tn.st, tn.rid)
    elif after == "victim_kept":  # 8단계: 3단계에서 정한 결과 통보 희망을 확인만 함
        tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {"text": C.VICTIM_KEPT}, tn.rid))
    elif (tn.ftext or tn.lost) and not tn.follow and not tn.qtext and not tn.flagged and not any(m["type"] == "notice" for m in tn.out) and tn.cur.slot not in ("confirm_snapshot", "done"):
        tn.follow = _unread_ask(tn.cur, tn.case, tn.st, tn.ftext or tn.text)
    guessed = tn.st.pop("guessed_fix", None)
    if guessed:  # 짐작으로 말해 넣지 않은 고침: 무엇을 넣지 않았는지 알린다(2026-12-07 3차 점검)
        tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice",
                        {"text": C.GUESS_SKIPPED.format(t=" ".join(x.rstrip(" .") for x in guessed))}, tn.rid))
    if tn.st.pop("do_snapshot", False):
        snap = case_svc.create_allegation_snapshot(tn.db, tn.case["id"], tn.case["revision"])
        tn.case = _fresh(tn.db, tn.case["id"])
        tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "applied", {"text": C.SNAPSHOT_DONE.format(v=snap.get("version", 1)), "changes": []}, tn.rid))


def _turn_next(tn: _Turn):
    """질문 답변·같은 질문 되풀이·다음 질문 또는 단계 마무리. 끝까지 처리했으면 보낼 메시지 목록을 돌려주고, 아니면 None(다음 단계로)."""
    # 질문 답변(법적 판단은 보류)
    if tn.qtext:
        tn.out.append(_answer_msg(tn.db, tn.case, tn.step, tn.qtext, tn.rid, tn.can_summarize, tn.search_q))
    # 같은 질문의 되풀이(2026-12-13 사용자 요청): 두 번째는 다른 방법을 함께 안내하고, 세 번째는 묻지 않고 '모름'으로 두고 넘어간다
    # 규정 질문을 하거나 무언가 반영됐으면 못 알아들은 것이 아니다
    changed = bool(tn.qtext) or _fresh(tn.db, tn.case["id"])["revision"] != tn.rev0 or _heard_part(tn.pend_was, tn.st)
    if tn.follow:
        guard = _reask(tn.db, tn.case, tn.step, tn.st, plan.Question(tn.slot or tn.cur.slot, tn.follow, act_id=tn.cur.act_id), changed, tn.rid, tn.u["id"])
        tn.out += guard[0]
        if guard[0] and tn.follow.startswith(C.NOTHING):  # 안내에서 이미 못 알아들었다고 말했으니 질문 앞의 같은 말은 뺀다
            tn.follow = tn.follow[len(C.NOTHING):].strip()
        if guard[1]:
            tn.case, tn.follow = _fresh(tn.db, tn.case["id"]), None
    # 다음 질문 또는 단계 마무리
    if tn.follow:
        tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "question", {"slot": tn.slot or "", "text": tn.follow, "act_id": tn.cur.act_id}, tn.rid))
    else:
        if not tn.st.get("pending"):
            auto, tn.case = _auto_surcharge(tn.db, tn.case, tn.step, tn.rid, tn.u["id"])
            tn.out += auto
        tn.nq = _current(tn.case, tn.step, tn.st)
        if tn.nq and not tn.st.get("pending"):
            guard = _reask(tn.db, tn.case, tn.step, tn.st, tn.nq, changed, tn.rid, tn.u["id"])
            tn.out += guard[0]
            if guard[1]:
                tn.case = _fresh(tn.db, tn.case["id"])
                tn.nq = _current(tn.case, tn.step, tn.st)
        if tn.nq:
            if tn.nq.act_id:
                tn.st["asked_acts"] = sorted(set(tn.st.get("asked_acts", [])) | {tn.nq.act_id})
            tn.out += _advice_msgs(tn.db, tn.case, tn.step, tn.nq.slot, tn.st, tn.rid)
            tn.out.append(_question_msg(tn.db, tn.case, tn.step, tn.nq, tn.rid))
        elif not tn.st.get("done"):
            tn.st["done"] = True
            tn.out += _advice_msgs(tn.db, tn.case, tn.step, "", tn.st, tn.rid, only_any=True)
            tn.out += _finish(tn.db, tn.case, tn.step, tn.rid, polish=True)
    _save(tn.db, tn.case["id"], tn.step, tn.st)
    return tn.out


_TURN_STAGES = (_turn_begin, _turn_gap, _turn_commands, _turn_pending, _turn_other, _turn_interpret, _turn_slot, _turn_settle, _turn_apply, _turn_next)


def _reask(db, case, step, st, q, changed: bool, rid, uid=None) -> tuple[list[dict], bool]:
    """같은 질문(칸·일)이 저장된 것 없이 다시 나오면 센다. 두 번째: 다른 방법 안내. 세 번째: 묻지 않고 '모름'으로 두고 넘어감
    (그 칸을 모름으로 둘 수 없으면 안내만). 앞서 반영한 내용은 건드리지 않는다. 돌려줌: (덧붙일 메시지, 넘어갔는지)."""
    key = f"{step}:{q.slot}:{q.act_id or ''}"
    if q.slot in _REASK_FREE:
        st.pop("reask", None)
        return [], False
    prev = st.get("reask") or {}
    n = prev.get("n", 0) + 1 if prev.get("key") == key and not changed else 0
    st["reask"] = {"key": key, "n": n}
    if n == 1:
        ex = _example(case, q.slot)
        return [_msg(db, case, step, "assistant", "notice", {"text": C.REASK_HELP.format(ex=f"(예: {ex})" if ex else "")}, rid)], False
    if n >= 2:
        items, fl = R.slot_items(q, case, st)  # '모르겠어요'라고 답했을 때와 같은 칸(모든 단계, 2027-01-01 사용자 결정)
        if not items and not fl:  # 비워 둘 수 없는 질문(무슨 일이 있었는지): 안내만 한다
            return [], False
        st["flags"] = sorted(set(st.get("flags", [])) | set(fl))
        st.pop("reask", None)
        dropped = st.pop("pending", None)  # 되묻던 일부 값(합계가 맞지 않는 표결 등)은 저장하지 않고 넘어간다
        _note_skipped(st, q)
        if items:
            A.apply_values(db, case, items, uid, source="skip")
        label = _slot_label(q.slot, items)
        if not label:  # 적을 칸이 없는 질문(더 반영할 사실): 넘어간다는 표시만 둔다(끝없는 되풀이 방지, 2026-12-15)
            return [_msg(db, case, step, "assistant", "notice", {"text": C.REASK_SKIP_MORE}, rid)], True
        first = label.split("·")[0]

        def eun(w: str) -> str:
            w = re.sub(r"\([^)]*\)$", "", w)  # '징계권자(직위)'의 조사는 괄호 앞 낱말에 맞춘다
            return A_.josa(w, "은/는")[len(w):]
        text = C.REASK_SKIP.format(label=label, eun=eun(label), first=first, eun1=eun(first), kept=C.REASK_DROPPED if dropped else C.REASK_KEPT)
        return [_msg(db, case, step, "assistant", "notice", {"text": text}, rid)], True
    return [], False


def _edit_target_act(case: dict, step: int, st: dict, cmd) -> dict | None:
    acts = case["acts"]
    if cmd.nth:
        return next((a for a in acts if a["position"] == cmd.nth), None)
    if len(acts) == 1:
        return acts[0]
    cur = _current(case, step, st)
    return _act(case, cur.act_id) if cur and cur.act_id else None


def _swap_phrase(db, case, step, st, cmd, u, rid) -> list[dict] | None:
    """행위 기록(내용·실제 말·행동·상대방·장소 등) 속 구절 old를 new로 바꾼다(2026-12-13 사용자 점검: 4단계
    '‘소령 김한솔’을 ‘중령 정민영, 소령 김한솔’로 바꿔줘'가 반영되지 않음). 구절이 기록에 없으면 None(보통 답으로 읽음)."""
    acts = [a for a in case["acts"] if cmd.nth is None or a["position"] == cmd.nth]
    items = []
    for a in acts:
        for k, cell in (a.get("fields") or {}).items():
            v = (cell or {}).get("value")
            if k in _SWAP_SKIP or (cell or {}).get("knowledge_state") != "known" or not isinstance(v, str) or cmd.label not in v:
                continue
            items.append(_it(_ap(a["id"], k), RV.swap(v, cmd.label, cmd.value)))
    if not items:
        return None
    cq = _current(case, step, st) if step == 4 else None
    if cq is not None and cq.slot == "change":
        items.append(_it("/case/allegation_change", "changed"))  # 달라진 점 질문에서 행위 내용을 고쳤다
    res = A.apply_values(db, case, items, u["id"], source=A.said())
    case = _fresh(db, case["id"])
    payload = {"text": C.SWAPPED.format(old=cmd.label, new=cmd.value, ro=A_.josa(cmd.value, "으로/로")[len(cmd.value):]), "changes": _shown_changes(res.changes, step), "undo_message_id": u["id"]}
    pv = _preview(case, res.changes) if step <= 4 else None
    if pv:
        payload.update(preview=pv, preview_head=C.PREVIEW)
    out = [_msg(db, case, step, "assistant", "applied", payload, rid)] + _sentence_gap(db, case, step, st, res, rid, ask=True)
    nq = _current(case, step, st)
    if nq:
        out.append(_question_msg(db, case, step, nq, rid, lead=C.BACK_TO))
    _save(db, case["id"], step, st)
    return out


def _edit(db, case, step, st, cmd, text, extractor, u, rid) -> list[dict] | None:
    """말로 고치기·지우기. 처리하지 못하면 None(보통 답으로 읽는다)."""
    out: list[dict] = []
    path = None
    act = None
    if cmd.kind == "swap":
        return _swap_phrase(db, case, step, st, cmd, u, rid)
    if cmd.scope == "act" and cmd.kind != "drop_act" and _CHANGER.get() is not None:
        cq = _current(case, step, st)
        if cq is not None and cq.slot == "change":
            return None  # '달라진 점' 질문의 고치기 말은 그 질문의 처리기(AI가 읽고 코드가 검증, 문장·'변경 있음' 함께)가 맡는다
    if cmd.scope == "act" or cmd.kind == "drop_act":
        act = _edit_target_act(case, step, st, cmd)
        if not act:
            if not case["acts"]:
                return None
            cq = _current(case, step, st)
            if cq is not None and cq.slot == "change":  # '달라진 점' 질문에서는 그 질문의 읽기(규칙·AI, 어느 일인지 가림)에 맡긴다
                return None
            return [_msg(db, case, step, "assistant", "notice", {"text": C.EDIT_WHICH.format(label=cmd.label)}, rid)]
    if cmd.kind == "set":
        cmd = _without_old_side(case, act, cmd)
    if cmd.kind == "drop_act":
        A.archive_act(db, case, act["id"], u["id"], source=A.said())
        case = _fresh(db, case["id"])
        out.append(_msg(db, case, step, "assistant", "applied", {"text": C.DROPPED.format(nth=C.NTH.get(cmd.nth, f"{cmd.nth}번째")),
                                                                  "changes": [], "undo_message_id": u["id"]}, rid))
    elif cmd.kind == "clear":
        paths = ([_ap(act["id"], k) for k in ("date_mode", "date_exact", "date_start", "date_end", "date_text", "time_text")]
                 if cmd.key == "when" else [_ap(act["id"], cmd.key) if act else f"/{cmd.scope}/{cmd.key}"])
        res = A.clear_values(db, case, paths, u["id"], source=A.said())
        if not res.changes:
            return [_msg(db, case, step, "assistant", "notice", {"text": C.EDIT_EMPTY.format(label=cmd.label)}, rid)]
        case = _fresh(db, case["id"])
        out.append(_msg(db, case, step, "assistant", "applied", {"text": C.CLEARED.format(label=A_.josa(cmd.label, "을/를")),
                                                                  "changes": res.changes, "undo_message_id": u["id"]}, rid))
    else:  # set
        if act and cmd.key in ED._ACT_SLOT:
            slot = ED._ACT_SLOT[cmd.key]
            if cmd.key == "when":  # 일시는 통째로 다시 받는다
                st.pop("pending", None)
            items, _c, follow, _f = _answer(slot, plan.Question(slot, "", None, act["id"]), case, cmd.value, st, extractor)
            if follow and not items:
                _save(db, case["id"], step, st)
                return [_msg(db, case, step, "assistant", "question", {"slot": slot, "text": follow, "act_id": act["id"]}, rid)]
            if cmd.key == "count_text" and plan.val(act["fields"], "count_text") is None:  # 행위 글에 적힌 횟수가 하나면 그것을 고친다(2027-01-01)
                items = RV.read(case, f"횟수는 {cmd.value}", act["position"]).items or items
        elif cmd.ftype in ("date", "datetime"):
            v, follow, _src = late._resolve_dt("edit", cmd.value, st, need_time=cmd.ftype == "datetime")
            st.pop("pending", None)
            if not v:
                return [_msg(db, case, step, "assistant", "notice", {"text": C.EDIT_DATE}, rid)]
            items = [_it(f"/{cmd.scope}/{cmd.key}", v)]
        else:
            path = _ap(act["id"], cmd.key) if act else f"/{cmd.scope}/{cmd.key}"
            items = [_it(path, cmd.value.strip() if cmd.key == "act_sentence" else clean(cmd.value))]  # 직접 고친 문장은 그대로
        if not items:
            return None
        cq = _current(case, step, st) if step == 4 else None
        if cq is not None and cq.slot == "change" and act is not None:
            items = items + [_it("/case/allegation_change", "changed")]  # 달라진 점 질문에서 행위 내용을 고쳤다
        items = _cite_duty_items(db, case, items)
        res = A.apply_values(db, case, items, u["id"], source=A.said())
        case = _fresh(db, case["id"])
        fixed = [c for c in res.changes if c["old"] not in (None, "") and c["old"] != c["new"]]
        payload = {"text": _ack(res.changes, fixed, st), "changes": _shown_changes(res.changes, step), "undo_message_id": u["id"]}
        pv = _preview(case, res.changes) if step <= 4 else None
        if pv:
            payload.update(preview=pv, preview_head=C.PREVIEW)
        out.append(_msg(db, case, step, "assistant", "applied", payload, rid))
        out += _sentence_gap(db, case, step, st, res, rid, ask=True)
    case = _fresh(db, case["id"])
    nq = _current(case, step, st)
    if nq:
        out.append(_question_msg(db, case, step, nq, rid, lead=C.BACK_TO))
    _save(db, case["id"], step, st)
    return out


def _cancel(db: Database, case: dict, step: int, rid) -> list[dict]:
    mid = A.last_undoable(db, case["id"], step)
    if not mid:
        out = [_msg(db, case, step, "assistant", "notice", {"text": C.NOTHING_TO_UNDO}, rid)]
    else:
        try:
            A.undo(db, case["id"], mid, case["revision"])
        except ApiError as e:
            if e.status != 409:
                raise
            return [_msg(db, case, step, "assistant", "notice", {"level": "warning", "text": e.message}, rid)]
        case = _fresh(db, case["id"])
        out = [_msg(db, case, step, "assistant", "applied", {"text": C.UNDONE, "changes": []}, rid)]
    return out + reask(db, _fresh(db, case["id"]), step, rid)


def reask(db: Database, case: dict, step: int, rid, recommender=None) -> list[dict]:
    """되돌리기 뒤 지금 물을 것을 다시 묻는다(되돌린 칸이 비면 그 질문이 다시 나온다)."""
    _RECOMMENDER.set(recommender)
    _DB.set(db)
    st = _state(db, case["id"], step)
    st.pop("pending", None)
    st.pop("correcting", None)
    q = _current(case, step, st)
    out = []
    if q:
        st.pop("done", None)
        out.append(_question_msg(db, case, step, q, rid))
    _save(db, case["id"], step, st)
    return out


def _prev_question(db, case_id: str) -> str | None:
    """바로 앞의 규정 질문(최근 메시지 8개 안). 그사이 다른 답(사실 입력)이 끼어 있어도 질문만 본다."""
    from ..domain.util import loads  # noqa: PLC0415
    for r in db.q("SELECT payload_json FROM chat_messages WHERE case_id = ? ORDER BY rowid DESC LIMIT 8", (case_id,)):
        p = loads(r["payload_json"]) or {}
        if p.get("status") in ("cited", "withheld") and p.get("question"):
            # 사용자가 한 말 그대로 돌려준다(합친 검색어가 아님 → 이어 묻기가 계속 쌓이지 않음, 2026-12-02).
            # 앞 질문이 이어 묻기였으면 그 바탕 질문을 쓴다('징계시효는?' → '병사는요?' → '간부는요?'도 징계시효로 찾음).
            return (p.get("follow_up_of") if p.get("search_question") else None) or p["question"]
    return None


def _answer_msg(db, case, step, qtext, rid, can_summarize: bool = False, search_query: str = "") -> dict:
    from ..services import procedure  # noqa: PLC0415
    from ..services.conversation import _procedure_q, _related_articles  # noqa: PLC0415
    def guided():
        b = procedure.briefing(case, step)
        return _msg(db, case, step, "assistant", "answer", {"status": "guided", "question": qtext, "text": b["purpose"] + " " + C.GUIDED,
                                                            "tasks": b["tasks"]}, rid)
    if _procedure_q(db, qtext):  # 지금 단계에서 할 일만 묻는 말. 주제가 있는 질문은 아래 근거 검색으로 간다(2026-12-06)
        return guided()
    from ..retrieval import answer, rerank, semantic, terms  # noqa: PLC0415
    prev = _prev_question(db, case["id"])
    joined = answer.follow_up(prev, qtext)  # 이어 묻기: 짧은 후속 질문은 앞 질문과 합쳐 찾는다
    on_date = _act_date(case)  # 행위일에 시행 중인 조문(없으면 오늘). 화면에 기준일을 함께 보인다.
    # AI가 고른 핵심어(원문 구절)는 문장 앞에 붙여 무게를 더한다. 핵심어만으로 찾으면 문장의 다른 뜻('승인은 누가')을 잃는다(실측).
    query = joined or (f"{search_query} {qtext}" if search_query else qtext)
    # 의미 검색 모델이 있으면 혼합 검색, 재정렬 모델이 있으면 상위 후보를 다시 줄 세운다
    sources = answer.find_sources(db, query, on_date=on_date, semantic=semantic.get(), rerank=rerank.get())
    if search_query and not joined:
        joined = search_query
    if sources:  # 사용자가 확인한 해석 메모(조문 원문 아님)를 근거 끝에 붙인다(2026-12-02 사용자 요청)
        from ..retrieval import notes  # noqa: PLC0415
        sources = sources + notes.for_sources(db, sources)
    extra = ({"search_question": joined, "follow_up_of": prev} if joined != search_query else {"search_question": joined, "search_keywords": True}) if joined else {}
    if on_date:
        extra["on_date"] = {"date": on_date, "basis": "행위일"}
    if sources:  # 근거 인용 답변(RAG 검색 단계). 답하는 문장 강조는 별도 요청(/messages/{id}/highlight)으로 만든다.
        from ..retrieval import precedents  # noqa: PLC0415
        # 참고 판례(사용자 제공 정리): 근거(sources)와 따로 두어 AI 강조·설명이 판례 요지를 원문처럼 쓰지 않게 한다.
        precs = precedents.for_question(f"{query} {qtext}", sources)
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
