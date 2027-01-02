"""2026-12-27 사용자 요청 '되풀이 결함 고치기': 같은 질문은 두 번까지만 묻는다(두 번째는 다른 방법 안내, 세 번째는 '모름'으로 두고 넘어감).

예전에는 5~10단계에서 네 질문만 넘어가고 나머지는 끝없이 되물었으며, 넘어갈 때 이미 들은 값을 '모름'으로 지우기도 했다.
세 번째 되풀이는 사용자가 '모름'이라고 답한 것과 같은 길을 탄다(QS.said_unknown). 가상 자료만."""
from __future__ import annotations

import re

import pytest

from app.dialogue import copy as C, edit as ED, late, questions as QS
from app.dialogue import turn_apply as TA
from app.dialogue.cells import Question
from app.domain import fields as F
from tests.flow24 import CANON, flow  # noqa: F401

HELP = "같은 질문을 다시 드리게 됐어요"
SKIP = "세 번째로 같은 질문을 드리지 않을게요"
WARNING = [("/case/referral_decision", "not_required"), ("/case/not_required_reason", "초범임"), ("/case/warning_planned", "yes"),
           ("/case/authority_referral", "warning")]
# 서면경고 경로에서만 묻는 질문 → 그 질문까지 오는 데 필요한 값
ON_WARNING = {"prenotice_date": (5, []), "prenotice_received": (5, [("/case/prenotice_date", "2026-12-07")]),
              "opinion_deadline": (5, [("/case/prenotice_date", "2026-12-07"), ("/case/prenotice_received_date", "2026-12-07")]),
              "opinion_office": (5, [("/case/prenotice_date", "2026-12-07"), ("/case/prenotice_received_date", "2026-12-07"), ("/case/opinion_deadline", "2026-12-17")]),
              "opinion": (7, []), "warning_decision": (7, [("/case/opinion_summary", "의견 없음")]),
              "warning_date": (8, [("/case/subject_duty", "운전"), ("/case/future_attitude", "성실히 근무함")])}


def _place(flow, slot):  # noqa: F811
    """그 질문이 나오는 정상 경로의 자리. 돌려줌: (사건, 단계, 질문)."""
    if slot in ON_WARNING:
        step, more = ON_WARNING[slot]
        cid, _q = flow.at("base", step, {5: "committee", 7: "legality", 8: "disposition_date"}[step])
        flow.api.patch(cid, WARNING + more)
        return cid, step, {"slot": slot}
    if slot == "gender":
        cid, _q = flow.at("base", 5, "recusal")
        act = flow.case(cid)["acts"][0]["id"]
        flow.api.patch(cid, [(f"/acts/{act}/charge_category", "품위유지의무위반(성희롱)")])
        return cid, 5, {"slot": slot}
    if slot in ("subject_duty", "future_attitude"):  # 8단계 경고장 칸
        cid, _q = flow.at("base", 8, "disposition_date")
        flow.api.patch(cid, WARNING + ([("/case/subject_duty", "운전")] if slot == "future_attitude" else []))
        return cid, 8, {"slot": slot}
    for name, canon in CANON.items():
        for step in range(5, 11):
            if slot in canon["steps"].get(str(step), {}):
                try:
                    cid, q = flow.at(name, step, slot)
                except LookupError:
                    continue
                return cid, step, q
    raise LookupError(slot)


LATE = sorted(s.slot for s in QS.QUESTIONS.values() if s.asked and s.steps and min(s.steps) >= 5)


@pytest.mark.parametrize("slot", LATE)
def test_every_late_question_moves_on(flow, slot):  # noqa: F811
    cid, step, q = _place(flow, slot)
    one = flow.say(cid, step, "음", q)
    assert not one.diff and HELP in one.text(), one.text()        # 두 번째: 다른 방법을 함께 안내
    two = flow.say(cid, step, "음", q)
    assert SKIP in two.text(), two.text()                         # 세 번째로는 묻지 않는다
    assert two.next != slot
    lost = {k: v for k, v in two.diff.items() if two.before.get(k) not in (None, "<모름>")}
    assert not lost, lost                                         # 이미 들은 값은 그대로


