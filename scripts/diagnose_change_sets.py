"""'달라진 점'(change*_dev / change*_holdout) 평가 세트와 dialogue_canon.json의 정합성 진단 도구.

원칙:
- 봉인(holdout) 세트의 문장 원문·기대값 텍스트는 절대 화면에 출력하지 않는다.
- eval_dialogue.py --no-llm --quiet를 호출해 variant/step/slot 메타데이터와 판정 합계 줄만 요약한다.
"""
from __future__ import annotations

import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    canon = json.loads((ROOT / "tests/eval/dialogue_canon.json").read_text("utf-8"))
    variants = set((canon.get("variants") or {}).keys())
    print(f"dialogue_canon variants: {sorted(variants)}")

    targets = [
        "change_dev.json", "change_holdout.json",
        "change4_dev.json", "change4_holdout.json",
        "change5_dev.json", "change5_holdout.json",
    ]
    for fname in targets:
        path = ROOT / "tests/eval" / fname
        if not path.exists():
            continue
        raw = json.loads(path.read_text("utf-8"))
        cases = raw.get("cases", raw) if isinstance(raw, dict) else raw
        missing_var = sum(1 for c in cases if c.get("variant") not in variants)
        steps = dict(Counter(c.get("step") for c in cases))
        slots = dict(Counter(c.get("slot") for c in cases))
        cmd = [sys.executable, "-I", str(ROOT / "scripts/eval_dialogue.py"), "--no-llm", "--quiet", "--cases", str(path)]
        proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, check=False)
        summary = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip().startswith(("합계", "응답 시간"))]
        print(f"{fname:22s} n={len(cases):2d} missing_var={missing_var} steps={steps} slots={slots} rc={proc.returncode}")
        for ln in summary:
            print(f"  {ln}")


if __name__ == "__main__":
    main()
