"""계획 5 Task 1: 답변 근거 검색(조문 상위 3개·관련 항 발췌)."""
from __future__ import annotations

from app.retrieval import answer as A
from app.retrieval import passages
from tests.test_dialogue_engine import _db

LEGAL = {"LAW_MPA", "DEC_MDD", "RUL_MDD", "ADM_3084"}


def test_keywords_strip_endings():
    k = passages.keywords("출석통지서는 언제까지 보내야 하나요?")
    assert "출석통지서" in k and "언제" not in k and "하나요" not in k


def test_sources_for_notice(api):
    s = A.find_sources(_db(api), "출석통지서는 언제까지 보내야 하나요?")
    hit = [x for x in s if x["doc_id"] == "DEC_MDD" and x["article_locator"] == "제9조"]
    assert hit and any("3일 전" in q for q in hit[0]["quotes"])


def test_excludes_civilian_chapter_and_refs(api):
    """근거는 법령·훈령 조문만. 편람(참고자료)은 맨 뒤 하나만, 참고자료 표시를 달고(2026-12-02 사용자 의견). 예규·통계는 쓰지 않는다."""
    db = _db(api)
    for q in ("징계위원회는 몇 명으로 구성되나요?", "징계양정 기준이 있나요?", "항고는 어떻게 하나요?"):
        src = A.find_sources(db, q)
        legal = [x for x in src if not x.get("reference")]
        refs = [x for x in src if x.get("reference")]
        assert legal and len(refs) <= 1 and src[: len(legal)] == legal
        for x in legal:
            assert x["doc_id"] in LEGAL and x.get("chapter") != "제4장 군무원징계", (q, x["doc_id"], x["article_locator"])
        for x in refs:
            assert x["doc_id"] == passages.REFERENCE_DOC and "참고자료" in x["reference_label"] and "근거 법령 아님" in x["reference_label"]


def test_manual_reference_appended_after_legal(api):
    db = _db(api)
    q = "징계위원회는 몇 명으로 구성하나요?"
    with_ref = A.find_sources(db, q)
    without = A.find_sources(db, q, reference=False)
    assert with_ref[: len(without)] == without and len(without) == 3  # 법령 근거 3개를 그대로 두고
    assert with_ref[-1]["reference"] and with_ref[-1]["doc_id"] == "REF_MPM2022"  # 편람은 그 뒤에
    assert all(x["document_kind"] for x in with_ref)


def test_manual_never_answers_alone(api):
    db = _db(api)
    # 편람에만 있는 국가공무원 용어(직위해제)는 법령 근거가 없으면 편람으로도 답하지 않는다(보류)
    assert A.find_sources(db, "직위해제는 무엇인가요?") == []


def test_no_keywords_no_sources(api):
    assert A.find_sources(_db(api), "음…?") == []


def test_sources_special_chars(api):
    db = _db(api)
    for q in ('"', "%", "*", "징계 % 시효 *", "가" * 100):
        A.find_sources(db, q)
