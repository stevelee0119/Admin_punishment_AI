"""5~10단계 대본 빠진 부분 보완(대본 docs/superpowers/specs/2026-11-30-대화대본-5-10단계-design.md). 가상 값만.

- 5단계 수령 거부 → 진술권 포기 안내(군인 징계령 제9조⑥·⑦)
- 6단계 위원 성별(선택)·위원 구성 안내(제5조)·의결 결과가 참고 집계와 다르면 알림(값은 그대로)
- 8단계 3단계에서 정한 피해자 결과 통보 희망은 확인만
- 10단계 마무리: 종결(보관)은 버튼으로 안내(말로 종결하지 않음)
- 1~10단계를 API로 끝까지 진행하고 종결(보관)
"""
from __future__ import annotations

from app.services import advice as AD
from app.services import procedure as P
from app.services import why
from tests.conftest import new_case
from tests.test_b2 import _patch
from tests.test_dialogue_engine import _case, _db
from tests.test_dialogue_s5_10 import GENDER, MEMBERS, cf, mem, q, say, start

S5 = ["대대 징계위원회요, 징계권자는 대대장이에요.", "2026년 12월 1일이요", "2026년 12월 10일 14시, 대대 본부 회의실이요.", "없어요"]
S6_BEFORE_VOTE = [MEMBERS, "해당 없어요", "2026년 12월 10일 14시에 열렸어요", "본인이 출석했고 변호인은 없었어요", "모두 인정했어요", "없어요"]


def advice_titles(msgs):
    return [m["payload"]["title"] for m in msgs if m["type"] == "advice"]


def notices(msgs):
    return [m["payload"]["text"] for m in msgs if m["type"] == "notice"]


# ---- 5단계: 수령 거부 ----
def test_refusal_shows_waiver_guidance(api):
    c = start(api, 5)
    for t in S5:
        say(api, c, t, 5)
    say(api, c, "고지서는 2026년 12월 3일 10시에 직접 줬어요", 5)
    m = say(api, c, "출석통지서는 수령을 거부했어요", 5)
    adv = [x for x in m if x["type"] == "advice" and x["payload"]["title"] == "출석통지서 수령 거부"]
    assert adv and "진술권을 포기" in adv[0]["payload"]["text"]
    assert [s_["id"] for s_ in adv[0]["payload"]["sources"]] == ["DEC_MDD:제9조"]
    art = _db(api).q1("SELECT text FROM source_articles WHERE id = ?", ("DEC_MDD:제9조",))["text"]  # 번들 원문에 있는 문장만 옮김
    assert "출석통지서의 수령을 거부한 경우에는 징계위원회에서의 진술권을 포기한 것으로 본다" in art and "수령을 거부한 사실을 증명하는 서류" in art


def test_refusal_said_as_special_circumstance(api):
    c = start(api, 5)
    for t in S5 + ["둘 다 2026년 12월 3일 10시에 직접 줬어요", MEMBERS, "해당 없어요"]:  # 위원 질문은 5단계(2026-12-06)
        m = say(api, c, t, 5)
    assert "출석통지서 수령 거부" not in advice_titles(m)  # 거부가 없으면 안내하지 않음
    m = say(api, c, "대상자가 출석통지서 수령을 거부했어요", 5)
    assert "출석통지서 수령 거부" in advice_titles(m) and any(x["type"] == "step_done" for x in m)


def test_refusal_advice_cites_existing_article_only():
    a = next(x for x in AD.ADVICE if x.id == "a05_refuse")
    assert a.source_ids == ("DEC_MDD:제9조",)
    comp = next(x for x in AD.ADVICE if x.id == "a06_compose")
    assert comp.source_ids == ("DEC_MDD:제5조",) and "3명 이상 7명 이하" in comp.text and comp.guide_item == "s06_members"


# ---- 6단계: 성별(징계건명에 성폭력·성희롱이 있을 때만)·구성 안내·의결 결과 비교 ----
def sexual_case(api, charge="품위유지의무위반(성희롱)"):
    c = new_case(api)
    r = api.post(f"/v1/cases/{c['id']}/entities", {"kind": "act", "expected_revision": _case(api, c)["revision"]})
    act = r.json()["data"]["entity_id"]
    _patch(api, _case(api, c), [{"path": f"/acts/{act}/charge_category", "value": charge}])
    return start(api, 6, c)


