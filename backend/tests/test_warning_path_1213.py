"""징계의결불요구(서면경고) 경로(2026-12-13 사용자 요청).

4단계 건의가 '징계의결불요구 + 서면경고'이면 징계위원회를 열지 않는다:
5단계 = 불요구 사유서(육군규정 서식 자리) + 처분사전통지서(행정절차법 시행규칙 별지 제8호), 6단계는 건너뜀,
7단계 = 제출 의견을 보고 서면경고 유지·철회(철회면 경고장 없이 종결(보관)), 8단계 = 경고장(훈령 별지 제4호) 수여 뒤 종결.
경고장은 4단계가 아니라 8단계에만 있다(사전통지·의견 확인 뒤 작성 여부를 정하므로, 사용자 지적). 가상 자료만."""
from __future__ import annotations

import io
import re
import zipfile

from app.documents import service as S
from app.services import advice
from app.dialogue import engine_slots
from app.documents import package
from app.documents import templates
from app.documents import versions
from tests.test_b2 import _case_with_act, _patch
from tests.test_c import _advance
from tests.test_dialogue_engine import _case, _db
from tests.test_dialogue_s5_10 import cf, q, say


def _text(data: bytes) -> str:
    x = zipfile.ZipFile(io.BytesIO(data)).read("Contents/section0.xml").decode()
    return re.sub(r"\s+", " ", " ".join(re.findall(r"<hp:t>([^<]*)</hp:t>", x)))


def _docs(api, c, step):
    return {d["type_id"]: d for d in S.list_for_case(_db(api), _case(api, c), step, False)}


def _to_step4(api, warning="yes", decide=True):
    """4단계: 징계간사가 불요구를 건의하고, decide면 징계권자 최종 결정까지(warning='yes' → 서면경고, 'no' → 불요구)."""
    act, c = _case_with_act(api)
    for _ in range(3):
        r, c = _advance(api, c, "가상 시험: 이전 단계 예외")
        assert r.status_code == 200, r.text
    c = _patch(api, c, [{"path": "/case/referral_decision", "value": "not_required"},
                        {"path": "/case/not_required_reason", "value": "초범이고 깊이 반성하고 있음"},
                        {"path": "/case/warning_planned", "value": warning},
                        {"path": "/case/authority_title", "value": "제1대대장"}])
    if decide:
        c = _patch(api, c, [{"path": "/case/authority_referral", "value": "warning" if warning == "yes" else "not_required"}])
    r = api.post(f"/v1/cases/{c['id']}/allegation-snapshots", {"expected_revision": c["revision"]})
    assert r.status_code == 201, r.text
    return act, api.get(f"/v1/cases/{c['id']}").json()["data"]


def test_warning_doc_only_at_step8_not_step4(api):
    _act, c = _to_step4(api)
    assert c["current_step"] == 4
    assert "D33" not in _docs(api, c, 4)  # 4단계에는 경고장이 없다(중복·충돌 방지)
    assert _docs(api, c, 8)["D33"]["available"] is True
    assert templates.CATALOG["D33"].step == 8 and templates.CATALOG["D33"].also_steps == ()


def test_plain_nonreferral_still_closes_at_step4(api):
    _act, c = _to_step4(api, warning="no")
    r = api.post(f"/v1/cases/{c['id']}/lifecycle", {"action": "close", "reason": "불요구 종결", "expected_revision": c["revision"]})
    assert r.status_code == 200 and r.json()["data"]["lifecycle"] == "closed"


