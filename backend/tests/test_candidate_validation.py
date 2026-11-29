"""AI 후보의 서버 측 검증(어댑터와 무관): PRD §9.2, AT-05·AT-07."""
from __future__ import annotations

import json

from app.inference.base import Candidate
from app.inference.kanana import _parse
from app.services.conversation import _valid_candidate

T = "병장 홍길동입니다. 2025년 3월 10일 부대 내 PX에서 노트북을 무단 사용했습니다."


def c(path, value, quote, text=T):
    s = text.find(quote)
    return Candidate(path, value, quote, s, s + len(quote) if s >= 0 else -1)


def test_value_must_come_from_quote():
    assert _valid_candidate(T, c("/subject/name", "홍길동", "홍길동"))
    assert not _valid_candidate(T, c("/subject/name", "본인", "홍길동"))  # 인용과 다른 값
    assert not _valid_candidate(T, c("/subject/name", "김철수", "김철수"))  # 원문에 없는 인용


def test_date_must_match_quote():
    assert _valid_candidate(T, c("/acts/+/date_exact", "2025-03-10", "2025년 3월 10일"))
    assert not _valid_candidate(T, c("/acts/+/date_exact", "2025-03-11", "2025년 3월 10일"))
    assert not _valid_candidate(T, c("/acts/+/date_exact", "2025-03-10", "부대 내 PX"))


def test_date_mode_requires_date_in_quote():
    assert _valid_candidate(T, c("/acts/+/date_mode", "exact", "2025년 3월 10일"))
    assert not _valid_candidate(T, c("/acts/+/date_mode", "exact", "홍길동"))


def test_span_mismatch_rejected():
    bad = Candidate("/subject/name", "홍길동", "홍길동", 0, 3)
    assert not _valid_candidate(T, bad)


def test_kanana_parse_computes_span_on_server():
    raw = json.dumps({"intent": "facts", "candidates": [{"path": "/subject/name", "value": "홍길동", "source_quote": "홍길동"},
                                                       {"path": "/subject/unit", "value": "제1대대", "source_quote": "제1대대"}],
                      "unanswered_fields": [], "clarification": None})
    ex = _parse(raw, T)
    assert ex.candidates[0].source_start == T.find("홍길동")
    assert ex.candidates[1].source_start == -1 and not _valid_candidate(T, ex.candidates[1])


def test_question_intent_and_hypothetical_do_not_create_candidates(api):
    case = api.post("/v1/cases").json()["data"]
    for text in ("만일 2025년 1월 1일에 병장 홍길동이 그랬다면?", "출석통지서는 언제까지 도달해야 하나요?"):
        msgs = api.post(f"/v1/cases/{case['id']}/messages", {"text": text, "step": 1}).json()["data"]
        assert all(m["type"] != "candidate_review" for m in msgs), text
