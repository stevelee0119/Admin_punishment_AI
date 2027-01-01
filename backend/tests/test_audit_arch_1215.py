"""외부 아키텍처 감사(2026-12-15)에서 확인된 결함 수정.

- 서식 채움은 한 번에 하나씩(모듈 부모 표 공유): 동시에 그려도 하나씩 그린 결과와 같다.
- '보완하기'가 갈 칸 이름(remediation label).
- 아무것도 바꾸지 않은 한글 저장 확인(3초마다)은 요청 기록(idempotency_keys)을 쌓지 않는다.
- 하루 지난 요청 기록은 잠금 해제 때 지운다.
가상 값만.
"""
from __future__ import annotations

import threading

from tests.flow24 import flow  # noqa: F401 — 모듈마다 서버 하나

from app.rules import engine as R
from app.services import state as S


def _db(flow):
    return flow.api.c.app.state.da.require(flow.api.session).db


def test_remediation_carries_the_field_label():
    assert R._focus("/case/notice_doc_status")[0]["label"] == "고지서 교부 상태"  # noqa: SLF001
    assert R._focus("/acts/abc/location")[0]["label"] == "장소"  # noqa: SLF001
    assert "label" not in R._focus("allegation_snapshot")[0]  # noqa: SLF001 — 칸이 아닌 대상은 이름 없이(화면은 규칙 제목)


def test_concurrent_layouts_match_serial_layouts(flow):  # noqa: F811
    cid, _q = flow.at("base", 4, "decision")
    want = {t: flow.api.get(f"/v1/cases/{cid}/documents/{t}/layout") for t in ("D09A", "D09")}
    got: list[tuple[str, dict]] = []
    errors: list[BaseException] = []

    def work(t: str) -> None:
        try:
            got.append((t, flow.api.get(f"/v1/cases/{cid}/documents/{t}/layout")))
        except BaseException as e:  # noqa: BLE001
            errors.append(e)
    threads = [threading.Thread(target=work, args=(t,)) for t in ("D09A", "D09") * 4]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert not errors
    assert len(got) == 8
    for t, lay in got:
        assert lay["layout"] == want[t]["layout"]


def test_noop_hangul_sync_does_not_store_request_rows(flow):  # noqa: F811
    cid, _q = flow.at("base", 4, "decision")
    db = _db(flow)
    before = db.q1("SELECT COUNT(*) AS n FROM idempotency_keys")["n"]
    for _ in range(3):
        r = flow.api.post(f"/v1/cases/{cid}/hangul-sync", {"step": 4})
        assert r["applied"] == []
    assert db.q1("SELECT COUNT(*) AS n FROM idempotency_keys")["n"] == before


def test_old_request_rows_are_pruned(flow):  # noqa: F811
    db = _db(flow)
    db.x("INSERT INTO idempotency_keys(key, operation, payload_hash, status_code, response_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
         ("00000000-0000-4000-8000-0000000a0001", "t", "h", 200, "{}", "2026-01-01T00:00:00.000+00:00"))
    db.x("INSERT INTO idempotency_keys(key, operation, payload_hash, status_code, response_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
         ("00000000-0000-4000-8000-0000000a0002", "t", "h", 200, "{}", "2999-01-01T00:00:00.000+00:00"))
    S._prune_idempotency(db)  # noqa: SLF001
    keys = {r["key"] for r in db.q("SELECT key FROM idempotency_keys WHERE operation = 't'")}
    assert keys == {"00000000-0000-4000-8000-0000000a0002"}


def test_warmup_prefills_the_interpreter_and_structure_prompts_first():
    """대부분의 턴이 쓰는 말 해석기·구조 해석 지시문을 먼저 미리 처리한다(실측: 첫 호출 16.5초 → 5.2초)."""
    from app.api import models as A
    from app.dialogue import interpret as I, kinds as K, polish as PO, structure as ST, where as W
    seen = []

    class Fake:
        def start_warmup(self, prompts):
            seen.extend(p for p, _s in prompts)
    A._start_warmup(Fake())  # noqa: SLF001
    assert seen[:2] == [I.SYSTEM, ST.SYSTEM] and len(seen) == 7
    assert seen[4:] == [W.SYSTEM, K.SYSTEM, PO.SYSTEM]  # 비위 유형 판정·문장 정리는 맨 뒤(2026-12-21 실측: 첫 호출 6.1 → 1.1초, 10.5 → 1.1초)


