"""말 해석기 단독 측정(P3, 2026-12-06): 엔진에 연결하기 전에 실제 모델이 조각 나누기를 얼마나 맞히는지 본다.

- 위치는 eval_dialogue와 같이 잡는다(정상 답으로 앞을 채움, 규칙만). 평가 문장은 저장하지 않고 해석기 출력만 기록한다.
- 지표(코드가 셀 수 있는 것만):
  · 말의 종류: 기대 변경이 없는 말(질문·가정·잡담)에 '답/다른 칸' 조각을 내지 않았는가, 답이 있는 말에 조각을 냈는가
  · 호출 시간
  조각이 어느 칸으로 갔는지는 --json 결과를 읽어 판단한다(자동 채점하지 않음).
- 봉인 세트(dialogue_holdout)로는 돌리지 않는다(지시문을 고치는 데 쓰는 도구이므로).

사용: backend/.venv/bin/python -I scripts/probe_interpret.py [--only D001,D002] [--dims Q,C,O,M,R] [--json 출력.json] [--manifest …]
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

import eval_dialogue as ED  # noqa: E402

from app.dialogue import copy as C  # noqa: E402
from app.dialogue import engine as E  # noqa: E402
from app.dialogue import interpret as R  # noqa: E402
from app.inference.mock import MockInferenceAdapter  # noqa: E402
from app.dialogue import cells  # noqa: E402
from app.dialogue import engine_base  # noqa: E402
from app.dialogue import read_base  # noqa: E402
from app.dialogue import turn_send  # noqa: E402
from app.dialogue import targets  # noqa: E402

PROBE: dict = {"on": False, "out": None}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default=str(ROOT / "tests/eval/dialogue_dev.json"))
    ap.add_argument("--canon", default=str(ROOT / "tests/eval/dialogue_canon.json"))
    ap.add_argument("--only", default="")
    ap.add_argument("--dims", default="")
    ap.add_argument("--json", default="")
    ap.add_argument("--manifest", default=str(ROOT / "models/ax4/model-manifest.json"))
    ap.add_argument("--dry", action="store_true", help="모델을 부르지 않고 칸 목록(지시문)만 본다")
    a = ap.parse_args()
    if "holdout" in Path(a.cases).name:
        print("봉인 세트로는 돌리지 않습니다.")
        return 2
    canon_all = json.loads(Path(a.canon).read_text(encoding="utf-8"))["variants"]
    llm = None
    if not a.dry:
        from app.inference.llm import LlamaAdapter  # noqa: PLC0415
        llm = LlamaAdapter(Path(a.manifest))
        llm.status()
    orig = E.handle

    def spy(db, case, step, text, extractor, rid, **kw):
        if PROBE["on"]:
            st = engine_base._state(db, case["id"], step)  # noqa: SLF001
            cur = turn_send._current(case, step, st) or cells.Question("done", C.AFTER_DONE)  # noqa: SLF001
            ts = targets.targets_for(case, step, st, cur)
            t0 = time.perf_counter()
            rd = R.read_with(llm.complete_json, read_base.normalize_input(text), ts) if llm else None
            PROBE["out"] = (ts, rd, time.perf_counter() - t0)
        return orig(db, case, step, text, extractor, rid, **kw)

    E.handle = spy
    only = set(filter(None, a.only.split(",")))
    dims = set(filter(None, a.dims.split(",")))
    rows = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        api = ED.make(MockInferenceAdapter(), Path(tmp))
        for c in json.loads(Path(a.cases).read_text(encoding="utf-8"))["cases"]:
            if (only and c["id"] not in only) or (dims and c["dim"] not in dims):
                continue
            try:
                cid, _q = ED.position(api, canon_all[c.get("variant", "base")], c["step"], c["slot"])
            except (LookupError, RuntimeError) as exc:
                print(f"! {c['id']} 준비 실패: {exc}")
                continue
            PROBE["on"], PROBE["out"] = True, None
            try:
                ED._say(api, cid, c["step"], c["text"])  # noqa: SLF001
            except RuntimeError:
                pass
            PROBE["on"] = False
            ts, rd, secs = PROBE["out"] or ([], None, 0.0)
            parts = [{"to": p.to, "kind": p.target.kind if p.target else p.to, "label": p.target.label if p.target else "", "quote": p.quote}
                     for p in (rd.parts if rd else [])]
            stores = bool(rd and (rd.answers or rd.others or rd.fixes))
            want = bool(c.get("expect"))
            row = {**c, "targets": [R._line(t) for t in ts], "parts": parts, "keywords": rd.keywords if rd else [],  # noqa: SLF001
                   "read": rd is not None, "kind_ok": stores == want, "secs": round(secs, 1)}
            rows.append(row)
            mark = "O" if row["kind_ok"] else "X"
            print(f"{mark} {c['id']} {c['dim']} {c['step']}:{c['slot']} {c['text']}")
            if a.dry:
                print("    " + " / ".join(row["targets"]))
            for p in parts:
                print(f"    → {p['to']}({p['kind']}) {p['label'][:24]} ‘{p['quote']}’")
            if rd is None and not a.dry:
                print("    (읽지 못함)")
    if rows and not a.dry:
        ok = sum(r["kind_ok"] for r in rows)
        bad_store = sum(1 for r in rows if not r["kind_ok"] and not r.get("expect"))
        ts = sorted(r["secs"] for r in rows)
        print(f"\n말의 종류 일치 {ok}/{len(rows)} · 저장하면 안 되는 말에 조각을 낸 것 {bad_store} · 읽지 못함 {sum(not r['read'] for r in rows)}")
        print(f"호출 시간: 중앙값 {statistics.median(ts):.1f}초, 최대 {ts[-1]:.1f}초")
    if a.json:
        Path(a.json).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        if hasattr(_s, "reconfigure"):
            _s.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
