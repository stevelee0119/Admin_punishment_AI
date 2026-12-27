"""1단계 마무리 전 행위를 일자 순으로 다시 번호 매김(2026-12-05 사용자 요청, 가상 문장만).
나중에 일어난 일을 먼저 말해도, 일자가 모두 확인되면 '1단계 정리가 끝났어요' 전에 먼저 일어난 일이 1항이 된다."""
from __future__ import annotations

from app.dialogue import copy as C
from app.services import allegation as AL
from app.dialogue import engine_msgs
from tests.conftest import new_case
from tests.test_dialogue_engine import _case, _db
from tests.test_feedback_1205 import _last_q, _talk

SAID = "26. 11. 1. 피해자 상병 이가상의 손을 한대 때려 폭행, 26. 10. 15. 피해자 소위 박가상에게 '바보 같다'고 욕을 하여 상관을 모욕"


def _answer(q):
    t = q.get("text") or ""
    if "더 있으신가요" in t:  # 2026-12-14 사용자 요청으로 생긴 질문(징계번호 전): 더 없음
        return "없어요"
    if "몇 년도" in t:
        return "2026년"
    if "몇 시" in t:
        return "오후 두시"
    if "어디" in t:
        return "행정반"
    if "통보" in t:
        return "없어"
    if "징계번호" in t:
        return "아직 없음"
    return "모름"


def _finish_step1(api, acts_text):
    c = new_case(api)
    msgs = _talk(api, c, 1, ["군수과 보급병 상병 손희진입니다.", "나중에", "인사과 행정병이었어.", acts_text])
    for _ in range(30):
        q = _last_q(msgs)
        if not q or any(m["type"] == "step_done" for m in msgs):
            break
        msgs = _talk(api, c, 1, [_answer(q)])
    assert any(m["type"] == "step_done" for m in msgs)
    return c, msgs


def test_earlier_act_becomes_first_before_step_done(api):
    c, msgs = _finish_step1(api, SAID)
    types = [m["type"] for m in msgs]
    i = types.index("notice")
    sorted_msg = msgs[i]["payload"]["text"]
    assert sorted_msg == C.ACTS_SORTED.format(order="1항 2026. 10. 15., 2항 2026. 11. 1.")
    assert i < types.index("step_done")  # 정리 안내가 '1단계 정리가 끝났어요'보다 먼저
    acts = _case(api, c)["acts"]
    assert [a["fields"]["date_exact"]["value"] for a in acts] == ["2026-10-15", "2026-11-01"]
    assert "모욕" in acts[0]["fields"]["content"]["value"] and "폭행" in acts[1]["fields"]["content"]["value"]
    # 혐의사실 문장도 같은 순서(1항 = 10. 15. 모욕)
    cs = _case(api, c)
    first, second = (AL.compose_act(cs, a) for a in cs["acts"])
    assert first.startswith("징계혐의자는 2026. 10. 15.") and second.startswith("징계혐의자는 2026. 11. 1.")


def test_already_in_order_no_notice(api):
    said = "26. 10. 15. 피해자 소위 박가상에게 '바보 같다'고 욕을 하여 상관을 모욕, 26. 11. 1. 피해자 상병 이가상의 손을 한대 때려 폭행"
    _, msgs = _finish_step1(api, said)
    assert not any(m["type"] == "notice" and "다시 정리" in (m["payload"].get("text") or "") for m in msgs)


def _act(aid, pos, day, time=None, mode="exact"):
    f = {"date_mode": {"value": mode, "knowledge_state": "known"}}
    if day:
        f["date_exact" if mode == "exact" else "date_start"] = {"value": day, "knowledge_state": "known"}
    if time:
        f["time_text"] = {"value": time, "knowledge_state": "known"}
    return {"id": aid, "position": pos, "fields": f}


def test_unknown_date_keeps_spoken_order(api):
    """일자를 모르는 일이 하나라도 있으면 짐작하지 않고 말한 순서를 둔다."""
    c = new_case(api)
    case = dict(_case(api, c), acts=[_act("a", 1, "2026-11-01"), _act("b", 2, None, mode="unknown")])
    assert engine_msgs.sort_acts_by_date(_db(api), case) is None


def test_same_day_by_time_only_when_all_timed(api):
    c = new_case(api)
    base = _case(api, c)
    ids = []
    for _ in range(3):
        r = api.post(f"/v1/cases/{c['id']}/entities", {"kind": "act", "expected_revision": _case(api, c)["revision"]})
        assert r.status_code in (200, 201), r.text
        ids.append(r.json()["data"]["entity_id"])
    pos = {a["id"]: a["position"] for a in _case(api, c)["acts"]}
    acts = [_act(ids[0], pos[ids[0]], "2026-11-01", "21:30경"), _act(ids[1], pos[ids[1]], "2026-11-01", "09:00경"),
            _act(ids[2], pos[ids[2]], "2026-10-02", "기간 범위", mode="range")]
    moved = engine_msgs.sort_acts_by_date(_db(api), dict(_case(api, c), acts=acts))
    assert [a["id"] for a in moved] == [ids[2], ids[1], ids[0]]  # 기간은 시작일, 같은 날은 시각 순
    assert [a["id"] for a in _case(api, c)["acts"]] == [ids[2], ids[1], ids[0]]
    # 같은 날 한쪽만 시각이 있으면 말한 순서 유지
    acts2 = [_act("x", 1, "2026-11-01", "21:30경"), _act("y", 2, "2026-11-01")]
    assert engine_msgs.sort_acts_by_date(_db(api), dict(base, acts=acts2)) is None
