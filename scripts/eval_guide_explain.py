"""교재(참고자료) 대목으로 만든 AI 설명 평가(2026-12-09) — 실제 모델을 프로그램 경로 그대로(검색 → 근거 자르기 → 설명 → 검사).

사용: backend/.venv/bin/python -I scripts/eval_guide_explain.py [--cases tests/eval/guide_dev.json] [--plain] [--only ref|mixed] [--json 결과.json]
- 근거 구성(법령만/법령+교재/교재만)별로 설명 상태(ok·withheld·not_found·failed)와 응답 시간을 센다.
- 답이 없는 질문(kind none)에 교재만으로 설명이 'ok'로 나오면 잘못 답한 것으로 센다.
- --plain: 교재 표시·덧붙인 지시문 없이(고치기 전 입력) 돌려 견준다.
- 봉인 세트(파일 이름에 holdout)는 문장·설명을 내지 않는다(합계만). 설명 글의 맞고 틀림은 사람이 --json 결과를 읽고 판단한다.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default=str(ROOT / "tests/eval/guide_dev.json"))
    ap.add_argument("--plain", action="store_true")
    ap.add_argument("--only", choices=["ref", "mixed"])
    ap.add_argument("--limit", type=int)
    ap.add_argument("--json")
    a = ap.parse_args()
    from tests.conftest import PASSWORD, make_api  # noqa: PLC0415
    from app.dialogue import qa  # noqa: PLC0415
    from app.inference import explainer as X  # noqa: PLC0415
    from app.inference.kanana import KananaAdapter  # noqa: PLC0415
    from app.retrieval import answer as A, semantic as S  # noqa: PLC0415
    api = make_api(Path(tempfile.mkdtemp(prefix="da-guide-explain-")))
    api.session = api.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False).json()["data"]["session"]
    db = api.c.app.state.da.require(api.session).db
    sem = S.SemanticSearch(ROOT / "models/e5/model-manifest.json")
    adapter = KananaAdapter(Path(os.environ.get("DA_EVAL_MANIFEST") or ROOT / "models/ax4/model-manifest.json"))
    print("AI:", adapter.status())
    ex = X.Explainer(None, complete=lambda s, u: adapter.complete_text(s, u, X.MAX_TOKENS))
    sealed = "holdout" in Path(a.cases).name
    cases = json.loads(Path(a.cases).read_text("utf-8"))
    rows = []
    for c in cases:
        src = A.find_sources(db, c["question"], semantic=sem)
        refs = [s for s in src if s.get("reference")]
        mix = "none" if not src else "ref" if len(refs) == len(src) else "mixed" if refs else "law"
        if mix in ("none", "law") or (a.only and mix != a.only):
            rows.append({"id": c["id"], "kind": c["kind"], "mix": mix})
            continue
        if a.limit and sum(1 for r in rows if "state" in r) >= a.limit:
            break
        use = [{k: v for k, v in s.items() if k != "reference"} for s in src] if a.plain else src
        t0 = time.time()
        e = ex.explain(c["question"], qa.fit(adapter, c["question"], use))
        row = {"id": c["id"], "kind": c["kind"], "mix": mix, "state": e["state"], "seconds": round(time.time() - t0, 1),
               "reference_nos": e.get("reference_nos"), "right_source": bool(set(c["expected"]) & {s["id"] for s in src})}
        if not sealed:
            row.update(question=c["question"], text=e.get("text"), flags=[*(e.get("outside_numbers") or []), *(e.get("unsupported") or [])],
                       sources=[f"{'교재' if s.get('reference') else '법령'} {s['document_name']} {s['article_locator']}" for s in src])
            print(f'{c["id"]} [{c["kind"]}/{mix}] {e["state"]} {row["seconds"]}s')
        rows.append(row)
    done = [r for r in rows if "state" in r]
    print(f"근거 구성: {dict(Counter(r['mix'] for r in rows))}")
    for mix in ("ref", "mixed"):
        g = [r for r in done if r["mix"] == mix]
        if g:
            print(f"  {mix} {len(g)}건: {dict(Counter(r['state'] for r in g))}")
    non = [r for r in done if r["kind"] == "none"]
    print(f"답 없는 질문에 만든 설명 {len(non)}건: {dict(Counter(r['state'] for r in non))} (ok는 잘못 답한 것)")
    ts = sorted(r["seconds"] for r in done)
    if ts:
        print(f"설명 시간: 중앙값 {ts[len(ts) // 2]}초, 최대 {ts[-1]}초 ({len(ts)}건)")
    if a.json:
        Path(a.json).write_text(json.dumps(rows, ensure_ascii=False, indent=1), "utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
