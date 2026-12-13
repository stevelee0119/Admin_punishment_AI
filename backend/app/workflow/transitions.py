"""WorkflowService 전이 트랜잭션 (PRD §7.3).

- expected_revision·evaluation_id가 최신이 아니면 409.
- 차단 항목이 있으면 공백이 아닌 사유와 현재 차단 결과 ID 전체를 요구한다.
- 예외를 써도 규칙 실패·문서 누락은 바뀌지 않는다.
"""
from __future__ import annotations

from ..domain import route
from ..domain.errors import ApiError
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
        # 징계의결불요구(서면경고, 2026-12-13 사용자 요청): 위원회를 열지 않으므로 6단계(위원회 심의)를 건너뛰고
        # 5단계(불요구 사유서·처분사전통지) 다음은 7단계(징계권자 조치). 경고장을 수여하는 8단계가 마지막이고, 철회하면 7단계에서 종결한다.
        skipped: list[int] = []
        if route.warning_path(case):
            if cur >= route.WARNING_LAST_STEP:
                raise ApiError(422, "WARNING_PATH_END", "징계의결불요구(서면경고) 사건은 경고장 수여 뒤 종결(보관)로 마칩니다.")
            if route.withdrawn(case):
                raise ApiError(422, "WARNING_WITHDRAWN", "서면경고를 철회했습니다. 경고장을 만들지 않으므로 종결(보관)로 마쳐 주세요.")
            while target in route.WARNING_SKIPPED:
                skipped.append(target)
                target += 1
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
        # 확인할 항목이 남아도 담당자 판단으로 다음 단계로 갈 수 있다(2026-12-03 사용자 결정). 남은 항목은 예외 기록으로 남기고
        # 상단 단계 번호에 표시한다(cases.get_case open_items). 요건이 충족된 것으로 바뀌지는 않는다.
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
        for sk in skipped:  # 건너뛴 단계는 '해당 없음'(not_applicable)으로 둔다
            db.x("UPDATE case_step_states SET state = 'not_applicable', advanced_at = ? WHERE case_id = ? AND step = ?", (ts, case_id, sk))
        db.x("UPDATE case_step_states SET state = 'active' WHERE case_id = ? AND step = ? AND state = 'not_started'", (case_id, target))
        db.x("UPDATE cases SET current_step = ? WHERE id = ?", (target, case_id))
        rev = case_svc.bump_revision(db, case_id)
        # 혐의사실 확정(2026-12-13 사용자 의견): '확정할까요?'를 따로 묻지 않고, 4단계 이후 다음 단계로 이동할 때 지금까지 작성한
        # 혐의사실이 확정본과 다르면(없거나 그 뒤 고쳤으면) 지금 내용으로 확정해 다음 단계 문서에서 쓴다.
        snap_now = case.get("allegation_snapshot")
        auto_snapshot = None
        if cur >= 4 and case["acts"] and not (snap_now and snap_now["is_current"]):
            res = case_svc.create_allegation_snapshot(db, case_id, rev)
            rev, auto_snapshot = res["case_revision"], res["version"]
        db.x("INSERT INTO workflow_transitions(id, case_id, from_step, to_step, evaluation_id, exception_id, revision, created_at) "
             "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (new_id(), case_id, cur, target, evaluation_id, exception_id, rev, ts))
    return {"from_step": cur, "to_step": target, "skipped_steps": skipped, "allegation_snapshot_version": auto_snapshot, "step_state": state, "exception_id": exception_id, "case_revision": rev,
            # 확인 필요가 남아 있으면 '모든 요건 충족'으로 표시하지 않는다.
            "remaining_needs_confirmation": fresh["needs_confirmation"]}
