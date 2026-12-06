"""지시문 처리 결과 보관소(P1, 2026-12-06 실측 뒤).

llama-cpp-python 0.3.38의 LlamaRAMCache는 보관하는 상태마다 scores 표 사본(줄 수 = 토큰 수, 최대 n_batch 512 × 어휘 수 × 4바이트)을
함께 두는데 한도(capacity_bytes)에는 세지 않는다. A.X 4.0 Light는 어휘 102,400개라 512토큰이 넘는 항목 하나가 200MiB를 더 쓴다
(실측: 한도 512MB인데 실제 1,420MB). 우리 호출은 그 표를 읽지 않으므로(logits_all=False, logprobs·logits_processor·stopping_criteria 없음)
한 줄만 남긴다(실측: 같은 출력, 277MB). 모델 없이 도는 시험만 둔다. 실제 모델 비교는 scripts/bench_cache.py.
"""
from __future__ import annotations

import inspect

import numpy as np
import pytest

pytest.importorskip("llama_cpp")

from llama_cpp import Llama  # noqa: E402
from llama_cpp.llama import LlamaState  # noqa: E402

from app.inference import kanana  # noqa: E402

VOCAB = 1000


def _state(rows: int = 512, size: int = 1000, fill: float = 1.0) -> LlamaState:
    return LlamaState(input_ids=np.arange(rows, dtype=np.intc), scores=np.full((rows, VOCAB), fill, dtype=np.single),
                      n_tokens=rows, llama_state=b"x" * size, llama_state_size=size, seed=7)


def test_stored_state_keeps_one_score_row_and_everything_else():
    c = kanana.prompt_cache(10_000)
    c[(1, 2, 3)] = _state()
    s = c[(1, 2, 3)]
    assert s.scores.shape == (1, VOCAB) and s.scores.dtype == np.single
    # 모델 상태·토큰·시드는 그대로(이것으로 앞부분 재사용이 된다)
    assert s.llama_state == b"x" * 1000 and s.llama_state_size == 1000 and s.n_tokens == 512 and s.seed == 7
    assert list(s.input_ids[:3]) == [0, 1, 2] and len(s.input_ids) == 512


@pytest.mark.parametrize("n_tokens", [1, 300, 512, 2000])
def test_restore_assignment_works_with_one_row(n_tokens):
    """Llama.load_state의 대입(self.scores[: n_tokens, :] = state.scores.copy())이 한 줄짜리 표로도 된다(토큰 수가 표 줄 수보다 커도)."""
    c = kanana.prompt_cache(10_000_000)
    c[(1,)] = _state(rows=min(n_tokens, 512))
    s = c[(1,)]
    table = np.zeros((512, VOCAB), dtype=np.single)  # logits_all=False일 때 표 줄 수는 n_batch
    table[:n_tokens, :] = s.scores.copy()
    rest = table[n_tokens:, :]
    rest[rest > 0] = 0.0
    assert table.shape == (512, VOCAB)


def test_capacity_now_matches_memory_and_old_entries_are_dropped():
    c = kanana.prompt_cache(2500)
    for k in (1, 2, 3):
        c[(k,)] = _state(size=1000)
    assert list(c.cache_state) == [(2,), (3,)]  # 한도를 넘으면 오래된 것부터
    real = sum(len(s.llama_state) + s.scores.nbytes for s in c.cache_state.values())
    assert real <= 2000 + 2 * VOCAB * 4  # 항목마다 상태 + 표 한 줄뿐


def test_longest_prefix_lookup_still_works():
    c = kanana.prompt_cache(10_000)
    c[(1, 2, 3)] = _state(size=10)
    c[(1, 2, 9, 9)] = _state(size=20)
    assert c[(1, 2, 3, 4, 5)].llama_state_size == 10 and (7, 7) not in c


def test_library_assumptions_still_hold():
    """이 보관 방식이 기대는 라이브러리 동작. 라이브러리 판이 바뀌어 이 시험이 깨지면 scripts/bench_cache.py로 출력이 같은지 다시 잰다."""
    assert inspect.signature(Llama.__init__).parameters["logits_all"].default is False  # 표를 채우지 않는 기본값
    assert "scores" in inspect.signature(LlamaState.__init__).parameters
    src = inspect.getsource(Llama.load_state)
    assert "state.scores" in src and "llama_state_set_data" in src  # 표는 그대로 덮어쓰고, 모델 상태는 따로 되돌린다


def test_adapter_uses_this_cache():
    assert "prompt_cache(" in inspect.getsource(kanana.KananaAdapter.__init__)
