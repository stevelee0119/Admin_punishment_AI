"""WorkflowService 전이 트랜잭션 (PRD §7.3).

- expected_revision·evaluation_id가 최신이 아니면 409.
- 차단 항목이 있으면 공백이 아닌 사유와 현재 차단 결과 ID 전체를 요구한다.
- 예외를 써도 규칙 실패·문서 누락은 바뀌지 않는다.
"""
from __future__ import annotations

from ..domain.errors import ApiError, revision_conflict
from ..domain.util import dumps, new_id, now_utc
from ..repositories.db import Database
from ..rules import engine
from ..services import cases as case_svc


def transition(db: Database, case_id: str, body: dict, *, development: bool, ctx: dict) -> dict:
    target = body.get("target_step")
    expected = body.get("expected_revision")
    evaluation_id = body.get("evaluation_id")
    exc = body.get("exception")
    if not isinstance(target, int) or not isinstance(evaluation_id, str):
        raise ApiError(400, "BAD_REQUEST", "target_step·evaluation_id가 필요합니다.")

    with db.tx():
        case_svc.assert_revision(db, case_id, expected)
        case = case_svc.get_case(db, case_id)
        if case["lifecycle"] != "active":
            raise ApiError(422, "LIFECYCLE_BLOCKS", "진행 중인 사건만 다음 단계로 이동할 수 있습니다.")
        cur = case["current_step"]
        if target != cur + 1 or target > 10:
            raise ApiError(400, "INVALID_TARGET", "다음 단계로만 이동할 수 있습니다. 결과 정리 후 종결은 별도 명령입니다.")
        supplied = db.q1("SELECT * FROM rule_evaluations WHERE id = ? AND case_id = ?", (evaluation_id, case_id))
        if supplied is None or supplied["purpose"] != "transition" or supplied["step"] != cur:
            raise ApiError(409, "EVALUATION_STALE", "진행 조건을 다시 확인해 주세요.")
        # 현재 스냅샷으로 재평가하여 제출된 평가와 일치하는지 확인한다.
        fresh = engine.evaluate(db, case, cur, "transition", development=development, ctx=ctx)
        if fresh["input_fingerprint"] != supplied["input_fingerprint"] or supplied["case_revision"] != case["revision"]:
            raise ApiError(409, "EVALUATION_STALE", "진행 조건이 바뀌었습니다. 다시 확인해 주세요.",
                           details={"evaluation": fresh})
        # 제출된 평가의 차단 결과 ID(재평가 결과와 내용이 같음을 지문으로 확인함)
        blockers = [r["id"] for r in db.q(
            "SELECT id FROM rule_results WHERE evaluation_id = ? AND status = 'fail' AND severity = 'block_transition'",
            (evaluation_id,))]
        unexc = [r for r in fresh["results"] if r["status"] == "fail" and r["severity"] == "block_transition" and not r["exception_allowed"]]
        if unexc:
            raise ApiError(422, "NOT_EXCEPTIONABLE", "예외 사유로 넘어갈 수 없는 항목이 있습니다.",
                           details={"result_ids": [r["id"] for r in unexc]})
        exception_id = None
        if blockers:
            if not exc:
                raise ApiError(422, "TRANSITION_BLOCKED", "진행 전에 확인할 항목이 있습니다.",
                               details={"blockers": blockers, "evaluation_id": evaluation_id})
            reason = exc.get("reason")
            if not isinstance(reason, str) or not reason.strip():
                raise ApiError(422, "EXCEPTION_REASON_REQUIRED", "사유를 입력해 주세요. 공백만으로는 저장할 수 없습니다.",
                               field_errors=[{"path": "exception.reason"}])
            if len(reason) > 2000:
                raise ApiError(422, "EXCEPTION_REASON_TOO_LONG", "사유는 2,000자 이내로 입력해 주세요.",
                               field_errors=[{"path": "exception.reason"}])
            if sorted(exc.get("result_ids") or []) != sorted(blockers):
                raise ApiError(409, "EXCEPTION_SCOPE_MISMATCH", "현재 차단 항목 전체에 대해 사유를 입력해 주세요.",
                               details={"blockers": blockers})
            exception_id = new_id()
            db.x("INSERT INTO exception_records(id, case_id, step, evaluation_id, result_ids_json, reason, input_fingerprint, created_at) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 (exception_id, case_id, cur, evaluation_id, dumps(sorted(blockers)), reason, supplied["input_fingerprint"], now_utc()))
            state = "advanced_with_exception"
        else:
            if exc:
                raise ApiError(400, "EXCEPTION_NOT_NEEDED", "차단 항목이 없어 예외 사유가 필요하지 않습니다.")
            state = "advanced"
        ts = now_utc()
        db.x("UPDATE case_step_states SET state = ?, advanced_at = ? WHERE case_id = ? AND step = ?", (state, ts, case_id, cur))
        db.x("UPDATE case_step_states SET state = 'active' WHERE case_id = ? AND step = ? AND state = 'not_started'", (case_id, target))
        db.x("UPDATE cases SET current_step = ? WHERE id = ?", (target, case_id))
        rev = case_svc.bump_revision(db, case_id)
        db.x("INSERT INTO workflow_transitions(id, case_id, from_step, to_step, evaluation_id, exception_id, revision, created_at) "
             "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (new_id(), case_id, cur, target, evaluation_id, exception_id, rev, ts))
    return {"from_step": cur, "to_step": target, "step_state": state, "exception_id": exception_id, "case_revision": rev,
            # 확인 필요가 남아 있으면 '모든 요건 충족'으로 표시하지 않는다.
            "remaining_needs_confirmation": fresh["needs_confirmation"]}
