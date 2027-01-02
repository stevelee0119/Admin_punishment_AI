"""계획 3 Task 1: 화면용 서버 보완 — 질문별 입력 예시, 말로 취소, 작성자란 정보. 가상 문장만."""
from __future__ import annotations

from app.dialogue import copy as C
from app.dialogue import engine as E
from tests.conftest import new_case
from tests.test_dialogue_engine import _case, _db
from tests.test_dialogue_review import _new, f, q, say
from tests.tone import lint


def test_question_has_example(api):
    c = new_case(api)
    msgs = E.start_step(_db(api), _case(api, c), 1, None)
    assert q(msgs)["example"]
    assert all(not lint(t) for t in C.EXAMPLE.values())
    for slot in ("subject", "acts", "specific", "target", "when", "location", "notice", "duty", "charge", "materials", "decision"):  # 목격자·상벌·조사 의견 질문은 삭제(2026-12-05)
        assert C.EXAMPLE.get(slot), slot


def test_cancel_by_speech_undoes_last(api):
    c = _new(api)
    say(api, c, "허가 없이 30분간 자리를 비웠어요.")
    say(api, c, "2026년 11월 3일 21시예요")
    m = say(api, c, "취소해 주세요")
    assert "date_mode" not in f(api, c) and any(x["type"] == "applied" and x["payload"]["text"] == C.UNDONE for x in m)
    assert q(m)["slot"] == "when"


def test_cancel_with_nothing(api):
    c = new_case(api)
    E.start_step(_db(api), _case(api, c), 1, None)
    m = say(api, c, "방금 거 취소해 주세요")
    assert any(x["payload"].get("text") == C.NOTHING_TO_UNDO for x in m)


def test_cancel_twice_removes_act(api):
    c = _new(api)
    say(api, c, "허가 없이 30분간 자리를 비웠어요.")
    say(api, c, "2026년 11월 3일 21시예요")
    say(api, c, "취소해 주세요")
    say(api, c, "취소해 주세요")
    assert not _case(api, c)["acts"]


def test_layout_editable_writer(api):
    c = new_case(api)
    d = api.get(f"/v1/cases/{c['id']}/documents/D35/layout").json()["data"]
    assert d["editable"] == ["writer"] and set(d["writer"]) == {"unit", "position", "rank", "name"}
    d = api.get(f"/v1/cases/{c['id']}/documents/D09A/layout").json()["data"]
    assert d["editable"] == []


def test_history_has_label_and_survives_undo(api):
    c = _new(api)
    say(api, c, "허가 없이 30분간 자리를 비웠어요.")
    say(api, c, "2026년 11월 3일 21시예요")
    say(api, c, "취소해 주세요")
    r = api.get(f"/v1/cases/{c['id']}/history")
    assert r.status_code == 200, r.text
    rows = r.json()["data"]
    assert all(x["label"] for x in rows) and any(x["label"] == "성명" for x in rows)
