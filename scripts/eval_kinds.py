"""② 비위 유형 판정 보조 실측(감사 6.2-2, 2026-12-12 2회차): 프로그램 함수 그대로(plan.needs_ai_kind → kinds.ask_with, 실제 A.X).

사용: backend/.venv/Scripts/python.exe -I scripts/eval_kinds.py tests/eval/ai_roles2_dev.json [--split dev|holdout|sealed] [--no-llm] [--save 판정.json]
- 정답: 독립 작성자가 붙인 갈래 중 요소 질문 틀이 있는 7갈래.
- 규칙만: concrete.kind가 7갈래 중 하나면 그것, 신체 접촉 꼴이면 접촉. 프로그램: 규칙이 7갈래를 못 찾으면 AI가 고른 갈래.
- 글 전체를 한 번에 본다(프로그램은 날짜로 나눈 행위 조각마다 부른다 — 이 세트는 대부분 한 행위).
- 봉인(holdout)은 문장·AI 답을 내지 않는다(합계와 사례 id별 판정만).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(os.environ.get("DA_ROOT") or Path(__file__).resolve().parents[1])
sys.path.insert(0, str(ROOT / "backend"))

from app.dialogue import concrete, kinds  # noqa: E402
from app.dialogue import frames  # noqa: E402

FRAMED = set(kinds.FRAMED)


def is_holdout(item_id: str) -> bool:
    return int(hashlib.sha256(item_id.encode("utf-8")).hexdigest(), 16) % 3 == 0


def rule_frames(text: str) -> set[str]:
    k = concrete.kind(text)
    out = {k} if k in FRAMED else set()
    if frames._CONTACT.search(text):  # noqa: SLF001
        out.add("contact")
    return out


def main() -> int:
    for _s in (sys.stdout, sys.stderr):
        if hasattr(_s, "reconfigure"):
            _s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("sets", nargs="+")
    ap.add_argument("--split", choices=("dev", "holdout", "sealed"), default="dev",
                    help="sealed: 세트 전체를 봉인으로(새로 받은 봉인 세트, 문장을 내지 않음)")
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--save", default="")
    a = ap.parse_args()
    items = [it for s in a.sets for it in json.loads(Path(s).read_text("utf-8"))]
    if a.split != "sealed":
        items = [it for it in items if is_holdout(it["id"]) == (a.split == "holdout")]
    sealed = a.split != "dev"
    ai = None
    if not a.no_llm:
        from app.inference.llm import LlamaAdapter  # noqa: PLC0415
        ai = LlamaAdapter(ROOT / "models/ax4/model-manifest.json")
        assert ai.status().available, ai.status().reason
    tot = {"rule": [0, 0, 0], "prog": [0, 0, 0]}
    better = worse = calls = 0
    times, rows = [], {}
    for it in items:
        text, gold = it["text"], set(it["frames"]) & FRAMED
        r = rule_frames(text)
        p = r
        if ai is not None and frames.needs_ai_kind(text):
            t0 = time.monotonic()
            got = kinds.ask_with(ai.complete_json, text)
            times.append(time.monotonic() - t0)
            calls += 1
            p = set(got or [])
        for k, pred in (("rule", r), ("prog", p)):
            tot[k][0] += len(gold & pred); tot[k][1] += len(pred - gold); tot[k][2] += len(gold - pred)
        rok, pok = r == gold, p == gold
        better += (not rok) and pok
        worse += rok and not pok
        rows[it["id"]] = {"rule_ok": rok, "prog_ok": pok}
        if not sealed and (not rok or not pok):
            print(f"{it['id']} {'규칙O' if rok else '규칙X'} {'프로그램O' if pok else '프로그램X'} | {text}\n    정답 {sorted(gold)} · 규칙 {sorted(r)} · 프로그램 {sorted(p)}")
    print(f"\n{a.split} {len(items)}건(7갈래 기준)")
    for k, (tp, fp, fn) in tot.items():
        print(f"  {k}: 맞힘 {tp} · 오탐 {fp} · 놓침 {fn} · 재현율 {tp / max(1, tp + fn):.3f} · 정밀도 {tp / max(1, tp + fp):.3f}")
    print(f"  사례: 규칙 틀림→맞음 {better} · 규칙 맞음→틀림 {worse} · 순이익 {better - worse}")
    if times:
        print(f"  AI 호출 {calls}건 · 중앙값 {statistics.median(times):.1f}초 · 최대 {max(times):.1f}초")
    if a.save:
        Path(a.save).write_text(json.dumps(rows, ensure_ascii=False, indent=0, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
