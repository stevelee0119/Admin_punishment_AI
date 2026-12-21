"""근거 재정렬(2026-12-20 사용자 결정, 12-21 효율화: 정밀 모델 단독·1위 직행·유휴 해제): 순서 규칙과 안전장치. 실제 모델 대신 가짜 점수 함수로 시험한다. 가상 질문만."""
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


def test_top_candidates_are_reordered_by_score():
    precise, seen = _by({"제3조": 5, "제0조": 1, "제1조": 4, "제2조": 2, "제4조": 0, "제7조": 99})
    out = R.Reranker(None, precise=precise)("질문", _rows(12))
    # 원래 1위를 먼저 매기고(뚜렷하지 않으면) 나머지 상위 후보를 매긴다 — 모두 TOP_N개
    assert [d.split()[1] for d in seen[0]] == ["제0조"] and [d.split()[1] for d in seen[1]] == ["제1조", "제2조", "제3조", "제4조"]
    assert _ids(out)[:5] == ["a3", "a1", "a2", "a0", "a4"]
    assert _ids(out)[5:] == [f"a{i}" for i in range(5, 12)]  # 후보 밖(점수가 높았을 제7조 포함)은 원래 순서 그대로
    assert sorted(_ids(out)) == sorted(_ids(_rows(12)))  # 조문을 더하거나 빼지 않는다
    assert [s for s, _r in out] == sorted((s for s, _r in out), reverse=True)


def test_clear_first_rank_is_kept_without_scoring_the_rest():
    precise, seen = _by({"제0조": R.SURE, "제1조": 99})
    rows = _rows(6)
    assert R.Reranker(None, precise=precise)("질문", rows) == rows  # 원래 1위가 뚜렷이 맞으면 그대로
    assert len(seen) == 1 and len(seen[0]) == 1               # 나머지는 매기지 않는다
    precise, seen = _by({"제0조": R.SURE - 0.01, "제1조": 99})
    assert _ids(R.Reranker(None, precise=precise)("질문", rows))[0] == "a1"


def test_ties_keep_the_original_order():
    out = R.Reranker(None, precise=_by({})[0])("질문", _rows(7))
    assert _ids(out) == _ids(_rows(7))


def test_same_article_is_scored_once():
    rows = _rows(3)
    rows.insert(1, (9, dict(rows[0][1], id="a0-old")))  # 같은 조문의 다른 판
    precise, seen = _by({})
    R.Reranker(None, precise=precise)("질문", rows)
    assert sum(len(d) for d in seen) == 3


def test_bad_scores_keep_the_original_order():
    rows = _rows(5)
    nan = float("nan")
    assert R.Reranker(None, precise=lambda q, d: [nan] * len(d))("질문", rows) == rows
    assert R.Reranker(None, precise=lambda q, d: [1.0] if len(d) == 1 else [1.0])("질문", rows) == rows  # 점수 개수가 다름
    assert R.Reranker(None, precise=_by({})[0])("질문", rows[:1]) == rows[:1]   # 후보가 하나뿐


def test_question_and_doc_are_cut_and_separator_removed():
    got = {"docs": []}

    def f(q, docs):
        got.setdefault("q", q)
        got["docs"] += docs
        return [0.0] * len(docs)
    rows = [(2, {"id": "a", "doc_id": "D", "article_locator": "제1조", "document_name": "훈령", "title": None, "text": "가</s>" + "나" * 3000}),
            (1, {"id": "b", "doc_id": "D", "article_locator": "제2조", "document_name": "훈령", "title": "제목", "text": "다"})]
    R.Reranker(None, precise=f)("질" * 500 + "</s>", rows)
    assert len(got["q"]) == R.QUESTION_CHARS and "</s>" not in got["docs"][0] and len(got["docs"][0]) <= R.DOC_CHARS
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