def test_flow_skips_committee_and_ends_at_step8(api):
    _act, c = _to_step4(api)
    r, c = _advance(api, c, "가상 시험")
    assert r.status_code == 200, r.text
    assert c["current_step"] == 5
    # 5단계: 위원회 문서 대신 불요구 사유서 자리 + 처분사전통지서
    d5 = _docs(api, c, 5)
    assert d5["D32"]["available"] and d5["D32P"]["available"]
    for hearing in ("D12", "D13"):
        if hearing in d5:
            assert d5[hearing]["available"] is False, hearing
    # 5단계 질문: 사전통지일 → 의견제출기한 → 제출처
    from app.dialogue import engine as E
    E.start_step(_db(api), _case(api, c), 5, None)
    m = say(api, c, "2026년 12월 10일에 보냈어요", 5)
    # 법무 검토(2026-12-31 Q5-1): 의견제출 기간은 통지서가 도달한 날부터 세므로 받은 날을 묻는다
    assert cf(api, c, "prenotice_date")["value"] == "2026-12-10" and q(m)["slot"] == "prenotice_received"
    m = say(api, c, "2026년 12월 10일에 직접 줬어요", 5)
    assert cf(api, c, "prenotice_received_date")["value"] == "2026-12-10" and q(m)["slot"] == "opinion_deadline"
    m = say(api, c, "2026년 12월 21일까지요", 5)
    assert cf(api, c, "opinion_deadline")["value"] == "2026-12-21" and q(m)["slot"] == "opinion_office"
    say(api, c, "대대 인사과, 전화 02-000-0000", 5)
    assert "대대 인사과" in cf(api, c, "opinion_office")["value"]
    c = api.get(f"/v1/cases/{c['id']}").json()["data"]
    # 5 → 7(6단계 건너뜀)
    r, c = _advance(api, c, "가상 시험")
    assert r.status_code == 200, r.text
    assert c["current_step"] == 7 and 6 in r.json()["data"]["skipped_steps"]
    s6 = next(s for s in c["steps"] if s["step"] == 6)
    assert s6["state"] == "not_applicable"
    # 7단계: 제출 의견 → 유지
    E.start_step(_db(api), _case(api, c), 7, None)
    m = say(api, c, "깊이 반성하고 있다는 의견서를 냈어요", 7)
    assert cf(api, c, "opinion_summary")["value"] and q(m)["slot"] == "warning_decision"
    say(api, c, "유지하기로 했어요, 2026년 12월 22일", 7)
    assert cf(api, c, "warning_decision")["value"] == "keep" and cf(api, c, "warning_decision_date")["value"] == "2026-12-22"
    c = api.get(f"/v1/cases/{c['id']}").json()["data"]
    r, c = _advance(api, c, "가상 시험")
    assert r.status_code == 200, r.text
    assert c["current_step"] == 8
    # 8단계: 경고장 질문(임무·근무자세·수여일)
    E.start_step(_db(api), _case(api, c), 8, None)
    m = say(api, c, "중대 행정병으로 문서 수발 업무를 맡고 있어요", 8)
    assert cf(api, c, "subject_duty")["value"] and q(m)["slot"] == "future_attitude"
    m = say(api, c, "앞으로 성실히 근무하겠다고 했어요", 8)
    assert q(m)["slot"] == "warning_date"
    say(api, c, "2026년 12월 23일, 제3호", 8)
    assert cf(api, c, "warning_date")["value"] == "2026-12-23" and cf(api, c, "warning_serial")["value"] == "3"
    c = api.get(f"/v1/cases/{c['id']}").json()["data"]
    # 경고장 서식: 일련번호·수여일
    ctx = versions._with_context(_db(api), _case(api, c))
    T = templates.CATALOG["D33"]
    vals, _missing = T.build_values(ctx)
    data = versions._render(T, vals)
    package.read_package(data)
    t = _text(data)
    assert "제 3 호" in t or "제3호" in t.replace(" ", "")
    assert "2026. 12. 23." in t
    # 8단계에서 종결(보관)할 수 있고(예전 그대로), 다음 단계는 9단계를 건너뛴 10단계 결과 정리다(2026-12-14 사용자 결정)
    r = api.post(f"/v1/cases/{c['id']}/lifecycle", {"action": "close", "reason": "경고장 수여", "expected_revision": c["revision"]})
    assert r.status_code == 200 and r.json()["data"]["lifecycle"] == "closed"
    c = r.json()["data"]
    r = api.post(f"/v1/cases/{c['id']}/lifecycle", {"action": "reopen", "reason": "결과 정리", "expected_revision": c["revision"]})
    assert r.status_code == 200, r.text
    c = api.get(f"/v1/cases/{c['id']}").json()["data"]
    r, c = _advance(api, c, "가상 시험")
    assert r.status_code == 200, r.text
    assert c["current_step"] == 10 and r.json()["data"].get("skipped_steps") == [9]


