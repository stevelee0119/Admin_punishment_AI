"""의미 검색 혼합(RAG 개선안 C). 실제 모델 대신 가짜 벡터로 합치기 규칙만 시험한다. 가상 질문만."""
from __future__ import annotations

import json

import pytest

from app.retrieval import answer as A
from app.retrieval import semantic as S
from tests.test_answer_sources import _db


def _keys(src):
    return [f"{s['doc_id']}:{s['article_locator']}" for s in src]


def _fixed(target_id: str, sim: float):
    """target 조문에만 sim, 나머지는 0.5인 가짜 의미 검색."""
    def f(_q, rows):
        return {r["id"]: (sim if r["id"] == target_id else 0.5) for r in rows}
    return f


def _id(db, key):
    doc, loc = key.split(":")
    return next(r["id"] for r in A.legal_rows(db) if r["doc_id"] == doc and r["article_locator"] == loc)


def test_semantic_adds_one_article_after_top_two_lexical(api):
    db = _db(api)
    q = "출석통지서는 언제까지 보내야 하나요?"
    lex = _keys(A.find_sources(db, q))
    got = _keys(A.find_sources(db, q, semantic=_fixed(_id(db, "LAW_MSB:제35조"), 0.9)))
    assert got[:2] == lex[:2] and got[2] == "LAW_MSB:제35조"


def test_low_similarity_is_not_added(api):
    db = _db(api)
    q = "출석통지서는 언제까지 보내야 하나요?"
    assert _keys(A.find_sources(db, q, semantic=_fixed(_id(db, "LAW_MSB:제35조"), 0.79))) == _keys(A.find_sources(db, q))


def test_semantic_only_needs_higher_similarity(api):
    db = _db(api)
    q = "항고하면서 변호인을 쓸 수 있나요?"
    assert A.find_sources(db, q) == []
    assert A.find_sources(db, q, semantic=_fixed(_id(db, "DEC_MDD:제27조"), 0.82)) == []
    assert _keys(A.find_sources(db, q, semantic=_fixed(_id(db, "DEC_MDD:제27조"), 0.86))) == ["DEC_MDD:제27조"]


def test_no_keywords_no_semantic(api):
    called = []
    assert A.find_sources(_db(api), "음…?", semantic=lambda q, r: called.append(q) or {}) == [] and not called


def test_semantic_failure_falls_back_to_lexical(api):
    db = _db(api)
    q = "출석통지서는 언제까지 보내야 하나요?"
    def boom(_q, _r):
        raise RuntimeError("model error")
    assert _keys(A.find_sources(db, q, semantic=boom)) == _keys(A.find_sources(db, q))


def test_search_object_uses_index_and_embeds_missing_chunks(api, tmp_path):
    db = _db(api)
    rows = [r for r in A.legal_rows(db) if r["chapter"] != "별표"][:3]  # 조각이 적은 조문(색인에 없는 조각은 MISSING_MAX까지만 계산)
    cs = S.chunks(rows)
    import numpy as np
    np.save(tmp_path / "vectors.npy", np.ones((1, 4), dtype="float16"))
    (tmp_path / "index.json").write_text(json.dumps({"model_sha256": "x", "keys": [S.text_key(cs[0][1])]}), "utf-8")
    seen = []

    def embed(texts):
        seen.extend(texts)
        return [[1.0, 0, 0, 0] for _ in texts]
    s = S.SemanticSearch(None, index_dir=tmp_path, embed=embed)
    sims = s("질문", rows)
    assert set(sims) == {r["id"] for r in rows}
    assert all(t.startswith(S.PASSAGE_PREFIX) for t in seen[:-1]) and seen[-1].startswith(S.QUERY_PREFIX)
    assert S.PASSAGE_PREFIX + cs[0][1] not in seen  # 색인에 있는 조각은 다시 계산하지 않는다


def test_get_is_off_without_manifest(monkeypatch):
    monkeypatch.setattr(S, "_CHECKED", False)
    monkeypatch.setattr(S, "_INSTANCE", None)
    monkeypatch.delenv("DA_EMBED_MANIFEST", raising=False)
    assert S.get() is None


@pytest.mark.skipif(not (S.Path(__file__).resolve().parents[2] / "models/e5/model-manifest.json").exists(), reason="e5 모델 없음(미실시)")
def test_real_model_finds_paraphrase(api):
    sem = S.SemanticSearch(S.Path(__file__).resolve().parents[2] / "models/e5/model-manifest.json")
    assert "DEC_MDD:제27조" in _keys(A.find_sources(_db(api), "항고하면서 변호인을 쓸 수 있나요?", semantic=sem))