@pytest.mark.parametrize("step,slot,said,kept", [
    (5, "committee", "제3보병대대 징계위원회요", {"case/committee_name": "제3보병대대 징계위원회"}),
    (5, "hearing", "2026년 12월 15일 14시요", {"case/hearing_datetime": "2026-12-15 14:00"}),
    (5, "hearing", "대대 본부 회의실이요", {"case/hearing_place": "대대 본부 회의실"}),
    (7, "final", "확인했어요", {"case/authority_action": "확인", "case/final_disposition": "군기교육"}),
])
@pytest.mark.parametrize("ending", [["음", "음"], ["모름"]])
def test_half_answered_question_keeps_what_was_said(flow, step, slot, said, kept, ending):  # noqa: F811
    cid, q = flow.at("base", step, slot)
    flow.say(cid, step, said, q)
    for t in ending:
        last = flow.say(cid, step, t, q)
    assert {k: last.after.get(k) for k in kept} == kept
    assert last.next != slot


@pytest.mark.parametrize("step,slot,said,key,value,nxt", [
    (5, "hearing", ["12월 15일", "2026년", "14시"], "case/hearing_datetime", "2026-12-15 14:00", "hearing"),
    (6, "held_at", ["12월 15일", "2026년", "14시"], "case/hearing_held_at", "2026-12-15 14:00", "participation"),
    (8, "delivery", ["12월 18일에 직접 줬어요", "2026년", "9시"], "case/delivered_at", "2026-12-18 09:00", "victim_result"),
])
def test_partly_heard_answer_is_not_counted(flow, step, slot, said, key, value, nxt):  # noqa: F811
    """빠진 연도·시각만 되묻는 것은 되풀이가 아니다: 알아듣지 못했다고 하지 않고 건너뛰지도 않는다."""
    cid, q = flow.at("base", step, slot)
    for t in said:
        last = flow.say(cid, step, t, q)
        assert HELP not in last.text() and SKIP not in last.text(), (t, last.text())
    assert last.after[key] == value and last.next == nxt


@pytest.mark.parametrize("step,slot,said,done", [
    (5, "referral_date", "12월 7일이요", {"case/referral_date": "<모름>"}),
    (5, "notice_delivery", "12월 8일에 직접 줬어요", {"case/notice_doc_status": "delivered", "case/notice_received_at": "<모름>"}),
    (8, "delivery", "12월 18일에 직접 줬어요", {"case/delivery_status": "delivered", "case/delivered_at": "<모름>"}),
])
def test_missing_year_moves_on_and_says_what_was_not_kept(flow, step, slot, said, done):  # noqa: F811
    cid, q = flow.at("base", step, slot)
    flow.say(cid, step, said, q)
    assert HELP in flow.say(cid, step, "음", q).text()
    last = flow.say(cid, step, "음", q)
    assert {k: last.after.get(k) for k in done} == done and last.next != slot
    assert "빠진 부분" in last.text() and said[:3] in last.text()  # 적지 못한 말을 밝힌다


def test_vote_mismatch_moves_on(flow):  # noqa: F811
    cid, q = flow.at("base", 6, "vote")
    flow.say(cid, 6, "근신 10일 1표요", q)
    flow.say(cid, 6, "음", q)
    last = flow.say(cid, 6, "음", q)
    assert SKIP in last.text() and last.next == "decision_result"


def test_counsel_name_unknown_keeps_attendance(flow):  # noqa: F811
    cid, q = flow.at("base", 6, "participation")
    first = flow.say(cid, 6, "본인이 출석했고 변호인도 있었어요", q)
    assert first.next == "participation"
    last = flow.say(cid, 6, "모름", q)
    assert "출석" in last.after["case/participation"] and last.next == "admission"


