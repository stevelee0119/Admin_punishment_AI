"""사용자 실사용 의견(2026-12-02) 반영: 더 말한 정보 반영·연도만 묻기·부대 이름·4단계 건의. 가상 문장만. 규칙 추출(Mock)로 시험."""
from __future__ import annotations

from tests.conftest import new_case


def _case(api, c):
    return api.get(f"/v1/cases/{c['id']}").json()["data"]


def start(api, c, step=1):
    r = api.post(f"/v1/cases/{c['id']}/dialogue/start", {"step": step})
    assert r.status_code == 201, r.text
    return r.json()["data"]


def say(api, c, text, step=1):
    r = api.post(f"/v1/cases/{c['id']}/dialogue/messages", {"step": step, "text": text, "expected_revision": _case(api, c)["revision"]})
    assert r.status_code == 201, r.text
    return r.json()["data"]


def q(msgs):
    qs = [m for m in msgs if m["type"] == "question"]
    return qs[-1]["payload"] if qs else None


def sv(api, c, k):
    cell = _case(api, c)["subject"].get(k) or {}
    return cell.get("value")


def _subject(api, text="본부근무대 상병 김가상이고 운전병이에요."):
    c = new_case(api)
    start(api, c)
    m = say(api, c, text)
    return c, m


# ---- 8. 숫자 없는 부대 이름 ----
def test_unit_names_without_numbers():
    from app.inference import extract as X
    for unit in ("본부근무대", "근무지원단", "정비대대", "○○사령부 본부대", "근무지원단 정비대대", "제3보병대대 1중대"):
        got = {c.path: c.value for c in X.rule_extract(f"{unit} 상병 김가상이고 운전병이에요.", extract_fields.SPECS["s01_subject"], {})}
        assert got.get("/subject/unit") == unit, (unit, got)
        assert got["/subject/name"] == "김가상" and got["/subject/position"] == "운전병"
    assert extract_names.find_unit("본부근무대요") == "본부근무대"
    assert extract_names.find_unit("상대에게 반대했어요") is None  # 부대 이름이 아닌 '…대'


def test_unit_only_answer_is_accepted(api):
    c, m = _subject(api, "상병 김가상이고 운전병이에요.")
    assert "소속" in q(m)["text"]
    m = say(api, c, "본부근무대요")
    assert sv(api, c, "unit") == "본부근무대" and "소속" not in q(m)["text"]


# ---- 6. 한 번 물은 것은 다시 묻지 않음 ----
def test_subject_all_at_once_asked_once(api):
    c, m = _subject(api)
    assert (sv(api, c, "unit"), sv(api, c, "rank"), sv(api, c, "name"), sv(api, c, "position")) == ("본부근무대", "상등병", "김가상", "운전병")
    assert q(m)["slot"] == "service_number"  # 소속·직책을 다시 묻지 않음


def test_act_sentence_with_date_place_target_not_reasked(api):
    c, _ = _subject(api)
    say(api, c, "나중에")
    say(api, c, "네, 같아요")
    m = say(api, c, "2026년 11월 3일 21시경 2생활관에서 후임 일병 피해자 A의 뺨을 손바닥으로 때렸어요.")
    a = _case(api, c)["acts"][0]["fields"]
    assert a["target"]["value"] == "후임 일병(피해자 A)" and a["location"]["value"] == "2생활관"
    assert q(m)["slot"] not in ("target", "when", "location", "body_part", "force")
    pv = next(x for x in m if x["type"] == "applied")["payload"]["preview"]
    assert pv == "징계혐의자는 2026. 11. 3. 21:00경 2생활관에서 피해자 A(후임 일병)의 뺨을 손바닥으로 때려 폭행하였다."


# ---- 7. '12. 2.'와 'HH시 MM분': 연도만 묻고 월·일·시간은 그대로 ----
def test_dot_month_day_and_times():
    from app.dialogue import when
    from app.inference import extract as X
    hits = extract_dates.find_dates("12. 2. 아침에 08시 30분까지 출근해야 하는데", known_only=False)
    assert [(h.quote, h.value) for h in hits] == [("12. 2.", None)]
    assert extract_dates.find_dates("12. 2. 08시 30분", known_only=False)[0].quote == "12. 2."  # 2012-02-08이 아님
    assert extract_dates.find_dates("혈중알코올농도 0.08.", known_only=False) == []
    assert when.parse("12. 2. 08시 30분에서 09시", prev_year=2026).dates == ["2026-12-02"]
    assert when.parse("12. 2. 08시 30분에서 09시").time_text == "08:30~09:00"
    assert when.parse("2시간 동안 자리를 비웠다").time_text is None  # '2시간'은 시각이 아님


