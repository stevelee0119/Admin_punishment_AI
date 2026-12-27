"""2단계(의무 조항·징계건명 정리): 일마다 의무 조항 → 징계건명."""
from __future__ import annotations

import re

from ...inference.base import Candidate
from .. import cells as CL
from .. import copy as C
from ..engine_ctx import _act
from ..engine_read import _ap
from ..engine_slots import _BARE_NUMBER, _charge_items
from ..engine_text import _it, clean
from .spec import Answer, AnswerCtx, QuestionSpec as Q


def read_charge(c: AnswerCtx) -> Answer:
    q, case, text, st = c.q, c.case, c.text, c.st
    act = _act(case, q.act_id)
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    got, follow_c = _charge_items(case, act, text, st)
    items += got
    if follow_c:
        follow = follow_c  # 안내한 후보(가까운 공식 건명·낱말로 찾은 건명)는 _charge_items가 st["charge_near"]에 적는다
    elif got:
        st.pop("charge_near", None)
    return Answer(items, cands, follow, flags)


def read_duty(c: AnswerCtx) -> Answer:
    q, case, text = c.q, c.case, c.text
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    quotes = re.findall(r"[‘'“\"]([^’'”\"]{6,})[’'”\"]", text)
    todo = [a for a in case["acts"] if not CL.rec(a["fields"], "duty_basis")]
    if len(quotes) >= 2 and len(todo) >= 2:
        flags.append("duty_all")
        for a, qt in zip(todo, quotes):
            items.append(_it(_ap(a["id"], "duty_basis"), qt.strip()))
    elif _BARE_NUMBER.fullmatch(text):
        follow = C.DUTY_NO_OPTIONS  # 고를 추천 조항이 없는데 번호만 말하면 '1'을 의무 근거로 적지 않는다(2026-12-06 점검)
    else:
        items.append(_it(_ap(aid, "duty_basis"), (quotes[0] if quotes else clean(text)).strip()))
    return Answer(items, cands, follow, flags)


SPECS = (
    Q("duty", one_field=True, steps=(2,), why_from="s04_allegation", reread=10, read=read_duty, unknown_act="duty_basis"),
    Q("charge", one_field=True, steps=(2,), guide="s02_narrative", reread=11, read=read_charge, unknown_act="charge_category"),
)