def test_requested_approval_stays_when_date_is_unknown(flow):  # noqa: F811
    cid, q = flow.at("officer", 7, "approval")
    flow.say(cid, 7, "12월 17일에 승인 요청했어요", q)
    last = flow.say(cid, 7, "모름", q)
    assert last.after["case/approval_needed"] == "yes" and last.next == "approval_reply"


def test_requested_legality_stays_when_date_is_unknown(flow):  # noqa: F811
    cid, q = flow.at("base", 7, "legality")
    flow.say(cid, 7, "적법성심사는 12월 16일에 요청했어요", q)
    last = flow.say(cid, 7, "모름", q)
    assert last.after["case/legality_review"] == "applicable" and last.next == "legality_reply"


def test_confirmed_action_without_decision_does_not_loop(flow):  # noqa: F811
    """의결 결과를 모르는 사건: '확인'한 처분을 모른다고 하면 끝없이 되묻지 않는다."""
    cid, q = flow.at("base", 6, "decision_result")
    flow.say(cid, 6, "모름", q)
    first = flow.say(cid, 7, "확인했어요. 2026년 12월 16일이요", q)
    assert first.next == "final"
    last = flow.say(cid, 7, "모름", q)
    assert last.next != "final" and last.after["case/authority_action"] == "확인"


def test_waiting_is_not_counted(flow):  # noqa: F811
    cid, q = flow.at("base", 5, "referral_date")
    for _ in range(3):
        t = flow.say(cid, 5, "잠깐만요", q)
        assert not t.diff and HELP not in t.text() and SKIP not in t.text() and t.next == "referral_date"


@pytest.mark.parametrize("said,kept", [
    ("11월 3일 21시에 생활관에서 후임 일병 피해자 A의 뺨을 때렸어요", {"act1/date_text": "11. 3.", "act1/time_text": "21:00"}),
    ("2026년 11월 3일에 생활관에서 후임 일병 피해자 A의 뺨을 때렸어요", {"act1/date_exact": "2026-11-03"}),
])
def test_step1_date_survives_the_skip(flow, said, kept):  # noqa: F811
    """1단계: 연도나 시각을 끝내 듣지 못해도 앞서 들은 날짜는 남는다(예전에는 일시 전체를 '모름'으로 지우고 다시 물었다)."""
    cid, q = flow.at("base", 1, "acts")
    before = flow.say(cid, 1, said, q).after
    assert {k: before.get(k) for k in kept} == kept
    for _ in range(3):
        last = flow.say(cid, 1, "음", q)
        if last.next != "when":
            break
    assert last.next != "when" and SKIP in last.text()
    assert {k: last.after.get(k) for k in kept} == kept
    assert last.after["act1/date_mode"] == before["act1/date_mode"]


def test_step1_year_unknown_is_asked_once_then_time(flow):  # noqa: F811
    """연도를 모른다고 하면 월·일을 남기고 그 일의 연도를 다시 묻지 않는다. 시각도 듣지 못했으면 이어서 시각을 묻는다."""
    cid, q = flow.at("base", 1, "acts")
    flow.say(cid, 1, "11월 3일에 생활관에서 후임 일병 피해자 A의 뺨을 때렸어요", q)
    a = flow.say(cid, 1, "모름", q)
    assert a.after["act1/date_text"] == "11. 3." and "act1/time_text" not in a.diff and "몇 시" in a.text()
    assert C.SKIPPED in a.text()
    b = flow.say(cid, 1, "모름", q)
    assert "시간불상" in b.after["act1/time_text"] and b.after["act1/date_text"] == "11. 3." and b.next != "when"


