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


def test_opening_model_loads_cpu_engines_first(monkeypatch, tmp_path):
    """(2026-12-13 Windows 실측) 설치본의 llama.cpp는 CPU 엔진을 동적으로 불러온다(GGML_BACKEND_DL). 의미 검색이 A.X보다 먼저
    모델을 열면(AI 모델이 없거나 뒤에서 아직 여는 중) 'no backends are loaded'로 실패하고, 실패를 삼켜 낱말 검색만 남았다.
    모델을 열기 전에 A.X와 같은 엔진 불러오기를 부른다."""
    import sys
    import types

    from app.inference import llm

    order = []
    monkeypatch.setattr(llm, "_load_cpu_backends", lambda: order.append("engines"))

    class FakeLlama:
        def __init__(self, **_k):
            order.append("model")

        def embed(self, _t, truncate=True):
            return [1.0, 0.0]

    monkeypatch.setitem(sys.modules, "llama_cpp", types.SimpleNamespace(Llama=FakeLlama))
    (tmp_path / "m.json").write_text(json.dumps({"file": "x.gguf", "model_id": "t", "source_revision": "r", "quantization": "q"}), "utf-8")
    s = S.SemanticSearch(tmp_path / "m.json", index_dir=tmp_path)
    s._vecs(["질문"])  # noqa: SLF001
    assert order == ["engines", "model"]


def test_byeolpyo_chunks_are_not_cut_at_40_rows():
    """(2026-12-02) 별표는 행이 많아도 모두 검색 조각으로 넣는다(조문 항은 40개까지)."""
    rows = [{"id": "t", "document_name": "훈령", "article_locator": "별표 1", "title": "양정기준", "chapter": "별표",
             "text": "\n".join(f"행 {i} — 감봉" for i in range(60))},
            {"id": "a", "document_name": "훈령", "article_locator": "제1조", "title": "목적", "chapter": "제1장",
             "text": "\n".join(f"① 항 {i}이다." for i in range(60))}]
    cs = S.chunks(rows)
    assert sum(1 for i, _t in cs if i == "t") == 60
    assert sum(1 for i, _t in cs if i == "a") <= 40


def test_verify_uses_cache(tmp_path, monkeypatch):
    import hashlib
    import json
    g = tmp_path / "e5.gguf"
    g.write_bytes(b"e5")
    man = tmp_path / "model-manifest.json"
    man.write_text(json.dumps({"file": "e5.gguf", "sha256": hashlib.sha256(b"e5").hexdigest()}), "utf-8")
    monkeypatch.setattr(S, "VERIFY_CACHE", tmp_path / "embed-verified.json")
    from app.inference import llm as K
    monkeypatch.setattr(K, "pinned", lambda _m, _role: True)  # 여기서는 확인값 캐시만 본다
    calls = []
    real = hashlib.sha256
    monkeypatch.setattr(K.hashlib, "sha256", lambda *a: calls.append(1) or real(*a))
    assert S._verify(man) and S._verify(man)
    assert len(calls) == 1
