"""B2(S02~S04) 시험: AT-13·14·15·16·17·27."""
from __future__ import annotations

from app.domain import fields as F
from tests.conftest import new_case


def _patch(api, c, changes):
    r = api.patch(f"/v1/cases/{c['id']}/facts", {"expected_revision": c["revision"], "changes": changes})
    assert r.status_code == 200, r.text
    return r.json()["data"]


def _add(api, c, kind):
    r = api.post(f"/v1/cases/{c['id']}/entities", {"kind": kind, "expected_revision": c["revision"]})
    assert r.status_code == 201, r.text
    d = r.json()["data"]
    return d["entity_id"], d["case"]


def _advance(api, c, reason=None):
    ev = api.post(f"/v1/cases/{c['id']}/evaluate", {"purpose": "transition"}, mutate=False).json()["data"]
    body = {"target_step": c["current_step"] + 1, "expected_revision": c["revision"], "evaluation_id": ev["evaluation_id"]}
    if reason:
        body["exception"] = {"result_ids": ev["blockers"], "reason": reason}
    r = api.post(f"/v1/cases/{c['id']}/transitions", body)
    return r, api.get(f"/v1/cases/{c['id']}").json()["data"]


def _case_with_act(api):
    c = new_case(api)
    act, c = _add(api, c, "act")
    c = _patch(api, c, [{"path": "/subject/name", "value": "가상대상자"}, {"path": "/subject/rank", "value": "병장"},
                        {"path": "/subject/unit", "value": "제1대대"},
                        {"path": f"/acts/{act}/title", "value": "공용물품 무단 사용"},
                        {"path": f"/acts/{act}/date_mode", "value": "exact"}, {"path": f"/acts/{act}/date_exact", "value": "2026-11-10"},
                        {"path": f"/acts/{act}/location", "value": "부대 내 PX"}, {"path": f"/acts/{act}/content", "value": "노트북 무단 사용"}])
    return act, c


def test_no_prohibited_fields_in_catalog():
    """AT-14·의견 11·12: 신고자 분류·피해자 이름/연락처·비교/불일치 필드 없음."""
    keys = {k for k in F.FIELDS}
    for bad in ("phone", "contact", "victim_name", "reporter", "mismatch", "comparison", "evidence_analysis"):
        assert not any(bad in k for k in keys), bad
    assert "신고자" not in F.FIELDS["related_party/relation"].choices
    assert set(F.FIELDS["related_party/relation"].choices) == {"피해자", "목격자", "기타"}


def test_parties_link_and_suggestions_only_for_entered(api):
    """AT-13: 입력한 관련자·행위 연결로만 질문 추천, 인물 발명 없음."""
    act, c = _case_with_act(api)
    p1, c = _add(api, c, "related_party")
    c = _patch(api, c, [{"path": f"/parties/{p1}/relation", "value": "목격자"}, {"path": f"/parties/{p1}/alias", "value": "목격자 B"},
                        {"path": f"/parties/{p1}/linked_act_ids", "value": [act]}])
    bad = api.patch(f"/v1/cases/{c['id']}/facts", {"expected_revision": c["revision"],
                                                     "changes": [{"path": f"/parties/{p1}/linked_act_ids", "value": ["00000000-0000-4000-8000-000000000999"]}]})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "UNKNOWN_ACT"
    s = api.post(f"/v1/cases/{c['id']}/investigation-suggestions", {}, mutate=False).json()["data"]
    assert len(s) == 1 and s[0]["alias"] == "목격자 B" and s[0]["linked_acts"][0]["id"] == act
    assert [q["text"] for q in s[0]["questions"]][0] == "직접 본 행동은 무엇인가요?"
    # 추천은 확정 데이터를 바꾸지 않는다
    assert api.get(f"/v1/cases/{c['id']}").json()["data"]["revision"] == c["revision"]
    # 채택·수정 저장
    qs = [{"text": "직접 본 행동은 무엇인가요?", "adopted": True, "source": "basic"},
          {"text": "시간과 장소를 기억하는 만큼 알려 주세요.", "adopted": False, "source": "basic"},
          {"text": "당시 들은 말을 그대로 기억하나요?", "adopted": True, "source": "user"}]
    c = _patch(api, c, [{"path": f"/parties/{p1}/questions", "value": qs}])
    s = api.post(f"/v1/cases/{c['id']}/investigation-suggestions", {}, mutate=False).json()["data"]
    assert s[0]["saved"] and [q["adopted"] for q in s[0]["questions"][:3]] == [True, False, True]
    # 행위 제외 시 연결도 정리
    c = api.post(f"/v1/cases/{c['id']}/entities/{act}/archive", {"expected_revision": c["revision"]}).json()["data"]
    assert c["parties"][0]["fields"]["linked_act_ids"]["value"] == []


