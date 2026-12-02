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
        got = {c.path: c.value for c in X.rule_extract(f"{unit} 상병 김가상이고 운전병이에요.", X.SPECS["s01_subject"], {})}
        assert got.get("/subject/unit") == unit, (unit, got)
        assert got["/subject/name"] == "김가상" and got["/subject/position"] == "운전병"
    assert X.find_unit("본부근무대요") == "본부근무대"
    assert X.find_unit("상대에게 반대했어요") is None  # 부대 이름이 아닌 '…대'


def test_unit_only_answer_is_accepted(api):
    c, m = _subject(api, "상병 김가상이고 운전병이에요.")
    assert "소속" in q(m)["text"]
    m = say(api, c, "본부근무대요")
    assert sv(api, c, "unit") == "본부근무대" and "소속" not in q(m)["text"]


# ---- 6. 한 번 물은 것은 다시 묻지 않음 ----
def test_subject_all_at_once_asked_once(api):
    c, m = _subject(api)
    assert (sv(api, c, "unit"), sv(api, c, "rank"), sv(api, c, "name"), sv(api, c, "position")) == ("본부근무대", "상병", "김가상", "운전병")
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
    hits = X.find_dates("12. 2. 아침에 08시 30분까지 출근해야 하는데", known_only=False)
    assert [(h.quote, h.value) for h in hits] == [("12. 2.", None)]
    assert X.find_dates("12. 2. 08시 30분", known_only=False)[0].quote == "12. 2."  # 2012-02-08이 아님
    assert X.find_dates("혈중알코올농도 0.08.", known_only=False) == []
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
    assert q(m)["slot"] == "notice"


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
    assert "포상 및 처벌 내역" in C.ASK["awards"] and "상과 벌" not in C.ASK["awards"]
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
    E._save(_db(api), c["id"], 4, {"flags": []})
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
    assert fields["suggestion"] == "징계의결불요구(서면경고) (이유: 초범)"
    assert not any("authority" in k or "조치" in k for k in fields)  # '징계권자의 조치'란에는 쓰지 않음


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
    assert q(m)["slot"] == "notice_special"


def test_attend_delivery_same_day_other_time(api):
    c = _to_delivery(api)
    _say5(api, c, "고지서는 2026년 12월 3일 10시에 직접 줬어요")
    _say5(api, c, "같은 날 15시에 줬어요")
    assert cfv(api, c, "attend_received_at") == "2026-12-03 15:00"


def test_both_delivered_together_skips_second_question(api):
    c = _to_delivery(api)
    m = _say5(api, c, "고지서랑 출석통지서를 2026년 12월 3일 10시에 함께 전달했어요")
    assert cfv(api, c, "attend_received_at") == "2026-12-03 10:00" and cfv(api, c, "notice_received_at") == "2026-12-03 10:00"
    assert q(m)["slot"] == "notice_special"
