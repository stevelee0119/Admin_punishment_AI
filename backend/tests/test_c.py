"""C(S05~S10) 시험: 정상·미충족·예외·중지·재개·이송·표결·문서·정정 경로 (개발계획 §6 C, PRD §16.1)."""
from __future__ import annotations

import zipfile
import io

from app.documents import hwpx
from tests.conftest import new_case
from tests.test_b2 import _add, _case_with_act, _patch


def _advance(api, c, reason=None):
    """차단 항목이 있을 때만 예외 사유를 붙인다."""
    ev = api.post(f"/v1/cases/{c['id']}/evaluate", {"purpose": "transition"}, mutate=False).json()["data"]
    body = {"target_step": c["current_step"] + 1, "expected_revision": c["revision"], "evaluation_id": ev["evaluation_id"]}
    if reason and ev["blockers"]:
        body["exception"] = {"result_ids": ev["blockers"], "reason": reason}
    r = api.post(f"/v1/cases/{c['id']}/transitions", body)
    return r, api.get(f"/v1/cases/{c['id']}").json()["data"]


def _to_step5(api):
    act, c = _case_with_act(api)
    v, c = _add(api, c, "related_party")
    c = _patch(api, c, [{"path": f"/parties/{v}/relation", "value": "피해자"}, {"path": f"/parties/{v}/alias", "value": "피해자 A"},
                        {"path": f"/parties/{v}/schedule_notice", "value": "yes"}, {"path": f"/parties/{v}/result_notice", "value": "yes"}])
    for _ in range(3):
        r, c = _advance(api, c, "가상 시험: 이전 단계 예외")
        assert r.status_code == 200, r.text
    c = _patch(api, c, [{"path": "/case/referral_decision", "value": "request"}])
    cid = c["id"]
    r = api.post(f"/v1/cases/{cid}/allegation-snapshots", {"expected_revision": c["revision"]})
    assert r.status_code == 201, r.text
    c = api.get(f"/v1/cases/{cid}").json()["data"]
    r, c = _advance(api, c, "가상 시험")
    assert r.status_code == 200, r.text
    assert c["current_step"] == 5
    return act, v, c


def _docs(api, c, step):
    return {d["type_id"]: d for d in api.get(f"/v1/cases/{c['id']}/steps/{step}").json()["data"]["documents"]}


def _gen(api, c, type_id):
    r = api.post(f"/v1/cases/{c['id']}/documents", {"type_id": type_id, "expected_revision": c["revision"]})
    assert r.status_code == 201, r.text
    return r.json()["data"]


def _text_of(api, c, version_id) -> str:
    cap = api.post("/v1/internal/capabilities", {"purpose": "document_export"}, mutate=False)
    if cap.status_code != 200:
        return ""
    return ""


def test_step5_blocks_until_delivery_and_allows_exception(api):
    _, _, c = _to_step5(api)
    ev = api.post(f"/v1/cases/{c['id']}/evaluate", {"purpose": "transition"}, mutate=False).json()["data"]
    st = {r["rule_id"]: r["status"] for r in ev["results"]}
    assert st["P05_HEARING"] == "fail" and st["P05_DELIVERY"] == "fail"
    assert st["R05_NOTICE_PERIOD"] == "needs_confirmation"  # 법무 검토 전: 계산·판정하지 않음
    # 사유 없는 예외 진행 거절
    body = {"target_step": 6, "expected_revision": c["revision"], "evaluation_id": ev["evaluation_id"],
            "exception": {"result_ids": ev["blockers"], "reason": "   "}}
    r = api.post(f"/v1/cases/{c['id']}/transitions", body)
    assert r.status_code == 422 and r.json()["error"]["code"] == "EXCEPTION_REASON_REQUIRED"
    # 입력 후 충족
    c = _patch(api, c, [{"path": "/case/referral_date", "value": "2026-12-01"}, {"path": "/case/hearing_datetime", "value": "2026-12-10 14:00"},
                        {"path": "/case/hearing_place", "value": "대대 본부 회의실"},
                        {"path": "/case/notice_doc_status", "value": "delivered"}, {"path": "/case/notice_received_at", "value": "2026-12-03 10:00"},
                        {"path": "/case/attend_doc_status", "value": "delivered"}, {"path": "/case/attend_received_at", "value": "2026-12-03 10:00"}])
    ev = api.post(f"/v1/cases/{c['id']}/evaluate", {"purpose": "transition"}, mutate=False).json()["data"]
    assert ev["can_proceed"], [r for r in ev["results"] if r["status"] == "fail"]
    # 받은 일시가 개최 이후면 경고 문구(판정은 여전히 확인 필요)
    bad = api.patch(f"/v1/cases/{c['id']}/facts", {"expected_revision": c["revision"],
                                                     "changes": [{"path": "/case/attend_received_at", "value": "2026-12-10 25:00"}]})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "INVALID_DATETIME"


