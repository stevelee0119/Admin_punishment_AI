"""질문 정의 모음: 이름 → 정의(2026-12-27 질문 단위 재편).

`of(slot)`으로 성질을 읽는다. 등록되지 않은 이름(예전 판이 저장한 대화의 질문 등)은 성질이 모두 꺼진 빈 정의를 돌려준다 —
사용자의 턴을 오류로 끝내지 않기 위해서다. 코드가 만드는 이름이 모두 등록돼 있는지는 시험(test_question_registry)이 본다.
"""
from __future__ import annotations

import copy
from dataclasses import replace

from ...domain.casefields import case_value
from ...domain import fields as F
from .. import copy as C
from .. import shape as SH
from .. import when
from ..cells import Question
from ..read_base import _ap
from ..engine_slots import _FILLER, strip_filler
from ..engine_text import _bare, _it
from ..late import spoken_period
from . import act_details, ask, flow, step1, step2, step3, step4, step5, step6, step7, step8, step9_10  # noqa: F401
from .common_late import recount_members
from .registry import QUESTIONS, of, spec  # noqa: F401
from .spec import Answer, AnswerCtx, Claim, QuestionSpec, ans  # noqa: F401
from .step1 import only_count

_MODULES = (step1, step2, step3, step4, step5, step6, step7, step8, step9_10, flow)


def _collect() -> dict[str, QuestionSpec]:
    out: dict[str, QuestionSpec] = {}
    for m in _MODULES:
        for s in m.SPECS:
            if s.slot in out:
                raise ValueError(f"질문 이름이 두 번 정의됨: {s.slot}")
            out[s.slot] = s
    return out


QUESTIONS.update(_collect())

# 단계 → 그 단계의 질문 순서 함수
ORDER = {1: step1.order, 2: step2.order, 3: step3.order, 4: step4.order, 5: step5.order, 6: step6.order, 7: step7.order, 8: step8.order,
         9: step9_10.order_9, 10: step9_10.order_10}


def next_question(case: dict, step: int, state: dict) -> Question | None:
    """사건 정보를 보고 '다음에 물을 것' 하나를 정한다(빈 칸만, 한 번에 하나). 없으면 None.
    값이 이미 기록된 칸(known·explicitly_none·unknown)은 다시 묻지 않는다. 대화 상태(state)의 flags·asked_acts도 본다."""
    order = ORDER.get(step)
    return order(case, state) if order else None


def ordered(prop: str) -> tuple[str, ...]:
    """순번이 있는 성질(reread)의 질문 이름을 순번대로."""
    return tuple(s.slot for s in sorted((s for s in QUESTIONS.values() if getattr(s, prop) is not None), key=lambda s: getattr(s, prop)))


def read_answer(c: AnswerCtx) -> Answer:
    """지금 질문의 답 읽기: 질문과 무관한 앞 처리 뒤에 그 질문의 읽기 함수(정의의 read)를 부른다.
    돌려줌: 사건 정보에 넣을 값, AI 후보, 되물을 말, 단계 상태 표시."""
    sp = of(c.slot)
    text, extractor = c.text, c.extractor
    if _FILLER.match((text or "").strip()) and not sp.takes_filler:
        # 군말만 한 답('음', '어…', '글쎄요')은 어느 칸에도 값으로 적지 않는다(2026-12-13 실측: '음'이 경위·횟수로 저장됨)
        return ans([], C.NOTHING + " " + (c.q.text or C.ASK.get(c.slot, "")))
    # 말머리 군말('음 …', '어 그러니까 …')은 값이 아니다: 뒤에 내용이 있으면 떼고 읽는다(2026-12-14 감사: '음 항고 기간이 …'을
    # 딴말로 보아 버림, '어 그러니까 후임한테 …'가 혐의사실 문장에 남음). 군말 낱말은 _FILLER와 같은 감탄·망설임 소리만.
    said, text = text, strip_filler(text)
    if text != said:  # AI·규칙 추출 후보의 위치(source_start)는 원래 말 기준으로 검증되므로 추출기에는 원래 말을 준다
        _base_ex = extractor

        def extractor(t, cs, spec, _b=_base_ex, _s=said, _t=text):  # noqa: E306
            return _b(_s if t == _t else t, cs, spec)
    if sp.late and SH.muses(_bare(text)):
        # 5~10단계: 기억을 더듬는 혼잣말('어디로 보내더라… 지난번엔 어디였지')은 칸 규칙으로 읽지 않는다 — 읽은 것 없음으로 넘겨
        # AI 자리 고르기(딴말이면 저장 없이 기다림)·그 말을 짚는 되묻기가 받는다(2026-12-14 세트 8 개발)
        return ans()
    if sp.period_words:
        text = spoken_period(text)
    if sp.recount:
        again = recount_members(c.case, text)
        if again is not None:
            return again
    if sp.spoken_digits:
        text = when.spoken_to_digits(text)  # '오후 두시에' → '오후 2시에'(시각으로 읽고 행위 문장에서는 뺀다, 2026-12-05)
    c = replace(c, text=text, extractor=extractor, again=answer)
    if sp.not_a_count:
        counted = only_count(c)
        if counted is not None:
            return counted
    return sp.read(c) if sp.read else ans()


