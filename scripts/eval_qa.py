"""근거 질의응답(RAG) 평가(계획 5). 개발 자료 패키지를 임시 암호화 DB에 설치하고 평가 세트를 돌린다.

기본: 검색 — 정답 조문이 상위 3개 근거에 드는 비율(적중률). 14/15 미만이면 종료 코드 1.
--llm: 실제 Kanana(models/kanana/model-manifest.json)로 쉬운 말 정리를 만들고, 원문 대조 검사 통과율과 질문당 시간을 잰다.
사용: backend/.venv/bin/python -I scripts/eval_qa.py [--llm]
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.retrieval import answer as A  # noqa: E402
from tests.conftest import PASSWORD, make_api  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", action="store_true")
    a = ap.parse_args()
    cases = json.loads((ROOT / "tests/eval/qa_cases.json").read_text(encoding="utf-8"))["cases"]
    api = make_api(Path(tempfile.mkdtemp(prefix="da-eval-qa-")))
    api.session = api.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False).json()["data"]["session"]
    db = api.c.app.state.da.require(api.session).db
    adapter = None
    if a.llm:
        from app.inference.kanana import KananaAdapter  # noqa: PLC0415
        adapter = KananaAdapter(ROOT / "models/kanana/model-manifest.json")
        print("Kanana:", adapter.status())
        from app.dialogue import qa  # noqa: PLC0415
    hits, ok, times, rows = 0, 0, [], []
    for c in cases:
        src = A.find_sources(db, c["q"])
        got = [f"{s['doc_id']}:{s['article_locator']}" for s in src]
        hit = any(g in c["expect"] for g in got)
        hits += hit
        line = {"q": c["q"], "hit": hit, "top3": got}
        if adapter is not None and src:
            t = time.time()
            r = qa.summarize(adapter, c["q"], src)
            dt = round(time.time() - t, 1)
            times.append(dt)
            ok += r["state"] == "ok"
            line.update({"summary": r.get("state"), "seconds": dt, "text": r.get("text"), "reason": r.get("reason")})
        rows.append(line)
        print(json.dumps(line, ensure_ascii=False))
    res = {"retrieval_hit": f"{hits}/{len(cases)}"}
    if adapter is not None:
        res.update({"summary_ok": f"{ok}/{len(times)}", "seconds_avg": round(sum(times) / len(times), 1) if times else None,
                    "seconds_max": max(times) if times else None})
    print(json.dumps(res, ensure_ascii=False))
    return 0 if hits >= len(cases) - 1 else 1


if __name__ == "__main__":
    raise SystemExit(main())