def test_step5_official_forms_render(api):
    _, _, c = _to_step5(api)
    c = _patch(api, c, [{"path": "/case/referral_date", "value": "2026-12-01"}, {"path": "/case/hearing_datetime", "value": "2026-12-10 14:00"},
                        {"path": "/case/hearing_place", "value": "대대 본부 회의실"}, {"path": "/case/committee_name", "value": "제1대대 징계위원회"},
                        {"path": "/case/authority_title", "value": "제1대대장"}, {"path": "/case/ballot_members", "value": "3"},
                        {"path": "/case/ballot_spare", "value": "2"}])
    docs = _docs(api, c, 5)
    assert docs["D12"]["origin"] == "official_public" and docs["D13"]["origin"] == "official_public"
    assert docs["D15"]["available"]  # 피해자 일정 안내 희망(3단계 입력 재사용)
    for t in ("D11", "D12", "D13", "D14", "D15", "D16"):
        v = _gen(api, c, t)
        assert v["version_no"] == 1
    pv = api.get(f"/v1/document-versions/{_gen(api, c, 'D12')['id']}/preview").json()["data"]
    reason = next(i["value"] for i in pv["items"] if i["label"].startswith("징계사유"))
    assert "노트북 무단 사용" in " ".join(reason)  # 확정 스냅샷 사실 그대로
    sur = next(i["value"] for i in pv["items"] if i["label"].startswith("징계부가금"))
    assert "확인 전" in sur  # 미확인 부가금은 자동 기재하지 않음
    # 공식 서식 완료는 법무 검토 전이라 막힘
    r = api.post(f"/v1/document-versions/{pv['id']}/complete", {"expected_revision": c["revision"], "acknowledged": True})
    assert r.status_code == 422 and r.json()["error"]["code"] == "COMPLETION_BLOCKED"
    pv16 = api.get(f"/v1/document-versions/{_gen(api, c, 'D16')['id']}/preview").json()["data"]
    assert sum(1 for x in next(i["value"] for i in pv16["items"] if i["label"] == "투표용지") if x.startswith("[")) == 5


def _to_step6(api):
    act, v, c = _to_step5(api)
    c = _patch(api, c, [{"path": "/case/referral_date", "value": "2026-12-01"}, {"path": "/case/hearing_datetime", "value": "2026-12-10 14:00"},
                        {"path": "/case/hearing_place", "value": "회의실"},
                        {"path": "/case/notice_doc_status", "value": "delivered"}, {"path": "/case/notice_received_at", "value": "2026-12-03 10:00"},
                        {"path": "/case/attend_doc_status", "value": "delivered"}, {"path": "/case/attend_received_at", "value": "2026-12-03 10:00"}])
    r, c = _advance(api, c)
    assert r.status_code == 200, r.text
    return act, v, c


def _members(api, c, spec):
    for role, mtype, att in spec:
        m, c = _add(api, c, "member")
        c = _patch(api, c, [{"path": f"/members/{m}/role", "value": role}, {"path": f"/members/{m}/member_type", "value": mtype},
                            {"path": f"/members/{m}/attendance", "value": att}])
    return c


def _votes(api, c, spec):
    for disp, period, n in spec:
        vt, c = _add(api, c, "vote")
        ch = [{"path": f"/votes/{vt}/disposition", "value": disp}, {"path": f"/votes/{vt}/count", "value": str(n)}]
        if period:
            ch.append({"path": f"/votes/{vt}/period", "value": period})
        c = _patch(api, c, ch)
    return c


