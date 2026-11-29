"""질문별 추출(1차 규칙) 시험: AI 없이도 정형 값이 후보로 나오고, 확인 후에만 반영된다."""
from __future__ import annotations

from app.inference import extract as X
from tests.test_b2 import _add, _advance, _case_with_act, _patch
from tests.conftest import new_case


def _paths(text, item, ctx=None):
    return {c.path: c.value for c in X.rule_extract(text, X.SPECS[item], ctx or {})}


def test_rule_subject_and_acts():
    p = _paths("제3보병대대 병장 홍길동입니다.", "s01_subject")
    assert p == {"/subject/rank": "병장", "/subject/name": "홍길동", "/subject/unit": "제3보병대대"}
    p = _paths("2025년 3월 10일 부대 내 PX에서 노트북을 무단 사용했습니다.", "s01_acts")
    assert p["/acts/+1/date_exact"] == "2025-03-10" and p["/acts/+1/location"] == "부대 내 PX"


def test_rule_enums_with_negation():
    assert _paths("없습니다.", "s03_awards") == {"/case/award_status": "none"}
    assert _paths("표창을 받은 적이 있습니다.", "s03_awards") == {"/case/award_status": "exists"}
    assert _paths("변경 없습니다.", "s04_change") == {"/case/allegation_change": "none"}
    assert _paths("징계의결 불필요로 검토합니다.", "s04_decision")["/case/referral_decision"] == "not_required"


def test_rule_parties_multiple():
    p = _paths("당시 목격자 B가 있었고 피해자 A는 후임입니다.", "s02_parties")
    assert p["/parties/+1/alias"] == "목격자 B" and p["/parties/+1/relation"] == "목격자"
    assert p["/parties/+2/alias"] == "피해자 A" and p["/parties/+2/relation"] == "피해자"


def test_question_flow_via_chat_creates_two_parties(api):
    act, c = _case_with_act(api)
    _, c = _advance(api, c)
    msgs = api.post(f"/v1/cases/{c['id']}/messages", {"text": "당시 목격자 B가 있었고 피해자 A는 후임입니다.", "step": 2,
                                                       "guide_item": "s02_parties"}).json()["data"]
    card = next(m for m in msgs if m["type"] == "candidate_review")
    assert card["payload"]["guide_item"] == "s02_parties"
    assert api.get(f"/v1/cases/{c['id']}").json()["data"]["parties"] == []  # 확인 전 반영 없음
    c = api.get(f"/v1/cases/{c['id']}").json()["data"]
    r = api.post(f"/v1/cases/{c['id']}/candidates/{card['payload']['candidate_set_id']}/confirm",
                 {"expected_revision": c["revision"], "accepted_field_ids": [f["id"] for f in card["payload"]["fields"]]})
    assert r.status_code == 200, r.text
    parties = r.json()["data"]["case"]["parties"]
    assert sorted((p["fields"]["alias"]["value"], p["fields"]["relation"]["value"]) for p in parties) == [("목격자 B", "목격자"), ("피해자 A", "피해자")]
    g = api.get(f"/v1/cases/{c['id']}/steps/2").json()["data"]["guide"]
    item = next(i for i in g["items"] if i["id"] == "s02_parties")
    assert item["status"] != "done" and item["ready"]  # 입력은 있으나 "모두 입력했어요" 전에는 완료로 보지 않음


def test_follow_up_when_required_missing(api):
    c = new_case(api)
    msgs = api.post(f"/v1/cases/{c['id']}/messages", {"text": "병장 홍길동입니다.", "step": 1, "guide_item": "s01_subject"}).json()["data"]
    q = [m for m in msgs if m["type"] == "question"]
    assert q and "소속" in q[0]["payload"]["text"]


def test_narrative_whole_text_targets_single_act(api):
    act, c = _case_with_act(api)
    _, c = _advance(api, c)
    msgs = api.post(f"/v1/cases/{c['id']}/messages", {"text": "폭언의 구체적 표현을 확인하려 합니다.", "step": 2, "guide_item": "s02_narrative"}).json()["data"]
    card = next(m for m in msgs if m["type"] == "candidate_review")
    assert card["payload"]["fields"][0]["path"] == f"/acts/{act}/narrative"


def test_llm_quote_shape_guards():
    """평가 세트에서 실측된 Kanana 오탐 유형: 부정 문장을 관련자 표기로, 시간을 장소로 읽음."""
    from app.inference import extract as X
    ctx = {}
    t = "현장에 있던 사람은 없었습니다."
    assert X.from_llm_items(t, X.SPECS["s02_parties"], [{"field": "alias", "entity": "1", "quote": t}], ctx) == []
    t2 = "취침 시간에 휴대전화를 사용했습니다."
    got = X.from_llm_items(t2, X.SPECS["s01_acts"], [{"field": "location", "entity": "1", "quote": "취침 시간"}], ctx)
    assert got == []
    t3 = "당시 목격자 B가 있었고 피해자 A는 후임입니다."
    got = X.from_llm_items(t3, X.SPECS["s02_parties"], [{"field": "known", "entity": "1", "quote": "있었고"}], ctx)
    assert got == []
