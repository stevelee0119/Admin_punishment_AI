#!/usr/bin/env python3
"""하드코딩 검사(2026-12-12 사용자 지시: 특정 문장·과제에만 맞춘 구현 금지).

바뀐 코드(git diff, 기본은 작업 트리 대 HEAD; --base로 비교 기준 지정)에서 '더해진 줄'의 한글 연속 구간을 뽑아,
평가 세트(tests/eval/*.json)의 문장 속 같은 구간과 겹치는지 찾는다. 겹침이 있으면 평가 문장을 코드에 옮긴 흔적일 수 있다.
  python -I scripts/check_hardcode.py [--base HEAD] [--min 6]
겹친 구간·파일·평가 세트를 출력하고, 겹침이 있으면 종료 코드 1. (낱말 목록 자체를 막지는 않는다 — 사람이 출력을 보고 판단)
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUN = re.compile(r"[가-힣]+(?:\s[가-힣]+)*")


UTTER = {"text", "q", "said", "say", "utterance", "answer_text"}  # 평가 세트에서 사용자가 한 말을 담는 칸(설명·메모 칸은 제외)


def strings(obj, key: str = ""):
    if isinstance(obj, str):
        if key in UTTER:
            yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from strings(v, k)
    elif isinstance(obj, list):
        for v in obj:
            yield from strings(v, key)


def grams(text: str, n: int) -> set[str]:
    out = set()
    for m in RUN.finditer(text):
        s = re.sub(r"\s", "", m.group(0))
        out.update(s[i:i + n] for i in range(len(s) - n + 1))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="HEAD")
    ap.add_argument("--min", type=int, default=6, help="겹침으로 볼 한글 글자 수(띄어쓰기 무시)")
    a = ap.parse_args()
    diff = subprocess.run(["git", "diff", "-U0", a.base, "--", "backend/app"], cwd=ROOT, capture_output=True,
                          text=True, encoding="utf-8").stdout
    added: dict[str, list[str]] = {}
    cur = ""
    for line in diff.splitlines():
        if line.startswith("+++ b/"):
            cur = line[6:]
        elif line.startswith("+") and not line.startswith("+++"):
            code = line[1:].split("#", 1)[0]  # 주석은 빼고 코드(문자열·정규식)만
            added.setdefault(cur, []).append(code)
    evalset: dict[str, set[str]] = {}
    for f in (ROOT / "tests/eval").glob("*.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        g: set[str] = set()
        for s in strings(d):
            g |= grams(s, a.min)
        evalset[f.name] = g
    # 여러 세트(3개 이상)에 두루 나오는 구간은 업무 상용어로 보고 뺀다('징계혐의자는' 등)
    from collections import Counter  # noqa: PLC0415
    spread = Counter(g for gs in evalset.values() for g in gs)
    common = {g for g, n in spread.items() if n >= 3}
    hits = 0
    for path, lines in added.items():
        for ln in lines:
            for g in grams(ln, a.min):
                where = [] if g in common else [n for n, gs in evalset.items() if g in gs]
                if where:
                    hits += 1
                    print(f"{path}: '{g}' ← {', '.join(sorted(where)[:3])}{' 외' if len(where) > 3 else ''}\n    {ln.strip()[:140]}")
    print(f"겹침 {hits}건 (기준 {a.base}, 한글 {a.min}자)")
    return 1 if hits else 0


if __name__ == "__main__":
    raise SystemExit(main())