LATE = "12. 2. 아침에 늦잠을 자서 08시 30분까지 출근해야 하는데, 09시에 출근해서 무단이탈을 했어요."


def test_late_arrival_asks_only_year(api):
    c, _ = _subject(api)
    say(api, c, "나중에")
    say(api, c, "네, 같아요")
    m = say(api, c, LATE)
    applied = next(x for x in m if x["type"] == "applied")["payload"]
    assert "일시불상" not in applied["preview"] and applied["preview"].startswith("징계혐의자는 12. 2. 늦잠을 자서 08:30경까지")
    assert q(m)["text"].startswith("12월 2일은 몇 년도였나요?")
    m = say(api, c, "2026년이요")
    a = {k: v["value"] for k, v in _case(api, c)["acts"][0]["fields"].items()}
    assert a["date_exact"] == "2026-12-02" and a["leave_from"] == "08:30" and a["leave_to"] == "09:00" and a["circumstance"] == "늦잠을 자서"
    assert "12. 2." not in a["content"]
    assert q(m)["slot"] == "location" and "근무해야 했던 장소" in q(m)["text"]  # 시간·동기는 다시 묻지 않음
    m = say(api, c, "본부근무대 행정반이요")
    pv = next(x for x in m if x["type"] == "applied")["payload"]["preview"]
    assert pv == ("징계혐의자는 2026. 12. 2. 늦잠을 자서 08:30경까지 근무지인 본부근무대 행정반에 출근하여야 함에도 "
                  "09:00경 출근하여 08:30경부터 09:00경까지 근무지를 이탈하였다.")
    assert q(m)["slot"] == "more_acts"  # 징계번호 전 '더 반영할 사항'(2026-12-14 사용자 요청)


def test_late_arrival_year_unknown_keeps_month_day(api):
    c, _ = _subject(api)
    say(api, c, "나중에")
    say(api, c, "네, 같아요")
    say(api, c, LATE)
    say(api, c, "모르겠어요")
    a = {k: v["value"] for k, v in _case(api, c)["acts"][0]["fields"].items()}
    assert a["date_mode"] == "free_text" and a["date_text"] == "12. 2." and a["leave_from"] == "08:30"


# ---- 10·11·13. 문구와 3단계 질문 ----
def test_copy_and_plan_changes():
    from app.dialogue import copy as C
    from app.dialogue import plan
    # 3단계 포상·처벌 질문은 사용자 결정(2026-12-05)으로 삭제됨 — 문구도 남기지 않는다(확인서에서 받음)
    assert "awards" not in C.ASK and not any("상과 벌" in v for v in C.ASK.values())
    assert "징계의결요구 여부를 결정하는 단계" in C.INTRO[4] and "넘길지" not in C.INTRO[4]
    case = {"subject": {}, "case_fields": {"award_status": {"value": "none", "knowledge_state": "known"},
                                           "conduct": {"value": "성실", "knowledge_state": "known"}},
            "acts": [], "parties": [], "materials": []}
    assert plan.next_question(case, 3, {}).slot == "materials"  # 정상 참작 사유는 묻지 않음


# ---- 17·18. 4단계 건의 ----
def _step4(api, answer):
    from app.dialogue import engine as E
    from tests.test_dialogue_engine import _db, fake_extractor
    c = new_case(api)
    engine_base._save(_db(api), c["id"], 4, {"flags": []})
    for t in ("변경 없어요", "가상 의견입니다"):
        E.handle(_db(api), _case(api, c), 4, t, fake_extractor, None)
    m = E.handle(_db(api), _case(api, c), 4, answer, fake_extractor, None)
    cf = _case(api, c)["case_fields"]
    return {k: (cf.get(k) or {}).get("value") for k in ("referral_decision", "warning_planned")}, m


