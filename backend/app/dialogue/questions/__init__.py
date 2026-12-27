"""질문 정의 모음: 이름 → 정의(2026-12-27 질문 단위 재편).

`of(slot)`으로 성질을 읽는다. 등록되지 않은 이름(예전 판이 저장한 대화의 질문 등)은 성질이 모두 꺼진 빈 정의를 돌려준다 —
사용자의 턴을 오류로 끝내지 않기 위해서다. 코드가 만드는 이름이 모두 등록돼 있는지는 시험(test_question_registry)이 본다.
"""
from __future__ import annotations

from . import flow, step1, step2, step3, step4, step5, step6, step7, step8, step9_10
from .spec import QuestionSpec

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
