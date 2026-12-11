"""절차 질문 가로채기 수정(2026-12-06, 외부 검토 의견 확인): '어떻게 해야'·'절차'·'무슨 서류' 같은 말만 있으면
법령·실무 질문도 근거 검색 없이 단계 할 일 목록으로 답하던 결함. 주제 낱말이 있는 질문은 근거를 찾는다. 가상 문장만."""
from __future__ import annotations

import pytest

from tests.conftest import new_case
from tests.test_dialogue_feedback_1202 import say, start


def _answer(api, text, step=1):
    c = new_case(api)
    start(api, c, step)
    return [m for m in say(api, c, text, step) if m["type"] == "answer"][0]["payload"]


# 지금 단계에서 할 일만 묻는 말: 예전처럼 단계 할 일 목록
@pytest.mark.parametrize("text", [
    "이 단계에서 제가 뭘 해야 하나요?",
    "지금 뭘 해야 하죠?",
    "다음에 뭐 해야 돼요?",
    "필요한 서류가 뭐예요?",
    "이번 단계 절차 좀 알려 주세요",
])
def test_step_overview_question_is_guided(api, text):
    a = _answer(api, text)
    assert a["status"] == "guided" and a["tasks"]


# 주제가 있는 질문: 단계 할 일 목록으로 가로채지 않는다
@pytest.mark.parametrize("text", [
    "혐의자가 출석을 거부하면 어떻게 해야 하나요?",
    "항고 절차가 어떻게 되나요?",
    "항고할 때 무슨 서류가 필요해요?",
    "수사 통보를 받으면 징계 절차를 중지해야 하나요?",
    "징계위원회 위원이 피해자와 친족이면 어떻게 해야 해요?",
])
def test_topical_question_is_not_hijacked(api, text):
    assert _answer(api, text)["status"] == "cited"


def test_overview_question_still_gets_tasks(api):
    a = _answer(api, "이 단계에서 제가 뭘 해야 하나요?")
    assert a["status"] == "guided" and a["tasks"]


def test_topical_question_gets_sources(api):
    a = _answer(api, "징계위원회 위원이 피해자와 친족이면 어떻게 해야 해요?")
    assert a["status"] == "cited" and a["sources"]


def test_procedure_word_question_without_sources_falls_back_to_tasks(api):
    """절차를 묻는 꼴인데 근거를 못 찾으면 보류 대신 단계 할 일을 보여 준다(예전에 안내받던 질문이 보류로 떨어지지 않게)."""
    a = _answer(api, "간담회 준비는 어떻게 해야 하나요?")
    assert a["status"] in ("guided", "cited")