def test_decision_three_choices(api):
    from app.dialogue import copy as C
    assert all(w in C.ASK["decision"] for w in ("징계의결요구", "징계의결불요구", "징계의결불요구(서면경고)", "징계권자"))
    assert _step4(api, "징계의결요구로 건의할게요")[0] == {"referral_decision": "request", "warning_planned": None}
    got, m = _step4(api, "징계의결불요구로 할게요")
    assert got == {"referral_decision": "not_required", "warning_planned": "no"} and q(m)["slot"] == "not_required_reason"
    got, m = _step4(api, "징계의결불요구(서면경고)요")
    assert got == {"referral_decision": "not_required", "warning_planned": "yes"}


def test_d09_suggestion_and_authority_cell_blank():
    from app.documents import catalog_b2 as B
    def case(**cf):
        return {"subject": {}, "acts": [{"id": "a", "position": 1, "fields": {
                    "title": {"value": "늦잠을 자서 늦게 출근", "knowledge_state": "known"},
                    "charge_category": {"value": "복종의무위반(근무지이탈금지의무 위반)", "knowledge_state": "known"}}}],
                "materials": [], "awards": [], "parties": [],
                "case_fields": {k: {"value": v, "knowledge_state": "known"} for k, v in cf.items()}}
    pv, fields, _ = B.fact_report(case(referral_decision="request", mitigation="반성"))
    assert pv["charge"] == "복종의무위반(근무지이탈금지의무 위반)" and fields["suggestion"] == "징계의결요구"
    assert fields["mitigation"] == ["상벌발췌확인서"]
    _, fields, _ = B.fact_report(case(referral_decision="not_required", warning_planned="yes", not_required_reason="초범"))
    assert fields["suggestion"] == "징계의결불요구(서면경고)"  # 이유는 불요구 사유서(D32)에만(2026-12-14 사용자 결정)
    assert fields["authority_action"] is None  # '징계권자의 조치'란은 비움(2026-12-03: 서식 문구 '요구'도 지움)


def test_subject_answer_with_act_applies_both(api):
    c, m = _subject(api, "본부근무대 상병 김가상이고 운전병인데, " + LATE)
    assert sv(api, c, "unit") == "본부근무대" and sv(api, c, "position") == "운전병"
    a = _case(api, c)["acts"][0]["fields"]
    assert a["leave_from"]["value"] == "08:30" and q(m)["text"].startswith("12월 2일은 몇 년도였나요?")
    m = say(api, c, "2026년이요")
    assert q(m)["slot"] == "service_number"  # 행위는 이미 들었으니 '어떤 일이 있었는지'를 다시 묻지 않음


# ---- 20·21·22. 5단계: 징계권자·위원회, 고지서·출석통지서 전달 ----
def _s5(api, c=None):
    from app.dialogue import engine as E
    from tests.test_dialogue_engine import _db
    c = c or new_case(api)
    return c, E.start_step(_db(api), _case(api, c), 5, None)


def _say5(api, c, text):
    from app.dialogue import engine as E
    from tests.test_dialogue_engine import _db, fake_extractor
    return E.handle(_db(api), _case(api, c), 5, text, fake_extractor, None)


def cfv(api, c, k):
    return (_case(api, c)["case_fields"].get(k) or {}).get("value")


def test_committee_from_saved_settings(api):
    r = api.patch("/v1/settings", {"values": {"authority.title": "3대대장"}})
    assert r.status_code == 200, r.text
    c, m = _s5(api)
    assert cfv(api, c, "authority_title") == "3대대장" and cfv(api, c, "committee_name") == "3대대 징계위원회"
    assert q(m)["slot"] == "referral_date"  # 저장된 정보가 있으면 묻지 않음


def test_committee_names_derived():
    from app.dialogue import late
    assert late.committee_of("1사단장") == "1사단 징계위원회" and late.committee_of("본부근무대장") == "본부근무대 징계위원회"
    assert late.committee_parts("3대대 징계위원회이고 징계권자는 3대대장이에요") == ("3대대 징계위원회", "3대대장")
    assert late.committee_parts("본부근무대장이 징계권자입니다") == (None, "본부근무대장")


