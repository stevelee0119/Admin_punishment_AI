"""대화 엔진 검토 반영(2026-11-30): 바로 반영 방식에서 자연스러운 답을 잘못 읽어 사건 정보에 잘못 들어가던 사례. 가상 문장만."""
from __future__ import annotations

from app.dialogue import engine as E
from tests.conftest import new_case
from tests.test_dialogue_engine import _case, _db, fake_extractor


def _new(api, subject=True, acts=0):
    c = new_case(api)
    E.start_step(_db(api), _case(api, c), 1, None)
    if subject:
        say(api, c, "제3보병대대 1중대 상병 김가상이고 운전병이에요.")
        say(api, c, "나중에 알려 드릴게요.")
        say(api, c, "네, 같아요.")
    return c


def say(api, c, text, step=1):
    return E.handle(_db(api), _case(api, c), step, text, fake_extractor, None)


def q(msgs):
    qs = [m for m in msgs if m["type"] == "question"]
    return qs[-1]["payload"] if qs else None


def f(api, c, i=0):
    return _case(api, c)["acts"][i]["fields"]


def _one_act(api, text="PX에서 허가 없이 30분간 자리를 비웠어요."):
    c = _new(api)
    say(api, c, text)
    return c


# ---- 심각 ----
def test_time_unknown_keeps_date(api):
    c = _one_act(api)
    say(api, c, "2026년 11월 3일이에요")
    m = say(api, c, "시간 모름")
    a = f(api, c)
    assert a["date_mode"]["value"] == "exact" and a["date_exact"]["value"] == "2026-11-03" and a["time_text"]["value"] == "시간불상"
    assert q(m)["slot"] != "when"


def test_quoted_moreu_is_not_unknown(api):
    c = _new(api)
    say(api, c, "후임에게 폭언을 했어요")
    say(api, c, "‘그것도 모르냐 바보야’라고 했어요")
    a = f(api, c)
    assert a["specific"]["knowledge_state"] == "known" and "모르냐" in a["specific"]["value"]


def test_dont_confirm_does_not_confirm(api):
    from tests.test_dialogue_script import test_script_steps_1_to_4  # noqa: F401 — 같은 흐름 재사용 대신 최소 준비
    c = _one_act(api)
    st = E._state(_db(api), c["id"], 4)
    st["flags"] = []
    E._save(_db(api), c["id"], 4, st)
    # 4단계 확정 질문을 직접 만들어 답한다
    E._save(_db(api), c["id"], 4, {"flags": []})
    msgs = E.handle(_db(api), _case(api, c), 4, "확정하지 말아 주세요", fake_extractor, None)
    assert not _case(api, c)["allegation_snapshot"]
    assert msgs  # 응답은 있다


def test_label_word_inside_sentence_not_overwrite(api):
    c = _new(api)
    say(api, c, "후임에게 폭언을 했어요")
    say(api, c, "“바보야”라고 했어요")
    say(api, c, "이름 대신 피해자 A로 할게요")
    assert _case(api, c)["subject"]["name"]["value"] == "김가상"


def test_natural_correction_takes_new_value(api):
    c = _new(api)
    m = say(api, c, "이름 김가상 아니고 김가람이에요")
    assert _case(api, c)["subject"]["name"]["value"] == "김가람"
    assert any(x["type"] == "applied" and "김가상 → 김가람" in x["payload"]["text"] for x in m)


def test_rank_correction_during_location_question(api):
    c = _one_act(api)
    say(api, c, "2026년 11월 3일 21시예요")
    say(api, c, "아니 계급이 상병이 아니라 병장이에요")
    assert _case(api, c)["subject"]["rank"]["value"] == "병장"
    assert "location" not in f(api, c) or "병장" not in str(f(api, c)["location"].get("value"))


def test_location_unknown_is_unknown(api):
    c = _one_act(api)
    say(api, c, "2026년 11월 3일 21시예요")
    say(api, c, "장소는 모르겠어요")
    assert f(api, c)["location"]["knowledge_state"] == "unknown"


def test_negative_answers(api):
    c = _one_act(api)
    for t in ("2026년 11월 3일 21시예요", "위병소요"):
        say(api, c, t)
    say(api, c, "통보는 받은 적 없어요")
    assert _case(api, c)["case_fields"].get("notice_kind", {}).get("value") != "수사기관"
    c2 = new_case(api)
    E._save(_db(api), c2["id"], 2, {"flags": ["parties"]})
    E.handle(_db(api), _case(api, c2), 2, "금품은 안 받았어요", fake_extractor, None)
    assert _case(api, c2)["case_fields"]["surcharge_applicable"]["value"] == "no"


