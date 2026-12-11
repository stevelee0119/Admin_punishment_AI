"""혐의사실 문장 다듬기의 프로그램 연결(2026-12-09 사용자 요청).

1단계 마무리 때 규칙 문장을 AI가 다듬고, 코드 검사(polish.check)를 통과한 글만 넣는다. 알림에 보이고 '취소해 주세요'로 되돌린다.
사실이 바뀌어 규칙 문장이 달라지면 다듬은 글은 쓰지 않는다. AI가 없으면 예전과 같다. 가상 값만.
"""
from __future__ import annotations

from app.dialogue import engine as E
from app.services import allegation as AL
from tests.flow24 import EV, flow  # noqa: F401
from tests.test_dialogue_engine import fake_extractor


def _last_step1(flow, polisher):  # noqa: F811
    cid, _q = flow.at("base", 1, "notice")
    db = flow.api.c.app.state.da.require(flow.api.session).db
    msgs = E.handle(db, flow.case(cid), 1, "없어요.", fake_extractor, None, polisher=polisher)
    return cid, db, msgs


def _sentence(flow, cid) -> str:  # noqa: F811
    case = flow.case(cid)
    return AL.compose_act(case, case["acts"][0])


def test_checked_polish_is_used_and_announced_and_undone(flow):  # noqa: F811
    cid, db, msgs = _last_step1(flow, lambda s: s.replace("뺨을", "뺨을 ", 1).replace("  ", " ").replace("2생활관에서", "2생활관 안에서"))
    before = AL.rule_sentence(flow.case(cid), flow.case(cid)["acts"][0])
    note = [m for m in msgs if "AI가 다듬었어요" in str((m.get("payload") or {}).get("text", ""))]
    f = flow.case(cid)["acts"][0]["fields"]
    assert note, before
    assert f["polished_from"]["value"] == before and f["polished"]["value"] in _sentence(flow, cid)
    assert "취소해 주세요" in note[0]["payload"]["text"]
    E.handle(db, flow.case(cid), 1, "취소해 주세요", fake_extractor, None)
    assert before in _sentence(flow, cid) and not (flow.case(cid)["acts"][0]["fields"].get("polished") or {}).get("value")


def test_polish_that_changes_a_fact_is_not_used(flow):  # noqa: F811
    cid, _db, msgs = _last_step1(flow, lambda s: s.replace("2회", "3회").replace("뺨", "얼굴"))
    assert "polished" not in flow.case(cid)["acts"][0]["fields"]
    assert not any("AI가 다듬었어요" in str((m.get("payload") or {}).get("text", "")) for m in msgs)


def test_without_ai_nothing_changes(flow):  # noqa: F811
    cid, _db, msgs = _last_step1(flow, None)
    assert "polished" not in flow.case(cid)["acts"][0]["fields"]


def test_stale_polish_is_ignored_when_facts_change():
    act = {"id": "a", "position": 1, "fields": {k: {"value": v, "knowledge_state": "known"} for k, v in {
        "specific": "행정반에서 의자를 발로 찼다", "date_mode": "exact", "date_exact": "2026-12-01"}.items()}}
    rule = AL.rule_sentence({}, act)
    act["fields"]["polished"] = {"value": rule.replace("행정반에서", "행정반 안에서"), "knowledge_state": "known"}
    act["fields"]["polished_from"] = {"value": rule, "knowledge_state": "known"}
    assert "행정반 안에서" in AL.compose_act({}, act)
    act["fields"]["date_exact"]["value"] = "2026-12-02"     # 사실이 바뀜 → 규칙 문장이 달라짐
    assert "행정반 안에서" not in AL.compose_act({}, act) and "2026. 12. 2." in AL.compose_act({}, act)
    act["fields"]["act_sentence"] = {"value": "징계혐의자는 직접 고친 문장이다", "knowledge_state": "known"}
    assert AL.rule_sentence({}, act) is None                 # 사용자가 직접 고친 문장은 다듬지 않는다
