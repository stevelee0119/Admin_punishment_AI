"""피해자 징계 일정 안내서(2026-12-05 사용자 확인: 육군규정 서식) — 서식을 받기 전까지 5단계에 자리만 둔다(가상 자료만)."""
from __future__ import annotations

from app.documents import service as S
from app.services import advice
from app.documents import templates
from tests.conftest import new_case
from tests.test_b2 import _patch
from tests.test_c import _to_step5


def test_pending_form_at_step5():
    t = templates.CATALOG["D13V"]
    assert t.origin == "pending_form" and t.step == 5 and "육군규정 서식 확인 시 반영 예정" in templates.form_label(t)


def test_only_when_victim_asked(api):
    c = new_case(api)
    docs = api.get(f"/v1/cases/{c['id']}/steps/5").json()["data"]["documents"]
    d = next(x for x in docs if x["type_id"] == "D13V")
    assert d["available"] is False and "개최일시 안내를 신청" in d["unavailable_reason"]


def test_layout_shows_schedule_and_alias(api):
    _, v, c = _to_step5(api)
    c = _patch(api, c, [{"path": "/case/hearing_datetime", "value": "2026-12-10 14:00"},
                        {"path": "/case/hearing_place", "value": "대대 본부 회의실"},
                        {"path": f"/parties/{v}/schedule_request_date", "value": "2026-12-04"},
                        {"path": f"/parties/{v}/schedule_request_method", "value": "서면"}])
    lay = api.get(f"/v1/cases/{c['id']}/documents/D13V/layout").json()["data"]
    assert lay["form_label"].startswith("피해자 징계 일정 안내서(육군규정 서식)")
    docs = api.get(f"/v1/cases/{c['id']}/steps/5").json()["data"]["documents"]
    assert next(x for x in docs if x["type_id"] == "D13V")["available"] is True
    case = api.get(f"/v1/cases/{c['id']}").json()["data"]
    from app.documents import catalog_c as C
    body = "\n".join(C.victim_schedule_notice(case)[0]["body"])
    assert "육군규정 서식 확인 시 반영 예정" in body and "대대 본부 회의실" in body and "2026. 12. 10." in body
    assert "피해자 A" in body and "서면" in body
    tip = next(a for a in advice.for_step(case, 5) if a["id"] == "a05_victim")
    assert "육군규정 서식" in tip["text"] and "만들지 않습니다" not in tip["text"]