def test_committee_answer_not_asked_again(api):
    for text, com, auth in (("3대대 징계위원회이고 징계권자는 3대대장이에요", "3대대 징계위원회", "3대대장"),
                            ("본부근무대장이 징계권자입니다", "본부근무대 징계위원회", "본부근무대장")):
        c, _ = _s5(api)
        m = _say5(api, c, text)
        assert (cfv(api, c, "committee_name"), cfv(api, c, "authority_title")) == (com, auth)
        assert q(m)["slot"] == "referral_date"
    c, _ = _s5(api)
    m = _say5(api, c, "대대 징계위원회예요")
    assert q(m)["slot"] == "committee" and q(m)["text"].startswith("징계권자 직위도")  # 남은 것만
    m = _say5(api, c, "대대장이요")
    assert cfv(api, c, "authority_title") == "대대장" and q(m)["slot"] == "referral_date"


def _to_delivery(api):
    c, _ = _s5(api)
    for t in ("3대대 징계위원회이고 징계권자는 3대대장이에요", "2026년 12월 1일에 요구했어요.", "2026년 12월 10일 14시, 대대 본부 회의실이요.", "없어요", "없어요"):
        m = _say5(api, c, t)
    assert q(m)["slot"] == "notice_delivery"
    return c


def test_attend_delivery_same_as_notice(api):
    c = _to_delivery(api)
    m = _say5(api, c, "고지서는 2026년 12월 3일 10시에 직접 줬어요")
    assert q(m)["slot"] == "attend_delivery"
    m = _say5(api, c, "같이 전달했어요")
    assert cfv(api, c, "attend_doc_status") == "delivered" and cfv(api, c, "attend_received_at") == "2026-12-03 10:00"
    assert q(m)["slot"] == "members"  # 위원 수는 5단계 의결기록용으로 이어서 묻는다(2026-12-06 사용자 요청)


def test_attend_delivery_same_day_other_time(api):
    c = _to_delivery(api)
    _say5(api, c, "고지서는 2026년 12월 3일 10시에 직접 줬어요")
    _say5(api, c, "같은 날 15시에 줬어요")
    assert cfv(api, c, "attend_received_at") == "2026-12-03 15:00"


def test_both_delivered_together_skips_second_question(api):
    c = _to_delivery(api)
    m = _say5(api, c, "고지서랑 출석통지서를 2026년 12월 3일 10시에 함께 전달했어요")
    assert cfv(api, c, "attend_received_at") == "2026-12-03 10:00" and cfv(api, c, "notice_received_at") == "2026-12-03 10:00"
    assert q(m)["slot"] == "members"  # 두 번째 전달 질문을 건너뛰고 위원 수(2026-12-06 의결기록 5단계)


# ---- 24. 6단계: 표결로 의결 결과를 계산해 제안하고 확인받기(군인 징계령 제14조제3항) ----
def _s6_votes(api, members, votes):
    from app.dialogue import engine as E
    from tests.test_dialogue_engine import _db
    from tests.test_dialogue_s5_10 import GENDER
    c = new_case(api)
    E.start_step(_db(api), _case(api, c), 6, None)
    for t in (members, "해당 없어요", "2026년 12월 10일 14시에 열렸어요", "본인이 출석했고 변호인은 없었어요", "모두 인정했어요", "없어요"):
        _say(api, c, t, 6)
    return c, _say(api, c, votes, 6)


def _say(api, c, text, step):
    from app.dialogue import engine as E
    from tests.test_dialogue_engine import _db, fake_extractor
    return E.handle(_db(api), _case(api, c), step, text, fake_extractor, None)


THREE = "위원장은 부대대장 중령, 위원은 작전과장 소령, 인사과장 대위요."
FIVE = "위원장은 부대대장 중령, 위원은 작전과장 소령, 인사과장 대위, 군수과장 대위, 주임원사요."


