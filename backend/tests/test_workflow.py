"""사건·후보·전이·문서 시험: AT-03, 05, 06, 08~12, 26, 27, 30."""
from __future__ import annotations

import uuid
import zipfile
import io

from app.documents import devtemplate, hwpx
from tests.conftest import PASSWORD, make_api, new_case


def _msg(api, cid, text, mode="auto"):
    r = api.post(f"/v1/cases/{cid}/messages", {"text": text, "mode": mode, "step": 1})
    assert r.status_code == 201, r.text
    return r.json()["data"]


def test_new_case_without_name_and_resume(tmp_path):
    """AT-03: 이름 없이 임시 사건 생성, 재시작 후 복원, 공식번호 없이 진행 가능."""
    a = make_api(tmp_path)
    a.session = a.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False).json()["data"]["session"]
    c = new_case(a)
    assert c["title"].startswith("새 사건 · ") and c["current_step"] == 1 and c["official_number"] is None
    a.patch(f"/v1/cases/{c['id']}/draft-inputs/subject", {"step": 1, "content": {"name": "입력중"}})
    b = make_api(tmp_path)  # 새 프로세스
    b.session = b.post("/v1/auth/unlock", {"password": PASSWORD}, mutate=False).json()["data"]["session"]
    assert b.get(f"/v1/cases/{c['id']}").json()["data"]["id"] == c["id"]
    assert b.get(f"/v1/cases/{c['id']}/draft-inputs", step=1).json()["data"]["subject"]["content"] == {"name": "입력중"}
    ev = b.post(f"/v1/cases/{c['id']}/evaluate", {"purpose": "transition"}, mutate=False).json()["data"]
    assert ev["can_proceed"] is True  # 번호 없이 진행 가능


def test_idempotency_same_and_different_body(api):
    """AT-12."""
    key = str(uuid.uuid4())
    r1 = api.post("/v1/cases", {}, idem=key)
    r2 = api.post("/v1/cases", {}, idem=key)
    assert r1.json()["data"]["id"] == r2.json()["data"]["id"]
    assert len(api.get("/v1/cases").json()["data"]) == 1
    assert api.post("/v1/cases", {"x": 1}, idem=key).status_code == 409
    assert api.post("/v1/cases", {}, idem="not-a-uuid").status_code == 400


def test_revision_conflict(api):
    """AT-11: 오래된 revision은 409."""
    c = new_case(api)
    ok = api.patch(f"/v1/cases/{c['id']}/facts", {"expected_revision": c["revision"], "changes": [{"path": "/subject/name", "value": "가상"}]})
    assert ok.status_code == 200
    stale = api.patch(f"/v1/cases/{c['id']}/facts", {"expected_revision": c["revision"], "changes": [{"path": "/subject/unit", "value": "제1대대"}]})
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "REVISION_CONFLICT"


def test_field_catalog_rejects_unknown_paths(api):
    c = new_case(api)
    for path in ("/subject/phone", "/victim/name", "/acts/0/date_exact", "/../x"):
        r = api.patch(f"/v1/cases/{c['id']}/facts", {"expected_revision": c["revision"], "changes": [{"path": path, "value": "x"}]})
        assert r.status_code == 400, path
    r = api.patch(f"/v1/cases/{c['id']}/facts", {"expected_revision": c["revision"], "changes": [{"path": "/subject/name", "value": None, "knowledge_state": "unknown"}]})
    assert r.status_code == 200


