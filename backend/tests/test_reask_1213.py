"""2026-12-13 사용자 요청: 같은 질문이 2회 이상 반복되면 못 알아들은 것으로 보고 다른 방법을 함께 안내하고,
세 번째로 같은 질문을 하지 않으며(모름으로 두고 넘어감), 구체화 답이 처음 말의 다른 내용을 지우지 않는다."""
from __future__ import annotations

from app.services import allegation as AL
from tests.conftest import new_case
from tests.test_dialogue_engine import _case
from tests.test_feedback_1205 import _talk

SUBJECT = ["법무실 법무장교 대위 홍길동입니다.", "나중에", "같아요"]


def _qs(msgs):
    return [m["payload"] for m in msgs if m["type"] == "question"]


def _notes(msgs):
    return " ".join(m["payload"].get("text") or "" for m in msgs if m["type"] == "notice")


def test_concrete_answer_keeps_other_clauses(api):
    c = new_case(api)
    m = _talk(api, c, 1, SUBJECT + ["2026. 11. 9. 20시경 생활관에서 후임 일병 피해자 B의 휴대폰을 빼앗고 욕을 했어"])
    assert "‘욕을’이라고 하셨는데" in _qs(m)[-1]["text"]
    _talk(api, c, 1, ["너 같은 놈은 필요 없다고 했어요"])
    cs = _case(api, c)
    sent = AL.compose_act(cs, cs["acts"][0])
    assert "휴대폰을 빼앗고 너 같은 놈은 필요 없다고" in sent, sent  # 처음 말한 '휴대폰을 빼앗고'가 남는다


def test_concrete_answer_single_clause_unchanged(api):
    c = new_case(api)
    _talk(api, c, 1, SUBJECT + ["2026. 11. 3. 21시경 생활관에서 후임 일병 피해자 A를 비하했어", "이 새끼야 똑바로 안 해?라고 소리를 질렀대요"])
    cs = _case(api, c)
    sent = AL.compose_act(cs, cs["acts"][0])
    assert "피해자 A(후임 일병)에게 이 새끼야 똑바로 안 해?라고 소리를 질렀다." in sent, sent


def _say(api, c, step, t):
    r = api.post(f"/v1/cases/{c['id']}/dialogue/messages", {"step": step, "text": t, "expected_revision": _case(api, c)["revision"]})
    assert r.status_code == 201, r.text
    return r.json()["data"]


def test_same_question_second_time_offers_alternatives_third_time_skips(api):
    c = new_case(api)
    m0 = _talk(api, c, 1, SUBJECT + ["2026. 11. 3. 21시경 생활관에서 후임 일병 피해자 A를 때렸어"])
    first = _qs(m0)[-1]["slot"]  # 처음 보인 질문(경위)
    m = _say(api, c, 1, "음")  # 알아듣지 못할 말 → 같은 질문 두 번째
    assert _qs(m)[-1]["slot"] == first
    assert "같은 질문을 다시 드리게 됐어요" in _notes(m)  # 다른 방법 안내
    assert not _qs(m)[-1]["text"].startswith("제가 잘 알아듣지 못했어요")  # 같은 말을 두 번 하지 않음
    m = _say(api, c, 1, "음")  # 세 번째로는 묻지 않는다
    assert "세 번째로 같은 질문을 드리지 않을게요" in _notes(m) and "‘경위·이유’는" in _notes(m)
    assert _qs(m)[-1]["slot"] != first
    a = _case(api, c)["acts"][0]["fields"]
    assert a["circumstance"]["knowledge_state"] == "unknown"   # 모름으로 둠
    assert "때렸" in a["content"]["value"]                    # 앞서 말한 행위는 그대로
    m = _say(api, c, 1, "두 번이요")                           # 넘어간 뒤 다음 질문은 정상으로 받는다
    assert _case(api, c)["acts"][0]["fields"]["count_text"]["value"] == "총 2회"


def test_filler_is_not_stored_and_count_needs_count_shape(api):
    c = new_case(api)
    _talk(api, c, 1, SUBJECT + ["2026. 11. 3. 21시경 생활관에서 후임 일병 피해자 A를 때렸어"])
    _say(api, c, 1, "음")  # 경위 칸에 '음'을 적지 않는다
    assert not (_case(api, c)["acts"][0]["fields"].get("circumstance") or {}).get("value")
    _say(api, c, 1, "후임이 대답을 안 해서 그랬대요")
    _say(api, c, 1, "네")  # 횟수의 꼴이 없는 말은 횟수로 적지 않는다
    assert not (_case(api, c)["acts"][0]["fields"].get("count_text") or {}).get("value")
