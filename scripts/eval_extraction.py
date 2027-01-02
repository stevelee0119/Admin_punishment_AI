"""질문별 추출 평가 (PRD §16.2 AI 추출 기준: 필드별 정확도, 임의 사실 추가 0건 목표).

비교: (1) 1차 규칙만 (2) 규칙 + AI(A.X 4.0 Light). 최종 후보는 서버 검증(_valid_candidate)까지 통과한 것만 센다.
- 맞음: 기대 경로·값과 일치 / 틀린 값: 경로는 맞으나 값이 다름 / 놓침: 기대했으나 없음
- 추가(오탐): 기대하지 않은 경로의 후보. forbid_paths에 있는 경로가 나오면 '금지 위반'.
텍스트 값은 앞뒤 공백·마침표를 무시하고, 기대값이 후보값 안에 포함되거나 그 반대면 맞음으로 본다(구절 경계 차이 허용).
사용: backend/.venv/bin/python -I scripts/eval_extraction.py [--no-llm]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.inference import extract as X  # noqa: E402
from app.services.evidence import _valid_candidate  # noqa: E402
from app.inference import extract_fields  # noqa: E402


def norm(v: str) -> str:
    return v.strip().rstrip(".").strip()


def match(exp: str, got: str) -> bool:
    e, g = norm(exp), norm(got)
    return e == g or (len(e) >= 2 and (e in g or g in e))


def run(cases, ctx, adapter=None):
    tot = {"expected": 0, "correct": 0, "wrong_value": 0, "missed": 0, "extra": 0, "forbidden": 0}
    per_item: dict[str, dict] = {}
    times = []
    rows = []
    for case in cases:
        spec = extract_fields.SPECS[case["item"]]
        text = case["text"]
        cands = X.rule_extract(text, spec, ctx)
        if adapter is not None and spec.id not in extract_fields.WHOLE_TEXT:
            from app.inference.llm import extract_items  # noqa: PLC0415
            t = time.perf_counter()
            try:
                items = extract_items(adapter, X.prompt_for(spec, spec.id), X.llm_schema(spec), text)
                cands = X.merge(cands, X.from_llm_items(text, spec, items, ctx))
            except Exception as exc:  # noqa: BLE001
                rows.append({"text": text, "llm_error": str(exc)[:80]})
            times.append(time.perf_counter() - t)
        if case.get("question"):
            cands = []  # 대화 서비스는 질문·가정 문장에서 사실 후보를 만들지 않는다(별도 시험).
        got = {c.path: c.value for c in cands if _valid_candidate(text, c)}
        st = per_item.setdefault(case["item"], {"expected": 0, "correct": 0, "extra": 0})
        exp = case["expect"]
        tot["expected"] += len(exp)
        st["expected"] += len(exp)
        for p, v in exp.items():
            if p not in got:
                tot["missed"] += 1
            elif match(v, got[p]):
                tot["correct"] += 1
                st["correct"] += 1
            else:
                tot["wrong_value"] += 1
        extra = [p for p in got if p not in exp]
        tot["extra"] += len(extra)
        st["extra"] += len(extra)
        tot["forbidden"] += sum(1 for p in case.get("forbid_paths", []) if p in got)
        rows.append({"item": case["item"], "text": text[:40], "got": got, "missed": [p for p in exp if p not in got], "extra": extra})
    tot["recall"] = round(tot["correct"] / tot["expected"], 3) if tot["expected"] else None
    found = tot["correct"] + tot["wrong_value"] + tot["extra"]
    tot["precision"] = round(tot["correct"] / found, 3) if found else None
    if times:
        times.sort()
        tot["llm_median_s"] = round(times[len(times) // 2], 2)
        tot["llm_p95_s"] = round(times[max(0, int(len(times) * 0.95) - 1)], 2)
    return tot, per_item, rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--manifest", default=str(ROOT / "models/ax4/model-manifest.json"))
    a = ap.parse_args()
    data = json.loads((ROOT / "tests/eval/extraction_cases.json").read_text("utf-8"))
    ctx = data["context"]
    report = {"cases": len(data["cases"])}
    report["rules_only"], report["rules_only_by_item"], _ = run(data["cases"], ctx)
    if not a.no_llm:
        from app.inference.llm import LlamaAdapter  # noqa: PLC0415
        ad = LlamaAdapter(Path(a.manifest))
        if not ad.status().available:
            report["llm"] = {"available": False, "reason": ad.status().reason}
        else:
            report["llm_build"] = ad.status().build_id
            report["rules_plus_llm"], report["rules_plus_llm_by_item"], rows = run(data["cases"], ctx, ad)
            report["rules_plus_llm_rows"] = rows
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
