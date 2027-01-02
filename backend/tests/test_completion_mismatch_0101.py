"""작성 완료 때 남은 불일치를 걸러 알린다(2027-01-01 사용자 결정): 직접 고친 문장에 들어가지 않은 사실, 일자·시각 차이, 지금 계급의 표에 없는 건명."""
from __future__ import annotations

import pytest

from tests.flow24 import flow  # noqa: F401
from tests.test_direct_edit_sync_0101 import _edited, _gap
from tests.test_hangul_import_1212 import _open, _rewrite, _sync


def _complete(flow, cid, type_id="D09A", **extra):
    c = flow.case(cid)
    v = flow.api.post(f"/v1/cases/{cid}/documents", {"type_id": type_id, "expected_revision": c["revision"]})
    return flow.api.c.post(f"/v1/document-versions/{v['id']}/complete", headers=flow.api.h(True),
                           json={"expected_revision": flow.case(cid)["revision"], "acknowledged": True, **extra})


def _code(r):
    return r.status_code, (r.json().get("error") or {}).get("code")


def test_completion_reports_an_unresolved_gap(flow):
    cid = _gap(flow)
    flow.say(cid, 4, "징계의결요구로 할게요")  # 물음에 답하지 않고 넘어감
    r = _complete(flow, cid)
    assert _code(r) == (422, "MISMATCH_UNRESOLVED")
    e = r.json()["error"]
    assert "1항" in e["message"] and "3회" in e["message"] and e["details"]["mismatches"]
    assert _complete(flow, cid, accept_mismatch=True).status_code == 200  # 확인하고 그대로 완료할 수는 있다


@pytest.mark.parametrize("answer", ["1번", "2번", "징계혐의자는 2026. 11. 3. 21:30경 2생활관에서 피해자 A(후임 일병)의 얼굴을 3회 가격하여 폭행하였다."])
def test_completion_passes_after_the_gap_is_answered(flow, answer):
    cid = _gap(flow)
    flow.say(cid, 4, answer)
    flow.say(cid, 4, "징계의결요구로 할게요")
    assert _complete(flow, cid).status_code == 200


def test_completion_reports_a_date_changed_only_in_hangul(flow):
    cid, _q = flow.at("base", 4, "change")
    o = _open(flow, cid, "D09A")
    _rewrite(o["path"], "2026. 11. 3.", "2026. 11. 7.")
    _sync(flow, cid)
    msgs = flow.api.get(f"/v1/cases/{cid}/messages")
    assert "2026. 11. 7." in str(msgs) and "일자" in str(msgs)  # 저장을 반영한 때에도 알린다
    flow.say(cid, 4, "없어요")
    flow.say(cid, 4, "징계의결요구로 할게요")
    r = _complete(flow, cid)
    assert _code(r) == (422, "MISMATCH_UNRESOLVED") and "2026. 11. 7." in r.json()["error"]["message"]


def test_completion_is_quiet_when_everything_matches(flow):
    cid = _edited(flow, "손바닥으로", "주먹으로")
    flow.say(cid, 4, "날짜가 11월 3일이 아니라 11월 5일이에요")
    flow.say(cid, 4, "징계의결요구로 할게요")
    assert _complete(flow, cid).status_code == 200


def test_document_without_the_sentence_is_not_stopped(flow):
    """혐의사실이 들어가지 않는 문서는 막지 않는다."""
    cid = _gap(flow)
    flow.say(cid, 4, "징계의결요구로 할게요")
    assert _code(_complete(flow, cid, "D35"))[1] != "MISMATCH_UNRESOLVED"


def test_completion_reports_a_charge_outside_the_rank_table(flow):
    cid, _q = flow.at("base", 4, "change")
    flow.say(cid, 4, "징계건명을 품위유지의무위반(그 밖의 비행사실)로 바꿔 주세요")
    flow.say(cid, 4, "계급은 상등병이 아니라 중사예요")
    flow.say(cid, 4, "없어요")
    flow.say(cid, 4, "징계의결요구로 할게요")
    r = _complete(flow, cid)
    assert _code(r) == (422, "MISMATCH_UNRESOLVED") and "별표 7" in r.json()["error"]["message"]
