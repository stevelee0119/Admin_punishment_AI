"""대화 엔진 4: 질문 계획과 대화 진행(대본 3차안 §2·§4). 가상 문장만, 추출은 고정표(fake extractor)."""
from __future__ import annotations

from app.dialogue import copy as C
from app.dialogue import engine as E
from app.inference.base import Candidate
from tests.conftest import new_case
from tests.test_b2 import _patch
from tests.tone import lint

FIXED = {
    "제3보병대대 1중대 상병 김가상이고 운전병이에요.": [("/subject/unit", "제3보병대대 1중대"), ("/subject/rank", "상병"),
                                          ("/subject/name", "김가상"), ("/subject/position", "운전병")],
}


def fake_extractor(text, case, slot):
    out = []
    for path, val in FIXED.get(text, []):
        i = text.index(val)
        out.append(Candidate(path, val, val, i, i + len(val)))
    return out


def _db(api):
    return api.c.app.state.da.require(api.session).db


def _case(api, c):
    return api.get(f"/v1/cases/{c['id']}").json()["data"]


def say(api, c, text, step=1):
    return E.handle(_db(api), _case(api, c), step, text, fake_extractor, None)


def q(msgs):
    qs = [m for m in msgs if m["type"] == "question"]
    return qs[-1]["payload"] if qs else None


def _start(api):
    c = new_case(api)
    msgs = E.start_step(_db(api), _case(api, c), 1, None)
    return c, msgs


def _to_acts(api):
    c, _ = _start(api)
    say(api, c, "제3보병대대 1중대 상병 김가상이고 운전병이에요.")
    say(api, c, "나중에 알려 드릴게요.")
    say(api, c, "네, 같아요.")
    return c


def test_step1_intro_lists_tasks_and_first_question(api):
    c, msgs = _start(api)
    intro = next(m for m in msgs if m["type"] == "intro")
    assert len(intro["payload"]["tasks"]) >= 3
    assert q(msgs)["slot"] == "subject"
    assert E.start_step(_db(api), _case(api, c), 1, None) == []  # 같은 단계는 한 번만 시작


def test_subject_answer_applied_and_next_is_service_number(api):
    c, _ = _start(api)
    msgs = say(api, c, "제3보병대대 1중대 상병 김가상이고 운전병이에요.")
    applied = next(m for m in msgs if m["type"] == "applied")
    assert {ch["path"] for ch in applied["payload"]["changes"]} >= {"/subject/name", "/subject/position"}
    assert q(msgs)["slot"] == "service_number"
    assert _case(api, c)["subject"]["name"]["value"] == "김가상"


def test_value_word_triggers_concrete_question(api):
    c = _to_acts(api)
    msgs = say(api, c, "후임한테 폭언을 했고, 위병 근무 때 근무지를 이탈했어요.")
    assert len(_case(api, c)["acts"]) == 2
    assert q(msgs)["slot"] == "specific" and "바보 멍청이" in q(msgs)["text"]


def test_year_missing_asked_then_applied(api):
    c = _to_acts(api)
    say(api, c, "후임한테 폭언을 했고, 위병 근무 때 근무지를 이탈했어요.")
    say(api, c, "“이 새끼야 똑바로 안 해?”라고 소리를 질렀대요.")
    m = say(api, c, "후임 일병이요. 피해자 A로 할게요.")
    assert q(m)["slot"] == "when"
    m = say(api, c, "11월 3일 저녁 9시 반쯤이요.")
    assert q(m)["text"] == "몇 년도였나요?"
    m = say(api, c, "2026년이요.")
    a = _case(api, c)["acts"][0]["fields"]
    assert a["date_exact"]["value"] == "2026-11-03" and a["time_text"]["value"] == "21:30" and a["date_mode"]["value"] == "exact"
    assert q(m)["slot"] == "location"


def test_answer_goes_to_act_being_asked(api):
    c = _to_acts(api)
    say(api, c, "후임한테 폭언을 했고, 위병 근무 때 근무지를 이탈했어요.")
    say(api, c, "“이 새끼야 똑바로 안 해?”라고 소리를 질렀대요.")
    say(api, c, "후임 일병이요. 피해자 A로 할게요.")
    say(api, c, "2026년 11월 3일 21시 30분쯤이요.")
    say(api, c, "2생활관이요.")
    acts = _case(api, c)["acts"]
    assert acts[0]["fields"]["location"]["value"] == "2생활관" and "location" not in acts[1]["fields"]


