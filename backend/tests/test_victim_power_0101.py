"""지위·관계의 우위를 이용한 괴롭힘 등의 피해자에게도 징계 결과 통보를 안내한다(2027-01-01 사용자 결정).
근거: 군인사법 제59조제8항제3호(2026. 12. 10. 시행), 군인 징계령 제22조의3제1항(제20조제2항제13호·제19호의 행위). 가상 자료만."""
from __future__ import annotations

import pytest

from app.documents import catalog_c as C
from app.services import advice
from tests.test_feedback_1203 import _to_step2, say
from tests.test_victim_rights_1206 import _case_with


def _known(v):
    return {"knowledge_state": "known", "value": v}


@pytest.mark.parametrize("charge, content", [
    ("성실의무위반(갑질행위)", ""), ("성실의무위반(직권남용으로 인한 타인 권리 침해)", ""),
    ("성실의무위반(기타)", "부하 직원을 회식에서 따돌렸다"), ("성실의무위반(기타)", "개인 과제를 대신하라고 강요하였다"),
])
def test_abuse_of_position_gets_result_notice(charge, content):
    c = _case_with(charge, content)
    assert advice.victim_rights(c) == {"result": True, "schedule": False}  # 개최일시 안내(훈령 제27조)는 주요사건만 그대로
    assert C.victim_result(c)[0] is True and C.victim_rights_case(c)[0] is True
    body = "\n".join(C.victim_rights_notice(c)[0]["body"])
    assert "우위를 이용한 행위" in body and "훈령 제27조" not in body


def test_violation_type_alone_is_enough():
    c = _case_with("성실의무위반(기타)", "")
    assert advice.victim_rights(c)["result"] is False
    c["case_fields"]["violation_types"] = _known(["abuse_of_power"])
    assert advice.victim_rights(c)["result"] is True


def test_disposition_before_the_amendment_is_not_covered():
    """부칙(법률 제21765호) 제2조: 시행 뒤 징계처분등을 하는 경우부터 적용. 성폭력·성희롱은 예전부터 대상."""
    c = _case_with("성실의무위반(갑질행위)")
    c["case_fields"]["disposition_date"] = _known("2026-12-09")
    assert advice.victim_rights(c)["result"] is False
    c["case_fields"]["disposition_date"] = _known("2026-12-10")
    assert advice.victim_rights(c)["result"] is True
    s = _case_with("품위유지의무위반(성희롱)")
    s["case_fields"]["disposition_date"] = _known("2026-12-09")
    assert advice.victim_rights(s)["result"] is True


def test_violence_against_a_subordinate_is_only_flagged_for_check():
    """영내 폭행·가혹행위는 우위를 이용했는지가 사실 판단이라 대상으로 단정하지 않고 확인하라고만 알린다."""
    c = _case_with("품위유지의무위반(영내 폭행·가혹행위)", "피해자 A(후임 일병)의 뺨을 때려 폭행하였다")
    assert advice.victim_rights(c) == {"result": False, "schedule": True}
    assert "확인" in advice._victim_rights_text(c) and "제59조제8항제3호" in advice._victim_rights_text(c)
    assert "제59조제8항제3호" in "\n".join(C.victim_rights_notice(c)[0]["body"])
    assert C.victim_result(c)[0] is False
    peer = _case_with("품위유지의무위반(영내 폭행·가혹행위)", "동기의 뺨을 때려 폭행하였다")
    assert "제59조제8항제3호" not in advice._victim_rights_text(peer)


def test_step2_charge_shows_advice_and_documents(api):
    c = _to_step2(api)
    say(api, c, "계급을 중사로 바꿔 줘", step=2)  # 갑질행위는 별표 7(간부)에만 있다
    say(api, c, "네, 그대로 해 주세요.", step=2)
    m = say(api, c, "성실의무위반(갑질행위)으로 해 주세요.", step=2)
    tips = [x["payload"] for x in m if x["type"] == "advice" and x["payload"]["title"] == "피해자 권리 안내 대상 사건"]
    assert len(tips) == 1
    assert "우위를 이용한 행위" in tips[0]["text"]
    assert "LAW_MPA:제59조@2026-12-10" in {s["id"] for s in tips[0]["sources"]}  # 개정된 글이 열린다


def test_type_given_later_is_told_in_step4():
    got = [a for a in advice.for_step({**_case_with("성실의무위반(기타)"), "case_fields": {"violation_types": _known(["abuse_of_power"])}}, 4)
           if a["id"] == "a04_victim_rights"]
    assert got and "우위를 이용한 행위" in got[0]["text"]
    assert not [a for a in advice.for_step(_case_with("성실의무위반(갑질행위)"), 4) if a["id"] == "a04_victim_rights"]  # 2단계에서 이미 안내


def test_charge_recommendation_cites_the_right_item_of_table7():
    from app.dialogue import charges
    hit = next(r for r in charges.RULES if "성실의무위반(갑질행위)" in r)
    assert "차목" in str(hit) and "자목" not in str(hit)  # 별표 7 성실 의무 위반 차. ‘갑질행위’


def test_barracks_violence_is_never_covered_by_words():
    """2027-01-01 사용자 결정 '영내 폭행·가혹행위는 미포함': 그 건명의 행위 글에 '강요'가 있어도 통보 대상으로 보지 않는다."""
    c = _case_with("품위유지의무위반(영내 폭행·가혹행위)", "피해자 A(후임 일병)에게 엎드려뻗쳐를 강요하였다")
    assert advice.victim_rights(c) == {"result": False, "schedule": True}
    assert C.victim_result(c)[0] is False
    c["acts"] += _case_with("성실의무위반(직권남용으로 인한 타인 권리 침해)")["acts"]  # 다른 일이 대상이면 그 일로 안내한다
    assert advice.victim_rights(c)["result"] is True