def test_vote_proposal_user_example(api):
    c, m = _s6_votes(api, THREE, "군기교육 1일, 감봉 1월, 근신 10일 각 1표")
    assert len(_case(api, c)["votes"]) == 3 and not cfv(api, c, "decision_disposition")  # 확인 전에는 쓰지 않음
    note = next(x for x in m if x["type"] == "notice" and "제14조제3항" in x["payload"]["text"])["payload"]
    # 간결한 설명(2026-12-05 사용자 지정): 조문 원문은 본문 대신 근거(sources)로 붙인다
    assert "과반수는 2표" in note["text"] and note["text"].endswith("(군인 징계령 제14조제3항)")
    assert "DEC_MDD:제14조" in {s_["id"] for s_ in note["sources"]}
    assert q(m)["slot"] == "decision_result" and q(m)["text"].startswith("‘감봉 1월’로 의결된 것이 맞나요?")
    m = _say(api, c, "네, 맞아요", 6)
    assert (cfv(api, c, "decision_disposition"), cfv(api, c, "decision_period")) == ("감봉", "1월")
    assert any(x["type"] == "step_done" for x in m)


def test_vote_proposal_heaviest_has_majority_and_user_override(api):
    c, m = _s6_votes(api, FIVE, "군기교육 5일 3표, 근신 10일 2표")
    assert q(m)["text"].startswith("‘군기교육 5일’로 의결된 것이 맞나요?")
    _say(api, c, "근신 10일로 의결했어요", 6)  # 사용자가 말한 값이 의결 결과(계산과 다르면 알리기만)
    assert (cfv(api, c, "decision_disposition"), cfv(api, c, "decision_period")) == ("근신", "10일")


def test_vote_proposal_five_members_cumulative(api):
    c, m = _s6_votes(api, FIVE, "감봉 2월 1표, 감봉 1월 1표, 휴가단축 5일 2표, 견책 1표")
    assert q(m)["text"].startswith("‘휴가단축 5일’로 의결된 것이 맞나요?")  # 1+1+2 = 4 ≥ 3(5명 과반수)
    m = _say(api, c, "아니요", 6)
    assert q(m)["slot"] == "decision_result" and not cfv(api, c, "decision_disposition")


# ---- 26·27·28. 7단계: 조건부 질문(군기교육·강등)과 징계권자 조치(확인·감경·심사청구) ----
def _s7(api, disp, period=None):
    from tests.test_b2 import _patch
    from app.dialogue import engine as E
    from tests.test_dialogue_engine import _db
    c = new_case(api)
    vals = [{"path": "/case/decision_disposition", "value": disp}] + ([{"path": "/case/decision_period", "value": period}] if period else [])
    _patch(api, c, vals)
    return c, E.start_step(_db(api), _case(api, c), 7, None)


def _slots_until_done(api, c, answers):
    seen = []
    for t in answers:
        m = _say(api, c, t, 7)
        if q(m):
            seen.append(q(m)["slot"])
    return seen


def test_s7_gamgbong_no_legality_no_approval(api):
    for disp, per in (("감봉", "1월"), ("근신", "10일"), ("견책", None), ("휴가단축", "5일")):
        c, m = _s7(api, disp, per)
        assert q(m)["slot"] == "final"  # 조치 내용과 일자를 한 질문으로(2026-12-05 사용자 지정)
        m = _say(api, c, "확인이요", 7)
        assert q(m)["slot"] == "final" and "일자" in q(m)["text"]  # 빠진 조치 일자만 다시 묻는다
        m = _say(api, c, "2026년 12월 9일이요", 7)
        assert cfv(api, c, "action_date") == "2026-12-09"
        assert q(m) is None and any(x["type"] == "step_done" for x in m)
        assert not cfv(api, c, "legality_review") and not cfv(api, c, "approval_needed")


def test_s7_military_education_asks_legality_only(api):
    c, m = _s7(api, "군기교육", "5일")
    assert q(m)["slot"] == "legality"
    _say(api, c, "2026년 12월 11일에 요청했어요", 7)
    m = _say(api, c, "아직이에요", 7)
    assert q(m)["slot"] == "final"
    m = _say(api, c, "확인", 7)
    assert cfv(api, c, "final_disposition") == "군기교육" and q(m)["slot"] == "final"  # 승인 질문 없음, 조치 일자만 다시 물음


def test_s7_demotion_asks_approval_only(api):
    c, m = _s7(api, "강등")
    assert q(m)["slot"] == "final"  # 적법성심사 없음
    m = _say(api, c, "2026년 12월 11일에 의결대로 확인했어요", 7)
    assert q(m)["slot"] == "approval" and "연대장, 함정장 및 전대장" in q(m)["text"]


