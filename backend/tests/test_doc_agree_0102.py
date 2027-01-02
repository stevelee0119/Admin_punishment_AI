"""문서와 사건 정보가 맞는지(2027-01-02 근본 검토 4-③): 고친 칸은 고칠 때의 자동 값을 함께 두어, 사실이 바뀌면 반드시 알린다.
한글에서 고친 파일은 최종 파일을 다시 읽어 견주고, 이미 전달한 문서의 내용이 바뀌면 알린다."""
from __future__ import annotations

import json

from app.documents import agree
from app.documents.templates import CATALOG, editable_keys
from tests.flow24 import flow  # noqa: F401 — fixture
from tests.test_hangul_import_1212 import _rewrite


def _gen(flow, cid, t):
    return flow.api.post(f"/v1/cases/{cid}/documents", {"type_id": t, "expected_revision": flow.case(cid)["revision"]})


def _complete(flow, cid, v, **extra):
    r = flow.api.c.post(f"/v1/document-versions/{v['id']}/complete", headers=flow.api.h(True),
                        json={"expected_revision": flow.case(cid)["revision"], "acknowledged": True, **extra})
    return r.status_code, (r.json().get("error") or {})


def _override(flow, cid, t, **cells):
    flow.api.c.patch(f"/v1/cases/{cid}/facts", headers=flow.api.h(True), json={
        "expected_revision": flow.case(cid)["revision"],
        "changes": [{"path": "/case/doc_overrides", "value": json.dumps({t: cells}, ensure_ascii=False), "knowledge_state": "known"}]}).raise_for_status()


def _cell(flow, cid, t, key):
    return next(e for e in flow.api.get(f"/v1/cases/{cid}/documents/{t}/layout")["edit_fields"] if e["key"] == key)


def test_every_editable_cell_is_declared_fact_or_prose():
    """새 칸을 서식에 더하면 사실인지 글인지 정해야 한다(정하지 않으면 어긋나도 아무도 모른다)."""
    seen = {k for t in CATALOG.values() for k, _ in editable_keys(t.anchors or {})}
    assert not agree.FACT_CELLS & agree.PROSE_CELLS
    assert seen == agree.FACT_CELLS | agree.PROSE_CELLS


def test_fact_cell_that_differs_from_the_case_is_told_at_completion(flow):
    cid, _ = flow.at("base", 5, "members")
    when = _cell(flow, cid, "D13", "when")["auto"]
    _override(flow, cid, "D13", when=when.replace("14", "15"))
    flow.say(cid, 5, "위원회 개최 일시를 2026년 12월 22일 10시로 바꿔 줘")
    v = _gen(flow, cid, "D13")
    code, err = _complete(flow, cid, v)
    assert code == 422 and err["code"] == "MISMATCH_UNRESOLVED"
    assert any(when.replace("14", "15") in m and "12. 22." in m for m in err["details"]["mismatches"]), err
    assert _complete(flow, cid, v, accept_mismatch=True)[0] == 200


def test_prose_cell_is_told_only_when_the_case_changed_after_the_edit(flow):
    cid, _ = flow.at("base", 5, "referral_date")
    auto = _cell(flow, cid, "D09", "evidence")["auto"]
    _override(flow, cid, "D09", evidence=auto + "\n현장 사진")
    lay = flow.api.get(f"/v1/cases/{cid}/documents/D09/layout")
    assert lay["disagree"] == []
    e = flow.case(cid)
    ent = flow.api.post(f"/v1/cases/{cid}/entities", {"kind": "material", "expected_revision": e["revision"]})
    eid = ent["entity_id"] if "entity_id" in ent else ent["id"]
    flow.api.c.patch(f"/v1/cases/{cid}/facts", headers=flow.api.h(True), json={
        "expected_revision": flow.case(cid)["revision"],
        "changes": [{"path": f"/materials/{eid}/name", "value": "당직일지", "knowledge_state": "known"}]}).raise_for_status()
    lay = flow.api.get(f"/v1/cases/{cid}/documents/D09/layout")
    assert len(lay["disagree"]) == 1 and "당직일지" in lay["disagree"][0]


def test_saving_the_same_text_again_keeps_when_it_was_written(flow):
    """다른 칸을 고치며 다시 저장해도 앞서 고친 칸의 기준(그때의 자동 값)은 그대로다."""
    cid, _ = flow.at("base", 5, "members")
    _override(flow, cid, "D13", when="2026. 12. 15. 15:00")
    first = json.loads(flow.case(cid)["case_fields"]["doc_overrides"]["value"])[agree.BASIS]
    flow.say(cid, 5, "위원회 개최 일시를 2026년 12월 22일 10시로 바꿔 줘")
    _override(flow, cid, "D13", when="2026. 12. 15. 15:00", place="소회의실")
    now = json.loads(flow.case(cid)["case_fields"]["doc_overrides"]["value"])[agree.BASIS]
    assert now["D13"]["when"] == first["D13"]["when"] and "place" in now["D13"]


