"""절차 안내(챗봇이 '이 단계에서 할 일·필요한 서류·확인할 점'을 알려 줌) 시험. PRD §4.1 공통 흐름."""
from __future__ import annotations

from tests.test_b2 import _case_with_act, _patch


def _step(api, c, step):
    r = api.get(f"/v1/cases/{c['id']}/steps/{step}")
    assert r.status_code == 200, r.text
    return r.json()["data"]


def test_every_step_has_briefing_with_tasks_and_documents(api):
    _, c = _case_with_act(api)
    for step in range(1, 11):
        b = _step(api, c, step)["briefing"]
        assert b["purpose"], step
        assert b["tasks"], step
        for t in b["tasks"]:
            assert t["text"] and t["status"] in ("todo", "done", "info")


def test_step4_briefing_tracks_report_task_from_case_data(api):
    _, c = _case_with_act(api)
    tasks = {t["id"]: t for t in _step(api, c, 4)["briefing"]["tasks"]}
    report = tasks["t04_report"]
    assert "D09" in report["docs"] and report["status"] == "todo"
    c = _patch(api, c, [{"path": "/case/referral_decision", "value": "request"}])  # 조사 의견은 묻지 않는다(2026-12-05)
    tasks = {t["id"]: t for t in _step(api, c, 4)["briefing"]["tasks"]}
    assert tasks["t04_report"]["status"] == "done"


def test_questions_explain_why_they_are_asked(api):
    _, c = _case_with_act(api)
    items = _step(api, c, 1)["guide"]["items"]
    assert all(i.get("why") for i in items), [i["id"] for i in items if not i.get("why")]


def test_procedure_question_gets_guided_answer_not_withheld(api):
    _, c = _case_with_act(api)
    ms = api.post(f"/v1/cases/{c['id']}/messages", {"text": "이 단계에서 제가 뭘 해야 하나요?", "step": 1}).json()["data"]
    ans = [m for m in ms if m["type"] == "answer"]
    assert ans and ans[0]["payload"]["status"] == "guided"
    assert ans[0]["payload"]["tasks"]
    # 법적 판단 질문은 여전히 보류한다
    ms = api.post(f"/v1/cases/{c['id']}/messages", {"text": "시효는 어떻게 되나요?", "step": 1}).json()["data"]
    assert [m for m in ms if m["type"] == "answer"][0]["payload"]["status"] == "withheld"


def test_live_preview_reflects_current_input_without_saving(api):
    _, c = _case_with_act(api)
    c = _patch(api, c, [{"path": "/case/referral_decision", "value": "request"}])
    d = api.get(f"/v1/cases/{c['id']}/documents/D09/live-preview").json()["data"]
    vals = {i["label"]: i["value"] for i in d["items"]}
    assert vals["건의"] == "징계의결요구"
    assert vals["정상자료"] == ["상벌발췌확인서"]
    d = api.get(f"/v1/cases/{c['id']}/documents/D09A/live-preview").json()["data"]
    assert "노트북 무단 사용" in str(d["items"][0]["value"])
    assert api.get(f"/v1/cases/{c['id']}").json()["data"]["revision"] == c["revision"]


def test_briefing_names_only_existing_documents(api):
    from app.documents.service import CATALOG
    _, c = _case_with_act(api)
    for step in range(1, 11):
        for t in _step(api, c, step)["briefing"]["tasks"]:
            assert all(d in CATALOG for d in t["docs"]), (step, t["id"], t["docs"])
            assert "D30" not in t["text"]
