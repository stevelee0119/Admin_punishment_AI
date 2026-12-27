"""질문 정의 모음: 이름 → 정의(2026-12-27 질문 단위 재편).

`of(slot)`으로 성질을 읽는다. 등록되지 않은 이름(예전 판이 저장한 대화의 질문 등)은 성질이 모두 꺼진 빈 정의를 돌려준다 —
사용자의 턴을 오류로 끝내지 않기 위해서다. 코드가 만드는 이름이 모두 등록돼 있는지는 시험(test_question_registry)이 본다.
"""
from __future__ import annotations

from dataclasses import replace

from ..engine_text import _it
from ..late import _cf, spoken_period
from . import flow, step1, step2, step3, step4, step5, step6, step7, step8, step9_10
from .common_late import recount_members
from .spec import Answer, AnswerCtx, QuestionSpec  # noqa: F401

_MODULES = (step1, step2, step3, step4, step5, step6, step7, step8, step9_10, flow)


def _collect() -> dict[str, QuestionSpec]:
    out: dict[str, QuestionSpec] = {}
    for m in _MODULES:
        for s in m.SPECS:
            if s.slot in out:
                raise ValueError(f"질문 이름이 두 번 정의됨: {s.slot}")
            out[s.slot] = s
    return out


QUESTIONS: dict[str, QuestionSpec] = _collect()


def spec(slot: str) -> QuestionSpec:
    """등록된 정의. 없는 이름은 KeyError."""
    return QUESTIONS[slot]


def of(slot: str | None) -> QuestionSpec:
    """성질을 읽을 때: 등록되지 않은 이름은 빈 정의."""
    return QUESTIONS.get(slot) or QuestionSpec(slot or "")


def ordered(prop: str) -> tuple[str, ...]:
    """순번이 있는 성질(reread)의 질문 이름을 순번대로."""
    return tuple(s.slot for s in sorted((s for s in QUESTIONS.values() if getattr(s, prop) is not None), key=lambda s: getattr(s, prop)))


def read_answer(c: AnswerCtx) -> Answer:
    """지금 질문의 답 읽기(5~10단계 — 1~4단계는 과제 4에서 옮긴다). 질문과 무관한 앞 처리 뒤에 그 질문의 읽기 함수를 부른다."""
    sp = of(c.slot)
    if sp.period_words:
        c = replace(c, text=spoken_period(c.text))
    if sp.recount:
        again = recount_members(c.case, c.text)
        if again is not None:
            return again
    return sp.read(c) if sp.read else Answer([], [], None, [])


def answer(slot: str, q, case: dict, text: str, st: dict, extractor=None) -> Answer:
    """read_answer를 인수를 늘어놓아 부르는 앞면."""
    return read_answer(AnswerCtx(slot, q, case, text, st, extractor))


def unknown_items(q, case: dict, st: dict) -> tuple[list[dict], list[str]]:
    """'모르겠어요': 그 칸을 '모름'으로 두거나 건너뛰기 표시를 해서 같은 질문을 반복하지 않는다."""
    sp = of(q.slot)
    if callable(sp.unknown):
        return sp.unknown(q, case, st)
    if sp.unknown:
        return [_it(f"/case/{k}", None, "unknown") for k in sp.unknown if not _cf(case, k)] or [_it(f"/case/{sp.unknown[0]}", None, "unknown")], []
    return [], list(sp.unknown_flags)