def test_candidate_not_applied_until_confirm(api):
    """AT-06 및 §3.5: 후보는 확인 전 사건 데이터에 반영되지 않는다."""
    c = new_case(api)
    msgs = _msg(api, c["id"], "병장 홍길동입니다. 2025년 3월 10일 부대 내 PX에서 공용물품인 노트북을 무단 사용했습니다.")
    card = next(m for m in msgs if m["type"] == "candidate_review")
    assert card["payload"]["model_kind"] == "mock"  # 개발용 Mock임을 표시
    paths = {f["path"]: f for f in card["payload"]["fields"]}
    assert paths["/acts/+/date_exact"]["proposed_value"] == "2025-03-10"
    assert paths["/acts/+/location"]["proposed_value"] == "부대 내 PX"
    case = api.get(f"/v1/cases/{c['id']}").json()["data"]
    assert case["acts"] == [] and case["subject"] == {} and case["revision"] == c["revision"]
    ids = [f["id"] for f in card["payload"]["fields"] if f["path"] != "/subject/rank"]
    r = api.post(f"/v1/cases/{c['id']}/candidates/{card['payload']['candidate_set_id']}/confirm",
                 {"expected_revision": case["revision"], "accepted_field_ids": ids})
    assert r.status_code == 200, r.text
    case = r.json()["data"]["case"]
    assert case["subject"]["name"]["value"] == "홍길동" and "rank" not in case["subject"]
    assert case["acts"][0]["fields"]["date_exact"]["value"] == "2025-03-10"
    again = api.post(f"/v1/cases/{c['id']}/candidates/{card['payload']['candidate_set_id']}/confirm",
                     {"expected_revision": case["revision"], "accepted_field_ids": ids})
    assert again.status_code == 409


def test_mixed_correction_and_question(api):
    """AT-06·PRD §3.5 예시: 정정 후보와 질문을 분리하고 확인 전 기존값 유지."""
    c = new_case(api)
    api.post(f"/v1/cases/{c['id']}/entities", {"kind": "act", "expected_revision": c["revision"]})
    case = api.get(f"/v1/cases/{c['id']}").json()["data"]
    act = case["acts"][0]["id"]
    case = api.patch(f"/v1/cases/{c['id']}/facts", {"expected_revision": case["revision"], "changes": [
        {"path": f"/acts/{act}/date_mode", "value": "exact"}, {"path": f"/acts/{act}/date_exact", "value": "2026-11-10"}]}).json()["data"]
    msgs = _msg(api, c["id"], "행위일은 10일이 아니라 12일이고, 시효는 어떻게 되나요?")
    kinds = [m["type"] for m in msgs]
    assert "candidate_review" in kinds and "answer" in kinds
    card = next(m for m in msgs if m["type"] == "candidate_review")
    f = card["payload"]["fields"][0]
    assert f["old_value"] == "2026-11-10" and f["proposed_value"] == "2026-11-12"
    ans = next(m for m in msgs if m["type"] == "answer")
    assert ans["payload"]["status"] == "withheld"  # 근거 발명 없음(AT-30)
    assert any(r["id"] == "LAW_MPA:제60조의3" for r in ans["payload"]["related_articles"])
    still = api.get(f"/v1/cases/{c['id']}").json()["data"]
    assert still["acts"][0]["fields"]["date_exact"]["value"] == "2026-11-10"


def test_hypothetical_does_not_create_facts(api):
    """AT-05: 가정한 날짜·사실은 후보로 만들지 않는다."""
    c = new_case(api)
    msgs = _msg(api, c["id"], "만약 2025년 1월 1일에 다른 병사가 그랬다면 시효는 어떻게 되나요?")
    assert all(m["type"] != "candidate_review" for m in msgs)


