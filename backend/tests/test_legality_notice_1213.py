"""2026-12-13 사용자 요청:
① 5단계 통지 관련 특별한 사정을 입력하면 출석통지서 늦은 도달 경고를 빨강에서 주황('사유 있음')으로.
② 군기교육 의결이면 국방부 군인권지키미로 적법성심사를 요청하고, 군법무관의 의견을 회신받은 뒤 그에 따라 확인·감경·유예 등 조치를 하도록 안내."""
from __future__ import annotations

from app.services import advice, reminders
from tests.flow24 import flow  # noqa: F401


def _texts(t):
    return " ".join(m["payload"].get("text") or "" for m in t.msgs)


def test_legality_question_explains_order(flow):  # noqa: F811
    cid, q = flow.at("base", 7, "legality")
    assert "국방부 군인권지키미" in q["text"] and "인권담당 군법무관" in q["text"] and "조치하기 전에" in q["text"] and "회신받은 뒤" in q["text"]
    a = {x["id"]: x for x in advice.for_step(flow.case(cid), 7)}["a07_legality"]
    assert "회신받은 뒤 그 의견을 존중해" in a["text"] and "확인·감경·유예" in a["text"]


def test_action_question_waits_for_reply(flow):  # noqa: F811
    cid, _q = flow.at("base", 7, "legality")
    t = flow.say(cid, 7, "2026년 12월 15일에 요청했어요")
    assert "군법무관의 적법성심사 의견" in _texts(t)          # 다음은 회신 질문
    t = flow.say(cid, 7, "아직이에요")
    assert "적법성심사 회신을 아직 받지 않았어요" in _texts(t) and "징계권자의 조치 내용과 일자" in _texts(t)
    # 회신이 나중에 오면 말로 넣을 수 있다
    t = flow.say(cid, 7, "적법성심사 회신은 2026년 12월 17일에 적법하다는 의견이 왔어요")
    assert "case/legality_reply" in t.diff, t.diff


def test_not_requested_yet_prefix(flow):  # noqa: F811
    cid, _q = flow.at("base", 7, "legality")
    t = flow.say(cid, 7, "아직이요")
    assert "적법성심사를 아직 요청하지 않았어요" in _texts(t)
    t = flow.say(cid, 7, "적법성심사는 2026년 12월 15일에 요청했어요")   # 조치 질문 차례에 말한 요청일
    assert t.diff.get("case/legality_requested_date") == "2026-12-15" and "case/action_date" not in t.diff, t.diff
    assert "군법무관의 적법성심사 의견" in _texts(t)                      # 이제 회신을 묻는다


def test_reminder_late_cell_turns_orange_with_special_reason():
    case = {"case_fields": {"hearing_datetime": {"value": "2026-12-15 14:00", "knowledge_state": "known"},
                            "attend_received_at": {"value": "2026-12-14 09:00", "knowledge_state": "known"}},
            "subject": {}, "acts": [], "parties": [], "lifecycle": "active", "current_step": 5, "id": "x", "updated_at": ""}
    import app.documents.catalog_c as CC
    orig = CC._charge_names
    CC._charge_names = lambda c: []
    try:
        cell = next(c for c in reminders._row(case)["cells"] if c["key"] == "attend")
        assert cell["state"] == "late"
        case["case_fields"]["notice_special"] = {"value": "대상자가 장기 출장 중이라 개최일을 늦출 수 없었음", "knowledge_state": "known"}
        cell = next(c for c in reminders._row(case)["cells"] if c["key"] == "attend")
        assert cell["state"] == "late_excused" and "장기 출장" in cell["note"]
    finally:
        CC._charge_names = orig


def test_dialogue_notice_after_special_reason(flow):  # noqa: F811
    cid, _q = flow.at("base", 5, "attend_delivery")
    flow.say(cid, 5, "2026년 12월 14일 9시에 받았어요")   # 개최(12. 15. 14시)보다 3일 전보다 늦음
    nq = None
    for _ in range(8):  # 특별 사정 질문까지 정상 답으로
        c = flow.case(cid)
        from app.dialogue import plan
        q = plan.next_question(c, 5, {"flags": []})
        if q is None or q.slot == "notice_special":
            nq = q
            break
        from tests.flow24 import CANON
        ans = CANON["base"]["steps"]["5"].get(q.slot)
        if isinstance(ans, list):
            ans = ans[0]
        flow.say(cid, 5, ans)
    assert nq is not None
    t = flow.say(cid, 5, "대상자가 장기 출장 중이라 일정을 늦출 수 없었어요")
    assert "주황색 ‘사유 있음’" in _texts(t)
