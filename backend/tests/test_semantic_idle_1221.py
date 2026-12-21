"""의미 검색 모델 유휴 해제(2026-12-21): 쓰지 않으면 내리고 다음 계산 때 다시 올린다. 계산 중에는 내리지 않는다."""
import json
import sys
import threading
import time
import types

from app.inference import llm
from app.retrieval import idle as I
from app.retrieval import semantic as S


def _search(monkeypatch, tmp_path, idle, opened, closed, gate=None):
    monkeypatch.setattr(llm, "_load_cpu_backends", lambda: None)

    class FakeLlama:
        def __init__(self, **_k):
            opened.append(1)

        def embed(self, _t, truncate=True):
            if gate is not None:
                gate.wait(2)
            return [1.0, 0.0]

        def close(self):
            closed.append(1)

    monkeypatch.setitem(sys.modules, "llama_cpp", types.SimpleNamespace(Llama=FakeLlama))
    (tmp_path / "m.json").write_text(json.dumps({"file": "x.gguf", "model_id": "t", "source_revision": "r", "quantization": "q"}), "utf-8")
    return S.SemanticSearch(tmp_path / "m.json", index_dir=tmp_path, idle=idle)


def test_idle_embed_model_is_released_and_reopened(monkeypatch, tmp_path):
    opened, closed = [], []
    s = _search(monkeypatch, tmp_path, 0.15, opened, closed)
    v1 = s._vecs(["질문"])  # noqa: SLF001
    time.sleep(0.08)
    s._vecs(["질문"])  # noqa: SLF001 — 쓰는 동안에는 기한이 미뤄진다
    time.sleep(0.1)
    assert s.loaded() and not closed
    deadline = time.time() + 3
    while s.loaded() and time.time() < deadline:
        time.sleep(0.02)
    assert not s.loaded() and closed == [1]
    v2 = s._vecs(["질문"])  # noqa: SLF001 — 다음 계산에 다시 올린다
    assert s.loaded() and len(opened) == 2 and (v1 == v2).all()


def test_embed_model_is_not_released_while_computing(monkeypatch, tmp_path):
    opened, closed = [], []
    gate = threading.Event()
    gate.set()
    s = _search(monkeypatch, tmp_path, 0.05, opened, closed, gate)
    s._vecs(["질문"])  # noqa: SLF001
    gate.clear()
    t = threading.Thread(target=s._vecs, args=(["질문"],))  # noqa: SLF001
    t.start()
    time.sleep(0.3)  # 기한(0.05초)이 지나도 계산 중이면 내리지 않는다
    assert s.loaded() and not closed
    gate.set()
    t.join()
    assert s.loaded()


def test_no_idle_keeps_model_and_get_follows_ram(monkeypatch, tmp_path):
    opened, closed = [], []
    s = _search(monkeypatch, tmp_path, None, opened, closed)
    s._vecs(["질문"])  # noqa: SLF001
    time.sleep(0.1)
    assert s.loaded() and not closed
    from app.services import system
    monkeypatch.setattr(system, "_ram_gb", lambda: 31.6)
    assert I.roomy()
    monkeypatch.setattr(system, "_ram_gb", lambda: 15.8)
    assert not I.roomy()
