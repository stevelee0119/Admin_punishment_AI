"""질문 정의의 등록부: 이름 → 정의. 단계 모듈을 모두 불러온 뒤 questions/__init__이 채운다.
(질문 만들기 도우미 ask.py가 단계 모듈보다 먼저 불려도 정의를 찾을 수 있게 따로 둔다.)"""
from __future__ import annotations

from .spec import QuestionSpec

QUESTIONS: dict[str, QuestionSpec] = {}


def spec(slot: str) -> QuestionSpec:
    """등록된 정의. 없는 이름은 KeyError."""
    return QUESTIONS[slot]


def of(slot: str | None) -> QuestionSpec:
    """성질을 읽을 때: 등록되지 않은 이름은 빈 정의."""
    return QUESTIONS.get(slot) or QuestionSpec(slot or "")
