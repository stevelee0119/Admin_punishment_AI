"""피해자 권리 안내 대상 사건(2026-12-06 사용자 요청): 성폭력·성희롱 → 결과 통보 요청권(징계령 제22조의3),
성폭력·성희롱·영내 폭행·가혹행위 → 개최일시 안내·진술권(훈령 제27조). 2단계에서 조언하고 안내서 자리(육군규정 서식)를 둔다. 가상 자료만."""
from __future__ import annotations

from app.documents import service as S, catalog_c as C
from app.services import casefacts
from app.documents import templates
from tests.test_feedback_1203 import _to_step2, say
from tests.test_dialogue_engine import _case


def _case_with(charge="", content=""):
    return {"case_fields": {}, "parties": [], "acts": [{"fields": {"charge_category": {"knowledge_state": "known", "value": charge},
                                                                   "content": {"knowledge_state": "known", "value": content}}}]}


def test_detection():
    assert casefacts.victim_rights(_case_with("품위유지의무위반(성폭력등)")) == {"result": True, "schedule": True}
    assert casefacts.victim_rights(_case_with("품위유지의무위반(성희롱)")) == {"result": True, "schedule": True}
    assert casefacts.victim_rights(_case_with("품위유지의무위반(영내 폭행·가혹행위)")) == {"result": False, "schedule": True}
    assert casefacts.victim_rights(_case_with("성실의무위반(직무태만)", "보고서를 늦게 냈다")) == {"result": False, "schedule": False}


def test_pending_form_declared_step2_and_3():
    t = templates.CATALOG["D07V"]
    assert t.origin == "pending_form" and t.step == 2 and 3 in t.also_steps
    assert "육군규정 서식 확인 시 반영 예정" in templates.form_label(t)


def test_notice_body_lists_rights_by_case():
    body = "\n".join(C.victim_rights_notice(_case_with("품위유지의무위반(성폭력)"))[0]["body"])
    assert "훈령 제27조" in body and "제22조의3" in body
    body = "\n".join(C.victim_rights_notice(_case_with("품위유지의무위반(영내 폭행·가혹행위)"))[0]["body"])
    assert "훈령 제27조" in body and "제22조의3" not in body
    assert C.victim_rights_case(_case_with("성실의무위반(직무태만)"))[0] is False


def test_step2_charge_sexual_shows_advice_and_doc(api):
    c = _to_step2(api)
    docs = api.get(f"/v1/cases/{c['id']}/steps/2").json()["data"]["documents"]
    assert next(x for x in docs if x["type_id"] == "D07V")["available"] is False
    say(api, c, "네, 그대로 해 주세요.", step=2)
    m = say(api, c, "품위유지의무위반(성폭력)으로 해 주세요.", step=2)
    tips = [x for x in m if x["type"] == "advice" and x["payload"]["title"] == "피해자 권리 안내 대상 사건"]
    assert len(tips) == 1 and "제22조의3" in tips[0]["payload"]["text"] and "훈령 제27조" in tips[0]["payload"]["text"]
    assert {s["id"] for s in tips[0]["payload"]["sources"]} >= {"DEC_MDD:제22조의3", "ADM_3084:제27조"}
    docs = api.get(f"/v1/cases/{c['id']}/steps/2").json()["data"]["documents"]
    assert next(x for x in docs if x["type_id"] == "D07V")["available"] is True
    m = say(api, c, "취소해 주세요", step=2)  # 같은 조언을 되풀이하지 않는다
    assert not any(x["type"] == "advice" and x["payload"]["title"] == "피해자 권리 안내 대상 사건" for x in m)


def test_result_notice_form_17_shown_in_step8_for_sexual_cases(api):
    """2026-12-06 사용자 요청: 성폭력·성희롱 사건이면 8단계에 별지 제17호 '징계처분등 결과 통보서' 초안(요청한 경우도 그대로)."""
    t = templates.CATALOG["D23"]
    assert t.step == 8 and "제17호" in templates.form_label(t)
    assert C.victim_result(_case_with("품위유지의무위반(성희롱)"))[0] is True
    assert C.victim_result(_case_with("품위유지의무위반(성폭력등)"))[0] is True
    assert C.victim_result(_case_with("품위유지의무위반(영내 폭행·가혹행위)"))[0] is False
    req = _case_with("성실의무위반(직무태만)")
    req["parties"] = [{"fields": {"relation": {"knowledge_state": "known", "value": "피해자"},
                                  "result_notice": {"knowledge_state": "known", "value": "yes"}}}]
    assert C.victim_result(req)[0] is True
    c = _to_step2(api)
    say(api, c, "네, 그대로 해 주세요.", step=2)
    say(api, c, "품위유지의무위반(성폭력)으로 해 주세요.", step=2)
    docs = api.get(f"/v1/cases/{c['id']}/steps/8").json()["data"]["documents"]
    d = next(x for x in docs if x["type_id"] == "D23")
    assert d["available"] is True
