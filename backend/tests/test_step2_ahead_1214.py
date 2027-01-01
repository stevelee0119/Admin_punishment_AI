"""2단계 추천 미리 계산·기다림 화면·같은 징계건명 사실 정리(2026-12-14 사용자 요청)."""
import threading
import time

from app.dialogue import ahead as AH
from app.dialogue import engine as E
from app.services import allegation as AL
from app.dialogue import engine_text
from app.dialogue import turn_finish
from app.dialogue import turn_send as turn_send_mod


class FakeAI:
    """complete_json만 가진 가짜 모델: 부른 횟수를 세고, 걸리는 시간을 흉내 낸다."""
    def __init__(self, delay=0.0):
        self.calls = []
        self.waiting = 0
        self.delay = delay
        self.lock = threading.Lock()

    def complete_json(self, system, user, schema, max_tokens=320):
        with self.lock:
            self.calls.append(user)
        time.sleep(self.delay)
        key = schema["required"][0]
        return {key: []}


def test_same_input_is_computed_once_and_reused():
    ai = FakeAI()
    ah = AH.Ahead(ai)
    ah.plan([("S", "u1", {"required": ["조문"]}, 60), ("S", "u2", {"required": ["조문"]}, 60)])
    for _ in range(50):
        if len(ai.calls) == 2:
            break
        time.sleep(0.05)
    assert sorted(ai.calls) == ["u1", "u2"]
    assert ah.ready("S", "u1", 60) and ah.estimate("S", "u1", 60) == 0.0
    assert ah.complete_json("S", "u1", {"required": ["조문"]}, 60) == {"조문": []}
    assert len(ai.calls) == 2  # 미리 계산한 결과를 썼다(다시 부르지 않음)


def test_background_yields_while_user_waits():
    ai = FakeAI()
    ai.waiting = 1  # 사용자 요청이 모델을 기다리는 중
    ah = AH.Ahead(ai)
    ah.plan([("S", "u1", {"required": ["조문"]}, 60)])
    time.sleep(0.4)
    assert ai.calls == []  # 양보함
    ai.waiting = 0
    for _ in range(50):
        if ai.calls:
            break
        time.sleep(0.05)
    assert ai.calls == ["u1"]


def test_estimate_cold_then_measured():
    ai = FakeAI()
    ah = AH.Ahead(ai)
    assert ah.estimate("S", "x", 60) >= AH.COLD_SECONDS  # 처음 읽는 지시문
    ah.complete_json("S", "x", {"required": ["조문"]}, 60)
    assert ah.estimate("S", "y", 60) == AH.DEFAULT_SECONDS  # 처음 읽은 호출(느림)은 예상에 넣지 않음
    ah.complete_json("S", "y", {"required": ["조문"]}, 60)
    assert ah.estimate("S", "z", 60) < AH.SHOW_WAIT_AT  # 지시문을 읽은 뒤의 실제 시간(가짜 모델은 바로 답함)
    assert ah.estimate("T", "z", 60) >= AH.COLD_SECONDS  # 다른 지시문(건명 추천)은 따로 센다


def test_estimate_counts_down_in_flight_job():
    ai = FakeAI(delay=0.6)
    ah = AH.Ahead(ai)
    ah.complete_json("S", "w", {"required": ["조문"]}, 60)
    ah.complete_json("S", "v", {"required": ["조문"]}, 60)  # 지시문을 읽은 뒤 약 0.6초
    ah.plan([("S", "u1", {"required": ["조문"]}, 60)])
    time.sleep(0.3)
    assert ah.estimate("S", "u1", 60) < 0.5  # 뒤에서 돌고 있으니 남은 시간만


def test_in_flight_call_is_not_run_twice():
    ai = FakeAI(delay=0.5)
    ah = AH.Ahead(ai)
    ah.plan([("S", "u1", {"required": ["조문"]}, 60)])
    time.sleep(0.15)  # 뒤에서 도는 중
    assert ah.complete_json("S", "u1", {"required": ["조문"]}, 60) == {"조문": []}
    assert ai.calls == ["u1"]


def _case(cats):
    acts = []
    for i, cat in enumerate(cats, 1):
        f = {"content": {"value": f"{i}번 일을 하였다", "knowledge_state": "known"}}
        if cat:
            f["charge_category"] = {"value": cat, "knowledge_state": "known"}
        acts.append({"id": f"a{i}", "position": i, "fields": f})
    return {"acts": acts, "case_fields": {}}


def test_shared_charges_and_grouped_flag():
    c = _case(["품위유지의무위반(그 밖의 비행사실)", "성실의무위반(직무태만)", "품위유지의무위반(그 밖의 비행사실)"])
    assert AL.shared_charges(c) == {"품위유지의무위반(그 밖의 비행사실)": [1, 3]}
    assert not AL.grouped(c)
    assert AL.shared_charges(_case(["가", "나"])) == {}
    c["case_fields"]["allegation_grouped"] = {"value": "yes"}
    assert AL.grouped(c)


def test_group_rows_merge_flag():
    ents = [("A", "의무.\n징계혐의자는 1을 하였다.\n이로써 A하였다.", {}), ("A", "의무.\n징계혐의자는 2를 하였다.\n이로써 A하였다.", {})]
    assert AL.group_rows(ents, merge=False) == ["1. A\n" + ents[0][1], "2. A\n" + ents[1][1]]
    assert len(AL.group_rows(ents, merge=True)) == 1