def test_old_general_evaluations_are_pruned_but_referenced_ones_kept(flow):  # noqa: F811
    cid, _q = flow.at("base", 4, "decision")
    db = _db(flow)
    flow.api.post(f"/v1/cases/{cid}/evaluate", {"purpose": "general", "step": 4})
    db.x("UPDATE rule_evaluations SET evaluated_at = '2026-01-01T00:00:00.000+00:00' WHERE case_id = ?", (cid,))
    kept = {r["last_evaluation_id"] for r in db.q("SELECT last_evaluation_id FROM case_step_states WHERE case_id = ?", (cid,))} - {None}
    S._prune_idempotency(db)  # noqa: SLF001
    left = {r["id"] for r in db.q("SELECT id FROM rule_evaluations WHERE case_id = ?", (cid,))}
    gone_general = db.q1("SELECT COUNT(*) AS n FROM rule_evaluations WHERE case_id = ? AND purpose = 'general' AND id NOT IN "
                         "(SELECT last_evaluation_id FROM case_step_states WHERE last_evaluation_id IS NOT NULL)", (cid,))["n"]
    assert kept <= left and gone_general == 0
    assert db.q1("SELECT COUNT(*) AS n FROM rule_results WHERE evaluation_id NOT IN (SELECT id FROM rule_evaluations)")["n"] == 0


def test_internal_number_counts_past_999(flow):  # noqa: F811
    """내부 번호(yymm-NNN)는 수로 견준다: 글자로 견주면 1000번째 사건부터 같은 번호를 다시 만들어 새 사건을 만들 수 없었다(2026-12-15)."""
    from app.services import cases as CS
    db = _db(flow)
    prefix = CS._next_internal_number(db).split("-")[0]  # noqa: SLF001
    first = CS.create_case(db)
    db.x("UPDATE cases SET internal_number=? WHERE id=?", (f"{prefix}-999", first["id"]))
    second = CS.create_case(db)
    assert second["internal_number"] == f"{prefix}-1000"
    third = CS.create_case(db)
    assert third["internal_number"] == f"{prefix}-1001"


def test_wrong_value_kinds_get_400_not_500(flow):  # noqa: F811
    """본문 값 종류가 틀리면(목록 자리에 숫자 등) 서버 오류(500)가 아니라 400과 틀린 칸(2026-12-15, 165건 중 22건이 500이던 것)."""
    api = flow.api
    cid = api.post("/v1/cases")["id"]
    rev = api.get(f"/v1/cases/{cid}")["revision"]
    bad = [("PATCH", f"/v1/cases/{cid}/facts", {"expected_revision": rev, "changes": 123}, "/changes"),
           ("PATCH", "/v1/settings", {"values": [1]}, "/values"),
           ("POST", "/v1/case-deletions/preview", {"case_ids": 123}, "/case_ids"),
           ("POST", f"/v1/cases/{cid}/documents", {"expected_revision": rev, "type_id": [1]}, "/type_id"),
           ("POST", f"/v1/cases/{cid}/evaluate", {"step": None}, "/step"),
           ("POST", f"/v1/cases/{cid}/messages", {"step": "xxx", "text": "운전병입니다"}, "/step")]
    for meth, path, body, field in bad:
        r = api.c.request(meth, path, headers=api.h(True), json=body)
        assert r.status_code == 400, (path, r.status_code)
        err = r.json()["error"]
        assert err["code"] == "BAD_REQUEST" and err["field_errors"][0]["path"] == field
    # 예전에 받던 값은 그대로: 글자로 된 단계 번호, step 없음
    r = api.c.request("POST", f"/v1/cases/{cid}/evaluate", headers=api.h(True), json={"step": "1"})
    assert r.status_code == 200
    r = api.c.request("POST", f"/v1/cases/{cid}/evaluate", headers=api.h(True), json={})
    assert r.status_code == 200