def test_decision_negative_and_change_same(api):
    c = new_case(api)
    E._save(_db(api), c["id"], 4, {"flags": []})
    E.handle(_db(api), _case(api, c), 4, "아니요, 같아요", fake_extractor, None)
    assert _case(api, c)["case_fields"]["allegation_change"]["value"] == "none"
    E.handle(_db(api), _case(api, c), 4, "가상 의견입니다", fake_extractor, None)
    E.handle(_db(api), _case(api, c), 4, "의결요구는 안 하고 경고로 끝내기로 했어요", fake_extractor, None)
    assert _case(api, c)["case_fields"]["referral_decision"]["value"] == "not_required"


def test_warning_no(api):
    c = new_case(api)
    E._save(_db(api), c["id"], 4, {"flags": []})
    for t in ("변경 없어요", "가상 의견입니다", "의결을 요구하지 않기로 했어요", "가상 사유입니다"):
        E.handle(_db(api), _case(api, c), 4, t, fake_extractor, None)
    E.handle(_db(api), _case(api, c), 4, "아닙니다", fake_extractor, None)
    assert _case(api, c)["case_fields"]["warning_planned"]["value"] == "no"


# ---- 중요 ----
def test_suggested_answers_are_understood(api):
    c = new_case(api)
    E._save(_db(api), c["id"], 4, {"flags": []})
    for t in ("변경 없어요", "가상 의견입니다"):
        E.handle(_db(api), _case(api, c), 4, t, fake_extractor, None)
    m = E.handle(_db(api), _case(api, c), 4, "보고 후 정할게요", fake_extractor, None)
    assert _case(api, c)["case_fields"]["referral_decision"]["knowledge_state"] == "unknown"
    assert q(m) is None or q(m)["slot"] != "decision"


def test_which_act_has_way_out(api):
    c = _new(api)
    say(api, c, "후임한테 폭언을 했고, 위병 근무 때 근무지를 이탈했어요.")
    say(api, c, "장소는 행정반이에요")
    m = say(api, c, "모르겠어요")
    assert q(m)["slot"] != "which_act"


def test_no_parties_moves_on_without_complaint(api):
    c = new_case(api)
    m = E.handle(_db(api), _case(api, c), 2, "없어요", fake_extractor, None)
    assert not any("알아듣지 못했어요" in x["payload"].get("text", "") for x in m)


def test_message_after_step_done_is_answered(api):
    c = _one_act(api)
    for t in ("2026년 11월 3일 21시예요", "위병소요", "모름", "모름", "없어요"):  # 근무지 이탈 틀(이탈 시간·동기)은 모름
        m = say(api, c, t)
        if any(x["type"] == "step_done" for x in m):
            break
    assert any(x["type"] == "step_done" for x in m)
    m = say(api, c, "장소는 행정반이에요")
    assert f(api, c)["location"]["value"] == "행정반" and len(m) > 1


def test_snapshot_stale_warning(api):
    c = _one_act(api)
    for t in ("2026년 11월 3일 21시예요", "위병소요", "없어요"):
        say(api, c, t)
    cc = _case(api, c)
    api.post(f"/v1/cases/{c['id']}/allegation-snapshots", {"expected_revision": cc["revision"]})
    m = say(api, c, "장소는 행정반이에요")
    assert any("다시 확정" in x["payload"].get("text", "") for x in m)


def test_request_sentence_is_not_fact(api):
    c = _new(api)
    m = say(api, c, "시효가 얼마나 남았는지 알려 주세요")
    assert not _case(api, c)["acts"] and any(x["type"] == "answer" for x in m)


def test_memory_gap_is_unknown_not_question(api):
    c = _one_act(api, "허가 없이 30분간 자리를 비웠어요.")
    say(api, c, "2026년 11월 3일 21시예요")
    m = say(api, c, "기억이 안 나요")
    assert f(api, c)["location"]["knowledge_state"] == "unknown" and not any(x["type"] == "answer" for x in m)


def test_year_prefers_four_digits(api):
    c = _one_act(api)
    say(api, c, "11월 3일 21시요")
    say(api, c, "10월 아니고 11월, 2025년이에요")
    assert f(api, c)["date_exact"]["value"] == "2025-11-03"


def test_location_does_not_take_time_word(api):
    c = _new(api)
    say(api, c, "어제 생활관에서 후임에게 “바보야”라고 했어요")
    assert f(api, c)["location"]["value"] == "생활관"


