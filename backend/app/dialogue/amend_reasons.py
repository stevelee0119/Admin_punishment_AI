"""'이유는·사유는'이라고만 부른 말이 가리킬 수 있는 항목(2027-01-01): 비위 동기인지 건의·유예의 사유인지 짐작하지 않는다."""
from __future__ import annotations

import re

from ..domain import fields as F
from . import cells, place as P, questions as QS, targets
from .amend_targets import _acts, _now
from .amend_words import _stems
from .read_topic import _cond_holds


def _said_with_answer(case: dict, st: dict, cur: cells.Question, rest: str) -> bool:
    """함께 말한 답의 사유인가('의결요구로 건의합니다. 사유는 …'), 또는 사유를 되묻는 중인가('제척·기피·회피 사유')."""
    rest = rest.strip(" .,!~")
    return bool((rest and not P.asks_wait(rest)) or st.get("pending") or re.search("|".join(F.GENERIC_WHY), cur.text))


def _asked_soon(case: dict, step: int, st: dict, cur: cells.Question) -> set[str]:
    """곧 물을 질문들이 채우는 칸의 경로."""
    return {i["path"] for q in targets.upcoming(case, step, st, cur) if _cond_holds(case, st, cur, "", getattr(q, "cond", None) or ())
            for i in targets.slot_items(q, case, st)[0]}


def _reasons(case: dict, step: int, st: dict, cur: cells.Question | None, mine: set[str], text: str, clause: str, value: tuple) -> list[str]:
    """'이유는·사유는'이라고만 부른 마디가 가리킬 수 있는 칸. 이름만으로는 비위 동기인지 건의·유예의 사유인지 가릴 수 없다(2027-01-01: 건의
    질문에서 비위 동기를 고쳐 말하면 의결불요구 사유로 저장되던 결함). 예전처럼 지금 질문의 답으로 둘 말이면 []."""
    spec = QS.of(cur.slot) if cur is not None else None
    if spec is None or spec.free or spec.own_fix:
        return []
    own = [t for t in F.REASONS if t in mine and not spec.new_act]
    if own or any(t in F.FIELDS and F.FIELDS[t].kind in ("text", "free") for t in mine):
        return own  # 지금 질문이 그 사유를 묻거나, 글을 그대로 받는 질문이다
    said, cue, old = value
    if not said or _said_with_answer(case, st, cur, text.replace(clause, "", 1)):
        return []
    now = {t: str(v) for t in F.REASONS for a in (_acts(case) if t.startswith("act/") else [None]) if (v := _now(t, case, a)[0]) is not None}
    if old:  # 'A가 아니라 B': A가 적힌 사유와 같은 말일 때만 그 사유를 고치는 말이다('사유는 군기교육이 아니라 …'는 아니다)
        return [t for t, v in now.items() if _stems(old) & _stems(v)]
    written = list(now)
    if not written or cue:
        return written
    soon = _asked_soon(case, step, st, cur)
    return written + [t for t in F.REASONS if t not in written and f"/{t}" in soon]