def test_victim_preferences_and_awards(api):
    """§4.4: 피해자 의사 yes/no/unknown, 상벌유무, D31 누락 표시."""
    _, c = _case_with_act(api)
    v, c = _add(api, c, "related_party")
    c = _patch(api, c, [{"path": f"/parties/{v}/relation", "value": "피해자"}, {"path": f"/parties/{v}/alias", "value": "피해자 A"},
                        {"path": f"/parties/{v}/schedule_notice", "value": "yes"}])
    bad = api.patch(f"/v1/cases/{c['id']}/facts", {"expected_revision": c["revision"], "changes": [{"path": f"/parties/{v}/result_notice", "value": "maybe"}]})
    assert bad.status_code == 422
    # 상벌발췌확인서(D31)는 공개 별지에 없어 제외(2026-11-30). 상벌유무는 확인서(별지 제2호)에 쓰인다.
    c = _patch(api, c, [{"path": "/case/award_status", "value": "none"}])
    assert c["case_fields"]["award_status"]["value"] == "none"


def test_s04_request_requires_decision_and_current_snapshot(api):
    """AT-15·AT-16: 결정 선택과 혐의사실 확정 없이는 그냥 넘어가지 않음(2026-12-03부터 예외 진행은 가능, 별도 시험). 일정·휴가 공란은 차단하지 않음."""
    act, c = _case_with_act(api)
    for _ in range(3):
        r, c = _advance(api, c)
        assert r.status_code == 200, r.text
    assert c["current_step"] == 4
    r, c = _advance(api, c)
    assert r.status_code == 422 and r.json()["error"]["code"] == "TRANSITION_BLOCKED"  # 사유 없이 바로 넘어가지는 않음
    c = _patch(api, c, [{"path": "/case/referral_decision", "value": "request"}])
    r, c = _advance(api, c)
    assert r.status_code == 422  # 스냅샷 없음
    snap = api.post(f"/v1/cases/{c['id']}/allegation-snapshots", {"expected_revision": c["revision"]}).json()["data"]
    assert snap["version"] == 1
    c = api.get(f"/v1/cases/{c['id']}").json()["data"]
    assert c["allegation_snapshot"]["is_current"]
    # 확정 뒤 행위를 고치면 다시 확정 필요
    c = _patch(api, c, [{"path": f"/acts/{act}/location", "value": "생활관"}])
    assert c["allegation_snapshot"]["is_current"] is False
    r, c = _advance(api, c)
    assert r.status_code == 422
    api.post(f"/v1/cases/{c['id']}/allegation-snapshots", {"expected_revision": c["revision"]})
    c = api.get(f"/v1/cases/{c['id']}").json()["data"]
    assert c["allegation_snapshot"]["version"] == 2
    r, c = _advance(api, c)
    assert r.status_code == 200 and c["current_step"] == 5


def test_not_required_closes_and_keeps_case(api):
    """AT-17·§12.6: 불요구 → (경고 예정 시) 경고장(별지 제4호) → 5단계 건너뛰고 종결(보관), 재개 가능."""
    _, c = _case_with_act(api)
    for _ in range(3):
        _, c = _advance(api, c)
    docs = {d["type_id"]: d for d in api.get(f"/v1/cases/{c['id']}/steps/4").json()["data"]["documents"]}
    assert "D32" not in docs and docs["D33"]["available"] is False
    assert api.post(f"/v1/cases/{c['id']}/documents", {"type_id": "D33", "expected_revision": c["revision"]}).status_code == 422
    close_early = api.post(f"/v1/cases/{c['id']}/lifecycle", {"action": "close", "reason": "사유", "expected_revision": c["revision"]})
    assert close_early.status_code == 422
    c = _patch(api, c, [{"path": "/case/referral_decision", "value": "not_required"},
                        {"path": "/case/not_required_reason", "value": "가상 사유: 확인된 사정을 사용자가 적음"}])
    c = _patch(api, c, [{"path": "/case/warning_planned", "value": "yes"}, {"path": "/case/subject_duty", "value": "가상 임무"}])
    v = api.post(f"/v1/cases/{c['id']}/documents", {"type_id": "D33", "expected_revision": c["revision"]})
    assert v.status_code == 201, v.text
    assert api.post(f"/v1/cases/{c['id']}/lifecycle", {"action": "close", "reason": " ", "expected_revision": c["revision"]}).status_code == 422
    r = api.post(f"/v1/cases/{c['id']}/lifecycle", {"action": "close", "reason": "징계의결 불요구로 종결", "expected_revision": c["revision"]})
    assert r.status_code == 200
    c = r.json()["data"]
    assert c["lifecycle"] == "closed" and c["closed_at"]
    assert api.get("/v1/cases", lifecycle="closed").json()["data"][0]["id"] == c["id"]  # 보관·열람 가능
    blocked = api.patch(f"/v1/cases/{c['id']}/facts", {"expected_revision": c["revision"], "changes": [{"path": "/case/final_notes", "value": "x"}]})
    assert blocked.status_code == 422 and blocked.json()["error"]["code"] == "CASE_CLOSED"
    c = api.post(f"/v1/cases/{c['id']}/lifecycle", {"action": "reopen", "expected_revision": c["revision"]}).json()["data"]
    assert c["lifecycle"] == "active"