def test_s7_reduction_changes_conditions(api):
    c, m = _s7(api, "강등")
    _say(api, c, "감경했어요", 7)
    m = _say(api, c, "표창 공적이 있어 군기교육 10일로 했어요", 7)
    assert cfv(api, c, "final_disposition") == "군기교육" and cfv(api, c, "reduction") == "reduced"
    assert q(m) is None or q(m)["slot"] != "approval"  # 감경 뒤 강등이 아니므로 승인 질문 없음


def test_s7_review_request_guides_and_asks_result(api):
    c, m = _s7(api, "근신", "10일")
    m = _say(api, c, "심사청구를 했어요", 7)
    # 조치 내용은 징계(원심)사건기록용으로 저장(의결기록 '(1) 조치'는 자필, 2026-12-05 사용자 지정), 근거·할 일 안내
    assert cfv(api, c, "authority_action") == "심사청구"
    assert any(x["type"] == "notice" and "제59조제7항" in x["payload"]["text"] for x in m)
    assert q(m)["slot"] == "final" and "일자" in q(m)["text"]


def test_resolution_form_authority_action(api):
    """'(1) 조치'는 징계권자 자필 칸: 예전에 저장된 값이 있어도 채우지 않는다(2026-12-05 사용자 결정)."""
    from app.documents import catalog_c as CC
    case = {"subject": {}, "acts": [], "materials": [], "awards": [], "parties": [], "members": [], "votes": [],
            "case_fields": {"authority_action": {"value": "감경", "knowledge_state": "known"}}}
    _, fields, _ = CC.resolution_record(case)  # 의결기록은 5단계 별도 문서(2026-12-06 사용자 요청)
    assert fields["authority_action"] is None


# ---- 29·32. 건명 칸은 고른 징계건명만 / 31. 단계별 주어 ----
def _doc_case():
    k = lambda v: {"value": v, "knowledge_state": "known"}  # noqa: E731
    act = {"act_id": "a1", "position": 1, "title": "아침에 늦잠을 자서 늦게 출근", "content": "아침에 늦잠을 자서 늦게 출근",
           "charge_category": "복종의무위반(근무지이탈금지의무 위반)", "date_mode": "exact", "date_exact": "2026-12-02",
           "specific": "08:30까지 출근하여야 함에도 09:00경 출근함", "location": "행정반"}
    return {"subject": {"name": k("김가상"), "rank": k("상병"), "unit": k("본부근무대"), "position": k("운전병")},
            "acts": [{"id": "a1", "position": 1, "fields": {x: k(act[x]) for x in ("title", "content", "charge_category")}}],
            "allegation_snapshot": {"is_current": True, "content": [act]}, "materials": [], "awards": [], "parties": [],
            "members": [], "votes": [], "settings": {},
            "case_fields": {"final_disposition": k("근신"), "final_period": k("10일"), "decision_disposition": k("근신"),
                            "decision_period": k("10일")}}


def test_charge_cells_use_chosen_charge():
    from app.documents import catalog_c as CC
    case = _doc_case()
    for fn in (CC.disposition, CC.resolution, CC.case_record):
        _, fields, _ = fn(case)
        assert fields["charge"] in ("복종의무위반(근무지이탈금지의무 위반)", ["복종의무위반(근무지이탈금지의무 위반)"]), fn.__name__
        assert "늦잠" not in str(fields["charge"])
    _, fields, _ = CC.receipt(case)
    assert "에 대한 복종의무위반(근무지이탈금지의무 위반) 사건의 징계처분서 1부를" in fields["body"]  # 수령증은 한 문장(2026-12-04)
    assert "늦잠" not in str(fields)  # 수령증에는 사실 서술이 없다