def test_withdraw_at_step7_closes_without_warning(api):
    _act, c = _to_step4(api)
    r, c = _advance(api, c, "가상 시험")
    c = _patch(api, c, [{"path": "/case/prenotice_date", "value": "2026-12-10"}, {"path": "/case/opinion_deadline", "value": "2026-12-21"}])
    r, c = _advance(api, c, "가상 시험")
    assert c["current_step"] == 7
    from app.dialogue import engine as E
    E.start_step(_db(api), _case(api, c), 7, None)
    say(api, c, "피해 회복을 했다는 의견을 냈어요", 7)
    m = say(api, c, "철회하기로 했어요. 2026년 12월 22일에요", 7)
    assert cf(api, c, "warning_decision")["value"] == "withdraw"
    assert any("철회" in (x["payload"].get("text") or "") and "경고장은 만들지 않아요" in x["payload"].get("text", "") for x in m)
    # 7단계 정리 메시지는 정한 결과(철회)를 말하고, 철회 조치의 근거 조문을 눌러 볼 수 있다(2026-12-14 사용자 지적·요청)
    done = [x for x in m if x["type"] == "step_done"]
    assert done and done[-1]["payload"]["summary"] == "징계권자가 제출 의견을 고려해 서면경고를 철회하기로 결정하였습니다."
    assert "유지할지" not in done[-1]["payload"]["summary"]
    ids = {f'{s["doc_id"]}:{s["article_locator"]}' for s in done[-1]["payload"]["sources"]}
    assert {"LAW_APA:제27조의2", "ADM_3084:제21조"} <= ids, ids
    c = api.get(f"/v1/cases/{c['id']}").json()["data"]
    assert _docs(api, c, 8)["D33"]["available"] is False  # 철회하면 경고장 없음
    ev = api.post(f"/v1/cases/{c['id']}/evaluate", {"purpose": "transition"}, mutate=False).json()["data"]
    # 철회하면 경고장 수여(8)·집행(9)을 건너뛰고 10단계 결과 정리로 간다(2026-12-14 사용자 결정). 7단계 종결(보관)도 그대로 된다.
    assert ev["blockers"] == [], ev["blockers"]
    r = api.post(f"/v1/cases/{c['id']}/lifecycle", {"action": "close", "reason": "서면경고 철회", "expected_revision": c["revision"]})
    assert r.status_code == 200 and r.json()["data"]["lifecycle"] == "closed"


def test_prenotice_form_fills(api):
    _act, c = _to_step4(api)
    c = _patch(api, c, [{"path": "/case/opinion_deadline", "value": "2026-12-21"},
                        {"path": "/case/opinion_office", "value": "대대 인사과, 전화 02-000-0000"}])
    ctx = versions._with_context(_db(api), _case(api, c))
    T = templates.CATALOG["D32P"]
    assert T.label == "행정절차법 시행규칙 별지 제8호서식" and T.origin == "official_public"
    vals, missing = T.build_values(ctx)
    data = versions._render(T, vals)
    package.read_package(data)
    t = _text(data)
    assert "서면경고(경고장 수여)" in t and "가상대상자" in t and "2026. 12. 21.까지" in t
    assert "제21조" in t and "대대 인사과" in t and "02-000-0000" in t
    assert any(x.get("label") == "당사자 주소" for x in missing)
    # 불요구 사유서: 육군규정 서식 자리(공식 서식 아님) + 4단계 사유
    T = templates.CATALOG["D32"]
    assert T.origin == "pending_form"
    vals, _ = T.build_values(ctx)
    assert "초범이고 깊이 반성하고 있음" in _text(versions._render(T, vals))


