"""계획 5 Task 1: 답변 근거 검색(조문 상위 3개·관련 항 발췌)."""
from __future__ import annotations

from app.retrieval import answer as A
from tests.test_dialogue_engine import _db

LEGAL = {"LAW_MPA", "DEC_MDD", "RUL_MDD", "ADM_3084"}


def test_keywords_strip_endings():
    k = A.keywords("출석통지서는 언제까지 보내야 하나요?")
    assert "출석통지서" in k and "언제" not in k and "하나요" not in k


def test_sources_for_notice(api):
    s = A.find_sources(_db(api), "출석통지서는 언제까지 보내야 하나요?")
    hit = [x for x in s if x["doc_id"] == "DEC_MDD" and x["article_locator"] == "제9조"]
    assert hit and any("3일 전" in q for q in hit[0]["quotes"])


def test_excludes_civilian_chapter_and_refs(api):
    db = _db(api)
    for q in ("징계위원회는 몇 명으로 구성되나요?", "징계양정 기준이 있나요?", "항고는 어떻게 하나요?"):
        for x in A.find_sources(db, q):
            assert x["doc_id"] in LEGAL and x.get("chapter") != "제4장 군무원징계", (q, x["doc_id"], x["article_locator"])


def test_no_keywords_no_sources(api):
    assert A.find_sources(_db(api), "음…?") == []


def test_sources_special_chars(api):
    db = _db(api)
    for q in ('"', "%", "*", "징계 % 시효 *", "가" * 100):
        A.find_sources(db, q)