def test_gender_asked_only_for_sexual_charge(api):
    c = start(api, 6)
    assert q(say(api, c, MEMBERS, 6))["slot"] == "recusal"  # 일반 사건: 성별 질문 없음
    c2 = sexual_case(api, "품위유지의무위반(성폭력등)")
    assert q(say(api, c2, MEMBERS, 6))["slot"] == "gender"


def test_gender_per_position_and_rest(api):
    c = sexual_case(api)
    say(api, c, MEMBERS, 6)
    m = say(api, c, "인사과장이 여성이고 나머지는 남성이에요", 6)
    g = {x["position"]: x.get("gender") for x in mem(api, c)}
    assert g["인사과장"] == "여" and g["부대대장"] == "남" and g["군수과장"] == "남"
    applied = next(x for x in m if x["type"] == "applied")["payload"]["text"]
    assert "성별" in applied and "여 1명" in applied
    assert q(m)["slot"] == "recusal"


def test_gender_count_only_asks_who_and_skip(api):
    c = sexual_case(api)
    say(api, c, MEMBERS, 6)
    m = say(api, c, "여성 1명이에요", 6)
    assert q(m)["slot"] == "gender" and "직위" in q(m)["text"] and not any(x.get("gender") for x in mem(api, c))
    m = say(api, c, "넘어갈게요", 6)
    assert q(m)["slot"] == "recusal" and not any(x.get("gender") for x in mem(api, c))


def test_gender_rule_advice_only_for_sexual_cases(api):
    c = sexual_case(api)
    m = say(api, c, MEMBERS, 6)
    assert "성범죄·성희롱 사건의 위원 성별" in advice_titles(m)
    c2 = start(api, 6)
    m2 = say(api, c2, MEMBERS, 6)
    assert "성범죄·성희롱 사건의 위원 성별" not in advice_titles(m2)


def test_decision_differs_from_tally_keeps_user_value(api):
    c = start(api, 6)
    for t in S6_BEFORE_VOTE + ["근신 10일 3표, 견책 1표요"]:
        say(api, c, t, 6)
    m = say(api, c, "견책으로 의결했어요", 6)
    assert cf(api, c, "decision_disposition")["value"] == "견책"  # 사용자가 말한 값 그대로
    diff = [t for t in notices(m) if "참고 집계" in t and "달라요" in t]
    assert diff and "견책" in diff[0] and "근신 10일" in diff[0]


def test_decision_same_as_tally_no_warning(api):
    c = start(api, 6)
    for t in S6_BEFORE_VOTE + ["근신 10일 3표, 견책 1표요"]:
        say(api, c, t, 6)
    m = say(api, c, "근신 10일로 의결했어요", 6)
    assert not [t for t in notices(m) if "달라요" in t] and any(x["type"] == "step_done" for x in m)


# ---- 8단계: 피해자 결과 통보는 확인만 ----
def _victim_case(api, result_notice):
    c = new_case(api)
    r = api.post(f"/v1/cases/{c['id']}/entities", {"kind": "related_party", "expected_revision": _case(api, c)["revision"]})
    v = r.json()["data"]["entity_id"]
    _patch(api, _case(api, c), [{"path": f"/parties/{v}/relation", "value": "피해자"}, {"path": f"/parties/{v}/alias", "value": "피해자 A"},
                    {"path": f"/parties/{v}/result_notice", "value": result_notice}])
    return c, v


def test_step8_victim_confirm_only(api):
    c, v = _victim_case(api, "yes")
    start(api, 8, c)
    say(api, c, "2026년 12월 15일이요", 8)
    m = say(api, c, "2026년 12월 15일 9시에 직접 줬어요", 8)
    assert q(m)["slot"] == "victim_result" and "3단계에서 피해자 A가 결과 통보를 원한다고" in q(m)["text"]
    m = say(api, c, "네", 8)
    assert any("3단계에서 말씀하신 대로" in t for t in notices(m)) and any(x["type"] == "step_done" for x in m)
    assert not any(x["type"] == "applied" for x in m)
    p = next(x for x in _case(api, c)["parties"] if x["id"] == v)
    assert p["fields"]["result_notice"]["value"] == "yes"


def test_step8_victim_changed_mind(api):
    c, v = _victim_case(api, "yes")
    start(api, 8, c)
    for t in ("2026년 12월 15일이요", "2026년 12월 15일 9시에 직접 줬어요"):
        say(api, c, t, 8)
    say(api, c, "이제는 원하지 않는대요", 8)
    p = next(x for x in _case(api, c)["parties"] if x["id"] == v)
    assert p["fields"]["result_notice"]["value"] == "no"


