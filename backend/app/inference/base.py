"""InferenceService 어댑터 계약 (PRD §9.2).

AI 결과는 후보일 뿐이며 사건 DB에 직접 쓰지 않는다. 전이·문서 완료·파일 열기를 호출할 수 없다.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

INTENTS = ("facts", "correction", "question", "mixed", "ambiguous")


@dataclass
class Candidate:
    path: str  # 새 행위는 /acts/+/<field>
    value: str
    source_quote: str
    source_start: int
    source_end: int


@dataclass
class Extraction:
    intent: str
    candidates: list[Candidate] = field(default_factory=list)
    unanswered_fields: list[str] = field(default_factory=list)
    clarification: str | None = None
    question_text: str | None = None


@dataclass
class AdapterStatus:
    available: bool
    build_id: str
    kind: str  # kanana | mock | none
    reason: str | None = None


class InferenceAdapter(Protocol):
    def status(self) -> AdapterStatus: ...

    def extract(self, text: str, context: dict) -> Extraction: ...


class UnavailableAdapter:
    def __init__(self, reason: str):
        self._reason = reason

    def status(self) -> AdapterStatus:
        return AdapterStatus(False, "none", "none", self._reason)

    def extract(self, text: str, context: dict) -> Extraction:  # pragma: no cover - 호출 전 status로 거른다
        raise RuntimeError("inference unavailable")
