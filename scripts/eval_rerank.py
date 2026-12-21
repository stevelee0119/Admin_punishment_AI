"""근거 재정렬 평가 — 앱의 재정렬 모듈(retrieval/rerank.py)을 프로그램 경로(find_sources) 그대로 붙여 현행과 견준다(2026-12-20).

사용: python -I scripts/eval_rerank.py --rerank <models/rerank/model-manifest.json> --embed <models/e5/model-manifest.json>
        [--cases tests/eval/qa_cases.json …] [--out 결과.json]
- 세트마다 현행·재정렬의 hit@3·P@1·MRR@3, 사례별 좋아짐/나빠짐, 재정렬에 든 시간, 메모리 증가.
- 파일 이름에 holdout이 든 세트는 질문·조문을 내지 않는다(합계와 바뀐 사례 id만).
- 의미 검색 모델이 없으면 멈춘다(현행 비교가 무효가 됨).
기록: docs/eval/2026-12-20-재정렬-실측/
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

from tests.conftest import PASSWORD, make_api  # noqa: E402

from app.retrieval import answer as A  # noqa: E402
from app.retrieval import rerank as R  # noqa: E402

DEFAULT_SETS = ["tests/eval/qa_cases.json", "tests/eval/qa_paraphrase_cases.json", "tests/eval/rerank_dev.json",
                "tests/eval/qa_unseen_cases.json", "tests/eval/rerank_holdout.json"]


def metrics(got: list[str], expect: list[str]) -> tuple[int, int, float]:
    rank = next((i + 1 for i, g in enumerate(got[:3]) if g in expect), 0)
    return int(rank > 0), int(rank == 1), (1 / rank if rank else 0.0)


def rss_mb() -> float | None:
    """이 프로세스가 쓰는 메모리(MB). Windows는 작업 집합, 그 밖은 /proc. 알 수 없으면 None(psutil을 쓰지 않는다 — 백엔드 의존성 아님)."""
    try:
        if sys.platform == "win32":
            import ctypes  # noqa: PLC0415
            from ctypes import wintypes  # noqa: PLC0415

            class PMC(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [(n, ctypes.c_size_t) for n in (
                    "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
                    "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]
            c = PMC(); c.cb = ctypes.sizeof(c)
            k = ctypes.windll.kernel32; k.GetCurrentProcess.restype = wintypes.HANDLE
            ctypes.windll.psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
            if ctypes.windll.psapi.GetProcessMemoryInfo(k.GetCurrentProcess(), ctypes.byref(c), c.cb):
                return c.WorkingSetSize / 2**20
            return None
        for line in open("/proc/self/status", encoding="ascii"):
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024
    except Exception:  # noqa: BLE001
        pass
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rerank", default=str(ROOT / "models/rerank/model-manifest.json"))
    ap.add_argument("--embed", default=str(ROOT / "models/e5/model-manifest.json"))
    ap.add_argument("--cases", action="append")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    api = make_api(Path(tempfile.mkdtemp(prefix="da-eval-rerank-")))
    api.session = api.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False).json()["data"]["session"]
    db = api.c.app.state.da.require(api.session).db
    from app.retrieval import semantic as S  # noqa: PLC0415
    sem = S.SemanticSearch(Path(a.embed), None)
    sem("징계", A.legal_rows(db)[:1])  # 의미 검색 모델을 먼저 연다(메모리 증가를 재정렬 몫만 재려고)
    before = rss_mb()
    rr = R.Reranker(Path(a.rerank))
    spent = {"t": 0.0}

    def timed(q, scored):
        t = time.time()
        try:
            return rr(q, scored)
        finally:
            spent["t"] += time.time() - t

    report = {}
    total = {"n": 0, "현행": [0, 0, 0.0], "재정렬": [0, 0, 0.0], "P@1": [0, 0], "hit@3": [0, 0]}
    secs_all = []
    for path in a.cases or DEFAULT_SETS:
        sealed = "holdout" in Path(path).name
        cases = json.loads((ROOT / path).read_text(encoding="utf-8"))["cases"]
        rows, secs = [], []
        for i, c in enumerate(cases):
            got = {}
            for name, fn in (("현행", None), ("재정렬", timed)):
                spent["t"] = 0.0
                src = A.find_sources(db, c["q"], semantic=sem, reference=False, rerank=fn)
                got[name] = [f"{s['doc_id']}:{s['article_locator']}" for s in src]
            secs.append(spent["t"])
            rows.append((c.get("id", f"#{i + 1}"), metrics(got["현행"], c["expect"]), metrics(got["재정렬"], c["expect"]), got))
        res = {"cases": len(cases)}
        for j, name in ((1, "현행"), (2, "재정렬")):
            res[name] = {"hit@3": sum(r[j][0] for r in rows), "P@1": sum(r[j][1] for r in rows),
                         "MRR@3": round(100 * sum(r[j][2] for r in rows) / max(len(cases), 1), 1)}
            for k in range(3):
                total[name][k] += sum(r[j][k] for r in rows)
        total["n"] += len(cases)
        d = {"hit@3": [0, 0], "P@1": [0, 0]}
        for _cid, b, r, _g in rows:
            for j, name in ((0, "hit@3"), (1, "P@1")):
                d[name][0] += r[j] > b[j]
                d[name][1] += r[j] < b[j]
        for k in d:
            total[k][0] += d[k][0]
            total[k][1] += d[k][1]
        res["좋아짐·나빠짐"] = {k: f"+{v[0]}/-{v[1]}" for k, v in d.items()}
        changed = [r for r in rows if r[1][:2] != r[2][:2]]
        res["바뀐 사례"] = sorted(r[0] for r in changed) if sealed else [
            {"id": r[0], "P@1": f"{r[1][1]}→{r[2][1]}", "hit@3": f"{r[1][0]}→{r[2][0]}", **r[3]} for r in changed]
        res["재정렬 시간"] = {"중앙값": round(statistics.median(secs), 2), "최대": round(max(secs), 2)}
        secs_all += secs
        report[path] = res
        print(json.dumps({path: {k: v for k, v in res.items() if k != "바뀐 사례" or sealed}}, ensure_ascii=False), flush=True)
    after = rss_mb()
    n = max(total["n"], 1)
    report["합계"] = {"cases": total["n"],
                    **{name: {"hit@3": total[name][0], "P@1": total[name][1], "MRR@3": round(100 * total[name][2] / n, 1)} for name in ("현행", "재정렬")},
                    "좋아짐·나빠짐": {k: f"+{total[k][0]}/-{total[k][1]}" for k in ("hit@3", "P@1")},
                    "재정렬 시간": {"중앙값": round(statistics.median(secs_all), 2), "최대": round(max(secs_all), 2)},
                    "메모리 증가(MB)": round(after - before) if before and after else None}
    print(json.dumps({"합계": report["합계"]}, ensure_ascii=False, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
