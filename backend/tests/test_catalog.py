"""문서 목록 정리(임의 양식 제거)와 1~4단계 공식 서식(별지 제1·2·4·5·5의2호, 붙임 징계혐의사실) 시험. 가상 사건만 쓴다."""
from __future__ import annotations

from app.documents import official
from app.documents.templates import CATALOG, _template_bytes
from app.documents import package
from app.documents import templates
from app.documents import versions
from tests.conftest import new_case
from tests.test_b2 import _case_with_act, _patch

WRITER = {"writer.unit": "가상 본부", "writer.position": "징계업무담당", "writer.rank": "중사", "writer.name": "이가상",
          "authority.title": "가상대대장", "authority.rank": "중령", "authority.name": "박가상", "unit.name": "가상 제1대대"}


def _xml(api, c, tid):
    full = api.get(f"/v1/cases/{c['id']}").json()["data"]
    from app.documents import service as S
    values = api.get("/v1/settings").json()["data"]["values"]
    vals, _ = CATALOG[tid].build_values(versions.with_settings(full, values))
    return package.read_package(official.render(_template_bytes(CATALOG[tid]), vals["__ops__"]))["Contents/section0.xml"].decode("utf-8")


def _settings(api):
    r = api.patch("/v1/settings", {"values": WRITER})
    assert r.status_code == 200, r.text


def test_catalog_has_no_development_samples():
    assert not [t for t in CATALOG.values() if t.origin == "development_sample"]


def test_steps_1_to_4_documents():
    by_step = {s: sorted(t.type_id for t in CATALOG.values() if t.step == s) for s in (1, 2, 3, 4)}
    assert by_step == {1: ["D34", "D36"], 2: ["D07V"], 3: ["D30A", "D30B"], 4: ["D09", "D09A", "D32", "D35", "D35B"]}  # 경고장 D33은 8단계, 불요구 사유서 D32는 4단계(2026-12-13)


def test_confirmation_form_filled_from_case(api):
    _settings(api)
    _, c = _case_with_act(api)
    c = _patch(api, c, [{"path": "/case/referral_decision", "value": "request"},
                        {"path": "/case/violation_types", "value": []},
                        {"path": "/case/award_status", "value": "none"},
                        {"path": "/case/conduct", "value": "가상 평소 행실: 구두 주의 2회"},
                        {"path": "/case/mitigation", "value": "가상 참작 사유: 피해자와 화해"},
                        {"path": "/case/criminal_status", "value": "없음"}])
    xml = _xml(api, c, "D35")
    assert "가상대상자" in xml and "[√] 해당 없음" in xml
    assert "가상 평소 행실" in xml and "가상 참작 사유" in xml and "이가상" in xml


def test_confirmation_only_when_referral_requested(api):
    _, c = _case_with_act(api)
    ok, _ = CATALOG["D35"].availability(api.get(f"/v1/cases/{c['id']}").json()["data"])
    assert ok is False


def test_warning_letter_only_when_planned(api):
    _settings(api)
    _, c = _case_with_act(api)
    c = _patch(api, c, [{"path": "/case/referral_decision", "value": "not_required"},
                        {"path": "/case/not_required_reason", "value": "가상 불요구 사유"}])
    full = api.get(f"/v1/cases/{c['id']}").json()["data"]
    assert CATALOG["D33"].availability(full)[0] is False
    c = _patch(api, c, [{"path": "/case/warning_planned", "value": "yes"}, {"path": "/case/subject_duty", "value": "가상 운전 임무"}])
    full = api.get(f"/v1/cases/{c['id']}").json()["data"]
    assert CATALOG["D33"].availability(full)[0] is False  # 건의만으로는 안 됨 — 징계권자의 최종 결정이 있어야(2026-12-13)
    c = _patch(api, c, [{"path": "/case/authority_referral", "value": "warning"}])
    full = api.get(f"/v1/cases/{c['id']}").json()["data"]
    assert CATALOG["D33"].availability(full)[0] is True
    xml = _xml(api, c, "D33")
    assert "가상 운전 임무" in xml and "엄중 문책하여야 할 것이나" in xml and "가상대대장" in xml


