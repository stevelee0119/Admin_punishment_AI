"""항목 소속 단계를 실제로 묻는 단계에 맞춘다(2026-12-06 사용자 요청).

- 징계건명(charge_category)·의무 조항(duty_basis)·징계부가금 대상 여부: 2단계(예전 4·4·5)
- 비위 당시 직책(position_at_act): 1단계(비위 당시 소속·직책 질문과 같은 단계, 예전 4)
- 위원(member) 항목: 5단계(위원 수·성별·제척을 5단계에서 묻는다, 예전 6). 출석·표결(vote)은 위원회 당일이라 6단계 그대로.
지난 단계 항목을 고치면 그 항목을 실제로 묻는 단계에 '재검토'가 붙는다.
예외로 넘긴 단계의 빈 칸을 나중에 채우는 것은 보완(상단 '확인 N'이 사라짐)이라 '재검토'를 붙이지 않는다.
"""


from app.dialogue import plan
from app.domain import fields as F
from tests.test_b2 import _add, _advance, _case_with_act, _patch


def _go(api, c):
    """다음 단계로: 확인할 항목이 남았으면 예외 진행, 없으면 그냥 진행."""
    ev = api.post(f"/v1/cases/{c['id']}/evaluate", {"purpose": "transition"}, mutate=False).json()["data"]
    r, c = _advance(api, c, reason="시험" if ev["blockers"] else None)
    assert r.status_code == 200, r.text
    return c


def test_field_steps_follow_question_order():
    assert F.FIELDS["act/charge_category"].step == 2
    assert F.FIELDS["act/duty_basis"].step == 2
    assert F.FIELDS["case/surcharge_applicable"].step == 2
    assert F.FIELDS["subject/position_at_act"].step == 1
    assert F.FIELDS["subject/unit_at_act"].step == F.FIELDS["subject/position_at_act"].step == F.FIELDS["subject/rank_at_act"].step
    assert all(s.step == 5 for k, s in F.FIELDS.items() if k.startswith("member/") and k != "member/attendance")
    assert F.FIELDS["member/attendance"].step == 6  # 출석은 위원회 당일(6단계 표결 인원 확인) 확정
    assert F.KIND_STEP["member"] == 5 and F.KIND_STEP["vote"] == 6
    assert all(s.step == 6 for k, s in F.FIELDS.items() if k.startswith("vote/"))
    # 혐의사실 문안 확정(스냅샷)은 4단계 그대로
    assert F.FIELDS["act/allegation_text"].step == 4


def _ask_step(case, slot_field_check):
    """plan.next_question이 처음으로 그 항목을 묻는 단계."""
    for step in range(1, 11):
        q = plan.next_question(case, step, {})
        if q and slot_field_check(q.slot):
            return step
    return None


def test_plan_asks_charge_duty_members_in_their_field_step():
    act = {"id": "a1", "position": 1, "fields": {"title": {"value": "폭행", "knowledge_state": "known"}}}
    case = {"subject": {}, "case_fields": {}, "acts": [act], "parties": [], "materials": [], "members": [], "votes": []}
    assert plan.next_question(case, 2, {}).slot == "duty" and F.FIELDS["act/duty_basis"].step == 2
    act["fields"]["duty_basis"] = {"value": "제25조", "knowledge_state": "known"}
    assert plan.next_question(case, 2, {}).slot == "charge" and F.FIELDS["act/charge_category"].step == 2
    # 5단계 위원 질문(앞 칸을 다 채운 사건)
    cf = {k: {"value": v, "knowledge_state": "known"} for k, v in {
        "committee_name": "제1대대 징계위원회", "authority_title": "제1대대장", "referral_date": "2026-12-01",
        "hearing_datetime": "2026-12-10 14:00", "hearing_place": "대대 회의실", "hearing_directions": "본관 2층",
        "notice_doc_status": "delivered", "attend_doc_status": "delivered"}.items()}
    case["case_fields"] = cf
    assert plan.next_question(case, 5, {}).slot == "members" and F.KIND_STEP["member"] == 5


def test_review_marks_step2_when_charge_changes_later(api):
    act, c = _case_with_act(api)
    for _ in range(4):
        c = _go(api, c)
    assert c["current_step"] == 5
    c = _patch(api, c, [{"path": f"/acts/{act}/charge_category", "value": "품위유지의무위반(영내 폭행·가혹행위)"}])
    st = {s["step"]: s for s in c["steps"]}
    # 예전에는 4단계에 붙었다. 이제 징계건명을 묻는 2단계에 붙는다.
    assert st[2]["needs_review"] and not st[4]["needs_review"] and not st[1]["needs_review"]
    c = _patch(api, c, [{"path": f"/acts/{act}/duty_basis", "value": "군인의 지위 및 복무에 관한 기본법 제25조"}])
    c = _patch(api, c, [{"path": f"/acts/{act}/duty_basis", "value": "군인의 지위 및 복무에 관한 기본법 제26조"}])
    st = {s["step"]: s for s in c["steps"]}
    assert st[2]["needs_review"] and not st[4]["needs_review"]


def test_member_change_marks_step5_not_6(api):
    _, c = _case_with_act(api)
    for _ in range(6):
        c = _go(api, c)
    assert c["current_step"] == 7
    assert {s["step"]: s for s in c["steps"]}[5]["state"] == "advanced_with_exception"
    # 5단계를 예외로 넘겼고 위원이 없었다 → 처음 넣는 위원은 보완(재검토 없음)
    mid, c = _add(api, c, "member")
    st = {s["step"]: s for s in c["steps"]}
    assert not st[5]["needs_review"] and not st[6]["needs_review"]
    c = _patch(api, c, [{"path": f"/members/{mid}/role", "value": "위원장"}])
    st = {s["step"]: s for s in c["steps"]}
    assert not st[5]["needs_review"] and not st[6]["needs_review"]
    # 이미 적은 값을 바꾸면 5단계 재검토(6단계 아님)
    c = _patch(api, c, [{"path": f"/members/{mid}/role", "value": "위원"}])
    st = {s["step"]: s for s in c["steps"]}
    assert st[5]["needs_review"] and not st[6]["needs_review"]


def test_second_member_added_marks_step5(api):
    _, c = _case_with_act(api)
    for _ in range(6):
        c = _go(api, c)
    _, c = _add(api, c, "member")
    _, c = _add(api, c, "member")  # 이미 위원이 있는데 더하면 위원 구성 변경 → 재검토
    st = {s["step"]: s for s in c["steps"]}
    assert st[5]["needs_review"] and not st[6]["needs_review"]


def test_normal_advanced_step_blank_fill_still_marks_review(api):
    """정상 진행(예외 없음)한 단계는 빈 칸을 채워도 예전처럼 재검토(회귀 방지: 4단계에서 1단계 행위 요소 보완)."""
    act, c = _case_with_act(api)
    _, c = _advance(api, c)
    _, c = _advance(api, c)
    st = {s["step"]: s for s in c["steps"]}
    assert st[1]["state"] == "advanced"
    c = _patch(api, c, [{"path": f"/acts/{act}/body_part", "value": "왼쪽 뺨"}])
    st = {s["step"]: s for s in c["steps"]}
    assert st[1]["needs_review"]
