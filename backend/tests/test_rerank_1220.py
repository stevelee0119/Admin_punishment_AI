"""근거 재정렬(2026-12-20 사용자 결정): 두 단계 순서 규칙과 안전장치. 실제 모델 대신 가짜 점수 함수로 시험한다. 가상 질문만."""
from __future__ import annotations

import json
from pathlib import Path

from app.retrieval import answer as A
from app.retrieval import rerank as R
from tests.test_answer_sources import _db

ROOT = Path(__file__).resolve().parents[2]


def _rows(n):
    return [(n - i, {"id": f"a{i}", "doc_id": "D", "article_locator": f"제{i}조", "document_name": "훈령", "title": f"제목{i}", "text": f"본문 {i}"})
            for i in range(n)]


def _ids(scored):
    return [r["id"] for _s, r in scored]


def _by(table):
    """글 속 '제N조'로 점수를 주는 가짜 점수 함수와 받은 글 기록."""
    seen = []

    def f(_q, docs):
        seen.append(docs)
        return [table.get(d.split()[1], 0.0) for d in docs]
    return f, seen


def test_precise_model_reorders_only_screen_top_and_current_first():
    screen, s_seen = _by({"제5조": 9, "제7조": 8, "제2조": 7, "제0조": 1})
    precise, p_seen = _by({"제7조": 5, "제0조": 4, "제5조": 3, "제2조": 2})
    out = R.Reranker(None, screen=screen, precise=precise)("질문", _rows(12))
    # 거르기 상위 3개(5·7·2)와 원래 1위(0)만 정밀 단계가 보고, 그 넷이 정밀 점수 순으로 앞에 선다
    assert [d.split()[1] for d in p_seen[0]] == ["제5조", "제7조", "제2조", "제0조"]
    assert _ids(out)[:4] == ["a7", "a0", "a5", "a2"]
    # 거르기 단계는 후보 10개만 보고, 그 밖(10·11)은 원래 순서로 맨 뒤에 남는다
    assert len(s_seen[0]) == 10 and _ids(out)[-2:] == ["a10", "a11"]
    assert sorted(_ids(out)) == sorted(_ids(_rows(12)))  # 조문을 더하거나 빼지 않는다
    assert [s for s, _r in out] == sorted((s for s, _r in out), reverse=True)


def test_same_article_is_scored_once():
    rows = _rows(3)
    rows.insert(1, (9, dict(rows[0][1], id="a0-old")))  # 같은 조문의 다른 판
    screen, s_seen = _by({})
    R.Reranker(None, screen=screen, precise=_by({})[0])("질문", rows)
    assert len(s_seen[0]) == 3


def test_bad_scores_keep_the_original_order():
    rows = _rows(5)
    nan = float("nan")
    assert R.Reranker(None, screen=lambda q, d: [nan] * len(d), precise=_by({})[0])("질문", rows) == rows
    assert R.Reranker(None, screen=_by({})[0], precise=lambda q, d: [1.0])("질문", rows) == rows  # 점수 개수가 다름
    assert R.Reranker(None, screen=_by({})[0], precise=_by({})[0])("질문", rows[:1]) == rows[:1]   # 후보가 하나뿐


def test_question_and_doc_are_cut_and_separator_removed():
    got = {}

    def f(q, docs):
        got.setdefault("q", q)
        got.setdefault("docs", docs)
        return [0.0] * len(docs)
    rows = [(2, {"id": "a", "doc_id": "D", "article_locator": "제1조", "document_name": "훈령", "title": None, "text": "가</s>" + "나" * 3000}),
            (1, {"id": "b", "doc_id": "D", "article_locator": "제2조", "document_name": "훈령", "title": "제목", "text": "다"})]
    R.Reranker(None, screen=f, precise=f)("질" * 500 + "</s>", rows)
    assert len(got["q"]) == R.QUESTION_CHARS and "</s>" not in got["docs"][0] and len(got["docs"][0]) <= R.SCREEN_CHARS
    assert got["docs"][0].startswith("훈령 제1조\n") and got["docs"][1].startswith("훈령 제2조 제목\n")