def test_vote_calculation_follows_article14_and_needs_acceptance(api):
    _, _, c = _to_step6(api)
    c = _members(api, c, [("위원장", "장교", "출석"), ("위원", "장교", "출석"), ("위원", "부사관", "출석"), ("위원", "장교", "출석"), ("위원", "부사관", "출석")])
    # 5명 출석, 과반 3: 강등 1, 군기교육 10일 1, 근신 7일 2, 견책 1 → 누적 1,2,4 → 근신 7일
    c = _votes(api, c, [("견책", None, 1), ("군기교육", "10일", 1), ("강등", None, 1), ("근신", "7일", 2)])
    calc = api.post(f"/v1/cases/{c['id']}/vote-calculations", {}).json()["data"]
    assert calc["status"] == "needs_confirmation" and calc["majority"] == 3
    assert calc["result"] == {"disposition": "근신", "period": "7일"}
    assert [r["disposition"] for r in calc["table"]] == ["강등", "군기교육", "근신", "견책"]
    # 계산만으로는 의결값이 바뀌지 않음
    c2 = api.get(f"/v1/cases/{c['id']}").json()["data"]
    assert "decision_disposition" not in c2["case_fields"] and c2["revision"] == c["revision"]
    # 입력이 바뀌면 채택 거절(최신성)
    c3 = _patch(api, c2, [{"path": "/case/main_qa", "value": "가상 문답"}])
    r = api.post(f"/v1/cases/{c['id']}/vote-calculations/{calc['id']}/accept", {"expected_revision": c3["revision"]})
    assert r.status_code == 409
    calc = api.post(f"/v1/cases/{c['id']}/vote-calculations", {}).json()["data"]
    r = api.post(f"/v1/cases/{c['id']}/vote-calculations/{calc['id']}/accept", {"expected_revision": c3["revision"]})
    assert r.status_code == 200, r.text
    c = r.json()["data"]
    assert c["case_fields"]["decision_disposition"]["value"] == "근신" and c["case_fields"]["decision_period"]["value"] == "7일"
    ev = api.post(f"/v1/cases/{c['id']}/evaluate", {"purpose": "transition"}, mutate=False).json()["data"]
    st = {r["rule_id"]: r for r in ev["results"]}
    assert st["R06_QUORUM"]["status"] == "needs_confirmation" and "출석 5명" in st["R06_QUORUM"]["message"]
    assert st["P06_RECORD"]["status"] == "fail" and st["P06_DECISION"]["status"] == "pass"


def _full_to(api, target):
    _, v, c = _to_step6(api)
    c = _members(api, c, [("위원장", "장교", "출석"), ("위원", "부사관", "출석"), ("위원", "장교", "출석")])
    c = _patch(api, c, [{"path": "/case/hearing_held_at", "value": "2026-12-10 14:00"}, {"path": "/case/participation", "value": "본인 출석"},
                        {"path": "/case/fact_admission", "value": "인정함"}, {"path": "/case/decision_disposition", "value": "군기교육"},
                        {"path": "/case/decision_period", "value": "10일"}, {"path": "/case/committee_name", "value": "제1대대 징계위원회"},
                        {"path": "/case/authority_title", "value": "제1대대장"}])
    if target == 6:
        return v, c
    r, c = _advance(api, c)
    assert r.status_code == 200, r.text
    c = _patch(api, c, [{"path": "/case/legality_review", "value": "not_applicable"}, {"path": "/case/final_disposition", "value": "군기교육"},
                        {"path": "/case/final_period", "value": "10일"}, {"path": "/case/approval_needed", "value": "no"}])
    if target == 7:
        return v, c
    r, c = _advance(api, c)
    assert r.status_code == 200, r.text
    return v, c


def test_step6_decision_document_and_step7_unexceptionable(api):
    v, c = _full_to(api, 6)
    vv = _gen(api, c, "D17")
    pv = api.get(f"/v1/document-versions/{vv['id']}/preview").json()["data"]
    assert next(i["value"] for i in pv["items"] if i["label"] == "의결주문") == "군기교육 10일"
    r, c = _advance(api, c)
    assert c["current_step"] == 7
    # 최종 조치 없이 예외 진행 불가(승인받았다는 허위 상태를 만들지 않음)
    ev = api.post(f"/v1/cases/{c['id']}/evaluate", {"purpose": "transition"}, mutate=False).json()["data"]
    body = {"target_step": 8, "expected_revision": c["revision"], "evaluation_id": ev["evaluation_id"],
            "exception": {"result_ids": ev["blockers"], "reason": "가상"}}
    r = api.post(f"/v1/cases/{c['id']}/transitions", body)
    assert r.status_code == 422 and r.json()["error"]["code"] == "NOT_EXCEPTIONABLE"
    # 승인 필요 → D19 사용 가능, 회신 없으면 차단(예외 가능)
    c = _patch(api, c, [{"path": "/case/final_disposition", "value": "강등"}, {"path": "/case/approval_needed", "value": "yes"}])
    assert _docs(api, c, 7)["D19"]["available"]
    d19 = _docs(api, c, 7)["D19"]
    assert any(m["label"] == "승인 건의 수신처" for m in d19["missing_now"])
    routes = api.get("/v1/recipient-routes", purpose="approval").json()["data"]
    assert routes["status"] == "needs_confirmation" and routes["routes"] == []
    r = api.post(f"/v1/cases/{c['id']}/recipients/confirm", {"purpose": "approval", "destination": "가상 상급부대 인사과", "expected_revision": c["revision"]})
    assert r.status_code == 200, r.text
    c = r.json()["data"]
    assert c["case_fields"]["recipient_approval"]["value"] == "가상 상급부대 인사과"
    ev = api.post(f"/v1/cases/{c['id']}/evaluate", {"purpose": "transition"}, mutate=False).json()["data"]
    st = {r["rule_id"]: r for r in ev["results"]}
    assert st["P07_APPROVAL"]["status"] == "fail" and st["P07_APPROVAL"]["exception_allowed"]


