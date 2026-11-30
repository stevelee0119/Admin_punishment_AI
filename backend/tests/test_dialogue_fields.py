"""대화 엔진 1: 행위 사실 요소(챗봇이 대화로 채우는 내부 자리)와 변경 이력. 가상 값만."""
from __future__ import annotations

from app.services import cases as case_svc
from tests.test_b2 import _case_with_act, _patch

ELEMENTS = {"time_text": "21:30", "target": "후임인 일병(피해자 A)", "specific": "“이 새끼야 똑바로 안 해?”라고 소리침",
            "circumstance": "점호 준비가 늦었다는 이유로", "count_text": "1회", "on_duty": "위병소 근무 중",
            "result": "피해자가 정신적 고통을 호소함", "means": "휴대전화"}


def test_act_element_fields_accept_values(api):
    act, c = _case_with_act(api)
    c = _patch(api, c, [{"path": f"/acts/{act}/{k}", "value": v} for k, v in ELEMENTS.items()])
    a = next(x for x in c["acts"] if x["id"] == act)
    assert {k: a["fields"][k]["value"] for k in ELEMENTS} == ELEMENTS
    assert all(a["fields"][k]["knowledge_state"] == "known" for k in ELEMENTS)


def test_history_records_old_and_new(api, tmp_path):
    _, c = _case_with_act(api)
    c = _patch(api, c, [{"path": "/subject/unit", "value": "제2대대"}])
    h = api.get(f"/v1/cases/{c['id']}/history?path=/subject/unit").json()["data"]
    assert h[0]["old_value"] == "제1대대" and h[0]["new_value"] == "제2대대"
    assert h[0]["path"] == "/subject/unit"


def test_snapshot_fingerprint_unchanged_without_new_elements(api):
    _, c = _case_with_act(api)
    r = api.post(f"/v1/cases/{c['id']}/allegation-snapshots", {"expected_revision": c["revision"]})
    assert r.status_code == 201
    c = api.get(f"/v1/cases/{c['id']}").json()["data"]
    assert c["allegation_snapshot"]["is_current"]
    assert "time_text" not in case_svc.allegation_content(c["acts"])[0]


def test_snapshot_includes_elements_when_present(api):
    act, c = _case_with_act(api)
    c = _patch(api, c, [{"path": f"/acts/{act}/time_text", "value": "21:30"}])
    assert case_svc.allegation_content(c["acts"])[0]["time_text"] == "21:30"
