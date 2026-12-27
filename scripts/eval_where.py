#!/usr/bin/env python3
"""행위 장소 고르기 평가(2026-12-27): 규칙(_loc) 대 AI(dialogue/where, 실제 A.X).

  <llama_cpp가 있는 파이썬> -I scripts/eval_where.py --cases tests/eval/where_dev.json --manifest <A.X manifest> [--raw 답기록.json] [--save 판정.json]
--raw 파일이 있으면 그 답을 다시 쓴다(모델 없이 코드 검사만 다시 재기). 봉인(split: holdout)은 합계와 사례별 판정 변화 수만 낸다.
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import statistics
import sys
import time
from pathlib import Path
from app.dialogue import read_place

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", required=True)
    ap.add_argument("--manifest", default=str(ROOT / "models/ax4/model-manifest.json"))
    ap.add_argument("--raw", default="")
    ap.add_argument("--save", default="")
    a = ap.parse_args()
    from app.dialogue import where as W  # noqa: PLC0415
    data = json.loads(Path(a.cases).read_text(encoding="utf-8"))
    sealed = data.get("split") == "holdout"
    cases = data.get("cases") or data["place"]
    raws = json.loads(Path(a.raw).read_text(encoding="utf-8")) if a.raw and Path(a.raw).exists() else {}
    llm = None
    if any(c["id"] not in raws for c in cases):
        from app.inference.llm import LlamaAdapter  # noqa: PLC0415
        llm = LlamaAdapter(Path(a.manifest))
        assert llm.status().available, llm.status().reason
    sq = lambda s: None if s is None else re.sub(r"\s", "", s)  # noqa: E731
    tally: dict = collections.defaultdict(collections.Counter)
    out, times = {}, []
    for c in cases:
        first = {sq(c["place"]), *(sq(x) for x in c.get("also") or [])}  # 작성자가 처음 적은 정답
        # 보강한 정답(사전기준.md): 꾸미는 말이 붙은 곳은 마디 전체, 무단이탈은 벗어난 자리도 맞음
        want = {sq(c["full"])} if c.get("full") else first | ({sq(c["left"])} if c.get("left") else set())
        rule = read_place._loc(c["text"])  # noqa: SLF001
        if c["id"] not in raws:
            box = {}

            def call(*args):
                box["raw"] = llm.complete_json(*args)
                return box["raw"]
            t0 = time.perf_counter()
            W.ask_with(call, c["text"])
            raws[c["id"]] = {"raw": box.get("raw"), "secs": time.perf_counter() - t0}
        r = raws[c["id"]]
        times.append(r["secs"])
        took, place = W.choose(r["raw"], c["text"])
        got = place if took else rule
        a_ok, b_ok = sq(rule) in want, sq(got) in want
        move = "ok" if a_ok and b_ok else "better" if b_ok else "worse" if a_ok else "both_bad"
        for k in ("합계", c["kind"]):
            tally[k]["n"] += 1; tally[k]["rule"] += a_ok; tally[k]["ai"] += b_ok; tally[k][move] += 1
            tally[k]["blank"] += got is None and None not in want
            tally[k]["rule0"] += sq(rule) in first; tally[k]["ai0"] += sq(got) in first
            tally[k]["rejected"] += not took
        out[c["id"]] = {"rule": a_ok, "ai": b_ok}
        if not sealed and move in ("worse", "both_bad"):
            print(f"{move} {c['id']} {c['text']} | 규칙 {rule!r} · AI {(r['raw'] or {})} → {got!r} | 정답 {c['place']!r}")
    for k, t in tally.items():
        print(f"{k:12} {t['n']:3}건 · 바르게 규칙 {t['rule']:3} → AI {t['ai']:3} · 좋아짐 {t['better']} · 나빠짐 {t['worse']} · 있는 장소를 비움 {t['blank']} · 검사에 걸림 {t['rejected']} (처음 정답으로 {t['rule0']} → {t['ai0']})")
    print(f"호출 {len(times)}건 · 중앙값 {statistics.median(times):.1f}초 · 최대 {max(times):.1f}초")
    if a.raw:
        Path(a.raw).write_text(json.dumps(raws, ensure_ascii=False, indent=0), encoding="utf-8")
    if a.save:
        Path(a.save).write_text(json.dumps(out, indent=0), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