def test_stale_candidate_rejected(api):
    c = new_case(api)
    msgs = _msg(api, c["id"], "병장 홍길동입니다.")
    card = next(m for m in msgs if m["type"] == "candidate_review")
    case = api.patch(f"/v1/cases/{c['id']}/facts", {"expected_revision": c["revision"], "changes": [{"path": "/subject/name", "value": "다른이름"}]}).json()["data"]
    name_id = next(f["id"] for f in card["payload"]["fields"] if f["path"] == "/subject/name")
    r = api.post(f"/v1/cases/{c['id']}/candidates/{card['payload']['candidate_set_id']}/confirm",
                 {"expected_revision": case["revision"], "accepted_field_ids": [name_id]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "CANDIDATE_STALE"


def test_unreviewed_legal_rules_never_pass_or_fail(api):
    """AT-31: 미검토 규칙은 확인 필요."""
    c = new_case(api)
    ev = api.post(f"/v1/cases/{c['id']}/evaluate", {"purpose": "general"}, mutate=False).json()["data"]
    legal = [r for r in ev["results"] if r["category"] == "legal"]
    assert legal and all(r["status"] == "needs_confirmation" for r in legal)
    lim = next(r for r in legal if r["rule_id"] == "R01_LIMITATION")
    assert lim["sources"][0]["article_locator"] == "제60조의3" and lim["sources"][0]["review_state"] == "under_review"


def test_transition_exception_flow(api):
    """AT-09·AT-10·AT-11: 공백 사유 거절, 유효 사유로 진행하되 기록 유지, 오래된 평가 409."""
    c = new_case(api)
    api.patch("/v1/settings", {"values": {"dev.demo_block_step": 1}})
    ev = api.post(f"/v1/cases/{c['id']}/evaluate", {"purpose": "transition"}, mutate=False).json()["data"]
    assert ev["can_proceed"] is False and len(ev["blockers"]) == 1
    base = {"target_step": 2, "expected_revision": c["revision"], "evaluation_id": ev["evaluation_id"]}
    r = api.post(f"/v1/cases/{c['id']}/transitions", base)
    assert r.status_code == 422 and r.json()["error"]["code"] == "TRANSITION_BLOCKED"
    r = api.post(f"/v1/cases/{c['id']}/transitions", {**base, "exception": {"result_ids": ev["blockers"], "reason": "   "}})
    assert r.status_code == 422 and r.json()["error"]["code"] == "EXCEPTION_REASON_REQUIRED"
    r = api.post(f"/v1/cases/{c['id']}/transitions", {**base, "exception": {"result_ids": [], "reason": "사유"}})
    assert r.status_code == 409
    r = api.post(f"/v1/cases/{c['id']}/transitions", {**base, "exception": {"result_ids": ev["blockers"], "reason": "현재 확인된 사정으로 진행합니다."}})
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["to_step"] == 2 and d["step_state"] == "advanced_with_exception" and d["exception_id"]
    case = api.get(f"/v1/cases/{c['id']}").json()["data"]
    assert case["current_step"] == 2 and case["steps"][0]["state"] == "advanced_with_exception"
    # 오래된 평가로 다시 전이 시도
    r = api.post(f"/v1/cases/{c['id']}/transitions", {**base, "target_step": 3, "expected_revision": case["revision"]})
    assert r.status_code == 409


def test_document_draft_with_missing_and_completion_blocked(api):
    """AT-08·AT-26·AT-27: 누락 초안 저장 가능, 작성 완료 거절, 재생성은 새 버전·새 파일, 정정 시 재검토."""
    c = new_case(api)
    r = api.post(f"/v1/cases/{c['id']}/documents", {"type_id": "D09", "expected_revision": c["revision"]})
    assert r.status_code == 201, r.text
    v1 = r.json()["data"]
    assert v1["version_no"] == 1 and v1["status"] == "draft" and any(m["label"] == "성명" for m in v1["missing"])
    pv = api.get(f"/v1/document-versions/{v1['id']}/preview").json()["data"]
    # 빠진 값은 미리보기 자료에도 '[미입력]' 표시 없이 비워 두고 빠진 항목 목록으로만 알린다(사용자 결정 2026-12-02)
    assert not any("[미입력" in str(i["value"]) for i in pv["items"]) and pv["origin"] == "official_public"
    assert any(m["label"] == "성명" for m in pv["missing"])
    comp = api.post(f"/v1/document-versions/{v1['id']}/complete", {"expected_revision": c["revision"], "acknowledged": True})
    assert comp.status_code == 422 and comp.json()["error"]["code"] == "COMPLETION_BLOCKED"
    # 무엇이 빠졌는지와 할 일을 함께 알린다(2026-12-03 사용자 요청)
    msg = comp.json()["error"]["message"]
    assert "성명" in msg and "‘수정 내용 반영’" in msg and "‘새 버전’" not in msg and "검토되지 않은 서식" not in msg
    e1 = api.post(f"/v1/document-versions/{v1['id']}/export", {}).json()["data"]
    e1b = api.post(f"/v1/document-versions/{v1['id']}/export", {}).json()["data"]
    assert e1["file_name"] != e1b["file_name"]  # 덮어쓰지 않음
    case = api.patch(f"/v1/cases/{c['id']}/facts", {"expected_revision": c["revision"], "changes": [{"path": "/subject/name", "value": "가상"}]}).json()["data"]
    docs = api.get(f"/v1/cases/{c['id']}/steps/4").json()["data"]["documents"]
    d01 = next(d for d in docs if d["type_id"] == "D09")
    assert d01["latest_version"]["review_required"] is True
    v2 = api.post(f"/v1/cases/{c['id']}/documents", {"type_id": "D09", "expected_revision": case["revision"]}).json()["data"]
    assert v2["version_no"] == 2


def test_hwpx_package_is_valid_and_escapes(tmp_path):
    tpl = devtemplate.build_template("시험", [("값", "v"), ("목록", "items")])
    out = hwpx.render(tpl, {"v": "A & B < C > \"D\"", "items": ["첫째", "둘째"]})
    z = zipfile.ZipFile(io.BytesIO(out))
    assert z.infolist()[0].filename == "mimetype" and z.infolist()[0].compress_type == zipfile.ZIP_STORED
    sec = z.read("Contents/section0.xml").decode("utf-8")
    assert "A &amp; B &lt; C &gt;" in sec and sec.count("첫째") == 1 and "둘째" in sec
    assert devtemplate.DEV_BANNER in sec


def test_hwpx_rejects_unsafe_zip():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("mimetype", "application/hwp+zip")
        z.writestr("../evil.xml", "x")
    try:
        hwpx.read_package(buf.getvalue())
    except hwpx.HwpxError:
        return
    raise AssertionError("unsafe entry accepted")


def test_hwpx_rejects_xml_entities():
    tpl = devtemplate.build_template("시험", [("값", "v")])
    entries = hwpx.read_package(tpl)
    entries["Contents/section0.xml"] = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><x>&e;</x>'
    bad = hwpx.write_package(entries)
    try:
        hwpx.render(bad, {})
    except Exception as exc:  # defusedxml 예외
        assert "Entities" in type(exc).__name__ or "DTD" in type(exc).__name__ or "forbidden" in str(exc).lower()
        return
    raise AssertionError("entity accepted")


def test_backup_create_and_inspect(api, tmp_path):
    c = new_case(api)
    api.post(f"/v1/cases/{c['id']}/documents", {"type_id": "D01", "expected_revision": c["revision"]})
    b = api.post("/v1/backups", {}).json()["data"]
    ok = api.post("/v1/restores/inspect", {"file_name": b["file_name"], "password": PASSWORD}, mutate=False)
    assert ok.status_code == 200 and ok.json()["data"]["case_count"] == 1 and ok.json()["data"]["integrity_ok"]
    assert api.post("/v1/restores/inspect", {"file_name": b["file_name"], "password": "틀린 비밀번호 입니다"}, mutate=False).status_code == 401
    p = tmp_path / "backups" / b["file_name"]
    data = bytearray(p.read_bytes())
    data[-5] ^= 0xFF
    p.write_bytes(bytes(data))
    bad = api.post("/v1/restores/inspect", {"file_name": b["file_name"], "password": PASSWORD}, mutate=False)
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "BACKUP_TAMPERED"