def test_advice_on_warning_path_hides_committee_advice(api):
    _act, c = _to_step4(api)
    case = _case(api, c)
    ids5 = {a["id"] for a in advice.for_step(case, 5)}
    assert "w05_prenotice" in ids5 and not any(not i.startswith("w") for i in ids5)
    assert "w07_withdraw" in {a["id"] for a in advice.for_step(case, 7)}
    # 위원회 경로 사건에는 서면경고 조언이 보이지 않는다
    # (징계권자가 의결요구로 결정하면 표준 경로 — 단계는 징계권자 결정 기준, 2026-12-13)
    c = _patch(api, c, [{"path": "/case/referral_decision", "value": "request"}, {"path": "/case/authority_referral", "value": "request"}])
    assert not any(a["id"].startswith("w") for a in advice.for_step(_case(api, c), 5))


def test_intro_and_tasks_follow_warning_path(api):
    from app.dialogue import engine as E
    from app.services import procedure
    _act, c = _to_step4(api)
    r, c = _advance(api, c, "가상 시험")
    case = _case(api, c)
    assert [t["id"] for t in procedure.briefing(case, 5)["tasks"]] == ["w05_reason", "w05_prenotice"]
    assert procedure.briefing(case, 8)["tasks"][0]["docs"] == ["D33"]
    m = E.start_step(_db(api), case, 5, None)
    intro = next(x for x in m if x["type"] == "intro")["payload"]["text"]
    assert "위원회는 열지 않아요" in intro and "출석통지서" not in intro


# ---- 2026-12-13 사용자 결정: 단계는 징계권자의 최종 결정이 있을 때만 바뀐다(건의만으로는 양식만 추가) ----
def test_proposal_only_keeps_standard_path_and_adds_reason_form(api):
    from app.domain import route
    _act, c = _to_step4(api, decide=False)
    case = _case(api, c)
    assert route.proposed_nonref(case) and not route.warning_path(case) and route.final(case) is None
    d4 = _docs(api, c, 4)
    assert d4["D32"]["available"] is True  # 불요구 사유서 양식만 생긴다
    assert "D33" not in d4
    assert _docs(api, c, 5)["D32P"]["available"] is False  # 처분사전통지서는 징계권자가 서면경고로 결정해야
    # 4단계 종결은 징계권자가 불요구로 결정해야 할 수 있다
    r = api.post(f"/v1/cases/{c['id']}/lifecycle", {"action": "close", "reason": "건의만", "expected_revision": c["revision"]})
    assert r.status_code == 422 and r.json()["error"]["code"] == "CLOSE_NOT_AVAILABLE"
    # 다음 단계 이동은 징계권자 결정 전이라 막힌다(담당자 판단으로 예외 진행하면 표준 경로)
    ev = api.post(f"/v1/cases/{c['id']}/evaluate", {"purpose": "transition"}, mutate=False).json()["data"]
    p04 = next(x for x in ev["results"] if x["rule_id"] == "P04_DECISION")
    assert p04["status"] == "fail" and "징계권자의 최종 결정" in p04["message"]
    # 진행 단계 계획도 표준(5단계는 위원회 질문)
    assert [t["id"] for t in __import__("app.services.procedure", fromlist=["x"]).briefing(case, 5)["tasks"]][0] == "t05_request"


