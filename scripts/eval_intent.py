"""말 의도 판별 평가(dialogue/intent). 규칙(끝맺음 모호함)·AI 재료(사건 정보·핵심어)·코드 판정(decide)을 함께 본다.
cases의 known은 그 사건에 이미 입력된 값(가상), keyword는 질문일 때 검색어에 들어 있어야 할 핵심어.

사용: backend/.venv/bin/python -I scripts/eval_intent.py [--no-llm] [--cases tests/eval/intent_cases.json]
"""
from __future__ import annotations

import os
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.dialogue import intent  # noqa: E402
from app.dialogue import engine_base  # noqa: E402
from app.dialogue import engine_text  # noqa: E402
from app.dialogue import read_base  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default=str(ROOT / "tests/eval/intent_cases.json"))
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--compare", action="store_true", help="개선 전(규칙만)과 개선 후(규칙 → AI → 되묻기) 처리 결과 비교")
    a = ap.parse_args()
    data = json.loads(Path(a.cases).read_text(encoding="utf-8"))
    fields = data["fields"]
    adapter = None
    if not a.no_llm:
        from app.inference.llm import LlamaAdapter  # noqa: PLC0415
        adapter = LlamaAdapter(Path(os.environ.get("DA_EVAL_MANIFEST") or ROOT / "models/ax4/model-manifest.json"))  # 모델 파일 비교용
        adapter.status()
    if a.compare:
        return compare(data, fields, adapter)
    ok = 0
    kw_ok = kw_n = 0
    times = []
    for c in data["cases"]:
        mq = intent.is_ambiguous(c["text"])
        d = None
        if adapter is not None:
            t0 = time.perf_counter()
            r = intent.route_with(adapter.complete_json, c["text"], c["q"], fields)
            times.append(time.perf_counter() - t0)
            d = intent.decide(r, c.get("known", []), c["text"], fields)
        good = d is not None and d.kind == c["intent"] and (
            c["intent"] != "edit" or (d.field == c["field"] and c["value"] in d.quote))
        ok += good
        if c.get("keyword"):
            kw_n += 1
            kw_ok += bool(d and c["keyword"] in d.query)
        print(f"{'O' if good else 'X'} 규칙모호={'Y' if mq else '-'} 기대={c['intent']:8} 판정={d and (d.kind, d.field, d.quote, d.query)} | {c['text']}")
    n = len(data["cases"])
    print(f"\n판정 일치 {ok}/{n}" + (f", 핵심어 {kw_ok}/{kw_n}" if kw_n else "")
          + (f", 평균 {sum(times)/len(times):.1f}초, 최대 {max(times):.1f}초" if times else ""))
    return 0


def _before(c, E):
    """개선 전 엔진: 규칙(_split_question·_LABEL·_FIX)만으로 판단."""
    t = c["text"]
    q, _f = read_base._split_question(t)
    if q:
        return "question", ""
    lab = engine_base._LABEL.match(t)
    if lab:
        return "edit", lab.group(1)
    fx = engine_base._FIX.match(engine_text._bare(t))
    if fx and fx.group(1):
        return "edit", fx.group(1)
    if fx:
        return "edit", ""  # 항목을 밝히지 않은 고치기(저장된 값에서 찾음)
    return ("done_reply" if not c["q"] else "answer"), ""


def _after(c, E, adapter, fields):
    """개선 후 엔진 경로(engine.handle과 같은 순서): 규칙 확신 → 그대로, 아니면 AI, AI가 애매·실패면 되묻기."""
    from app.dialogue import intent  # noqa: PLC0415
    t = c["text"]
    b = _before(c, E)
    if b[0] in ("question", "edit"):
        return b, None
    uncertain = (intent.is_ambiguous if adapter else intent.likely_question)(t) and not read_base._is_unknown(t)
    done = not c["q"]
    if not (uncertain or done):
        return b, None  # 규칙이 답으로 확신(현재 칸의 규칙 처리, 못 찾으면 AI 1회 — 이 세트에서는 칸 정보가 없어 생략)
    r = intent.route_with(adapter.complete_json, t, c["q"], fields) if adapter else None
    d = intent.decide(r, c.get("known", []), t, fields)
    if d.kind == "ask":
        return ("ask" if uncertain else "done_reply", ""), d
    if d.kind == "answer" and done:
        return ("done_reply", ""), d
    return (d.kind, d.field), d


def _verdict(c, got):
    kind, field = got
    want = c["intent"]
    if kind == "ask":
        return "되묻기"
    if want == "edit":
        return "정답" if kind == "edit" and field == c["field"] else "오답"
    if kind == "done_reply":
        return "오답"
    return "정답" if kind == want else "오답"


_HARM = {"question": "질문을 답으로 처리(현재 칸에 저장·'못 알아들었어요')", "answer": "답을 질문으로 처리(저장 안 됨, 같은 질문 반복)",
         "edit": "고치는 말을 놓침(현재 칸에 저장 또는 '다 했어요')"}


def compare(data, fields, adapter) -> int:
    from app.dialogue import engine as E  # noqa: PLC0415
    rows = []
    for c in data["cases"]:
        b = _before(c, E)
        t0 = time.perf_counter()
        a, r = _after(c, E, adapter, fields)
        dt = time.perf_counter() - t0
        rows.append((c, b, _verdict(c, b), a, _verdict(c, a), r is not None or dt > 0.5, dt, r))
    for c, b, vb, a, va, used, dt, d in rows:
        kw = f" 검색어={d.query!r}" if d is not None and d.kind == "question" else ""
        print(f"[{c['intent']:8}] 전:{vb:3} {b[0]:10} → 후:{va:3} {a[0]:10}{' (AI %.1fs)' % dt if used else ''}{kw} | {c['text']}")
    n = len(rows)
    for label, idx in (("개선 전", 2), ("개선 후", 4)):
        cnt = {k: sum(1 for r in rows if r[idx] == k) for k in ("정답", "되묻기", "오답")}
        print(f"{label}: 정답 {cnt['정답']}/{n}, 되묻기 {cnt['되묻기']}, 오답 {cnt['오답']}")
    kws = [r for r in rows if r[0].get("keyword")]
    if kws:
        print(f"핵심어 검색어 일치 {sum(1 for r in kws if r[7] is not None and r[0]['keyword'] in r[7].query)}/{len(kws)}")
    for want in ("question", "answer", "edit"):
        sub = [r for r in rows if r[0]["intent"] == want]
        print(f"  {want:8} {len(sub)}건: 전 정답 {sum(r[2] == '정답' for r in sub)} / 후 정답 {sum(r[4] == '정답' for r in sub)}, 후 되묻기 {sum(r[4] == '되묻기' for r in sub)}")
    ai = [r[6] for r in rows if r[5]]
    if ai:
        print(f"AI 호출 {len(ai)}/{n}건, 평균 {sum(ai)/len(ai):.1f}초, 최대 {max(ai):.1f}초 (나머지는 규칙만, 추가 시간 없음)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
