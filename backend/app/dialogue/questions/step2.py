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
from .. import charges as CH
from ..cells import Question, rec, val
from .ask import _act_prefix, _q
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


# 징계부가금(군인사법 제56조의2) 관련 낱말: 금전·물품·향응 등 재산상 이익의 취득·제공, 공금 횡령·유용
_SURCHARGE_WORDS = re.compile(r"금품|향응|공금|횡령|유용|뇌물|재산상\s*이익|제56조의2|" + CH.MONEY_RECEIPT)


def surcharge_guess(case: dict) -> tuple[str, str]:
    """징계부가금 대상 여부를 묻지 않고 혐의사실·징계건명에 금품·공금 관련 낱말이 있는지로 정한다(2026-12-05 사용자 결정).
    법적 적용 판단이 아니라 낱말 확인이므로 반영 메시지로 알리고 사용자가 고칠 수 있다. (값, 찾은 낱말)."""
    for a in case["acts"]:
        f = a["fields"]
        for k in ("charge_category", "content", "specific", "title"):
            m = _SURCHARGE_WORDS.search(val(f, k) or "")
            if m:
                return "yes", m.group(0)
    return "no", ""


def order(case: dict, state: dict) -> Question | None:
    """2단계: 일마다 의무 조항, 이어서 일마다 징계건명. 빈 칸만, 한 번에 하나."""
    acts = case["acts"]
    flags = set(state.get("flags", []))
    # 의무 조항 추천은 징계건명 선정 직전에 한다(2026-12-05 사용자 결정, 예전에는 4단계).
    for a in acts:
        if not rec(a["fields"], "duty_basis"):
            return _q("duty", None, a, _act_prefix(case, a) if len(acts) > 1 and "duty_all" not in flags else "")
    for a in acts:
        if not rec(a["fields"], "charge_category"):
            return _q("charge", None, a, _act_prefix(case, a))
    # '조사로 확인할 점'·'현장 목격자' 질문은 묻지 않는다(2026-12-05 사용자 결정: 관련자별 조사 질문 추천 기능이 없음).
    # 피해자·목격자는 행위 문장에 '피해자 A'처럼 나오면 그대로 등록된다(engine._act_items).
    # 징계부가금 대상 여부도 묻지 않고 혐의사실·징계건명의 낱말로 정한다(surcharge_guess, engine._auto_surcharge).
    return None


SPECS = (
    Q("duty", one_field=True, steps=(2,), why_from="s04_allegation", reread=10, read=read_duty, unknown_act="duty_basis"),
    Q("charge", one_field=True, steps=(2,), guide="s02_narrative", reread=11, read=read_charge, unknown_act="charge_category"),
)
