"""프로그램이 업데이트되면 처리 중인 사건도 새 절차를 따른다(2027-01-02 사용자 결정).
'예전 판에는 없던 질문'은 그 질문의 기록을 지우고 대화 상태를 예전 판 것으로 바꿔 만든다(가상 자료)."""
from __future__ import annotations

import pytest

from app.domain.util import dumps, loads
from tests.flow24 import flow  # noqa: F401

OLD = "0.0.1"


def _db(flow):  # noqa: F811
    return flow.api.c.app.state.da.require(flow.api.session).db


def _state(db, cid, step):
    return loads(db.q1("SELECT content_json FROM draft_inputs WHERE case_id = ? AND step = ? AND widget_id = 'dialogue'", (cid, step))["content_json"])


def _put(db, cid, step, **kw):
    st = {**_state(db, cid, step), **kw}
    db.x("UPDATE draft_inputs SET content_json = ? WHERE case_id = ? AND step = ? AND widget_id = 'dialogue'", (dumps(st), cid, step))


def _start(flow, cid, step):  # noqa: F811
    return flow.api.post(f"/v1/cases/{cid}/dialogue/start", {"step": step})


def _step(flow, cid, step):  # noqa: F811
    return next(s for s in flow.case(cid)["steps"] if s["step"] == step)


@pytest.fixture()
def at3(flow):  # noqa: F811
    """1·2단계를 마치고 3단계 첫 질문에 있는 사건."""
    cid, _q = flow.at("base", 3, "materials")
    db = _db(flow)
    db.x("UPDATE case_step_states SET state = 'advanced' WHERE case_id = ? AND step < 3", (cid,))
    db.x("UPDATE case_step_states SET state = 'active' WHERE case_id = ? AND step = 3", (cid,))
    db.x("UPDATE cases SET current_step = 3 WHERE id = ?", (cid,))
    return cid


def test_finished_step_asks_the_new_question_and_keeps_answers(flow, at3):  # noqa: F811
    db = _db(flow)
    before = flow.case(at3)
    db.x("DELETE FROM case_facts WHERE case_id = ? AND field_key = 'official_number'", (at3,))
    _put(db, at3, 1, program=OLD)
    s = _step(flow, at3, 1)
    assert s["resume"] is True and any("징계번호" in x for x in s["open_items"])  # 상단 단계 번호에 '확인'이 뜬다
    msgs = _start(flow, at3, 1)
    assert [m["type"] for m in msgs][0] == "notice" and "업데이트" in msgs[0]["payload"]["text"]
    assert msgs[-1]["payload"]["slot"] == "number"
    assert _step(flow, at3, 1)["open_items"]  # 답하기 전에는 그대로 남는다
    t = flow.say(at3, 1, "2026-31이요")
    assert t.after["case/official_number"] and "step_done" in t.types
    s = _step(flow, at3, 1)
    assert not s["open_items"] and not s["needs_review"] and not s.get("resume")
    now = flow.case(at3)
    assert now["acts"][0]["fields"].keys() == before["acts"][0]["fields"].keys() and now["current_step"] == 3


def test_nothing_new_means_nothing_said(flow, at3):  # noqa: F811
    db = _db(flow)
    for step in (1, 2, 3):
        _put(db, at3, step, program=OLD)
        assert _step(flow, at3, step)["resume"] is True
        assert _start(flow, at3, step) == []
        assert not _step(flow, at3, step).get("resume") and not _step(flow, at3, step)["open_items"]


def test_steps_started_before_the_mark_existed_are_checked_once(flow, at3):  # noqa: F811
    db = _db(flow)
    st = _state(db, at3, 2)
    st.pop("program")
    db.x("UPDATE draft_inputs SET content_json = ? WHERE case_id = ? AND step = 2 AND widget_id = 'dialogue'", (dumps(st), at3))
    assert _step(flow, at3, 2)["resume"] is True and _start(flow, at3, 2) == []


def test_changed_current_question_replaces_the_shown_one(flow, at3):  # noqa: F811
    db = _db(flow)
    row = db.q1("SELECT rowid, payload_json FROM chat_messages WHERE case_id = ? AND step = 3 AND type = 'question' ORDER BY rowid DESC LIMIT 1", (at3,))
    db.x("UPDATE chat_messages SET payload_json = ? WHERE rowid = ?", (dumps({**loads(row["payload_json"]), "slot": "gone_question"}), row["rowid"]))
    _put(db, at3, 3, program=OLD, pending={"need": "dt_year", "slot": "gone_question"})
    msgs = _start(flow, at3, 3)
    assert "질문이 바뀌었어요" in msgs[0]["payload"]["text"] and msgs[-1]["payload"]["slot"] == "materials"
    assert flow.say(at3, 3, "진술서요").diff


def test_judgements_and_drafts_are_renewed_after_an_update(flow, at3, monkeypatch):  # noqa: F811
    """업데이트 전에 한 진행 확인은 새 기준으로 다시 해야 하고, 예전 판으로 만든 초안은 다시 만든다. 작성 완료한 문서는 그대로다."""
    from app.documents import versions
    from app.rules import engine
    db, api = _db(flow), flow.api
    c = flow.case(at3)
    ev = api.post(f"/v1/cases/{at3}/evaluate", {"step": 3, "purpose": "transition"})
    doc = lambda: next(d["latest_version"] for d in api.get(f"/v1/cases/{at3}/steps/2")["documents"] if d["type_id"] == "D09A")  # noqa: E731
    api.post(f"/v1/cases/{at3}/documents", {"type_id": "D09A", "expected_revision": c["revision"]})
    versions.renew_drafts(db)
    assert not doc()["review_required"]  # 같은 판이면 그대로
    for mod in (versions, engine):
        monkeypatch.setattr(mod, "made_by", lambda _db: "0.9.9 · 자료 9999.1.1")
    versions.renew_drafts(db)
    assert doc()["review_required"]
    assert engine.evaluate(db, flow.case(at3), 3, "transition", development=True)["input_fingerprint"] != ev["input_fingerprint"]
    assert db.q1("SELECT made_by FROM rule_evaluations WHERE id = ?", (ev["evaluation_id"],))["made_by"].startswith("0.")
    db.x("UPDATE document_versions SET status = 'completed', review_required = 0")
    versions.renew_drafts(db)
    assert not doc()["review_required"]