def test_step8_victim_not_wanted_is_asked_again(api):
    c, _v = _victim_case(api, "no")
    start(api, 8, c)
    say(api, c, "2026년 12월 15일이요", 8)
    m = say(api, c, "2026년 12월 15일 9시에 직접 줬어요", 8)
    assert q(m)["slot"] == "victim_result" and "3단계에서" not in q(m)["text"]


# ---- 10단계: 종결은 버튼으로 ----
def test_step10_closing_points_to_button(api):
    c = new_case(api)
    start(api, 10, c)
    m = say(api, c, "종결해 주세요", 10)  # 질문 도중에도 말로 종결하지 않는다
    assert any("‘사건 종결’ 버튼" in t for t in notices(m)) and q(m)["slot"] == "result_summary"
    assert not cf(api, c, "result_summary")
    for t in ("근신 10일 처분을 했어요", "항고 기간이 남아 있어요"):
        say(api, c, t, 10)
    say(api, c, "대대장에게 보고해요", 10)
    m = say(api, c, "아직 안 했어요", 10)  # 최종 결과보고일: 아직이면 모름으로 두고 넘어간다
    i = next(i for i, x in enumerate(m) if x["type"] == "step_done")
    assert any("‘사건 종결’ 버튼" in x["payload"].get("text", "") for x in m[i + 1:] if x["type"] == "notice")
    m = say(api, c, "이제 사건 종결할게요", 10)
    assert any("버튼" in t for t in notices(m)) and _case(api, c)["lifecycle"] == "active"


# ---- 절차 안내: 만들지 않는 문서를 만든다고 하지 않는다 ----
def test_why_texts_do_not_promise_unmade_documents():
    for k in ("s07_approval", "s09_order", "s09_edu", "s10_result"):
        assert "만들지 않아요" in why.WHY[k], k
        assert "공문을 만들어요" not in why.WHY[k] and "자료의 수신처" not in why.WHY[k]
    for step in (7, 9, 10):
        for t in P.PROCEDURE[step]["tasks"]:
            assert "공문을 보냅니다" not in t.text and "결과보고서를 작성" not in t.text, t.id


def test_step6_tasks_use_real_fields(api):
    c = start(api, 6)
    for t in S6_BEFORE_VOTE + ["근신 10일 3표, 견책 1표요", "근신 10일로 의결했어요"]:
        say(api, c, t, 6)
    st = {t["id"]: t["status"] for t in P.briefing(_case(api, c), 6)["tasks"]}
    assert st["t06_record"] == "done" and st["t06_vote"] == "done"
    # 위원 확인은 5단계 징계등 의결기록 준비로 옮겼다(2026-12-06 사용자 요청)
    assert "t06_members" not in st and {t["id"]: t["status"] for t in P.briefing(_case(api, c), 5)["tasks"]}["t06_members"] == "done"


# ---- 1~10단계 API로 끝까지 + 종결(보관) ----
S1_4 = {  # 대본 1~4단계 가상 사건(tests/test_dialogue_script.run_steps_1_to_4와 같은 문장). API 추출(규칙+Mock)로 진행.
    # API 추출(규칙)이 대상자 문장에서 직책까지 읽는다(2026-12-02) — 직책을 다시 묻지 않음
    1: ["제3보병대대 1중대 상병 김가상이고 운전병이에요.", "나중에 알려 드릴게요.", "네, 같아요.", "후임한테 폭언을 했고, 위병 근무 때 근무지를 이탈했어요.",
        "“이 새끼야 똑바로 안 해?”라고 소리를 질렀대요.", "후임 일병이요. 피해자 A로 할게요.", "11월 3일 저녁 9시 반쯤이요.", "2026년이요.", "2생활관이요.",
        "점호 준비가 늦었다는 이유로요. 그날 한 번이었어요.",
        "2026년 11월 20일 새벽 2시에 위병소 근무 중에 허락 없이 PX 앞 자판기에 갔다가 2시 30분쯤 돌아왔어요.", "없어요.", "아직 없어요.", "없어요."],  # 2026-12-14: 징계번호 전 '더 반영할 사항' 질문(more_acts)
    # 2단계: 조사로 확인할 점·목격자·징계부가금은 묻지 않는다(2026-12-05 사용자 결정, 징계부가금은 낱말로 자동)
    2: ["첫 번째는 ‘군인의 지위 및 복무에 관한 기본법 제26조에 따르면 군인은 사적 제재를 하여서는 아니 된다.’, 두 번째는 ‘같은 법 제25조, 제29조에 따르면 군인은 허가 없이 근무지를 이탈하여서는 아니 된다.’로 해 주세요.",
        "첫 번째는 ①번, 두 번째도 ①번이요."],
    3: ["진술은 하겠대요. 일정 안내랑 결과 통보 다 원한대요.", "2026년 12월 4일에 서면으로 신청했어요.", "위병소 근무일지, 피해자·목격자 진술서 3부요."],
    4: ["첫 번째 일이 한 번이 아니라 11월 3일, 7일, 10일 세 번이었고 말은 비슷했대요.", "둘 다 저녁 9시쯤이요.",
        "징계의결요구로 건의할게요.", "해당하는 거 없어요. 형사처벌이나 변상도 없어요.", "없어요.", "네, 확정해 주세요."],
}


