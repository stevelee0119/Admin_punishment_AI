"""물어본 말이 답도 저장도 없이 질문을 지나가게 하지 않는다(2027-01-01 논문 기반 구조검토에서 재현한 결함 ③).

기존 평가는 저장이 없으면 '바르게'로 세어 이 결함을 보지 못했다. 모든 질문에서 같은 말을 훑어 찾은 갈래를 꼴로 고친다.
"""
from __future__ import annotations

import pytest

from app.dialogue import intent as I
from tests.flow24 import flow  # noqa: F401

ALL = [("base", 1, "position"), ("base", 1, "at_act"), ("base", 1, "acts"), ("base", 1, "circumstance"), ("base", 3, "materials"), ("base", 4, "execution"),
       ("base", 5, "members"), ("base", 5, "notice_special"), ("base", 6, "record"), ("base", 7, "legality_reply"),
       ("notreq", 4, "not_required_reason"), ("defer", 7, "deferral_reason")]


@pytest.mark.parametrize("variant,step,slot", ALL)
def test_question_ending_in_a_noun_form_is_answered(flow, variant, step, slot):
    t = flow.turn(variant, step, slot, "이건 기준이 뭐임")
    assert not t.diff and "answer" in t.types and t.next == slot


@pytest.mark.parametrize("text", ["기준이 뭐임", "이건 언제까지임", "담당이 누구임", "제출하는 곳이 어디임"])
def test_wh_word_with_noun_copula_asks(text):
    assert I.asks_now(text)


@pytest.mark.parametrize("text", ["3중대 행정반임", "뭐 그런 일이었음", "누구였는지 모름"])
def test_plain_record_endings_do_not_ask(text):
    assert not I.asks_now(text)


@pytest.mark.parametrize("step,slot", [(5, "members"), (5, "referral_date"), (8, "delivery"), (9, "order"), (2, "duty")])
def test_not_knowing_something_else_is_not_an_unknown_answer(flow, step, slot):
    """'…이 무엇인지 모르겠네'의 모르는 것이 지금 물은 것이 아니면 '모름'으로 적고 넘어가지 않는다(AI가 없으면 되묻는다)."""
    t = flow.turn("base", step, slot, "규정상 최소 요건이 무엇인지 모르겠네")
    assert not t.diff and t.next == "q_or_a"


def test_wondering_who_is_not_an_answer_to_how_many(flow):
    """몇 명인지 물었는데 '위원장을 누가 맡는지 모르겠네': 질문에 나온 낱말이어도 묻는 것(누구)이 다르면 '모름'이 아니다."""
    t = flow.turn("base", 5, "members", "위원장을 누가 맡는지 모르겠네")
    assert not t.diff and t.next == "q_or_a"


def test_minimum_members_question(flow):
    t = flow.turn("base", 5, "members", "위원 최소 인원이 몇 명인지 모르겠네")
    assert not t.diff and t.next == "q_or_a"
    t = flow.say(t.cid, 5, "질문이요")
    assert "answer" in t.types and t.next == "members"


@pytest.mark.parametrize("step,slot,text", [
    (5, "members", "몇 명인지 모르겠어요"), (5, "members", "위원이 몇 명인지 아직 모르겠어요"), (5, "members", "인원이 몇 명인지 모르겠어요"),
    (5, "referral_date", "언제인지 모르겠어요"), (8, "delivery", "언제 전달했는지 모르겠어요"), (8, "disposition_date", "처분일이 며칠인지 모르겠어요"), (1, "service_number", "군번이 뭔지 모르겠어요"),
    (5, "members", "모르겠어요"), (9, "edu", "아직 모르겠어요")])
def test_not_knowing_the_asked_thing_is_still_unknown(flow, step, slot, text):
    t = flow.turn("base", step, slot, text)
    assert t.next not in (slot, "q_or_a")


@pytest.mark.parametrize("variant,step,slot", [("base", 9, "edu"), ("base", 8, "victim_result")])
def test_unread_answer_does_not_pass_the_question(flow, variant, step, slot):
    t = flow.turn(variant, step, slot, "서류가 잔뜩 쌓여 있네요")
    assert not t.diff and t.next == slot


def test_unread_answer_is_not_an_approval(flow):
    ref = next(v for v in ("officer", "multi", "base") if _reaches(flow, v, 7, "approval"))
    t = flow.turn(ref, 7, "approval", "서류가 잔뜩 쌓여 있네요")
    assert not t.diff and t.next == "approval"


def _reaches(flow, variant, step, slot):
    try:
        flow.at(variant, step, slot)
        return True
    except LookupError:
        return False