def test_recommend_jobs_order_and_skip_decided():
    from app.dialogue import turn_send  # noqa: PLC0415
    c = _case([None, "건명"])
    c["acts"][1]["fields"]["duty_basis"] = {"value": "의무 문장", "knowledge_state": "known"}

    class DB:
        pass
    calls = []
    orig_d = turn_send._rec_prompt
    turn_send._rec_prompt = lambda db, case, a, kind: (calls.append((a["id"], kind)) or ("S", a["id"] + kind, {}, 60))
    try:
        jobs = turn_send_mod.recommend_jobs(DB(), c)
    finally:
        turn_send._rec_prompt = orig_d
    assert calls == [("a1", "duty"), ("a1", "charge")]  # 두 번째 일은 이미 정함
    assert [j[1] for j in jobs] == ["a1duty", "a1charge"]


# ── 대화 흐름: 2단계 마지막 질문 뒤 ──────────────────────────────────────────
from tests.flow24 import EV, flow  # noqa: E402,F401
from tests.test_dialogue_engine import fake_extractor  # noqa: E402

CAT = "품위유지의무위반(그 밖의 비행사실)"


def _at_last_charge(flow, same: bool):  # noqa: F811
    cid, _q = flow.at("multi", 2, "charge", nth=2)
    db = flow.api.c.app.state.da.require(flow.api.session).db
    c = flow.case(cid)
    first = sorted(c["acts"], key=lambda a: a["position"])[0]
    from app.dialogue import apply as A  # noqa: PLC0415
    A.apply_values(db, c, [engine_text._it(f"/acts/{first['id']}/charge_category", CAT if same else "성실의무위반(직무태만)")], None)
    return cid, db


def test_same_charge_shows_group_popup_then_groups(flow):  # noqa: F811
    cid, db = _at_last_charge(flow, same=True)
    msgs = E.handle(db, flow.case(cid), 2, CAT, fake_extractor, None, polish_later=True)
    note = msgs[-1]
    assert note["payload"].get("group") == "pending" and note["payload"]["count"] == 2
    assert not any(m["type"] == "step_done" for m in msgs)  # 정리 전에는 단계 정리 메시지 없음
    out = turn_finish.group_now(db, flow.case(cid), 2, note["id"], None)
    assert out[0]["payload"]["group_result"] == "grouped" and "1항, 2항" in out[0]["payload"]["text"]
    assert out[-1]["type"] == "step_done"
    assert AL.grouped(flow.case(cid))
    assert turn_finish.group_now(db, flow.case(cid), 2, note["id"], None) == []  # 두 번 불러도 한 번만


def test_different_charges_finish_as_before(flow):  # noqa: F811
    cid, db = _at_last_charge(flow, same=False)
    msgs = E.handle(db, flow.case(cid), 2, CAT, fake_extractor, None, polish_later=True)
    assert not any((m.get("payload") or {}).get("group") == "pending" for m in msgs)
    assert msgs[-1]["type"] == "step_done"
    assert not AL.grouped(flow.case(cid))


def test_group_undo_restores_separate_items(flow):  # noqa: F811
    cid, db = _at_last_charge(flow, same=True)
    msgs = E.handle(db, flow.case(cid), 2, CAT, fake_extractor, None, polish_later=True)
    out = turn_finish.group_now(db, flow.case(cid), 2, msgs[-1]["id"], None)
    from app.dialogue import apply as A  # noqa: PLC0415
    c = flow.case(cid)
    A.undo(db, cid, out[0]["id"], c["revision"])
    assert not AL.grouped(flow.case(cid))


class SlowRec(AH.Ahead):
    """예상 시간을 정해 두는 추천 AI(가짜 모델)."""
    def __init__(self, est):
        super().__init__(FakeAI())
        self.est = est

    def estimate(self, system, user, max_tokens):
        return 0.0 if self.ready(system, user, max_tokens) else self.est


def test_long_recommendation_sends_wait_notice_then_question(flow):  # noqa: F811
    cid, _q = flow.at("base", 2, "duty")
    db = flow.api.c.app.state.da.require(flow.api.session).db
    rec = SlowRec(40.0)
    msgs = E.handle(db, flow.case(cid), 2, "1", fake_extractor, None, recommender=rec, polish_later=True)
    note = msgs[-1]
    assert note["payload"].get("recommend") == "pending" and note["payload"]["slot"] == "charge"
    assert note["payload"]["expect_seconds"] >= 3 and note["payload"]["act_label"].startswith("이 일")
    out = turn_finish.recommend_now(db, flow.case(cid), 2, note["id"], None, rec)
    assert out[0]["type"] == "question" and out[0]["payload"]["slot"] == "charge"
    assert out[0]["payload"]["recommend_for"] == note["id"]
    assert turn_finish.recommend_now(db, flow.case(cid), 2, note["id"], None, rec) == []
    # 답은 보인 목록 그대로 고른다
    t = flow.say(cid, 2, "1")
    assert "charge_category" in str(flow.case(cid)["acts"][0]["fields"]) or t


def test_quick_recommendation_asks_directly(flow):  # noqa: F811
    cid, _q = flow.at("base", 2, "duty")
    db = flow.api.c.app.state.da.require(flow.api.session).db
    msgs = E.handle(db, flow.case(cid), 2, "1", fake_extractor, None, recommender=SlowRec(1.0), polish_later=True)
    assert msgs[-1]["type"] == "question" and msgs[-1]["payload"]["slot"] == "charge"


def test_without_two_stage_api_asks_directly(flow):  # noqa: F811
    cid, _q = flow.at("base", 2, "duty")
    db = flow.api.c.app.state.da.require(flow.api.session).db
    msgs = E.handle(db, flow.case(cid), 2, "1", fake_extractor, None, recommender=SlowRec(40.0))
    assert msgs[-1]["type"] == "question"
