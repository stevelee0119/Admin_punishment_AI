"""지시문 처리 결과 보관 방식 비교(P1, 2026-12-06). 실제 모델로 잰다.

방식: thin(현행 kanana.prompt_cache: scores 표 한 줄만 보관) / orig(llama-cpp-python LlamaRAMCache 그대로) / none(보관 없음).
지시문을 오가며 부를 때(추출 → 문장 고르기 → 설명 → 추출로 복귀) 호출 시간, 보관소의 실제 메모리, 프로세스 최대 메모리,
출력 글의 확인값(sha)을 적는다. thin과 orig의 확인값이 같아야 한다(같은 출력).

사용: backend/.venv/bin/python -I scripts/bench_cache.py <thin|orig|none> [--manifest models/ax4/model-manifest.json]
      세 방식을 차례로 따로 실행해 비교한다(한 프로세스에서 모델을 여러 번 올리지 않는다). 문장은 모두 가상.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import resource
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.dialogue import qa  # noqa: E402
from app.inference import explainer, kanana  # noqa: E402

EVIDENCE = "\n".join(f"[{i}] 징계위원회는 징계심의대상자에게 충분한 진술 기회를 주어야 하며 출석통지서는 개최일 3일 전까지 도달하여야 한다." * 3
                     for i in range(1, 14))
CALLS = [
    ("추출", kanana.SYSTEM_PROMPT, "병장 이가상이 2026년 12월 1일 행정반에서 후임을 때렸어요."),
    ("추출(같은 지시문)", kanana.SYSTEM_PROMPT, "상병 박가상이 생활관에서 욕을 했대요."),
    ("문장 고르기", qa.SELECT_SYSTEM, "[질문]\n출석통지는 언제까지 해야 하나요?\n\n[근거 문장]\n" + EVIDENCE),
    ("설명", explainer.SYSTEM, "[근거]\n" + EVIDENCE + "\n\n[질문]\n출석통지는 언제까지 해야 하나요?"),
    ("추출로 복귀", kanana.SYSTEM_PROMPT, "하사 김가상이 2026년 12월 3일 음주운전을 했습니다."),
    ("문장 고르기로 복귀", qa.SELECT_SYSTEM, "[질문]\n위원은 몇 명이어야 하나요?\n\n[근거 문장]\n" + EVIDENCE),
    ("추출로 복귀 2", kanana.SYSTEM_PROMPT, "중사 최가상이 12월 5일 무단으로 자리를 비웠습니다."),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["thin", "orig", "none"])
    ap.add_argument("--manifest", default=str(ROOT / "models/ax4/model-manifest.json"))
    a = ap.parse_args()
    from llama_cpp import Llama, LlamaRAMCache  # noqa: PLC0415

    man = Path(a.manifest)
    m = json.loads(man.read_text("utf-8"))
    llm = Llama(model_path=str(man.parent / m["file"]), n_ctx=int(m.get("n_ctx", 4096)), n_gpu_layers=0,
                n_threads=kanana.n_threads(m), verbose=False)
    cache = None if a.mode == "none" else kanana.prompt_cache() if a.mode == "thin" else LlamaRAMCache(capacity_bytes=kanana.CACHE_BYTES)
    if cache is not None:
        llm.set_cache(cache)
    h = hashlib.sha256()
    for name, system, user in CALLS:
        t = time.time()
        out = llm.create_chat_completion(messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                                         temperature=0, max_tokens=96)
        dt = time.time() - t
        h.update(out["choices"][0]["message"]["content"].encode())
        u = out["usage"]
        real = counted = n = 0
        if cache is not None:
            n = len(cache.cache_state)
            real = sum(len(s.llama_state) + s.scores.nbytes + s.input_ids.nbytes for s in cache.cache_state.values())
            counted = cache.cache_size
        print(f"{a.mode:5s} {name:12s} {dt:6.1f}초 입력 {u['prompt_tokens']:5d} 출력 {u['completion_tokens']:3d} "
              f"보관 {n}개 센 크기 {counted / 2**20:6.1f}MB 실제 {real / 2**20:7.1f}MB")
    print(f"{a.mode} 출력 확인값 {h.hexdigest()[:16]} 최대 메모리 {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20:.2f}GB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
