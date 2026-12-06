"""계획 6: 5~10단계 대화(대본 docs/superpowers/specs/2026-11-30-대화대본-5-10단계-design.md). 가상 값만."""
from __future__ import annotations

from app.dialogue import copy as C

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
    # 징계부가금은 묻지 않고 혐의사실·건명의 낱말로 정한다(2026-12-05 사용자 결정)
    assert cf(api, c, "hearing_directions")["knowledge_state"] == "explicitly_none" and q(m)["slot"] == "notice_delivery"
    assert not cf(api, c, "surcharge_applicable").get("value")  # 행위가 없는 사건이면 정하지 않는다
    m = say(api, c, "둘 다 2026년 12월 3일 10시에 직접 줬어요", 5)
    for k in ("notice", "attend"):
        assert cf(api, c, f"{k}_doc_status")["value"] == "delivered" and cf(api, c, f"{k}_received_at")["value"] == "2026-12-03 10:00"
    # 위원 수·제척은 5단계 '징계등 의결기록' 작성에 쓴다(2026-12-06 사용자 요청: 의결기록은 의결서보다 먼저 작성)
    assert q(m)["slot"] == "members" and q(m)["text"] == "징계위원회 위원은 위원장을 포함해 몇 명인가요?"
    assert any(x["type"] == "advice" and x["payload"]["title"] == "징계위원회 구성" for x in m)  # 제5조(3~7명) 안내는 위원 질문과 함께
    m = say(api, c, "5명이에요", 5)
    assert len(_case(api, c)["members"]) == 5 and q(m)["slot"] == "recusal"
    m = say(api, c, "해당 없어요", 5)
    assert q(m)["slot"] == "notice_special"
    m = say(api, c, "없어요", 5)
    assert cf(api, c, "notice_special")["knowledge_state"] == "explicitly_none" and any(x["type"] == "step_done" for x in m)
    docs = {d["type_id"]: d for d in api.get(f"/v1/cases/{c['id']}/steps/5").json()["data"]["documents"]}
    assert "D17R" in docs and "D17" not in docs
    docs6 = {d["type_id"] for d in api.get(f"/v1/cases/{c['id']}/steps/6").json()["data"]["documents"]}
    assert "D17" in docs6 and "D17R" not in docs6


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


GENDER = "모두 남성이에요"
MEMBERS = "위원장은 부대대장 중령, 위원은 작전과장 소령, 인사과장 대위, 군수과장 대위, 주임원사요. 군수과장은 불참했어요."


def mem(api, c):
    return [{k: (v or {}).get("value") for k, v in m["fields"].items()} for m in _case(api, c)["members"]]


def test_members_parsed_per_person(api):
    c = new_case(api)
    E.start_step(_db(api), _case(api, c), 6, None)  # 5단계를 건너뛰어 위원 정보가 없으면 6단계에서 묻는다(표결 집계용)
    m = say(api, c, MEMBERS, 6)
    ms = mem(api, c)
    assert len(ms) == 5 and sum(1 for x in ms if x.get("role") == "위원장") == 1
    chair = next(x for x in ms if x.get("role") == "위원장")
    assert chair["position"] == "부대대장" and chair["rank"] == "중령" and chair["attendance"] == "출석"
    log = next(x for x in ms if x.get("position") == "군수과장")
    assert log["attendance"] == "불참" and log["rank"] == "대위"
    assert next(x for x in ms if x.get("position") == "주임원사")["attendance"] == "출석"
    assert q(m)["slot"] == "recusal"  # 성별 질문은 성폭력·성희롱 건명에서만(2026-12-05)


def test_member_name_refused(api):
    c = start(api, 6)
    m = say(api, c, "위원장은 김철수 중령이에요", 6)
    assert not _case(api, c)["members"] and q(m)["slot"] == "members" and "직위" in q(m)["text"]


def test_vote_does_not_set_decision(api):
    c = start(api, 6)
    for t in (MEMBERS, "해당 없어요", "2026년 12월 10일 14시에 열렸어요", "본인이 출석했고 변호인은 없었어요", "모두 인정했어요", "없어요"):
        say(api, c, t, 6)
    m = say(api, c, "근신 10일 3표, 견책 1표요", 6)
    vs = [{k: (v or {}).get("value") for k, v in x["fields"].items()} for x in _case(api, c)["votes"]]
    assert sorted((v["disposition"], v.get("period"), v["count"]) for v in vs) == [("견책", None, "1"), ("근신", "10일", "3")]
    assert not cf(api, c, "decision_disposition") and q(m)["slot"] == "decision_result"
    assert any("제14조제3항" in x["payload"].get("text", "") for x in m)  # 계산 제안(확인 전에는 쓰지 않음)
    m = say(api, c, "근신 10일로 의결했어요", 6)
    assert cf(api, c, "decision_disposition")["value"] == "근신" and cf(api, c, "decision_period")["value"] == "10일"
    assert any(x["type"] == "step_done" for x in m)


