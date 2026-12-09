"""참고자료(교재·편람) 검색 평가(2026-12-09).

사용: backend/.venv/bin/python -I scripts/eval_guide.py [--cases tests/eval/guide_dev.json] [--semantic] [--k 2] [--json 결과.json]
- 답이 있는 질문: 정답 절 조각이 상위 k개 안에 있는 비율(재현율@k), 첫 정답 순위의 역수 평균(MRR).
- 답이 없는 질문(kind none): 아무것도 보이지 않은 비율(멈춤).
- 봉인 세트(파일 이름에 holdout)는 문장·발췌를 내지 않고 합계와 사례별 판정(id)만 낸다. 이 세트에 맞춰 문턱·규칙을 고치지 않는다.
- 세트는 규칙 코드를 보지 않은 작성자가 편람 글만 보고 썼다(작성자 S, 갈래마다 3건 중 1건 봉인). 실제 교재가 오면 같은 방식으로 새로 만든다.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def wilson(k: int, n: int) -> tuple[float, float]:
    if not n:
        return 0.0, 0.0
    z, p = 1.96, k / n
    d = 1 + z * z / n
    c, h = (p + z * z / (2 * n)) / d, z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return max(0.0, c - h), min(1.0, c + h)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default=str(ROOT / "tests/eval/guide_dev.json"))
    ap.add_argument("--semantic", action="store_true")
    ap.add_argument("--manifest", default=os.environ.get("DA_EVAL_EMBED", str(ROOT / "models/e5/model-manifest.json")))
    ap.add_argument("--k", type=int, default=2)
    ap.add_argument("--json")
    ap.add_argument("--gate", type=float)
    ap.add_argument("--bonus", type=float)
    ap.add_argument("--lex-min", type=float)
    ap.add_argument("--lex-alone", type=float)
    a = ap.parse_args()
    from tests.conftest import PASSWORD, make_api  # noqa: PLC0415
    from app.retrieval import answer as A, guide as G, semantic as S  # noqa: PLC0415
    api = make_api(Path(tempfile.mkdtemp(prefix="da-guide-eval-")))
    api.session = api.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False).json()["data"]["session"]
    db = api.c.app.state.da.require(api.session).db
    sem = S.SemanticSearch(Path(a.manifest)) if a.semantic else None
    cases = json.loads(Path(a.cases).read_text("utf-8"))
    sealed = "holdout" in Path(a.cases).name
    rs = G.rows(db)
    us = G.all_units(rs)
    kw = {k: v for k, v in (("gate", a.gate), ("bonus", a.bonus), ("lex_min", a.lex_min), ("lex_alone", a.lex_alone)) if v is not None}
    rows, times = [], []
    for c in cases:
        t0 = time.perf_counter()
        got, seen = [], set()
        for _s, i in G.rank(c["question"], us, sem, **kw):
            rid = us[i][0]["id"]
            if rid not in seen:
                seen.add(rid)
                got.append(rid)
            if len(got) >= max(a.k, 5):
                break
        times.append(time.perf_counter() - t0)
        exp = set(c["expected"])
        rank = next((i + 1 for i, g in enumerate(got) if g in exp), None)
        rows.append({"id": c["id"], "kind": c["kind"], "rank": rank, "shown": len(got[: a.k]),
                     "ok": (not got) if not exp else (rank is not None and rank <= a.k)})
        if not sealed and not rows[-1]["ok"]:
            print(f'✗ {c["id"]} [{c["kind"]}] {c["question"]} → {got[:3]} (정답 {sorted(exp)})')
    ans = [r for r in rows if r["kind"] != "none"]
    non = [r for r in rows if r["kind"] == "none"]
    hit = sum(r["ok"] for r in ans)
    hit1 = sum(r["rank"] == 1 for r in ans)
    mrr = sum(1 / r["rank"] for r in ans if r["rank"]) / max(1, len(ans))
    stop = sum(r["ok"] for r in non)
    lo, hi = wilson(hit, len(ans))
    print(f"답 있는 질문 {len(ans)}건: 재현율@{a.k} {hit}/{len(ans)} = {hit / max(1, len(ans)):.1%} (95% 구간 {lo:.0%}~{hi:.0%}), 1위 {hit1}, MRR {mrr:.3f}")
    for k in sorted({r["kind"] for r in ans}):
        g = [r for r in ans if r["kind"] == k]
        print(f"  {k}: {sum(r['ok'] for r in g)}/{len(g)}")
    print(f"답 없는 질문 {len(non)}건: 멈춤 {stop}/{len(non)}")
    times.sort()
    print(f"질문당 시간: 중앙값 {times[len(times) // 2] * 1000:.0f}ms, 최대 {times[-1] * 1000:.0f}ms (단위 {len(us)}개)")
    if a.json:
        Path(a.json).write_text(json.dumps({r["id"]: r["ok"] for r in rows}, ensure_ascii=False, indent=0), "utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