def test_subject_term_by_stage():
    from app.documents import catalog_c as CC
    case = _doc_case()
    att = " ".join(CC.disposition_attachment(case)[0]["facts_block"])
    assert "징계대상자는" in att and "징계혐의자" not in att
    _, res, _ = CC.resolution(case)
    assert "징계심의대상자는" in " ".join(res["facts"]) and "징계혐의자" not in " ".join(res["facts"])
    _, rq, _ = CC.request_notice(case)
    assert rq["facts"] == "별지 참조"  # 고지서는 '별지 참조', 사실은 고지서 별지에(2026-12-04)
    assert "징계심의대상자는" in " ".join(CC.request_notice_attachment(case)[0]["facts_block"])
    from app.documents import catalog_forms as CF
    assert "징계혐의자는" in " ".join(CF.fact_attachment(case)[0]["facts_block"])
    assert case["allegation_snapshot"]["content"][0]["specific"].startswith("08:30")  # 저장한 스냅샷은 그대로


def test_result_report_hint():
    from app.dialogue import copy as C
    assert C.ASK["recipient_report"].endswith("(직근 상급부대 법무실로 보내야 해요)")
    assert C.EXAMPLE["recipient_report"].startswith("직근 상급부대 법무실")


def test_result_report_recipient_multiword(api):
    from tests.test_b2 import _patch
    from app.dialogue import engine as E
    from tests.test_dialogue_engine import _db
    c = new_case(api)
    _patch(api, c, [{"path": "/case/result_summary", "value": "근신 10일"}, {"path": "/case/remaining_procedures", "value": "없음"}])
    E.start_step(_db(api), _case(api, c), 10, None)
    _say(api, c, "직근 상급부대 법무실로 보내요", 10)
    assert cfv(api, c, "recipient_report") == "직근 상급부대 법무실"


# ---- 35. 모든 서식의 건명 칸(징계건명·비행건명)은 2단계에서 고른 건명 ----
import json as _json  # noqa: E402
from pathlib import Path as _Path  # noqa: E402

import pytest  # noqa: E402
from app.dialogue import engine_base  # noqa: E402
from app.inference import extract_dates  # noqa: E402
from app.inference import extract_fields  # noqa: E402
from app.inference import extract_names  # noqa: E402

_FS = _json.loads((_Path(__file__).resolve().parents[2] / "packages/content/form-sets/mnd-hunryeong-3084/formset.json").read_text(encoding="utf-8"))
_CHARGE_KEYS = ("charge", "record_charge")
_CHARGE_FORMS = [(f["doc"], f["role"], k) for f in _FS["forms"] for k in _CHARGE_KEYS if k in (f.get("anchors") or {})]


@pytest.mark.parametrize("doc,role,key", _CHARGE_FORMS)
def test_every_charge_cell_is_chosen_charge(doc, role, key):
    from app.documents.templates import ROLES
    case = _doc_case()
    case["case_fields"].update({k: {"value": v, "knowledge_state": "known"} for k, v in
                                (("referral_decision", "not_required"), ("warning_planned", "yes"), ("proceed_decision", "not_proceed"),
                                 ("notice_kind", "수사기관"))})
    _, fields, _ = ROLES[role](case)
    val = fields[key]
    assert val in ("복종의무위반(근무지이탈금지의무 위반)", ["복종의무위반(근무지이탈금지의무 위반)"]), (doc, val)
    case["allegation_snapshot"] = None
    case["acts"][0]["fields"].pop("charge_category")  # 건명을 고르기 전에는 행위 내용으로 채우지 않고 빈칸
    _, fields, _ = ROLES[role](case)
    assert "늦잠" not in str(fields.get(key) or ""), (doc, fields.get(key))


def test_committee_from_chief_and_commander_titles(api):
    """2026-12-06 사용자 요청: 징계권자 '참모총장' → '육군본부 징계위원회'(예전 '참모총 징계위원회'), ○○사령관 → ○○사령부."""
    from app.dialogue import late
    assert late.committee_of("참모총장") == "육군본부 징계위원회"
    assert late.committee_of("제2작전사령관") == "제2작전사령부 징계위원회"
    assert late.committee_of("0대대장") == "0대대 징계위원회" and late.committee_of("본부근무대장") == "본부근무대 징계위원회"
    assert late.auto_committee("참모총 징계위원회", "참모총장") and not late.auto_committee("육본 징계위원회", "참모총장")
    c, _ = _s5(api)
    _say5(api, c, "참모총장이 징계권자입니다")
    assert (cfv(api, c, "committee_name"), cfv(api, c, "authority_title")) == ("육군본부 징계위원회", "참모총장")
    r = api.patch("/v1/settings", {"values": {"authority.title": "참모총장"}})
    assert r.status_code == 200, r.text
    c, _ = _s5(api)
    assert cfv(api, c, "committee_name") == "육군본부 징계위원회"