def test_ambiguous_act_asks_which(api):
    c = _to_acts(api)
    say(api, c, "후임한테 폭언을 했고, 위병 근무 때 근무지를 이탈했어요.")
    m = say(api, c, "장소는 행정반이에요", )
    # 지금 묻는 것은 행위 1의 실제 말 — 장소 답은 어느 행위인지 모호하므로 되묻는다
    assert q(m)["slot"] == "which_act"


def test_mixed_question_does_not_apply_question_part(api):
    c = _to_acts(api)
    say(api, c, "후임한테 폭언을 했어요.")
    say(api, c, "“이 새끼야 똑바로 안 해?”라고 소리를 질렀대요.")
    say(api, c, "후임 일병이요. 피해자 A로 할게요.")
    m = say(api, c, "날짜는 모르겠는데 시효는 어떻게 되나요?")
    ans = [x for x in m if x["type"] == "answer"]
    # 계획 5: 근거를 찾으면 보류 대신 근거 인용 답변(판단은 하지 않음)
    assert ans and ans[0]["payload"]["status"] == "cited" and ans[0]["payload"]["text"] == C.CITED
    f = _case(api, c)["acts"][0]["fields"]
    assert f["date_mode"]["value"] == "unknown"


def test_correction_request_asks_what_then_overwrites(api):
    c, _ = _start(api)
    say(api, c, "제3보병대대 1중대 상병 김가상이고 운전병이에요.")
    m = say(api, c, "소속 고칠게요.")
    assert q(m)["slot"] == "correction"
    m = say(api, c, "소속은 제3보병대대 2중대예요.")
    ch = next(x for x in m if x["type"] == "applied")["payload"]["changes"][0]
    assert ch["old"] == "제3보병대대 1중대" and ch["new"] == "제3보병대대 2중대"
    assert "고쳤어요" in next(x for x in m if x["type"] == "applied")["payload"]["text"]


def test_correction_after_snapshot_warns(api):
    c = _to_acts(api)
    say(api, c, "PX에서 허가 없이 30분간 자리를 비웠어요.")
    cc = _case(api, c)
    api.post(f"/v1/cases/{c['id']}/allegation-snapshots", {"expected_revision": cc["revision"]})
    m = say(api, c, "장소는 위병소예요.")
    assert any("다시 확정" in x["payload"].get("text", "") for x in m)


def test_unknown_is_not_asked_again(api):
    c, _ = _start(api)
    say(api, c, "제3보병대대 1중대 상병 김가상이고 운전병이에요.")
    m = say(api, c, "나중에 알려 드릴게요.")
    assert q(m)["slot"] != "service_number"
    assert _case(api, c)["subject"]["service_number"]["knowledge_state"] == "unknown"


def test_step_done_lists_todo_and_missing(api):
    c = _to_acts(api)
    say(api, c, "위병 근무 중 허가 없이 PX에 가서 2026년 11월 20일 02시부터 02시 30분까지 자리를 비웠어요.")
    m = say(api, c, "위병소요.")
    m = say(api, c, "없어요.") if not any(x["type"] == "step_done" for x in m) else m
    while not any(x["type"] == "step_done" for x in m):
        m = say(api, c, "모름")
    done = next(x for x in m if x["type"] == "step_done")["payload"]
    assert any("군번" in t for t in done["missing"])
    assert done["todo"]


def test_all_copy_passes_tone_lint():
    assert not [t for t in C.ALL if lint(t)]
    assert lint("대상자의 인적사항을 입력하십시오.")


def test_dialogue_api_start_and_message(api):
    c = new_case(api)
    r = api.post(f"/v1/cases/{c['id']}/dialogue/start", {"step": 1})
    assert r.status_code == 201, r.text
    assert [m["type"] for m in r.json()["data"]] == ["intro", "advice", "question"]  # 유의사항은 관련 질문과 함께
    r = api.post(f"/v1/cases/{c['id']}/dialogue/messages", {"step": 1, "text": "제3보병대대 병장 홍가상입니다.", "expected_revision": _case(api, c)["revision"]})
    assert r.status_code == 201, r.text
    types = [m["type"] for m in r.json()["data"]]
    assert types[0] == "user_text" and "applied" in types
    listed = api.get(f"/v1/cases/{c['id']}/messages", step=1).json()["data"]
    assert any(m["type"] == "applied" for m in listed)  # 저장 종류가 달라도 읽을 때 kind로 보인다
