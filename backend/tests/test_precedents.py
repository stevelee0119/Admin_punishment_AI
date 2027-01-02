"""참고 판례: 단계별로만 보이고, 원문 아님·확인 상태 표시, 판단에 쓰지 않음."""
import pytest

from app.retrieval import precedents as P

from .conftest import new_case
from .test_dialogue_engine import _db


@pytest.fixture
def db(api):
    return _db(api)


def test_every_precedent_has_required_fields_and_valid_steps(db):
    items = P.all_precedents(db)
    assert len(items) == 26
    assert len({p['id'] for p in items}) == 26
    for p in items:
        for k in ("id", "court", "case_no", "kind", "steps", "facts", "holding", "meaning", "verification"):
            assert p.get(k), (p.get("id"), k)
        assert p["kind"] in ("대법원", "하급심", "참고")
        assert set(p["steps"]) <= set(range(1, 11))
        assert p["review_state"] == "needs_confirmation"  # 자동 판정에 쓰지 않음


def test_step_mapping_and_order(db):
    s1 = [p["case_no"] for p in P.for_step(db, 1)]
    assert s1 == ["2021두56190", "2020누67188", "2024구합11292", "2015구합105604", "2025구합30223"]
    assert {"2023구합14591", "2021구합104534", "2024구합18514"} <= {p["case_no"] for p in P.for_step(db, 7)}
    s6 = P.for_step(db, 6)
    assert s6[0]["kind"] == "대법원" and s6[-1]["kind"] == "참고"
    assert "2016두33339" in [p["case_no"] for p in s6]
    assert P.for_step(db, 9) == []


def test_verification_records_material_and_appeal(db):
    p = next(p for p in P.all_precedents(db) if p["case_no"] == "2024구합205759")
    assert p["checked_against"].startswith("사용자 제공 판결 전문")  # 사이트명이 아니라 실제 대조 자료의 성격
    assert "국가법령정보센터" in next(x for x in P.all_precedents(db) if x["case_no"] == "2016두33339")["checked_against"]
    c = next(x for x in P.all_precedents(db) if x["case_no"] == "2025구합30359")
    assert "2026누107" in c["related"] and "강등처분 취소" in c["finality"]
    assert "심리불속행" in next(x for x in P.all_precedents(db) if x["case_no"] == "2020누67188")["related"]
    assert all(x["checked_against"] for x in P.all_precedents(db))  # 모두 대조 자료 기록
    assert "판단에 쓰지 않는다" in P.notice(db)
    # 항소심 2024누45049·상고심 2025두31595 모두 전문 대조(2026-12-05)
    p16 = next(x for x in P.all_precedents(db) if x["case_no"] == "2023구합14591")
    assert "2025두31595" in p16["related"] and "2024누45049" in p16["related"] and "미열람" not in p16["related"]
    assert "확정" in p16["finality"]
    # 1심 대조로 바로잡은 사실: 2015누40851의 원고는 주임원사, 감봉 3개월 → 항고 감경 1개월
    p26 = next(x for x in P.all_precedents(db) if x["case_no"] == "2015누40851")
    assert "주임원사" in p26["facts"] and "감봉 3개월" in p26["facts"] and "장교" not in p26["facts"]
    # 2022구합22752 선고일은 2023. 6. 22.
    assert "2023. 6. 22." in next(x for x in P.all_precedents(db) if x["case_no"] == "2023누11567")["related"]
    # 판결들이 인용만 했던 대법원 판결도 전문 대조 기록(군인 사안이 아님을 함께 적음)
    rel = " ".join(x["related"] for x in P.all_precedents(db))
    for no in ("85누841", "87누493", "93다29358", "2003두8210", "2011두20505", "2011두28783", "2016누5128"):
        assert no in rel, no
    assert "미대조" not in rel


def test_step_api_returns_precedents(api):
    c = new_case(api)
    r = api.get(f"/v1/cases/{c['id']}/steps/6").json()["data"]
    assert r["precedents"]["label"] == "참고 판례 · 이 사건 판단 아님"
    assert any(p["case_no"] == "2010두3909" for p in r["precedents"]["items"])


def test_question_answer_carries_precedents_outside_ai_sources(api):
    from tests.test_dialogue_qa import _new, ask
    c = _new(api)
    m = ask(api, c, "출석통지서가 늦게 가면 어떻게 돼?")
    a = next(x for x in m if x["type"] == "answer")["payload"]
    assert a["status"] == "cited"
    nos = [p["case_no"] for p in a["precedents"]["items"]]
    assert "2014구합125" in nos and len(nos) <= P.MAX_IN_ANSWER
    assert a["precedents"]["label"] == P.LABEL
    # 판례 요지는 AI 강조·설명의 근거 목록에 들어가지 않는다
    assert not any(str(s.get("id", "")).startswith("PREC-") for s in a["sources"])


def test_unrelated_question_has_no_precedents(db):
    assert P.for_question(db, "휴가는 며칠까지 줄 수 있어?") == []
    assert [p["case_no"] for p in P.for_question(db, "이중징계가 되나요?")] == ["2017구합102210", "2019구합10318"]


def test_added_1205_fill_empty_steps_and_questions(db):
    # 2·3단계(조사)에도 참고 판례가 보인다(2026-12-05 추가분)
    assert "2015구합105604" in [p["case_no"] for p in P.for_step(db, 2)]
    s3 = [p["case_no"] for p in P.for_step(db, 3)]
    assert {"2024구합14942", "2017두47472", "66누168"} <= set(s3)
    assert P.for_step(db, 3)[-1]["kind"] == "참고"  # 공무원 사안은 뒤에
    assert "2023누11567" in [p["case_no"] for p in P.for_question(db, "무기명 투표를 나눠서 해도 되나요?")]
    assert "2024구합14942" in [p["case_no"] for p in P.for_question(db, "불송치 결정이 났는데 징계할 수 있나요?")]
    assert "2015누40851" in [p["case_no"] for p in P.for_question(db, "양정기준보다 과중한 처분은 비례원칙 위반인가요?")]
    assert "2025구합30223" in [p["case_no"] for p in P.for_question(db, "파견 간 병사는 누가 징계권자인가요?")]
