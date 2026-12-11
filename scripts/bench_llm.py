"""AI 모델(A.X 4.0 Light) 로컬 추론 실측 (PRD §13.4). 개발 컨테이너 결과는 운영 PC 사양을 대표하지 않는다.

측정: 모델 로딩 시간, 추출 1건당 전체 응답 시간(중앙값·p95), 최대 RSS, 원문 범위 검증 통과율, 후보 경로.
사용: backend/.venv/bin/python -I scripts/bench_llm.py [--runs N]
"""
from __future__ import annotations

import argparse
import json
import platform
import resource
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.inference.llm import LlamaAdapter  # noqa: E402
from app.services.conversation import _valid_candidate  # noqa: E402

# 가상 사례(실제 인물·사건 아님). 정상·정정·질문 혼합·가정 문장을 섞는다.
CASES = [
    "병장 홍길동입니다. 2025년 3월 10일 부대 내 PX에서 공용물품인 노트북을 무단 사용했습니다.",
    "상병 김가상, 제5보병대대 소속입니다.",
    "2026년 1월 5일 생활관에서 후임에게 폭언을 했습니다.",
    "행위일은 10일이 아니라 12일이고, 시효는 어떻게 되나요?",
    "만약 다른 병사가 2025년 1월 1일에 그랬다면 어떻게 되나요?",
    "출석통지서는 언제까지 도달해야 하나요?",
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=1)
    args = ap.parse_args()
    t0 = time.perf_counter()
    a = LlamaAdapter(ROOT / "models/ax4/model-manifest.json")
    load_s = time.perf_counter() - t0
    st = a.status()
    if not st.available:
        print(json.dumps({"available": False, "reason": st.reason}, ensure_ascii=False))
        return 1
    times, rows, failures = [], [], 0
    for _ in range(args.runs):
        for text in CASES:
            t = time.perf_counter()
            try:
                ex = a.extract(text, {"acts": []})
            except Exception as exc:  # noqa: BLE001
                failures += 1
                rows.append({"text": text, "error": str(exc)[:120]})
                continue
            dt = time.perf_counter() - t
            times.append(dt)
            valid = [c for c in ex.candidates if _valid_candidate(text, c)]
            rows.append({"text": text, "intent": ex.intent, "seconds": round(dt, 2), "candidates": len(ex.candidates),
                         "span_valid": len(valid), "paths": [f"{c.path}={c.value}" for c in valid]})
    times.sort()
    report = {
        "build": st.build_id, "cpu": platform.processor() or platform.machine(), "python": platform.python_version(),
        "load_seconds": round(load_s, 2), "runs": len(times), "failures": failures,
        "median_seconds": round(statistics.median(times), 2) if times else None,
        "p95_seconds": round(times[max(0, int(len(times) * 0.95) - 1)], 2) if times else None,
        "max_rss_mib": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
        "cases": rows,
        "note": "개발 컨테이너(Linux, 공유 CPU) 실측. 운영 Windows PC 성능 기준으로 사용하지 않는다.",
    }
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