def test_s6_flow_fields(api):
    c = start(api, 6)
    for t in (MEMBERS, "해당 없어요"):
        say(api, c, t, 6)
    assert all(x.get("recusal") == "해당 없음" for x in mem(api, c))
    say(api, c, "2026년 12월 10일 14시에 열렸어요", 6)
    assert cf(api, c, "hearing_held_at")["value"] == "2026-12-10 14:00"
    say(api, c, "본인이 출석했고 변호인은 없었어요", 6)
    say(api, c, "모두 인정했어요", 6)
    assert "출석" in cf(api, c, "participation")["value"] and "인정" in cf(api, c, "fact_admission")["value"]


def test_s7_flow(api):
    c = new_case(api)
    _patch(api, c, [{"path": "/case/decision_disposition", "value": "근신"}, {"path": "/case/decision_period", "value": "10일"}])
    start(api, 7, c)
    m = say(api, c, "의결대로 했어요", 7)
    assert q(m)["text"] == C.ASK["final_date"]  # 조치 내용과 일자를 한 질문으로 받고, 빠진 일자만 다시 묻는다(2026-12-05 사용자 지정)
    m = say(api, c, "2026년 12월 9일이요", 7)  # 근신: 적법성심사·승인 질문 없음
    assert cf(api, c, "authority_action")["value"] == "확인" and cf(api, c, "action_date")["value"] == "2026-12-09"
    assert not cf(api, c, "legality_review")
    assert cf(api, c, "final_disposition")["value"] == "근신" and cf(api, c, "final_period")["value"] == "10일"
    assert cf(api, c, "reduction")["value"] == "none" and any(x["type"] == "step_done" for x in m) and not cf(api, c, "approval_needed")


def test_s7_reduction_asked_when_different(api):
    c = new_case(api)
    _patch(api, c, [{"path": "/case/decision_disposition", "value": "근신"}, {"path": "/case/decision_period", "value": "10일"}])
    start(api, 7, c)
    m = say(api, c, "2026년 12월 11일에 감경했어요", 7)
    assert cf(api, c, "authority_action")["value"] == "감경" and cf(api, c, "action_date")["value"] == "2026-12-11"
    assert cf(api, c, "reduction")["value"] == "reduced" and q(m)["slot"] == "final" and "감경한 처분" in q(m)["text"]
    say(api, c, "표창 공적이 있어서 견책으로 했어요", 7)
    assert cf(api, c, "final_disposition")["value"] == "견책"
    assert cf(api, c, "reduction")["value"] == "reduced" and "표창" in cf(api, c, "reduction_reason")["value"]


def test_s8_flow(api):
    c = start(api, 8)
    m = say(api, c, "2026년 12월 15일이요", 8)
    assert cf(api, c, "disposition_date")["value"] == "2026-12-15" and q(m)["slot"] == "delivery"
    m = say(api, c, "2026년 12월 15일 9시에 직접 줬어요", 8)
    assert cf(api, c, "delivery_status")["value"] == "delivered" and cf(api, c, "delivered_at")["value"] == "2026-12-15 09:00"


def test_s9_s10_flow(api):
    c = new_case(api)
    _patch(api, c, [{"path": "/case/final_disposition", "value": "근신"}])
    start(api, 9, c)
    say(api, c, "인사과로 통보해요", 9)
    m = say(api, c, "2026년 12월 11일에 발령했어요", 9)
    assert cf(api, c, "order_date")["value"] == "2026-12-11" and any(x["type"] == "step_done" for x in m)  # 군기교육이 아니면 입소 질문 없음
    start(api, 10, c)
    say(api, c, "근신 10일 처분을 했고 피해자에게 결과를 통보했어요", 10)
    say(api, c, "항고 기간이 남아 있어요", 10)
    say(api, c, "대대장에게 보고해요", 10)
    m = say(api, c, "2026년 12월 12일에 보고했어요", 10)
    assert cf(api, c, "report_date")["value"] == "2026-12-12" and cf(api, c, "recipient_report")["value"] == "대대장" and any(x["type"] == "step_done" for x in m)
    assert _case(api, c)["lifecycle"] == "active"  # 종결은 말로 실행하지 않는다


