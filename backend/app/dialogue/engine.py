"""대화 엔진(1~4단계): 단계 시작 안내 → 질문 → 문장 답을 바로 반영 → 유의사항 → 다음 질문 → 단계 마무리.

메시지 종류(payload에 화면용 text 포함): user_text · intro · question · applied · advice · answer · notice · step_done.
- 반영하지 않고 되묻는 경우: 어느 행위인지 모호(which_act), 연도 없음(year), 질문·가정 문장.
- 'AI가 고른 값'(extractor 후보)은 원문 근거 검증을 통과한 것만 쓴다. 규칙으로 정한 값(행위 나누기·연도 합치기·모름 등)은 사용자의 문장에서 직접 나온다.
- 법적 판단(시효·양정·적법성)은 하지 않는다.
"""
from __future__ import annotations

from ..domain import route
from ..repositories.db import Database
from ..services import procedure
from . import copy as C, intent as I, interpret as R, place as P, plan, structure as SU, trace as TR
from .engine_base import Extractor, _fresh, _save, _state
from .engine_ctx import _DB, _RECOMMENDER, _RECOMMEND_LATER
from .turn_answer import _turn_settle, _turn_slot
from .turn_apply import _turn_apply, _turn_next
from .turn_finish import _auto_surcharge, _finish, _prefill_from_settings
from .turn_interpret import _turn_interpret
from .turn_open import _turn_begin, _turn_commands, _turn_pending
from .turn_send import _advice_msgs, _msg, _question_msg
from .turn_state import _Turn

# 다른 모듈·시험이 이 모듈 이름으로 부르는 것(정의는 각 조각에 있다)
from . import apply as A  # noqa: F401
from .engine_base import _CANCEL, _FIX, _LABEL, _SURCHARGE_SAY  # noqa: F401
from .engine_ctx import _STRUCTURER, _act_clauses, _comma_conj, _split_acts  # noqa: F401
from .engine_interp import _act_date, _decides_later, _plain_answer, _read_wanted, _vet  # noqa: F401
from .read_common import _TOPIC, _rule_reads, _word_occurs  # noqa: F401
from .read_fix import _compound_head, _inline_fixes  # noqa: F401
from .read_topic import _REASON_SENT, _act_mentions, _np_mods, _topic_clauses, _topic_reading  # noqa: F401
from .engine_msgs import _WORD, _ack, _example, _show, _spoken, sort_acts_by_date  # noqa: F401
from .questions.step2 import _cites, _duty_statement, _picks  # noqa: F401
from .engine_public import _left_out  # noqa: F401
from .engine_read import _question_words, _victim_request_items  # noqa: F401
from .read_act import _act_items, _at_act_items, _reason_clause, _strip_when  # noqa: F401
from .read_base import _is_unknown, _split_question, normalize_input  # noqa: F401
from .read_change import _amount_change, _place_change  # noqa: F401
from .read_place import _loc  # noqa: F401
from .engine_text import _bare, _it  # noqa: F401
from .engine_slots import (  # noqa: F401
    _first_pick, _not_material_sentence, _tells_act, _violation_types, authority_choice, material_entries, strip_filler,
)
from .engine_text import _close_verb_go, _content_of, clean, close_connective, formal, record_sentence  # noqa: F401
from .turn_edit import reask  # noqa: F401
from .turn_finish import group_now, polish_now, recommend_now  # noqa: F401
from .turn_send import _answer_msg, _current, _prev_question, _rec_prompt, plan_ahead, recommend_jobs  # noqa: F401


# ---------- 공개 함수 ----------
def start_step(db: Database, case: dict, step: int, rid, recommender=None, recommend_later: bool = False) -> list[dict]:
    _RECOMMENDER.set(recommender)
    _RECOMMEND_LATER.set(recommend_later)
    _DB.set(db)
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
            kinder=None, changer=None, locator=None) -> list[dict]:
    """reader(말 해석기, P3)가 있으면 의도 판별(router)·자리 고르기(placer) 대신 한 번의 해석을 함께 쓴다.
    read_all: 규칙이 확신하는 말도 모두 AI에게 먼저 보인다('AI 먼저' 방식, 비교 측정용)."""
    tn = _Turn(
        db=db, case=case, step=step, text=text, extractor=extractor, rid=rid, can_summarize=can_summarize,
        router=router, placer=placer, reader=reader, read_all=read_all, read_wide=read_wide, structurer=structurer,
        polisher=polisher, recommender=recommender, polish_later=polish_later, kinder=kinder, changer=changer, locator=locator)
    for stage in _TURN_STAGES:  # 단계마다: 이 턴을 끝냈으면 보낼 메시지, 아니면 None
        sent = stage(tn)
        if sent is not None:
            return sent
    raise AssertionError("턴 처리 단계가 끝맺지 않았어요")


_TURN_STAGES = (_turn_begin, _turn_commands, _turn_pending, _turn_interpret, _turn_slot, _turn_settle, _turn_apply, _turn_next)