def test_undo_of_act_creation_refused_when_later_facts(api):
    c = _new(api)
    m = say(api, c, "PX에서 허가 없이 30분간 자리를 비웠어요.")
    uid = m[0]["id"]
    say(api, c, "2026년 11월 3일 21시예요")
    cc = _case(api, c)
    r = api.post(f"/v1/cases/{c['id']}/messages/{uid}/undo", {"expected_revision": cc["revision"]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "UNDO_HAS_LATER"


def test_dialogue_api_requires_revision_and_valid_step(api):
    c = new_case(api)
    r = api.post(f"/v1/cases/{c['id']}/dialogue/messages", {"step": 1, "text": "가상"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "EXPECTED_REVISION_REQUIRED"
    r = api.post(f"/v1/cases/{c['id']}/dialogue/start", {"step": 11})
    assert r.status_code == 422
    r = api.post(f"/v1/cases/{c['id']}/dialogue/start", {"step": "abc"})
    assert r.status_code == 422


def _step3(api):
    c = new_case(api)
    E._save(_db(api), c["id"], 3, {"flags": ["victim_prefs"]})
    return c


def test_victim_prefs_per_clause(api):
    c = _one_act(api, "후임에게 폭언을 했어요")
    say(api, c, "“바보야”라고 했어요")
    say(api, c, "후임 일병이요. 피해자 A로 할게요.")
    E._save(_db(api), c["id"], 3, {"flags": []})
    E.handle(_db(api), _case(api, c), 3, "진술은 하겠대요. 일정 안내는 원하지 않고 결과 통보는 원한대요.", fake_extractor, None)
    v = next(p for p in _case(api, c)["parties"] if p["fields"]["relation"]["value"] == "피해자")["fields"]
    assert v["schedule_notice"]["value"] == "no" and v["result_notice"]["value"] == "yes"


def test_awards_without_date_and_multiple(api):
    c = _step3(api)
    E.handle(_db(api), _case(api, c), 3, "표창은 없고 경고 1회 있어요", fake_extractor, None)
    cc = _case(api, c)
    assert cc["case_fields"]["award_status"]["value"] == "exists"
    assert [a["fields"]["award_type"]["value"] for a in cc["awards"]] == ["벌"] and "경고 1회" in cc["awards"][0]["fields"]["content"]["value"]
    c2 = _step3(api)
    E.handle(_db(api), _case(api, c2), 3, "2026년 3월 1일 대대장 표창, 2026년 9월 15일 휴가제한 5일 받았어요", fake_extractor, None)
    kinds = sorted(a["fields"]["award_type"]["value"] for a in _case(api, c2)["awards"])
    assert kinds == ["벌", "상"]


def test_short_no_only_is_none(api):
    c = _step3(api)
    E._save(_db(api), c["id"], 3, {"flags": ["victim_prefs"]})
    for t in ("상벌 없어요", "성실한 편이에요"):
        E.handle(_db(api), _case(api, c), 3, t, fake_extractor, None)
    E.handle(_db(api), _case(api, c), 3, "없어요", fake_extractor, None)
    # 정상 참작 사유는 묻지 않는다(2026-12-02) — '없어요'는 확보 자료 질문의 답
    assert "mitigation" not in _case(api, c)["case_fields"]
    c4 = new_case(api)
    E._save(_db(api), c4["id"], 4, {"flags": []})
    for t in ("변경 없어요", "가상 의견입니다", "징계의결불요구(서면경고)로 건의할게요", "가상 사유입니다", "운전병"):
        E.handle(_db(api), _case(api, c4), 4, t, fake_extractor, None)
    E.handle(_db(api), _case(api, c4), 4, "불만 없고 열심히 하겠대요", fake_extractor, None)
    fa = _case(api, c4)["case_fields"]["future_attitude"]
    assert fa["knowledge_state"] == "known" and "열심히" in fa["value"]


def test_undo_with_step_asks_again(api):
    c = _new(api)
    m = say(api, c, "PX에서 허가 없이 30분간 자리를 비웠어요.")
    m = say(api, c, "2026년 11월 3일 21시예요")
    uid = m[0]["id"]
    cc = _case(api, c)
    r = api.post(f"/v1/cases/{c['id']}/messages/{uid}/undo", {"expected_revision": cc["revision"], "step": 1})
    assert r.status_code == 200, r.text
    listed = api.get(f"/v1/cases/{c['id']}/messages", step=1).json()["data"]
    assert listed[-1]["type"] == "question" and listed[-1]["payload"]["slot"] == "when"