def test_s7_demotion_asks_approval_reply_so_rule_can_pass(api):
    """강등 승인: 건의 뒤 회신을 묻는다. 묻지 않으면 P07_APPROVAL이 회신 없음으로 늘 막혔다(2026-12-06 감사)."""
    from app.rules import engine as R
    c, m = _s7(api, "강등")
    _say(api, c, "2026년 12월 11일에 의결대로 확인했어요", 7)
    m = _say(api, c, "2026년 12월 12일에 연대장에게 건의했어요", 7)
    assert cfv(api, c, "approval_needed") == "yes" and cfv(api, c, "approval_request_date") == "2026-12-12"
    assert q(m)["slot"] == "approval_reply"
    m = _say(api, c, "2026년 12월 15일에 승인됐어요", 7)
    assert "승인" in cfv(api, c, "approval_reply")
    assert q(m) is None and any(x["type"] == "step_done" for x in m)
    assert R._p07_approval(_case(api, c), {}).status == "pass"


def test_s7_approval_reply_not_yet_does_not_repeat(api):
    c, m = _s7(api, "강등")
    _say(api, c, "2026년 12월 11일에 의결대로 확인했어요", 7)
    _say(api, c, "2026년 12월 12일에 연대장에게 건의했어요", 7)
    m = _say(api, c, "아직이에요", 7)
    assert cfv(api, c, "approval_reply") is None and q(m) is None  # 모름으로 두고 되풀이하지 않음


def test_s7_legality_reply_not_yet_is_unknown_not_text(api):
    """'아직이에요'를 회신 내용 '아직임'으로 저장하던 오류(2026-12-06 감사): 모름으로 둔다."""
    c, m = _s7(api, "군기교육", "5일")
    _say(api, c, "2026년 12월 11일에 요청했어요", 7)
    m = _say(api, c, "아직이에요", 7)
    assert cfv(api, c, "legality_reply") is None and q(m)["slot"] == "final"
    assert _case(api, c)["case_fields"]["legality_reply"]["knowledge_state"] == "unknown"


def test_s7_procedure_task_done_for_defer_and_review_request(api):
    """7단계 할 일 '최종 조치'는 유예·심사청구도 완료로 본다(규칙 P07_FINAL과 같은 기준, 2026-12-06 감사)."""
    from app.services import procedure
    for act in ("유예", "심사청구"):
        c, m = _s7(api, "근신", "10일")
        _say(api, c, f"2026년 12월 11일에 {act}했어요", 7)
        t = next(x for x in procedure.briefing(_case(api, c), 7)["tasks"] if x["id"] == "t07_final")
        assert t["status"] == "done", (act, t)


def test_s3_materials_question_shows_investigation_advice(api):
    """3단계 자료 질문에 '조사와 소환'·'조사 시간과 휴식' 유의사항(훈령 제20조·제20조의2)이 함께 나온다.
    안내 항목 표(SLOT_GUIDE)에 자료 칸이 없어 한 번도 나오지 않던 오류(2026-12-06 감사)."""
    c = new_case(api)
    m = start(api, c, 3)
    assert q(m)["slot"] == "materials"
    titles = [x["payload"]["title"] for x in m if x["type"] == "advice"]
    assert "조사와 소환" in titles and "조사 시간과 휴식" in titles, titles


def test_s4_decision_question_shows_report_advice(api):
    from tests.test_b2 import _patch
    c = new_case(api)
    _patch(api, c, [{"path": "/case/allegation_change", "value": "none"}])
    m = start(api, c, 4)
    seen = [x["payload"]["title"] for x in m if x["type"] == "advice"]
    for _ in range(6):
        if q(m) and q(m)["slot"] == "decision":
            break
        m = say(api, c, "없어요", 4)
        seen += [x["payload"]["title"] for x in m if x["type"] == "advice"]
    assert q(m)["slot"] == "decision", q(m)
    assert "징계혐의 사실조사결과 보고" in seen, seen
