"""계획 6: 5~10단계 대화(대본 docs/superpowers/specs/2026-11-30-대화대본-5-10단계-design.md). 가상 값만."""
from __future__ import annotations

from app.dialogue import engine as E
from tests.conftest import new_case
from tests.test_b2 import _patch
from tests.test_dialogue_engine import _case, _db, fake_extractor


def start(api, step, c=None):
    c = c or new_case(api)
    E.start_step(_db(api), _case(api, c), step, None)
    return c


def say(api, c, text, step):
    return E.handle(_db(api), _case(api, c), step, text, fake_extractor, None)


def q(msgs):
    qs = [m for m in msgs if m["type"] == "question"]
    return qs[-1]["payload"] if qs else None


def cf(api, c, k):
    return (_case(api, c)["case_fields"].get(k) or {})


def test_s5_flow(api):
    c = start(api, 5)
    m = say(api, c, "대대 징계위원회요, 징계권자는 대대장이에요.", 5)
    assert cf(api, c, "committee_name")["value"] == "대대 징계위원회" and cf(api, c, "authority_title")["value"] == "대대장"
    assert q(m)["slot"] == "referral_date"
    m = say(api, c, "2026년 12월 1일에 요구했어요.", 5)
    assert cf(api, c, "referral_date")["value"] == "2026-12-01" and q(m)["slot"] == "hearing"
    m = say(api, c, "2026년 12월 10일 14시, 대대 본부 회의실이요.", 5)
    assert cf(api, c, "hearing_datetime")["value"] == "2026-12-10 14:00" and cf(api, c, "hearing_place")["value"] == "대대 본부 회의실"
    assert q(m)["slot"] == "directions"
    m = say(api, c, "없어요", 5)
    assert cf(api, c, "hearing_directions")["knowledge_state"] == "explicitly_none" and q(m)["slot"] == "surcharge"
    m = say(api, c, "없어요", 5)
    assert cf(api, c, "surcharge_applicable")["value"] == "no" and q(m)["slot"] == "notice_delivery"
    m = say(api, c, "둘 다 2026년 12월 3일 10시에 직접 줬어요", 5)
    for k in ("notice", "attend"):
        assert cf(api, c, f"{k}_doc_status")["value"] == "delivered" and cf(api, c, f"{k}_received_at")["value"] == "2026-12-03 10:00"
    assert q(m)["slot"] == "notice_special"
    m = say(api, c, "없어요", 5)
    assert cf(api, c, "notice_special")["knowledge_state"] == "explicitly_none" and any(x["type"] == "step_done" for x in m)


def test_both_documents_same_time_asks_year(api):
    c = start(api, 5)
    for t in ("대대 징계위원회요, 징계권자는 대대장이에요.", "2026년 12월 1일이요", "2026년 12월 10일 14시, 대대 본부 회의실이요.", "없어요", "없어요"):
        say(api, c, t, 5)
    m = say(api, c, "둘 다 12월 3일 10시에 줬어요", 5)
    assert q(m)["text"] == "몇 년도였나요?"
    say(api, c, "2026년이요", 5)
    assert cf(api, c, "notice_received_at")["value"] == "2026-12-03 10:00" and cf(api, c, "attend_received_at")["value"] == "2026-12-03 10:00"


def test_not_yet_and_undeliverable(api):
    c = start(api, 5)
    for t in ("대대 징계위원회요, 징계권자는 대대장이에요.", "2026년 12월 1일이요", "2026년 12월 10일 14시, 대대 본부 회의실이요.", "없어요", "없어요"):
        say(api, c, t, 5)
    say(api, c, "고지서는 아직 못 줬어요", 5)
    assert cf(api, c, "notice_doc_status")["value"] == "not_yet"
    say(api, c, "출석통지서는 수령을 거부했어요", 5)
    assert cf(api, c, "attend_doc_status")["value"] == "undeliverable" and "거부" in cf(api, c, "notice_special").get("value", "")


def test_reuse_previous_answers(api):
    c = new_case(api)
    _patch(api, c, [{"path": "/case/surcharge_applicable", "value": "no"}])
    start(api, 5, c)
    for t in ("대대 징계위원회요, 징계권자는 대대장이에요.", "2026년 12월 1일이요", "2026년 12월 10일 14시, 대대 본부 회의실이요."):
        say(api, c, t, 5)
    m = say(api, c, "없어요", 5)
    assert q(m)["slot"] == "notice_delivery"


def test_api_step_range(api):
    c = new_case(api)
    assert api.post(f"/v1/cases/{c['id']}/dialogue/start", {"step": 5}).status_code == 201
    assert api.post(f"/v1/cases/{c['id']}/dialogue/start", {"step": 11}).status_code == 422