def test_basis_goes_away_with_the_last_edit(flow):
    cid, _ = flow.at("base", 5, "members")
    _override(flow, cid, "D13", when="2026. 12. 15. 15:00")
    flow.api.c.patch(f"/v1/cases/{cid}/facts", headers=flow.api.h(True), json={
        "expected_revision": flow.case(cid)["revision"],
        "changes": [{"path": "/case/doc_overrides", "value": json.dumps({agree.BASIS: {"D13": {"when": "x"}}}), "knowledge_state": "known"}]}).raise_for_status()
    assert not (flow.case(cid)["case_fields"].get("doc_overrides") or {}).get("value")


def _hangul(flow, cid, t, old, new, step):
    v = _gen(flow, cid, t)
    o = flow.api.post(f"/v1/document-versions/{v['id']}/open-copy", {})
    _rewrite(o["path"], old, new)
    flow.api.post(f"/v1/cases/{cid}/hangul-sync", {"step": step})
    docs = flow.api.get(f"/v1/cases/{cid}/steps/{step}")["documents"]
    return next(d["latest_version"] for d in docs if d["type_id"] == t)


def test_disposition_changed_in_hangul_is_told_at_once_and_at_completion(flow):
    cid, _ = flow.at("base", 8, "victim_result")
    v = _hangul(flow, cid, "D21", "군기교육 10일", "근신 10일", 8)
    said = [(m["payload"] or {}).get("text", "") for m in flow.api.get(f"/v1/cases/{cid}/messages?step=8") if m["type"] == "notice"]
    assert any("군기교육 10일" in t and "근신 10일" in t for t in said), said
    code, err = _complete(flow, cid, v)
    assert code == 422 and any("군기교육 10일" in m for m in err["details"]["mismatches"])
    assert _complete(flow, cid, v, accept_mismatch=True)[0] == 200


def test_final_hangul_file_is_read_again_at_completion(flow):
    """서식 칸 밖까지 함께 고쳐 칸 값으로 옮기지 못한 수정도 최종 파일에서 찾아낸다."""
    cid, _ = flow.at("base", 8, "victim_result")
    name = flow.case(cid)["subject"]["name"]["value"]
    v = _hangul(flow, cid, "D22", f"{name}에 대한", "아무개(가명)과 그 밖의 사람에 관한", 8)
    code, err = _complete(flow, cid, v)
    assert code == 422 and any("성명" in m and name in m for m in err["details"]["mismatches"]), err


def test_hangul_copy_without_changes_to_facts_completes(flow):
    cid, _ = flow.at("base", 8, "victim_result")
    flow.api.post(f"/v1/cases/{cid}/allegation-snapshots", {"expected_revision": flow.case(cid)["revision"]})
    v = _hangul(flow, cid, "D21", "징계사유 인정됨", "징계 사유가 인정됨", 8)
    assert _complete(flow, cid, v)[0] == 200


def test_change_after_delivery_is_told(flow):
    cid, _ = flow.at("base", 5, "attend_delivery")
    _gen(flow, cid, "D13")
    flow.say(cid, 5, "2026년 12월 5일 10시에 전달했어요")
    assert flow.case(cid)["case_fields"]["attend_received_at"]["value"]
    assert flow.api.get(f"/v1/cases/{cid}/steps/5")["delivered_changed"] == []
    t = flow.say(cid, 5, "위원회 개최 일시를 2026년 12월 22일 10시로 바꿔 줘")
    assert "이미 전달한" in t.text() and "출석통지서" in t.text()
    left = flow.api.get(f"/v1/cases/{cid}/steps/6")["delivered_changed"]  # 단계를 옮겨도 남는다
    assert len(left) == 1 and "출석통지서" in left[0]
    t = flow.say(cid, 5, "위원회 장소를 소회의실로 바꿔 줘")
    assert "이미 전달한" not in t.text()  # 같은 문서를 되풀이해 알리지 않는다
    _gen(flow, cid, "D13")
    flow.say(cid, 5, "출석통지서 전달 일시를 2026년 12월 8일 9시로 바꿔 줘")
    assert flow.api.get(f"/v1/cases/{cid}/steps/5")["delivered_changed"] == []