def test_correction_marks_step_review_without_rollback(api):
    """AT-27: 지난 단계 정보 정정 시 해당 단계 재검토 표시, 현재 단계는 그대로, 기존 문서 보존."""
    act, c = _case_with_act(api)
    v1 = api.post(f"/v1/cases/{c['id']}/documents", {"type_id": "D09", "expected_revision": c["revision"]}).json()["data"]
    _, c = _advance(api, c)
    _, c = _advance(api, c)
    c = _patch(api, c, [{"path": f"/acts/{act}/date_exact", "value": "2026-11-12"}])
    st = {s["step"]: s for s in c["steps"]}
    assert c["current_step"] == 3 and st[1]["needs_review"] and not st[2]["needs_review"]
    d01 = next(d for d in api.get(f"/v1/cases/{c['id']}/steps/4").json()["data"]["documents"] if d["type_id"] == "D09")
    assert d01["latest_version"]["id"] == v1["id"] and d01["latest_version"]["review_required"]
    api.post(f"/v1/cases/{c['id']}/steps/1/acknowledge", {"expected_revision": c["revision"]})
    c = api.get(f"/v1/cases/{c['id']}").json()["data"]
    assert not c["steps"][0]["needs_review"]


def test_d09_and_public_form_export(api, tmp_path):
    _, c = _case_with_act(api)
    docs = {d["type_id"]: d for d in api.get(f"/v1/cases/{c['id']}/steps/4").json()["data"]["documents"]}
    labels = [m["label"] for m in docs["D09"]["missing_now"]]
    assert "혐의사실 확정(4단계)" in labels and "건의(징계의결요구·불요구)" in labels and "징계 건명" in labels  # 건명은 행위 내용(title)으로 대신하지 않음
    assert docs["D09"]["public_form"] == "ADM_3084:별지1"
    r = api.post(f"/v1/cases/{c['id']}/public-forms/ADM_3084:별지1/export", {}, mutate=False)
    assert r.status_code == 200, r.text
    p = tmp_path / "dev-exports" / r.json()["data"]["file_name"]
    assert p.exists() and p.read_bytes()[:2] == b"PK"
    assert api.post(f"/v1/cases/{c['id']}/public-forms/ADM_3084:별지19/export", {}, mutate=False).status_code == 404


def test_step_skip_open_items(api):
    """2026-12-03 사용자 결정: 확인할 항목이 남아도 담당자 판단(예외 진행)으로 다음 단계로 가고, 상단에 남은 항목을 표시한다."""
    act, c = _case_with_act(api)
    for _ in range(3):
        r, c = _advance(api, c)
        assert r.status_code == 200, r.text
    r, c = _advance(api, c, reason="확인할 항목을 남긴 채 담당자 판단으로 진행")
    assert r.status_code == 200, r.text
    assert c["current_step"] == 5
    s4 = next(s for s in c["steps"] if s["step"] == 4)
    assert s4["state"] == "advanced_with_exception" and s4["open_items"] == ["징계의결요구 검토"]
    assert next(s for s in c["steps"] if s["step"] == 5)["open_items"] == []  # 현재 단계는 표시하지 않음
    c = _patch(api, c, [{"path": "/case/referral_decision", "value": "request"}])
    s4 = next(s for s in c["steps"] if s["step"] == 4)
    assert s4["open_items"] == ["혐의사실 확정"]  # 보완한 항목은 사라지고, 새로 필요한 항목(의결요구 → 혐의사실 확정)이 보임