def test_suspension_decision_form(api):
    _settings(api)
    _, c = _case_with_act(api)
    c = _patch(api, c, [{"path": "/case/notice_kind", "value": "수사기관"}, {"path": "/case/proceed_decision", "value": "not_proceed"},
                        {"path": "/case/stop_reason", "value": "가상 수사기관 수사 중"}])
    xml = _xml(api, c, "D36")
    assert "가상 수사기관 수사 중" in xml and "가상대상자" in xml and "가상 제1대대" in xml


def test_allegation_attachment_uses_saved_text(api):
    act, c = _case_with_act(api)
    text = "가상 의무 문장이다.\n그럼에도 불구하고 징계혐의자는 노트북을 무단 사용하였다."
    c = _patch(api, c, [{"path": f"/acts/{act}/charge_category", "value": "품위유지의무위반(기타)"},
                        {"path": f"/acts/{act}/allegation_text", "value": text},
                        {"path": "/case/allegation_position", "value": "징계혐의자는 가상 직책으로 근무하는 자이다."}])
    vals, _ = CATALOG["D09A"].build_values(api.get(f"/v1/cases/{c['id']}").json()["data"])
    joined = "\n".join(vals["facts_block"])
    assert "징계혐의자는 가상 직책으로 근무하는 자이다." in joined and "노트북을 무단 사용하였다." in joined


def test_layout_for_empty_case(api):
    c = new_case(api)
    r = api.get(f"/v1/cases/{c['id']}/documents/D09/layout")
    assert r.status_code == 200, r.text
    assert r.json()["data"]["layout"]["blocks"]


def test_layout_endpoint_marks_filled(api):
    from app.documents.layout import walk
    _, c = _case_with_act(api)
    d = api.get(f"/v1/cases/{c['id']}/documents/D09/layout").json()["data"]
    texts = ["".join(r["text"] for r in b["runs"]) for b in walk(d["layout"]) if b["type"] == "p"]
    assert any("가상대상자" in t for t in texts)
    assert d["form_label"] == "국방부 군인·군무원 징계업무처리훈령 별지 제1호서식"


def test_attachment_d21s_has_no_internal_number(api):
    _, c = _case_with_act(api)
    vals, _ = CATALOG["D21S"].build_values(api.get(f"/v1/cases/{c['id']}").json()["data"])
    assert "internal_number" not in vals
    assert all(k != "internal_number" for _, k in CATALOG["D21S"].lines)


def test_advice_does_not_name_removed_documents():
    from app.services.advice import ADVICE
    import re
    for a in ADVICE:
        text = a.text({"parties": [], "case_fields": {}}) if callable(a.text) else a.text
        for d in re.findall(r"D\d+[A-Z]?", text):
            assert d in CATALOG, (a.id, d)


def test_retired_form_version_answers_404_not_500(api, monkeypatch):
    from app.documents import service as S
    c = new_case(api)
    monkeypatch.setitem(templates.CATALOG, "DX", templates.CATALOG["D09"].__class__(**{**templates.CATALOG["D09"].__dict__, "type_id": "DX"}))
    v = api.post(f"/v1/cases/{c['id']}/documents", {"type_id": "DX", "expected_revision": c["revision"]}).json()["data"]
    monkeypatch.delitem(templates.CATALOG, "DX")
    for r in (api.get(f"/v1/document-versions/{v['id']}/preview"),
              api.post(f"/v1/document-versions/{v['id']}/export", {}),
              api.post(f"/v1/document-versions/{v['id']}/complete", {"expected_revision": c["revision"], "acknowledged": True})):
        assert r.status_code == 404 and r.json()["error"]["code"] == "RETIRED_FORM", r.text