def test_authority_question_and_answers(api):
    from app.dialogue import plan
    _act, c = _to_step4(api, decide=False)
    c = _patch(api, c, [{"path": "/case/allegation_change", "value": "none"}])
    q = plan.next_question(_case(api, c), 4, {"flags": []})
    assert q and q.slot == "authority_referral"  # 건의·사유·서면경고 다음, 징계권자 최종 결정
    m = say(api, c, "아직 결정 안 하셨어요", 4)
    assert cf(api, c, "authority_referral")["knowledge_state"] == "unknown"
    assert any("단계를 바꾸지 않아요" in (x["payload"].get("text") or "") for x in m)
    # 나중에 알려 준 결정도 받는다
    say(api, c, "징계권자가 징계의결불요구(서면경고)로 결정했어요", 4)
    assert cf(api, c, "authority_referral")["value"] == "warning"
    assert engine_slots.authority_choice("대대장님이 불요구로 결정하셨어요") == "not_required"
    assert engine_slots.authority_choice("경고 없이 불요구로 하신대요") == "not_required"
    assert engine_slots.authority_choice("위원회에 넘기기로 했어요") == "request"
    assert engine_slots.authority_choice("서면경고로 하기로 했어요") == "warning"


def test_authority_request_overrides_proposal(api):
    """불요구 건의에도 징계권자가 의결요구로 결정하면 표준 경로 + 의결요구 문서(확인서)."""
    from app.domain import route
    _act, c = _to_step4(api, decide=False)
    c = _patch(api, c, [{"path": "/case/authority_referral", "value": "request"}])
    case = _case(api, c)
    assert route.requested(case) and not route.warning_path(case)
    assert _docs(api, c, 4)["D32"]["available"] is False


def test_next_step_confirms_allegation_without_asking(api):
    """'혐의사실을 확정할까요?'를 묻지 않고, 다음 단계로 이동할 때 지금 혐의사실로 확정한다(2026-12-13 사용자 의견)."""
    act, c = _case_with_act(api)
    for _ in range(3):
        r, c = _advance(api, c, "가상 시험: 이전 단계 예외")
    c = _patch(api, c, [{"path": "/case/referral_decision", "value": "request"}])
    assert c.get("allegation_snapshot") is None
    ev = api.post(f"/v1/cases/{c['id']}/evaluate", {"purpose": "transition"}, mutate=False).json()["data"]
    snap_rule = next(x for x in ev["results"] if x["rule_id"] == "P04_SNAPSHOT")
    assert snap_rule["status"] == "pass" and "다음 단계로 이동하면" in snap_rule["message"]
    r, c = _advance(api, c, "가상 시험")
    assert r.status_code == 200, r.text
    assert c["current_step"] == 5 and c["allegation_snapshot"]["is_current"]
    assert r.json()["data"]["allegation_snapshot_version"] == 1
    # 대화 계획에 확정 질문이 없다
    from app.dialogue import plan
    _a, c2 = _case_with_act(api)
    c2 = _patch(api, c2, [{"path": "/case/referral_decision", "value": "request"}, {"path": "/case/allegation_change", "value": "none"},
                          {"path": "/case/violation_types", "value": []}, {"path": "/case/criminal_status", "value": "없음"},
                          {"path": "/case/execution_check", "value": "ok"}])
    assert plan.next_question(_case(api, c2), 4, {"flags": []}) is None


def test_prenotice_received_day_can_wait(api):
    """통지서를 아직 전하지 않았으면 도달일은 '모름'으로 두고 다음 질문으로 간다(되풀이하지 않음)."""
    from app.dialogue import engine as E
    _act, c = _to_step4(api)
    r, c = _advance(api, c, "가상 시험")
    assert r.status_code == 200, r.text
    E.start_step(_db(api), _case(api, c), 5, None)
    say(api, c, "2026년 12월 10일에 보낼 거예요", 5)
    m = say(api, c, "아직 안 줬어요", 5)
    assert cf(api, c, "prenotice_received_date")["knowledge_state"] == "unknown" and q(m)["slot"] == "opinion_deadline"
