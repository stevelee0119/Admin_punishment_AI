"""계획 6 최종 검토 반영: 5~10단계에서 자연스러운 말을 잘못 읽거나 같은 질문을 반복하던 문제. 가상 값만."""
from __future__ import annotations

from app.dialogue import engine as E
from tests.conftest import new_case
from tests.test_b2 import _patch
from tests.test_dialogue_engine import _case, _db
from tests.test_dialogue_s5_10 import GENDER, MEMBERS, cf, mem, q, say, start

S5 = ["대대 징계위원회요, 징계권자는 대대장이에요.", "2026년 12월 1일이요", "2026년 12월 10일 14시, 대대 본부 회의실이요.", "없어요", "없어요"]


def at(api, step, lines, c=None):
    c = start(api, step, c)
    for t in lines:
        say(api, c, t, step)
    return c


# ---- 심각 ----
def test_members_variants(api):
    c = at(api, 6, ["위원장은 부대대장 중령, 위원은 작전과장 소령, 인사과장 대위, 주임원사, 군수과장은 불참했어요"])
    ms = {x["position"]: x for x in mem(api, c)}
    assert set(ms) == {"부대대장", "작전과장", "인사과장", "주임원사", "군수과장"} and ms["군수과장"]["attendance"] == "불참"
    c = at(api, 6, ["위원장은 부대대장 중령, 위원은 작전과장 소령, 인사과장 대위예요. 군수과장 소령은 불참했어요"])
    ms = {x["position"]: x for x in mem(api, c)}
    assert set(ms) == {"부대대장", "작전과장", "인사과장", "군수과장"} and ms["군수과장"]["attendance"] == "불참" and ms["인사과장"]["rank"] == "대위"
    c = at(api, 6, ["위원장은 부대대장 중령, 위원은 작전과장 소령과 인사과장 대위예요"])
    assert {x["position"] for x in mem(api, c)} == {"부대대장", "작전과장", "인사과장"}
    c = at(api, 6, ["부대대장 중령이 위원장이고, 작전과장 소령, 인사과장 대위가 위원이에요"])
    ms = {x["position"]: x for x in mem(api, c)}
    assert set(ms) == {"부대대장", "작전과장", "인사과장"} and ms["부대대장"]["role"] == "위원장"
    c = start(api, 6)
    m = say(api, c, "위원 셋이요", 6)
    assert not mem(api, c) and q(m)["slot"] == "members"


def test_recusal_by_position_and_rank(api):
    c = at(api, 6, [MEMBERS, "작전과장 소령이 회피했어요"])
    ms = {x["position"]: x for x in mem(api, c)}
    assert ms["작전과장"]["recusal"] == "회피" and ms["부대대장"]["recusal"] == "해당 없음"


# ---- 중요 ----
def test_unknown_moves_on_every_slot(api):
    for step, lines in ((5, []), (5, S5[:2]), (5, S5), (6, [MEMBERS]), (7, []), (8, []), (10, [])):
        c = at(api, step, lines)
        before = q(E.start_step(_db(api), _case(api, c), step, None) or [{"type": "question", "payload": {"slot": None}}])
        m1 = say(api, c, "모르겠어요", step)
        m2 = say(api, c, "모르겠어요", step)
        s1, s2 = (q(m1) or {}).get("slot"), (q(m2) or {}).get("slot")
        assert not (s1 and s1 == s2 and not any(x["type"] == "applied" for x in m2)), (step, lines[-1:] if lines else None, s1)
        del before


def test_time_followup_kept_and_time_unknown(api):
    c = at(api, 5, S5[:2])
    m = say(api, c, "2026년 12월 10일, 대대 본부 회의실이요", 5)
    assert "몇 시" in q(m)["text"]
    m = say(api, c, "오후쯤이요", 5)
    assert "몇 시" in q(m)["text"]
    say(api, c, "14시요", 5)
    assert cf(api, c, "hearing_datetime")["value"] == "2026-12-10 14:00" and cf(api, c, "hearing_place")["value"] == "대대 본부 회의실"
    c = at(api, 5, S5[:2] + ["2026년 12월 10일, 대대 본부 회의실이요"])
    m = say(api, c, "시간 모름", 5)
    assert cf(api, c, "hearing_place")["value"] == "대대 본부 회의실" and q(m)["slot"] != "hearing"


def test_place_alone_and_no_verb_as_place(api):
    c = at(api, 5, S5[:2])
    m = say(api, c, "2026년 12월 10일 14시에 열려요", 5)
    assert not cf(api, c, "hearing_place") and q(m)["slot"] == "hearing"
    say(api, c, "대대 본부 회의실이요", 5)
    assert cf(api, c, "hearing_place")["value"] == "대대 본부 회의실" and cf(api, c, "hearing_datetime")["value"] == "2026-12-10 14:00"


