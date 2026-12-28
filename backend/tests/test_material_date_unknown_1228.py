"""3단계 자료 작성일을 모를 때 '모름'으로 두고 넘어간다(사용자 결정 2026-12-28). 나중에 알려 주면 그 자료에 채운다."""
from __future__ import annotations

import pytest

from app.documents.catalog_b2 import fact_report
from tests.flow24 import flow  # noqa: F401

A, B = "material1/made_date", "material2/made_date"
U = "<모름>"


def at(flow, variant="base"):
    return flow.at(variant, 3, "material_dates")


@pytest.mark.parametrize("text", ["모름", "작성일은 모름", "모르겠어요", "없어요", "둘 다 날짜가 없어요", "날짜가 안 적혀 있어요", "작성일 미상",
                                  "작성일은 모릅니다 진술서에 날짜를 안 적었더라고요"])
def test_unknown_marks_every_asked_statement_and_moves_on(flow, text):
    cid, q = at(flow)
    r = flow.say(cid, 3, text, q)
    assert r.diff == {A: U, B: U} and r.next != "material_dates"


@pytest.mark.parametrize("text", ["진술서 스캔본이 흐려서 날짜가 잘 안 보이네… 원본 가져올게요", "날짜가 안 적혀 있네요. 확인해 볼게요", "나중에 알려 드릴게요"])
def test_going_to_look_it_up_is_not_unknown(flow, text):
    """찾아보겠다는 말은 '모름'이 아니다: 저장하지 않고 다시 묻는다(2026-12-28 골든 K3-057)."""
    cid, q = at(flow)
    r = flow.say(cid, 3, text, q)
    assert r.diff == {} and r.next == "material_dates"


def test_third_unread_answer_moves_on(flow):
    cid, q = at(flow)
    first = flow.say(cid, 3, "음", q)
    assert first.diff == {} and first.next == "material_dates"
    second = flow.say(cid, 3, "음", q)
    assert second.diff == {A: U, B: U} and second.next != "material_dates"
    assert "‘작성일’은 ‘모름’" in second.text()


@pytest.mark.parametrize("text,diff,again", [
    ("피해자 A 진술서는 2026년 12월 2일이고 나머지는 몰라요", {A: "2026-12-02", B: U}, False),
    ("피해자 A 진술서는 모르고 이가상 진술서는 2026년 12월 3일이에요", {A: U, B: "2026-12-03"}, False),
    ("이가상 진술서는 모르겠어요", {B: U}, True),
])
def test_only_the_named_statement_is_unknown(flow, text, diff, again):
    cid, q = at(flow)
    r = flow.say(cid, 3, text, q)
    assert r.diff == diff and (r.next == "material_dates") is again


def test_month_and_day_are_kept_until_the_year_is_said(flow):
    """월·일만 말한 답은 버리지 않는다: 연도를 되묻고, 이름을 짚은 자료에 넣는다."""
    cid, q = at(flow)
    r = flow.say(cid, 3, "피해자 A 진술서는 12월 2일이고 나머지는 몰라요", q)
    assert r.diff == {} and r.next == "material_dates" and "연도" in r.text()
    assert flow.say(cid, 3, "2026", q).diff == {A: "2026-12-02"}


def test_heard_month_and_day_is_told_when_moving_on(flow):
    cid, q = at(flow)
    flow.say(cid, 3, "12월 2일이요", q)
    r = flow.say(cid, 3, "음", q)
    assert r.next == "material_dates"  # 월·일을 들은 뒤의 되물음은 새 질문이다
    r = flow.say(cid, 3, "음", q)
    assert r.diff == {A: U, B: U} and "12월 2일이요" in r.text()


def test_unknown_notice_names_the_statement(flow):
    cid, q = at(flow)
    r = flow.say(cid, 3, "피해자 A 진술서는 2026년 12월 2일이고 나머지는 몰라요", q)
    assert "피해자 A 진술서 작성일은 2026. 12. 2." in r.text() and "이가상 진술서 작성일은 모르는 것으로" in r.text()


def test_date_told_later_fills_the_named_statement(flow):
    """'알게 되면 말씀해 주세요'라고 안내하므로 나중에 말하면 채워진다."""
    cid, q = at(flow)
    flow.say(cid, 3, "모름", q)
    assert flow.say(cid, 3, "피해자 A 진술서는 2026년 12월 2일에 썼어요", q).diff == {A: "2026-12-02"}
    assert flow.say(cid, 3, "작성일은 12월 3일이에요", q).diff == {}
    assert flow.say(cid, 3, "26년이요", q).diff == {B: "2026-12-03"}


def test_date_told_later_without_a_name_is_not_guessed(flow):
    cid, q = at(flow)
    flow.say(cid, 3, "모름", q)
    r = flow.say(cid, 3, "작성일은 2026년 12월 2일이에요", q)
    assert r.diff == {} and "피해자 A 진술서와" in r.text()
    assert flow.say(cid, 3, "12월 2일에 회의했어요", q).diff == {}


def test_date_of_an_unknown_statement_does_not_go_to_the_asked_one(flow):
    cid, q = at(flow)
    flow.say(cid, 3, "피해자 A 진술서는 몰라요", q)
    r = flow.say(cid, 3, "피해자 A는 2026년 12월 2일이에요", q)
    assert r.diff == {A: "2026-12-02"} and r.next == "material_dates"


def test_undo_brings_the_question_back(flow):
    cid, q = at(flow)
    flow.say(cid, 3, "모름", q)
    r = flow.say(cid, 3, "취소해 주세요", q)
    assert r.next == "material_dates"


def test_evidence_summary_has_only_the_name(flow):
    """작성일이 '모름'이면 증거요지에는 자료 이름만 적는다(빈 괄호·None 없음)."""
    cid, q = at(flow)
    flow.say(cid, 3, "피해자 A 진술서는 2026년 12월 2일이고 나머지는 몰라요", q)
    evidence = fact_report(flow.case(cid))[0]["evidence"]
    assert any(x.startswith("피해자 A 진술서(2026. 12. 2.") for x in evidence)
    assert "목격자 일병 이가상 진술서" in evidence


def test_date_told_in_the_next_stage_does_not_answer_that_question(flow):
    """4단계 질문을 받는 중에 알려 준 작성일도 그 자료에 넣고, 묻던 질문은 다시 묻는다."""
    cid, q = at(flow)
    flow.say(cid, 3, "모름", q)
    flow.api.post(f"/v1/cases/{cid}/dialogue/start", {"step": 4})
    asked = flow.say(cid, 4, "잠깐만요").next
    r = flow.say(cid, 4, "피해자 A 진술서 작성일은 2026년 12월 2일이에요")
    assert r.diff == {A: "2026-12-02"} and r.next == asked