def test_step8_documents_and_undeliverable(api):
    v, c = _full_to(api, 8)
    assert c["current_step"] == 8
    docs = _docs(api, c, 8)
    assert {"D21", "D21S", "D22", "D23"} <= set(docs) and docs["D23"]["available"]
    c = _patch(api, c, [{"path": "/case/disposition_date", "value": "2026-12-20"}])
    for t in ("D21", "D21S", "D22", "D23"):
        vv = _gen(api, c, t)
        assert vv["version_no"] == 1
    pv = api.get(f"/v1/document-versions/{_gen(api, c, 'D21')['id']}/preview").json()["data"]
    assert next(i["value"] for i in pv["items"] if i["label"] == "처분") == "군기교육 10일"
    # 교부불능 기록만으로 도달로 보지 않음(차단, 예외 가능)
    c = _patch(api, c, [{"path": "/case/delivery_status", "value": "undeliverable"}, {"path": "/case/undeliverable_reason", "value": "가상 사유"}])
    ev = api.post(f"/v1/cases/{c['id']}/evaluate", {"purpose": "transition"}, mutate=False).json()["data"]
    st = {r["rule_id"]: r for r in ev["results"]}
    assert st["P08_DELIVERY"]["status"] == "fail" and "도달" in st["P08_DELIVERY"]["message"]
    r, c = _advance(api, c, "교부불능 — 공시 등 별도 처리 예정(가상)")
    assert r.status_code == 200 and c["current_step"] == 9
    assert _docs(api, c, 9)["D27"]["available"]  # 군기교육
    r, c = _advance(api, c)
    assert r.status_code == 200 and c["current_step"] == 10
    c = _patch(api, c, [{"path": "/case/result_summary", "value": "가상 요약"}])
    pv = api.get(f"/v1/document-versions/{_gen(api, c, 'D28')['id']}/preview").json()["data"]
    assert any("교부불능" in str(i["value"]) for i in pv["items"])
    r = api.post(f"/v1/cases/{c['id']}/lifecycle", {"action": "close", "reason": "결과 정리 완료", "expected_revision": c["revision"]})
    assert r.status_code == 200 and r.json()["data"]["lifecycle"] == "closed"


def test_official_forms_render_valid_hwpx_with_values(api):
    """공식 원본에 채운 결과가 유효한 HWPX이고 값이 들어갔는지(서식 고정 문구 보존)."""
    from app.documents import catalog_c as C
    from app.documents import official
    from app.documents.service import CATALOG, _template_bytes
    v, c = _full_to(api, 8)
    c = _patch(api, c, [{"path": "/case/disposition_date", "value": "2026-12-20"}, {"path": "/case/delivery_status", "value": "delivered"},
                        {"path": "/case/delivered_at", "value": "2026-12-21 09:30"}, {"path": "/subject/service_number", "value": "00-00000000"}])
    full = api.get(f"/v1/cases/{c['id']}").json()["data"]
    for tid, fn, must in (("D12", C.official_d12, "노트북 무단 사용"), ("D13", C.official_d13, "회의실"), ("D17", C.official_d17, "군기교육 10일"),
                          ("D21", C.official_d21, "군기교육 10일에 처함"), ("D22", C.official_d22, "2026. 12. 21. 09:30"),
                          ("D23", C.official_d23, "2026. 12. 20.")):
        vals, _ = fn(full)
        out = official.render(_template_bytes(CATALOG[tid]), vals["__ops__"])
        xml = hwpx.read_package(out)["Contents/section0.xml"].decode("utf-8")
        assert must in xml, tid
        assert "가상대상자" in xml, tid
    vals, _ = C.official_d21(full)
    xml = hwpx.read_package(official.render(_template_bytes(CATALOG["D21"]), vals["__ops__"]))["Contents/section0.xml"].decode()
    assert "항고할 수 있습니다" in xml  # 고정 안내 문구 보존