def test_step1_yearless_date_answer_is_kept_when_year_is_unknown(flow):  # noqa: F811
    cid, q = flow.at("base", 1, "acts")
    flow.say(cid, 1, "생활관에서 후임 일병 피해자 A의 뺨을 때렸어요", q)
    assert "몇 년도" in flow.say(cid, 1, "11월 3일 21시요", q).text()
    t = flow.say(cid, 1, "모름", q)
    assert (t.after.get("act1/date_text"), t.after.get("act1/time_text")) == ("11. 3.", "21:00") and t.next != "when"


@pytest.mark.parametrize("slot", LATE)
def test_the_way_to_fill_in_later_really_works(flow, slot):  # noqa: F811
    """넘어가며 알려 주는 말('‘○○을 …(으)로 바꿔 줘’')을 그대로 하면 그 칸에 들어간다."""
    cid, step, q = _place(flow, slot)
    flow.say(cid, step, "음", q)
    text = flow.say(cid, step, "음", q).text()
    m = re.search(r"‘([^’]+?)[을를] …\(으\)로 바꿔 줘’", text)
    if not m:
        assert "우측 문서에서" in text
        return
    spec = next(s for s in F.FIELDS.values() if s.label == m.group(1))
    value, want = {"date": ("2026년 12월 20일", "2026-12-20"), "datetime": ("2026년 12월 20일 14시", "2026-12-20 14:00")}.get(spec.type, ("새 내용", "새 내용"))
    t = flow.say(cid, step, f"{m.group(0)[1:-1].replace('…(으)로', value + '으로')}", q)
    if spec.key == "fact_admission":
        want = late.shape(spec.key, want)  # 말로 고친 값도 그 질문의 답과 같은 모양(기록체)으로 들어간다
    assert t.diff.get(f"{spec.scope}/{spec.key}") == want, (t.diff, t.text())


def test_label_letters_are_not_read_as_particles():
    """'찾아오는'의 '는', '남은'의 '은'에서 끊어 칸에 '방법을 본관 2층'이 들어가던 결함."""
    got = [(c.key, c.value) for c in (ED.parse(t, s) for t, s in (
        ("찾아오는 방법을 본관 2층으로 바꿔 줘", 5), ("남은 절차를 기록 이관으로 바꿔 줘", 10), ("장소를 3생활관으로 바꿔 줘", 1), ("계급은 병장으로 고쳐 주세요", 1)))]
    assert got == [("hearing_directions", "본관 2층"), ("remaining_procedures", "기록 이관"), ("location", "3생활관"), ("rank", "병장")]


def test_pointed_follow_up_at_step4_is_not_a_repeat(flow):  # noqa: F811
    """4단계 '달라진 점'은 못 읽은 말을 짚어 되묻는다: 그 물음에 '같은 질문을 다시 드리게 됐어요'를 덧붙이지 않는다."""
    t = flow.turn("base", 4, "change", "조금 달라졌어요")
    assert t.next == "change" and HELP not in t.text(), t.text()


def test_follow_up_about_another_slot_is_not_a_repeat():
    """못 읽은 말이 이미 한 번 있었어도, 다른 칸의 값을 알아듣고 되묻는 말은 되풀이가 아니다(앞 질문을 '모름'으로 넘기지 않음)."""
    q = Question("referral_date", "의결요구는 언제 했나요?")
    plain = TA._asking_key(5, q, {})
    asks = [{"need": "dt_year", "slot": "hearing", "text": "12월 1일"}, {"need": "confirm_answer", "text": "회의실이요"},
            {"need": "place_dt", "field": "hearing_datetime", "text": "12월 1일"}]
    keys = [TA._asking_key(5, q, p) for p in asks]
    assert plain not in keys and len(set(keys)) == len(keys)
    assert keys[0] == TA._asking_key(5, q, dict(asks[0]))  # 들은 것이 그대로인 되묻기는 되풀이로 센다
    assert TA._asking_key(1, q, {"need": "time", "act_id": "a"}) == TA._asking_key(1, q, {})  # 들은 것 없이 빠진 것만 적힌 되묻기
