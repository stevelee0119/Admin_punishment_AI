"""2026-12-13 사용자 결정 실측(대화 경로 그대로): 진행 단계는 징계권자의 최종 결정이 있을 때만 바뀐다.
징계간사가 불요구를 건의하면 불요구 사유서 양식만 생기고(4단계), 표준 10단계 그대로다."""
from __future__ import annotations

from app.domain import route
from tests.flow24 import flow  # noqa: F401


def _docs(flow, cid, step):
    return {d["type_id"]: d for d in flow.api.get(f"/v1/cases/{cid}/steps/{step}")["documents"]}


def _advance(flow, cid, reason="담당자 판단(시험)"):
    c = flow.case(cid)
    ev = flow.api.post(f"/v1/cases/{cid}/evaluate", {"purpose": "transition"}, mutate=False)
    body = {"target_step": c["current_step"] + 1, "expected_revision": c["revision"], "evaluation_id": ev["evaluation_id"]}
    if ev["blockers"]:
        body["exception"] = {"result_ids": ev["blockers"], "reason": reason}
    return flow.api.post(f"/v1/cases/{cid}/transitions", body), ev


def _to4(flow, cid):
    while flow.case(cid)["current_step"] < 4:  # 평가 도구는 단계 대화만 열고 사건 단계를 옮기지 않으므로 옮겨 둔다
        _advance(flow, cid)


def test_proposal_then_later_warning_decision_through_dialogue(flow):  # noqa: F811
    cid, q = flow.at("notreq", 4, "authority_referral")
    assert "최종적으로 어떻게 결정" in q["text"]
    case = flow.case(cid)
    assert route.proposed_nonref(case) and route.final(case) is None
    assert _docs(flow, cid, 4)["D32"]["available"] is True          # 사유서 양식만 생김
    t = flow.say(cid, 4, "아직 보고 전이에요")
    assert "단계를 바꾸지 않아요" in " ".join(m["payload"].get("text") or "" for m in t.msgs)
    assert route.final(flow.case(cid)) is None
    t = flow.say(cid, 4, "징계권자께서 징계의결불요구(서면경고)로 결정하셨어요.")
    assert t.diff.get("case/authority_referral") == "warning", t.diff
    case = flow.case(cid)
    assert route.warning_path(case)
    # 4 → 5 → (6 건너뜀) → 7
    move = flow.case(cid)["current_step"]
    while move < 5:
        r, _ = _advance(flow, cid)
        move = flow.case(cid)["current_step"]
    assert move == 5 and _docs(flow, cid, 5)["D32P"]["available"] is True
    r, _ = _advance(flow, cid)
    assert flow.case(cid)["current_step"] == 7


def test_plain_nonref_decision_closes_at_step4(flow):  # noqa: F811
    cid, _q = flow.at("notreq", 4, "authority_referral")
    _to4(flow, cid)
    _to4(flow, cid)
    c = flow.case(cid)
    r = flow.api.c.post(f"/v1/cases/{cid}/lifecycle", json={"action": "close", "reason": "건의만", "expected_revision": c["revision"]},
                        headers=flow.api.h(True))
    assert r.status_code == 422  # 결정 전에는 종결 못 함
    t = flow.say(cid, 4, "대대장님이 불요구로 결정하셨어요")
    assert t.diff.get("case/authority_referral") == "not_required", t.diff
    assert route.nonref_final(flow.case(cid))
    c = flow.case(cid)
    r = flow.api.c.post(f"/v1/cases/{cid}/lifecycle", json={"action": "close", "reason": "징계의결불요구", "expected_revision": c["revision"]},
                        headers=flow.api.h(True))
    assert r.status_code == 200, r.text


def test_request_decision_keeps_standard_and_confirms_on_next(flow):  # noqa: F811
    cid, _q = flow.at("notreq", 4, "authority_referral")
    _to4(flow, cid)
    flow.say(cid, 4, "징계권자께서 징계의결요구로 결정하셨어요.")
    case = flow.case(cid)
    assert route.requested(case) and not case.get("allegation_snapshot")
    # 의결요구로 결정했으니 확인서 질문 등 의결요구 질문으로 이어진다(확정 질문은 없음)
    while flow.case(cid)["current_step"] < 5:
        _advance(flow, cid)
    case = flow.case(cid)
    assert case["current_step"] == 5 and case["allegation_snapshot"]["is_current"]   # 이동할 때 확정