def test_suspend_waiting_transfer_resume_and_events(api):
    _, _, c = _to_step5(api)
    r = api.post(f"/v1/cases/{c['id']}/lifecycle", {"action": "suspend", "reason": "", "date": "2026-12-02", "expected_revision": c["revision"]})
    assert r.status_code == 422
    r = api.post(f"/v1/cases/{c['id']}/lifecycle", {"action": "suspend", "reason": "수사 개시 통보(가상)", "date": "2026-12-02",
                                                    "expected_revision": c["revision"]})
    assert r.status_code == 200, r.text
    c = r.json()["data"]
    assert c["lifecycle"] == "suspended" and c["lifecycle_since"] == "2026-12-02"
    # 중지 중에는 단계 이동 불가, 정보 입력은 가능
    ev = api.post(f"/v1/cases/{c['id']}/evaluate", {"purpose": "transition"}, mutate=False).json()["data"]
    r = api.post(f"/v1/cases/{c['id']}/transitions", {"target_step": 6, "expected_revision": c["revision"], "evaluation_id": ev["evaluation_id"],
                                                     "exception": {"result_ids": ev["blockers"], "reason": "x"}})
    assert r.status_code == 422 and r.json()["error"]["code"] == "LIFECYCLE_BLOCKS"
    c = _patch(api, c, [{"path": "/case/notice_special", "value": "중지 중 메모(가상)"}])
    r = api.post(f"/v1/cases/{c['id']}/lifecycle", {"action": "resume", "reason": "수사 종료 통보(가상)", "date": "2026-12-15", "expected_revision": c["revision"]})
    c = r.json()["data"]
    assert c["lifecycle"] == "active" and c["current_step"] == 5
    r = api.post(f"/v1/cases/{c['id']}/lifecycle", {"action": "transfer", "reason": "소속 변경(가상)", "date": "2026-12-16", "expected_revision": c["revision"]})
    assert r.status_code == 422 and r.json()["error"]["code"] == "TRANSFER_DESTINATION_REQUIRED"
    r = api.post(f"/v1/cases/{c['id']}/lifecycle", {"action": "transfer", "reason": "소속 변경(가상)", "date": "2026-12-16", "destination": "가상 부대",
                                                    "expected_revision": c["revision"]})
    c = r.json()["data"]
    assert c["lifecycle"] == "transferred" and "가상 부대" in c["lifecycle_reason"]
    r = api.post(f"/v1/cases/{c['id']}/events", {"event_type": "note", "text": "이송 공문 발송(가상)", "date": "2026-12-16", "expected_revision": c["revision"]})
    assert r.status_code == 201
    evs = api.get(f"/v1/cases/{c['id']}/events").json()["data"]
    assert [e["event_type"] for e in evs] == ["lifecycle.suspend", "lifecycle.resume", "lifecycle.transfer", "note"]
    assert evs[0]["label"] == "절차 중지"


def test_extraction_specs_for_later_steps():
    from app.inference import extract as X
    from app.services.conversation import _valid_candidate
    t = "2026년 12월 1일에 요구했고 2026년 12월 10일 오후 2시에 대대 본부 회의실에서 열립니다."
    cands = X.rule_extract(t, X.SPECS["s05_hearing"], {})
    got = {c.path: c.value for c in cands if _valid_candidate(t, c)}
    assert got == {"/case/referral_date": "2026-12-01", "/case/hearing_datetime": "2026-12-10 14:00"}
    t = "2026년 12월 20일 처분했고 2026년 12월 21일 9시 30분에 교부했습니다."
    got = {c.path: c.value for c in X.rule_extract(t, X.SPECS["s08_delivery"], {}) if _valid_candidate(t, c)}
    assert got["/case/delivered_at"] == "2026-12-21 09:30" and got["/case/delivery_status"] == "delivered"
    # LLM 인용 경로: 표결 표 수
    t = "군기교육 10일 2표, 근신 7일 1표입니다."
    items = [{"field": "disposition", "entity": "1", "quote": "군기교육"}, {"field": "period", "entity": "1", "quote": "10일"},
             {"field": "count", "entity": "1", "quote": "2표"}]
    got = {c.path: c.value for c in X.from_llm_items(t, X.SPECS["s06_vote"], items, {}) if _valid_candidate(t, c)}
    assert got == {"/votes/+1/disposition": "군기교육", "/votes/+1/period": "10일", "/votes/+1/count": "2"}
