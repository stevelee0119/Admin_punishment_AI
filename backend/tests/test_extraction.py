"""질문별 추출(1차 규칙) 시험: AI 없이도 정형 값이 후보로 나오고, 확인 후에만 반영된다."""
from __future__ import annotations

from app.inference import extract as X
from app.inference import extract_dates
from app.inference import extract_fields
from tests.test_b2 import _add, _advance, _case_with_act, _patch
from tests.conftest import new_case


def _paths(text, item, ctx=None):
    return {c.path: c.value for c in X.rule_extract(text, extract_fields.SPECS[item], ctx or {})}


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
    got = {f["path"]: f["proposed_value"] for f in card["payload"]["fields"]}
    pairs = sorted((got[f"/parties/+{n}/alias"], got[f"/parties/+{n}/relation"]) for n in (1, 2))
    assert pairs == [("목격자 B", "목격자"), ("피해자 A", "피해자")]
    c = api.get(f"/v1/cases/{c['id']}").json()["data"]
    for alias, relation in pairs:  # 읽은 값을 사건 정보에 넣는다(관련자 둘)
        pid, c = _add(api, c, "related_party")
        c = _patch(api, c, [{"path": f"/parties/{pid}/alias", "value": alias}, {"path": f"/parties/{pid}/relation", "value": relation}])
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
    """평가 세트에서 실측된 AI 오탐 유형(당시 Kanana): 부정 문장을 관련자 표기로, 시간을 장소로 읽음."""
    from app.inference import extract as X
    ctx = {}
    t = "현장에 있던 사람은 없었습니다."
    assert X.from_llm_items(t, extract_fields.SPECS["s02_parties"], [{"field": "alias", "entity": "1", "quote": t}], ctx) == []
    t2 = "취침 시간에 휴대전화를 사용했습니다."
    got = X.from_llm_items(t2, extract_fields.SPECS["s01_acts"], [{"field": "location", "entity": "1", "quote": "취침 시간"}], ctx)
    assert got == []
    t3 = "당시 목격자 B가 있었고 피해자 A는 후임입니다."
    got = X.from_llm_items(t3, extract_fields.SPECS["s02_parties"], [{"field": "known", "entity": "1", "quote": "있었고"}], ctx)
    assert got == []


def test_clause_split_rules_do_not_split_nouns():
    """'~고/~며' 연결 어미로만 절을 나눈다. 명사 '항고·보고'에서는 나누지 않는다."""
    from app.inference import extract as X
    from app.services.evidence import _valid_candidate
    t = "군기교육 10일 처분을 마쳤고 항고 기간이 남아 있습니다."
    got = {c.path: c.value for c in X.rule_extract(t, extract_fields.SPECS["s10_result"], {}) if _valid_candidate(t, c)}
    assert got == {"/case/remaining_procedures": "항고 기간이 남아 있습니다", "/case/result_summary": "군기교육 10일 처분을 마쳤고"}
    t = "2026년 12월 10일 14시에 개최했고 심의대상자는 출석해 진술했으며 사실을 모두 인정했습니다."
    got = {c.path: c.value for c in X.rule_extract(t, extract_fields.SPECS["s06_record"], {}) if _valid_candidate(t, c)}
    assert got["/case/participation"] == "심의대상자는 출석해 진술했으며"
    assert X._is_connective("마쳤고") and X._is_connective("있고") and not X._is_connective("항고") and not X._is_connective("보고")


def test_rank_particle_not_read_as_name():
    from app.inference import extract as X
    t = "대상자는 김가상 상병이고 소속은 제12보병대대입니다."
    assert "/subject/name" not in {c.path for c in X.rule_extract(t, extract_fields.SPECS["s01_subject"], {})}, t
    # '이름은 …'으로 밝혀 말하면 성명으로 읽는다(조사 '이고'는 빼고). 계급의 조사도 성명이 아님(2026-12-02)
    got = {c.path: c.value for c in X.rule_extract("이름은 최가상이고 계급은 이병입니다.", extract_fields.SPECS["s01_subject"], {})}
    assert got["/subject/name"] == "최가상" and got["/subject/rank"] == "이등병"  # 줄임말은 정식 명칭으로
    got = {c.path: c.value for c in X.rule_extract("병장 이가상입니다.", extract_fields.SPECS["s01_subject"], {})}
    assert got["/subject/name"] == "이가상"


def test_date_formats_extracted_and_validated(api):
    """사용자 보고(2026-11-30): '2026. 11. 3.' 등 점 표기 날짜가 검증에서 버려지던 결함."""
    from app.inference import extract as X
    for t, v in (("2026. 11. 3. 생활관", "2026-11-03"), ("2026.11.3 생활관", "2026-11-03"), ("26. 11. 3. 생활관", "2026-11-03"),
                 ("26년 11월 3일", "2026-11-03"), ("2026/11/03", "2026-11-03")):
        assert extract_dates.find_dates(t)[0].value == v, t
    # 연도 생략은 추정하지 않는다(사용자 결정 2026-11-30): 값 없이 표시만
    for t in ("11월 3일", "12월 25일"):
        assert extract_dates.find_dates(t) == [] and extract_dates.find_dates(t, known_only=False)[0].value is None
    c = api.post("/v1/cases").json()["data"]
    for text, want in (("2026. 11. 3. 생활관에서 폭언함", {"date_exact": "2026-11-03", "location": "생활관", "date_mode": "exact"}),
                       ("2026년 11월 1일부터 11월 20일까지 근무지를 이탈함", {"date_start": "2026-11-01", "date_end": "2026-11-20", "date_mode": "range"}),
                       ("2026년 11월 초 생활관에서 폭언", {"date_mode": "free_text", "date_text": "2026년 11월 초"})):
        ms = api.post(f"/v1/cases/{c['id']}/messages", {"text": text, "step": 1, "guide_item": "s01_acts"}).json()["data"]
        cr = [m for m in ms if m["type"] == "candidate_review"][0]["payload"]["fields"]
        got = {f["path"].rsplit("/", 1)[1]: f["proposed_value"] for f in cr}
        assert all(got.get(k) == v for k, v in want.items()), (text, got)
