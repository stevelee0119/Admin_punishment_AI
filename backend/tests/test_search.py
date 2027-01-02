"""계획 4 Task 3: 근거 검색 누락 수정(2글자·띄어쓰기·별지 번호). 정답은 instr 전수 조회로 계산한다."""
from __future__ import annotations

from app.retrieval import knowledge as K
from app.retrieval.passages import ended
from tests.test_dialogue_engine import _db

ALL = 100000


def _truth(db, *terms) -> set:
    rows = db.q("SELECT id, effective_to, title || char(10) || text AS hay FROM source_articles")
    return {r["id"] for r in rows if not ended(r) and all(t in r["hay"] for t in terms)}  # 끝난 옛 판은 행위 때의 글을 볼 때만 쓴다


def _compact_truth(db, phrase) -> set:
    p = phrase.replace(" ", "")
    rows = db.q("SELECT id, effective_to, title || text AS hay FROM source_articles")
    return {r["id"] for r in rows if not ended(r) and p in "".join(r["hay"].split())}


def _ids(db, q):
    return {r["id"] for r in K.search(db, q, limit=ALL)}


def test_two_char_only_complete(api):
    db = _db(api)
    assert _ids(db, "징계") == _truth(db, "징계")


def test_short_terms_not_truncated(api):
    db = _db(api)
    assert _ids(db, "징계 의결") >= _truth(db, "징계", "의결")


def test_spacing_insensitive(api):
    db = _db(api)
    want = _compact_truth(db, "징계의결요구")
    assert want and _ids(db, "징계 의결 요구") >= want and _ids(db, "징계의결요구") >= want


def test_attachment_locator(api):
    db = _db(api)
    for q in ("별지 제1호", "별지1", "별지 1호서식"):
        assert K.search(db, q)[0]["article_locator"] == "별지 1", q


def test_short_results_ranked(api):
    db = _db(api)
    top = K.search(db, "징계", limit=5)
    assert all("징계" in r["title"] for r in top)


def test_special_chars_literal(api):
    db = _db(api)
    for q in ('"', "*", "%", "_", "\\", 'a"b', "징계*", "가" * 100):
        K.search(db, q)
    import pytest
    from app.domain.errors import ApiError
    with pytest.raises(ApiError):
        K.search(db, "가" * 101)


def test_migration_fills_compact_index(api):
    db = _db(api)
    n = db.q1("SELECT count(*) AS n FROM source_articles")["n"]
    assert db.q1("SELECT count(*) AS n FROM source_articles_compact_fts")["n"] == n


def test_locator_query_still_exact(api):
    db = _db(api)
    assert K.search(db, "징계령 제9조")[0]["article_locator"] == "제9조"