def _api_talk(api, c, step, lines):
    """API(dialogue/start·messages)로 한 단계를 진행한다. 마지막 응답 메시지를 돌려준다."""
    cid = c["id"]
    r = api.post(f"/v1/cases/{cid}/dialogue/start", {"step": step})
    assert r.status_code == 201, r.text
    msgs = r.json()["data"]
    for t in lines:
        r = api.post(f"/v1/cases/{cid}/dialogue/messages", {"step": step, "text": t, "expected_revision": _case(api, c)["revision"]})
        assert r.status_code == 201, (step, t, r.text)
        msgs = r.json()["data"]
    return msgs


def test_api_full_run_to_close(api):
    from tests.test_dialogue_script import _advance
    c = new_case(api)
    cid = c["id"]
    for step, lines in S1_4.items():
        if step > 1:
            _advance(api, c)
        msgs = _api_talk(api, c, step, lines)
        if step == 4:  # 2026-12-13 사용자 결정: 확정 질문 삭제 — 4단계는 앞 답에서 끝나고, 말로 '확정해 주세요'면 확정 알림만
            assert any("확정했어요" in (x["payload"].get("text") or "") for x in msgs), [x["payload"].get("text") for x in msgs][-3:]
            continue
        assert any(x["type"] == "step_done" for x in msgs), (step, [x["payload"].get("text") for x in msgs][-3:])
    case = _case(api, c)
    assert case["subject"]["name"]["value"] == "김가상" and len(case["acts"]) == 2 and case["allegation_snapshot"]["is_current"]
    scene = {5: S5[:4] + ["둘 다 2026년 12월 3일 10시에 직접 줬어요", "2026년 12월 4일 10시에 전화로 안내했어요"] + S6_BEFORE_VOTE[:2] + ["없어요"],
             6: S6_BEFORE_VOTE[2:] + ["근신 10일 3표, 견책 1표요", "근신 10일로 의결했어요"],
             7: ["의결대로요", "2026년 12월 9일이요"],
             8: ["2026년 12월 15일이요", "2026년 12월 15일 9시에 직접 줬어요", "네"],
             9: ["인사과로 통보해요", "2026년 12월 11일에 발령했어요"],
             10: ["근신 10일 처분을 했고 피해자에게 결과를 통보했어요", "항고 기간이 남아 있어요", "대대장에게 보고해요", "2026년 12월 12일에 보고했어요"]}
    for step, lines in scene.items():
        _advance(api, c)
        assert _case(api, c)["current_step"] == step
        msgs = _api_talk(api, c, step, lines)
        assert any(x["type"] == "step_done" for x in msgs), (step, [x["payload"].get("text") for x in msgs][-3:])
        if step == 5:
            assert cf(api, c, "attend_received_at")["value"] == "2026-12-03 10:00"
        if step == 8:
            assert any("3단계에서 말씀하신 대로" in x["payload"].get("text", "") for x in msgs)
        if step == 10:
            assert any("‘사건 종결’ 버튼" in x["payload"].get("text", "") for x in msgs if x["type"] == "notice")
    case = _case(api, c)
    assert case["lifecycle"] == "active" and cf(api, c, "decision_disposition")["value"] == "근신"
    assert cf(api, c, "final_disposition")["value"] == "근신" and cf(api, c, "recipient_report")["value"] == "대대장"
    r = api.post(f"/v1/cases/{cid}/lifecycle", {"action": "close", "reason": "시험 종결(가상)", "expected_revision": case["revision"]})
    assert r.status_code == 200, r.text
    assert _case(api, c)["lifecycle"] == "closed"