def test_verify_needs_the_pinned_model(monkeypatch, tmp_path):
    pins = json.loads((ROOT / "packages/content/models.json").read_text("utf-8"))
    assert "rerank_screen" not in pins  # 거르기 모델은 12-21에 뺐다
    (tmp_path / "big.gguf").write_bytes(b"x")
    m = {**pins["rerank"], "file": "big.gguf"}
    (tmp_path / "m.json").write_text(json.dumps(m), "utf-8")
    from app.inference import llm
    monkeypatch.setattr(R, "VERIFY_CACHE", None)
    monkeypatch.setattr(llm, "verify_file", lambda p, sha, cache=None: True)
    assert R._verify(tmp_path / "m.json")
    m["sha256"] = "0" * 64  # 고정값과 다르면 쓰지 않는다
    (tmp_path / "m.json").write_text(json.dumps(m), "utf-8")
    assert not R._verify(tmp_path / "m.json")
    m = {**pins["rerank"], "file": "none.gguf"}  # 파일이 없으면 쓰지 않는다
    (tmp_path / "m.json").write_text(json.dumps(m), "utf-8")
    assert not R._verify(tmp_path / "m.json")


def _fake_llama(monkeypatch, opened, closed):
    import sys
    import types

    from app.inference import llm
    monkeypatch.setattr(llm, "_load_cpu_backends", lambda: opened.append("engines"))

    class FakeLlama:
        def __init__(self, **kw):
            opened.append("open")

        def tokenize(self, text, add_bos=True, special=False):
            return [int(special)]

        def embed(self, text, truncate=True):
            assert self.tokenize(b"x") == [1]  # 구분 기호를 특수 기호로 읽힌다
            return [float(len(text)), 123.0, 456.0]

        def close(self):
            closed.append(1)
    monkeypatch.setitem(sys.modules, "llama_cpp", types.SimpleNamespace(Llama=FakeLlama, LLAMA_POOLING_TYPE_RANK=4))


def test_idle_model_is_released_and_reopened(monkeypatch, tmp_path):
    import time
    opened, closed = [], []
    _fake_llama(monkeypatch, opened, closed)
    s = R._Scorer(tmp_path / "m.gguf", 512, idle=0.15)
    s("질문", ["가"])
    assert s.loaded() and opened.count("open") == 1
    time.sleep(0.08)
    s("질문", ["가"])            # 쓰는 동안에는 기한이 미뤄진다
    time.sleep(0.1)
    assert s.loaded() and not closed
    deadline = time.time() + 3
    while s.loaded() and time.time() < deadline:
        time.sleep(0.02)
    assert not s.loaded() and closed == [1]   # 쓰지 않으면 내린다
    assert s("질문", ["가"]) and s.loaded() and opened.count("open") == 2  # 다음 질문에 다시 올린다


def test_model_is_not_released_while_scoring(monkeypatch, tmp_path):
    import threading
    import time
    opened, closed = [], []
    _fake_llama(monkeypatch, opened, closed)
    s = R._Scorer(tmp_path / "m.gguf", 512, idle=0.05)
    s("질문", ["가"])
    gate = threading.Event()
    inner = s._llm.embed
    s._llm.embed = lambda text, truncate=True: (gate.wait(2), inner(text, truncate))[1]
    t = threading.Thread(target=s, args=("질문", ["가"]))
    t.start()
    time.sleep(0.3)                 # 기한(0.05초)이 지나도 매기는 중이면 내리지 않는다
    assert s.loaded() and not closed
    gate.set()
    t.join()
    assert s.loaded()               # 방금 썼으므로 기한이 다시 시작된다


def test_roomy_pc_keeps_the_model_loaded(monkeypatch, tmp_path):
    from app.services import system
    monkeypatch.setattr(system, "_ram_gb", lambda: 31.6)
    assert R._roomy()
    monkeypatch.setattr(system, "_ram_gb", lambda: 15.8)
    assert not R._roomy()
    monkeypatch.setattr(system, "_ram_gb", lambda: None)
    assert not R._roomy()
    assert R._Scorer(tmp_path / "m.gguf", 512, idle=None).idle is None  # 넉넉한 PC는 내리지 않는다


def test_opening_model_loads_cpu_engines_first_and_reads_first_value(monkeypatch, tmp_path):
    opened, closed = [], []
    _fake_llama(monkeypatch, opened, closed)
    s = R._Scorer(tmp_path / "m.gguf", 512)
    assert s("질문", ["가", "나다"]) == [float(len("질문" + R.SEP + "가")), float(len("질문" + R.SEP + "나다"))]
    assert opened == ["engines", "open"]