def test_script_steps_5_to_10(api):
    from app.documents import service as S
    from app.documents.layout import walk
    from tests.test_dialogue_script import _advance, run_steps_1_to_4

    def text(t):
        lay = S.layout_for(_db(api), _case(api, c), t, True)["layout"]
        return "".join(r["text"] for b in walk(lay) if b["type"] == "p" for r in b["runs"])
    c = run_steps_1_to_4(api)
    scene = {5: ["대대 징계위원회요, 징계권자는 대대장이에요.", "2026년 12월 1일에 요구했어요.", "2026년 12월 10일 14시, 대대 본부 회의실이요.",
                 "없어요", "둘 다 2026년 12월 3일 10시에 직접 줬어요", "2026년 12월 4일 10시에 전화로 안내했어요", MEMBERS, "해당 없어요", "없어요"],
             6: ["2026년 12월 10일 14시에 열렸어요", "본인이 출석했고 변호인은 없었어요", "모두 인정했어요", "없어요",
                 "근신 10일 3표, 견책 1표요", "근신 10일로 의결했어요"],
             7: ["의결대로요", "2026년 12월 9일이요"],
             8: ["2026년 12월 15일이요", "2026년 12월 15일 9시에 직접 줬어요", "네"],
             9: ["인사과로 통보해요", "2026년 12월 11일에 발령했어요"],
             10: ["근신 10일 처분을 했고 피해자에게 결과를 통보했어요", "항고 기간이 남아 있어요", "대대장에게 보고해요", "2026년 12월 12일에 보고했어요"]}
    for step, lines in scene.items():
        _advance(api, c)
        E.start_step(_db(api), _case(api, c), step, None)
        for t in lines:
            m = say(api, c, t, step)
        assert any(x["type"] == "step_done" for x in m), (step, [x["payload"].get("text") for x in m][-2:])
        if step == 5:
            assert "2026. 12. 10." in text("D13") and "대대 본부 회의실" in text("D13")
            t17r = text("D17R")  # 5단계 징계등 의결기록: 의결서 쪽은 없다(2026-12-06)
            assert "징계등 의결기록" in t17r.replace(" ", "") or "의결기록" in t17r
            assert "의결주문" not in t17r.replace(" ", "")
        if step == 6:
            t17 = text("D17")
            assert "근신" in t17 and "의결기록" not in t17.replace(" ", "")  # 6단계는 의결서만(2026-12-06)
        if step == 7:  # '(1) 조치'는 징계권자 자필 칸이라 비워 둔다(2026-12-05 사용자 결정)
            t17 = text("D17R")
            assert "(1) 조    치" in t17 and "조    치  확인" not in t17
        if step == 8:
            assert "근신" in text("D21") and "근신" in text("D23")


def test_late_dates_ask_year_and_continue(api):
    c = new_case(api)
    _patch(api, c, [{"path": "/case/decision_disposition", "value": "군기교육"}, {"path": "/case/decision_period", "value": "5일"}])
    start(api, 7, c)
    m = say(api, c, "대상이에요. 12월 11일에 요청했어요", 7)
    assert q(m)["text"] == "몇 년도였나요?"
    say(api, c, "2026년이요", 7)
    assert cf(api, c, "legality_review")["value"] == "applicable" and cf(api, c, "legality_requested_date")["value"] == "2026-12-11"


def test_s7_confirm_without_decision_and_defer_do_not_block(api):
    """2026-12-06 사용자 점검: 7단계 '확인' 답 뒤 '최종 조치 — 징계권자가 정한 최종 조치를 입력해 주세요'로 다음 단계가 막혔다.
    원인: 6단계 의결 결과가 비어 있으면 '확인'의 처분을 정하지 못한 채 '7단계 정리가 끝났어요'로 끝나고, 유예·심사청구는 최종 처분이 없어 규칙이 막았다."""
    from app.rules import engine as R
    c = new_case(api)
    start(api, 7, c)
    say(api, c, "확인했어요", 7)
    m = say(api, c, "2026년 12월 9일", 7)
    assert q(m)["text"] == C.ASK["final_confirmed"]
    assert R._p07_final(_case(api, c), {}).status == "fail"
    m = say(api, c, "근신 10일이에요", 7)
    assert cf(api, c, "final_disposition")["value"] == "근신" and cf(api, c, "final_period")["value"] == "10일"
    assert cf(api, c, "decision_disposition")["value"] == "근신" and any(x["type"] == "step_done" for x in m)
    assert R._p07_final(_case(api, c), {}).status == "pass"
    for said in ("유예했어요. 2026년 12월 9일", "심사청구했어요. 2026년 12월 9일"):
        c = new_case(api)
        _patch(api, c, [{"path": "/case/decision_disposition", "value": "근신"}, {"path": "/case/decision_period", "value": "10일"}])
        start(api, 7, c)
        say(api, c, said, 7)
        assert R._p07_final(_case(api, c), {}).status == "pass", said