def answer(slot: str, q, case: dict, text: str, st: dict, extractor=None, db=None) -> Answer:
    """read_answer를 인수를 늘어놓아 부르는 앞면. db는 지금 질문의 답을 읽을 때만 넘긴다(설정 값을 함께 보는 질문이 쓴다)."""
    return read_answer(AnswerCtx(slot, q, case, text, st, extractor, db))


def try_answer(slot: str, q, case: dict, text: str, st: dict) -> Answer | None:
    """규칙만으로 미리 읽어 본다(AI 추출 없음, 대화 상태는 사본). 읽다가 실패하면 None — 미리 읽기는 대화를 막지 않는다."""
    try:
        return answer(slot, q, case, text, copy.deepcopy(st), lambda *_a, **_k: [])
    except Exception:  # noqa: BLE001
        return None


def claim(q, case: dict, text: str, st: dict, db=None) -> Claim | None:
    """그 질문이 일반 읽기보다 먼저 직접 받는 답(정의의 claim). 그런 질문이 아니거나 해당 없으면 None."""
    sp = of(q.slot)
    return sp.claim(AnswerCtx(q.slot, q, case, text, st, None, db)) if sp.claim else None


def unknown_items(q, case: dict, st: dict) -> tuple[list[dict], list[str]]:
    """'모르겠어요': 그 칸을 '모름'으로 두거나 건너뛰기 표시를 해서 같은 질문을 반복하지 않는다.
    그 질문이 채우는 칸을 알아볼 때도 이것을 쓴다(질문 → 칸 표를 따로 두지 않는다)."""
    sp = of(q.slot)
    if callable(sp.unknown):
        return sp.unknown(q, case, st)
    if sp.unknown:
        def path(k: str) -> str:
            return k if k.startswith("/") else f"/case/{k}"
        return [_it(path(k), None, "unknown") for k in sp.unknown if k.startswith("/") or not case_value(case, k)] or [_it(path(sp.unknown[0]), None, "unknown")], []
    if sp.unknown_act and q.act_id:
        return [_it(_ap(q.act_id, sp.unknown_act), None, "unknown")], []
    return [], list(sp.unknown_flags)


def said_unknown(q, case: dict, st: dict, text: str, pend: dict) -> tuple[list[dict], list[str]]:
    """사용자가 지금 질문에 모른다고 답했을 때(같은 질문을 되풀이해 넘어갈 때도 같다) 넣을 값과 표시. 그 질문의 특례(정의의 unknown_said)가 먼저, 없거나 해당 없으면 unknown_items."""
    sp = of(q.slot)
    got = sp.unknown_said(AnswerCtx(q.slot, q, case, text, st), pend) if sp.unknown_said else None
    return got if got is not None else unknown_items(q, case, st)


def half_heard(slot: str, st: dict) -> str:
    """그 질문에서 일부만 들어 아직 적지 못한 말(없으면 빈 글)."""
    key = of(slot).half_key
    return (st.get(key) or "").strip() if key else ""


def late_question(case: dict, st: dict, text: str) -> "Question | None":
    """'모름'으로 둔 칸의 값을 나중에 말했으면 그 값을 물었던 질문. 아니면 None."""
    return next((Question(sp.slot, "") for sp in QUESTIONS.values() if sp.late_said and sp.late_said(case, st, text)), None)


def note_skipped(st: dict, slot: str) -> None:
    """'모름'으로 두고 넘어간 5~10단계 질문을 적어 둔다 — 나중에 '표결은 …'처럼 말하면 그 질문의 답으로 읽는다(turn_open._back_to_skipped)."""
    if of(slot).late:
        st["skipped"] = [*(s for s in st.get("skipped", []) if s != slot), slot]


def names(q, case: dict, st: dict) -> list[str]:
    """그 질문을 부르는 이름: 정의에 적은 이름(topic), 없으면 채우는 칸들의 이름."""
    return [of(q.slot).topic] if of(q.slot).topic else labels(q, case, st)


def labels(q, case: dict, st: dict) -> list[str]:
    """그 질문이 채우는 칸들의 이름(domain.fields). 새 항목을 만드는 질문은 그 항목 종류의 칸 이름."""
    try:
        labs = F.field_labels([i["path"] for i in unknown_items(q, case, st)[0]])
    except Exception:  # noqa: BLE001
        labs = []
    creates = of(q.slot).creates
    if not labs and creates:
        labs = [sp.label for sp in F.FIELDS.values() if sp.scope == creates]
    return labs