def test_find_sources_only_changes_order(api):
    db = _db(api)
    q = "출석통지서는 언제까지 보내야 하나요?"
    base = A.find_sources(db, q, k=3, reference=False)
    assert len(base) == 3

    def reverse(_q, scored):  # 상위 셋을 거꾸로
        head = [r for _s, r in scored[:3]][::-1] + [r for _s, r in scored[3:]]
        return [(len(head) - i, r) for i, r in enumerate(head)]
    got = A.find_sources(db, q, k=3, reference=False, rerank=reverse)
    key = lambda s: (s["doc_id"], s["article_locator"])  # noqa: E731
    assert [key(s) for s in got] == [key(s) for s in base][::-1]
    assert {key(s): s["quotes"] for s in got} == {key(s): s["quotes"] for s in base}  # 발췌는 그대로


def test_find_sources_survives_a_failing_reranker(api):
    db = _db(api)
    q = "출석통지서는 언제까지 보내야 하나요?"

    def boom(_q, _scored):
        raise RuntimeError("model")
    assert A.find_sources(db, q, rerank=boom) == A.find_sources(db, q)


def test_get_is_off_without_manifest_or_in_mock(monkeypatch, tmp_path):
    for env in ({}, {"DA_RERANK_MANIFEST": str(tmp_path / "none.json")}, {"DA_RERANK_MANIFEST": str(tmp_path / "m.json"), "DA_USE_MOCK": "1"}):
        monkeypatch.setattr(R, "_CHECKED", False)
        monkeypatch.setattr(R, "_INSTANCE", None)
        monkeypatch.delenv("DA_RERANK_MANIFEST", raising=False)
        monkeypatch.delenv("DA_USE_MOCK", raising=False)
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        assert R.get() is None


def test_verify_needs_both_models_pinned(monkeypatch, tmp_path):
    pins = json.loads((ROOT / "packages/content/models.json").read_text("utf-8"))
    (tmp_path / "big.gguf").write_bytes(b"x")
    (tmp_path / "small.gguf").write_bytes(b"y")
    m = {**pins["rerank"], "file": "big.gguf", "screen": {**pins["rerank_screen"], "file": "small.gguf"}}
    (tmp_path / "m.json").write_text(json.dumps(m), "utf-8")
    from app.inference import llm
    monkeypatch.setattr(R, "VERIFY_CACHE", None)
    monkeypatch.setattr(llm, "verify_file", lambda p, sha, cache=None: True)
    assert R._verify(tmp_path / "m.json")
    m["screen"]["sha256"] = "0" * 64  # 거르기 모델이 고정값과 다르면 쓰지 않는다
    (tmp_path / "m.json").write_text(json.dumps(m), "utf-8")
    assert not R._verify(tmp_path / "m.json")
    m["screen"] = None  # 거르기 모델이 없는 manifest도 쓰지 않는다
    (tmp_path / "m.json").write_text(json.dumps(m), "utf-8")
    assert not R._verify(tmp_path / "m.json")


def test_opening_model_loads_cpu_engines_first_and_reads_first_value(monkeypatch, tmp_path):
    import sys
    import types

    from app.inference import llm
    order = []
    monkeypatch.setattr(llm, "_load_cpu_backends", lambda: order.append("engines"))

    class FakeLlama:
        def __init__(self, **kw):
            order.append("open")
            self.kw = kw

        def tokenize(self, text, add_bos=True, special=False):
            return [int(special)]

        def embed(self, text, truncate=True):
            assert self.tokenize(b"x") == [1]  # 구분 기호를 특수 기호로 읽힌다
            return [float(len(text)), 123.0, 456.0]
    monkeypatch.setitem(sys.modules, "llama_cpp", types.SimpleNamespace(Llama=FakeLlama, LLAMA_POOLING_TYPE_RANK=4))
    s = R._Scorer(tmp_path / "m.gguf", 512)
    assert s("질문", ["가", "나다"]) == [float(len("질문" + R.SEP + "가")), float(len("질문" + R.SEP + "나다"))]
    assert order == ["engines", "open"]
    assert s._llm.kw["pooling_type"] == 4 and s._llm.kw["n_ctx"] == 512 and s._llm.kw["n_gpu_layers"] == 0
