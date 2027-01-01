"""한글에서 고친 징계혐의자 칸과 계급이 바뀐 뒤의 징계건명(2027-01-01 논문 기반 구조검토에서 재현한 결함 ②와 사용자 결정).

'상등병(25-71234567)'처럼 인적사항이 합쳐진 칸을 고쳐도 사건 정보를 고친다. 저장된 것을 확인한 뒤에만 '반영했어요'라고 알린다.
"""
from __future__ import annotations

import pytest

from tests.flow24 import flow  # noqa: F401
from tests.test_direct_edit_sync_0101 import _act, _edited
from tests.test_hangul_import_1212 import _open, _rewrite, _sync


def _rank_cell(flow, new):
    cid, _q = flow.at("base", 4, "change")
    o = _open(flow, cid, "D09")
    _rewrite(o["path"], ">상등병(25-71234567)<", f">{new}<")
    r = _sync(flow, cid)
    return cid, r["applied"][0]


def test_rank_and_number_cell_updates_case_info(flow):
    cid, _r = _rank_cell(flow, "병장(25-71234567)")
    c = flow.case(cid)
    assert c["subject"]["rank"]["value"] == "병장" and c["subject"]["service_number"]["value"] == "25-71234567"
    assert not (c["case_fields"].get("doc_overrides") or {}).get("value")


def test_service_number_part_updates_case_info(flow):
    cid, _r = _rank_cell(flow, "상등병(25-71239999)")
    c = flow.case(cid)
    assert c["subject"]["rank"]["value"] == "상등병" and c["subject"]["service_number"]["value"] == "25-71239999"


@pytest.mark.parametrize("typed", ["전역(25-71234567)", "병장"])
def test_cell_that_no_longer_reads_as_rank_and_number_stays_in_the_document(flow, typed):
    cid, r = _rank_cell(flow, typed)
    c = flow.case(cid)
    assert c["subject"]["rank"]["value"] == "상등병" and typed in c["case_fields"]["doc_overrides"]["value"]
    assert any("이 문서에만" in x for x in r["labels"])


def test_rank_written_as_abbreviation_is_the_same_rank(flow):
    """'상병'은 '상등병'의 줄임말이라 사건 정보가 바뀌지 않는다 — 바뀌었다고 알리지 않는다."""
    cid, r = _rank_cell(flow, "상병(25-71234567)")
    assert flow.case(cid)["subject"]["rank"]["value"] == "상등병" and any("이 문서에만" in x for x in r["labels"])


def test_hangul_edit_is_not_reported_as_done_unless_it_is_stored(flow, monkeypatch):
    from app.dialogue import apply as A
    cid, _q = flow.at("base", 4, "change")
    o = _open(flow, cid, "D09")
    _rewrite(o["path"], ">상등병(25-71234567)<", ">병장(25-71234567)<")
    monkeypatch.setattr(A, "apply_values", lambda db, case, items, mid, source: A.Applied(revision=case["revision"]))
    for _ in range(5):
        r = _sync(flow, cid)
        assert not r["applied"]
    said = str(flow.api.get(f"/v1/cases/{cid}/messages"))
    assert "내용을 반영하지 못했어요" in said and "고친 내용을 반영했어요" not in said


@pytest.mark.parametrize("how", ["hangul", "said"])
def test_rank_moving_to_the_other_charge_table_is_told(flow, how):
    """병(별표 8) → 간부(별표 7): 건명을 몰래 바꾸지 않고, 그 표에 없으면 가까운 건명과 함께 알리고 작성 완료 때도 알린다."""
    cid, _q = flow.at("base", 4, "change")
    flow.say(cid, 4, "징계건명을 품위유지의무위반(그 밖의 비행사실)로 바꿔 주세요")
    was = _act(flow, cid)["charge_category"]
    assert was == "품위유지의무위반(그 밖의 비행사실)"
    if how == "hangul":
        o = _open(flow, cid, "D09")
        _rewrite(o["path"], ">상등병(25-71234567)<", ">중사(25-71234567)<")
        assert _sync(flow, cid)["applied"]
    else:
        flow.say(cid, 4, "계급은 상등병이 아니라 중사예요")
    c = flow.case(cid)
    assert c["subject"]["rank"]["value"] == "중사" and _act(flow, cid)["charge_category"] == was
    assert "중사" in c["title"]
    assert "별표 7" in str(flow.api.get(f"/v1/cases/{cid}/messages"))


def test_rank_within_the_same_table_says_nothing(flow):
    cid, _r = _rank_cell(flow, "병장(25-71234567)")
    assert "별표" not in str([m["payload"].get("text") for m in flow.api.get(f"/v1/cases/{cid}/messages")[-2:]])


@pytest.mark.parametrize("step,slot", [(4, "change"), (4, "decision"), (5, "referral_date")])
def test_charge_can_be_changed_after_step_two(flow, step, slot):
    t = flow.turn("base", step, slot, "징계건명을 품위유지의무위반(그 밖의 비행사실)로 바꿔 주세요")
    assert t.diff.get("act1/charge_category") == "품위유지의무위반(그 밖의 비행사실)" and t.next == slot


def test_charge_outside_the_table_is_not_stored(flow):
    t = flow.turn("base", 4, "decision", "징계건명을 품위유지의무위반(언어폭력)으로 바꿔 주세요")
    assert not t.diff and "별표 8" in t.text() and "품위유지의무위반(" in t.text()


def test_date_changed_only_in_hangul_is_told(flow):
    """한글에서 문장의 일자만 고치면 사건 정보의 일자와 다르다고 바로 알린다."""
    cid = _edited(flow, "2026. 11. 3.", "2026. 11. 7.")
    msgs = str(flow.api.get(f"/v1/cases/{cid}/messages"))
    assert "문장의 일자(2026. 11. 7.)" in msgs