def test_delivery_right_document(api):
    c = at(api, 5, S5)
    say(api, c, "2026년 12월 3일 10시에 출석한 대상자에게 직접 줬어요", 5)
    assert cf(api, c, "notice_received_at")["value"] == "2026-12-03 10:00" and not cf(api, c, "attend_received_at")
    c = at(api, 5, S5)
    say(api, c, "고지서는 2026년 12월 3일 10시에 줬고 출석통지서는 2026년 12월 4일 9시에 줬어요", 5)
    assert cf(api, c, "notice_received_at")["value"] == "2026-12-03 10:00" and cf(api, c, "attend_received_at")["value"] == "2026-12-04 09:00"


def test_final_disposition_variants(api):
    c = new_case(api)
    _patch(api, c, [{"path": "/case/decision_disposition", "value": "근신"}, {"path": "/case/decision_period", "value": "10일"}])
    at(api, 7, ["근신 10일에서 견책으로 감경했어요"], c)  # 근신 의결: 적법성심사 질문 없음(2026-12-02)
    assert cf(api, c, "final_disposition")["value"] == "견책" and cf(api, c, "reduction")["value"] == "reduced"
    c = new_case(api)
    _patch(api, c, [{"path": "/case/decision_disposition", "value": "근신"}, {"path": "/case/decision_period", "value": "10일"}])
    m = at(api, 7, [], c)
    m = say(api, c, "의결대로 근신이에요", 7)
    assert cf(api, c, "final_period")["value"] == "10일" and cf(api, c, "reduction")["value"] == "none"
    # '의결대로' = 조치 '확인'. 강등이 아니면 승인 질문 없이 조치 일자를 묻는다(2026-12-05 사용자 지정: 조치 내용·일자 한 질문)
    assert cf(api, c, "authority_action")["value"] == "확인" and q(m)["slot"] == "final" and "일자" in q(m)["text"]


def test_victims_each_wish(api):
    c = new_case(api)
    for al in ("피해자 A", "피해자 B"):
        cc = _case(api, c)
        pid = api.post(f"/v1/cases/{c['id']}/entities", {"kind": "related_party", "expected_revision": cc["revision"]}).json()["data"]["entity_id"]
        _patch(api, _case(api, c), [{"path": f"/parties/{pid}/relation", "value": "피해자"}, {"path": f"/parties/{pid}/alias", "value": al}])
    at(api, 8, ["2026년 12월 15일이요", "2026년 12월 15일 9시에 직접 줬어요", "피해자 A는 원했고 피해자 B는 원하지 않았어요"], c)
    got = {p["fields"]["alias"]["value"]: p["fields"]["result_notice"]["value"] for p in _case(api, c)["parties"]}
    assert got == {"피해자 A": "yes", "피해자 B": "no"}


def test_position_names_not_refused(api):
    c = at(api, 6, ["위원장은 부대대장 중령, 위원은 정보장교 대위, 작전장교 대위, 인사계 상사요"])
    assert {x["position"] for x in mem(api, c)} == {"부대대장", "정보장교", "작전장교", "인사계"}


def test_vote_variants(api):
    base = [MEMBERS, "해당 없어요", "2026년 12월 10일 14시에 열렸어요", "본인이 출석했고 변호인은 없었어요", "모두 인정했어요", "없어요"]
    for t, want in (("근신 10일에 3표, 견책에 1표요", {("근신", "3"), ("견책", "1")}),
                    ("근신 10일(3표), 견책(1표)", {("근신", "3"), ("견책", "1")}),
                    ("3표는 근신 10일, 1표는 견책이에요", {("근신", "3"), ("견책", "1")}),
                    ("만장일치로 근신 10일이요", {("근신", "4")})):
        c = at(api, 6, base + [t])
        got = {(v["fields"]["disposition"]["value"], v["fields"]["count"]["value"]) for v in _case(api, c)["votes"]}
        assert got == want, (t, got)


def test_edu_without_recipient_does_not_loop(api):
    c = new_case(api)
    _patch(api, c, [{"path": "/case/final_disposition", "value": "군기교육"}])
    c = at(api, 9, ["인사과로 통보해요"], c)
    m = say(api, c, "2027년 1월 5일 사단 군기교육대 입소 예정이에요", 9)
    assert cf(api, c, "edu_place")["value"] == "사단 군기교육대" and cf(api, c, "edu_planned_date")["value"] == "2027-01-05"
    assert q(m)["slot"] == "edu_recipient"
    m = say(api, c, "사단 인사처로 보내요", 9)
    assert cf(api, c, "recipient_edu")["value"] == "사단 인사처" and q(m)["slot"] == "order_date"
    m = say(api, c, "2026년 12월 20일에 발령했어요", 9)
    assert cf(api, c, "order_date")["value"] == "2026-12-20" and any(x["type"] == "step_done" for x in m)


def test_start_on_complete_step_sends_step_done(api):
    c = new_case(api)
    _patch(api, c, [{"path": "/case/result_summary", "value": "가상 요약"}, {"path": "/case/remaining_procedures", "value": "가상"},
                    {"path": "/case/recipient_report", "value": "대대장"}, {"path": "/case/report_date", "value": "2026-12-12"}])
    m = E.start_step(_db(api), _case(api, c), 10, None)
    assert any(x["type"] == "step_done" for x in m)
