"""근거 질의응답(RAG) 평가(계획 5). 개발 자료 패키지를 임시 암호화 DB에 설치하고 평가 세트를 돌린다.

기본: 검색 — 정답 조문이 상위 3개 근거에 드는 비율(적중률). 14/15 미만이면 종료 코드 1.
--llm: 실제 Kanana(models/ax4/model-manifest.json)가 근거 문장 중 답하는 문장을 고르게 하고(원문 강조형),
       고른 문장에 핵심 표현(key)이 들어 있는 비율과 질문당 시간을 잰다.
사용: backend/.venv/bin/python -I scripts/eval_qa.py [--llm] [--cases tests/eval/qa_paraphrase_cases.json --min 0.9 --quiet] [--semantic]
"""
from __future__ import annotations

import os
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
    ap.add_argument("--cases", default="tests/eval/qa_cases.json", help="평가 세트(바꿔 말한 질문: tests/eval/qa_paraphrase_cases.json)")
    ap.add_argument("--min", type=float, default=None, help="통과 기준 적중률(기본: 1건 빼고 모두)")
    ap.add_argument("--quiet", action="store_true", help="틀린 질문만 출력")
    ap.add_argument("--semantic", action="store_true", help="의미 검색 혼합(models/e5, 색인 packages/content/semantic-index)")
    ap.add_argument("--embed-manifest", default=None, help="다른 임베딩 모델 비교용 manifest")
    ap.add_argument("--embed-index", default=None, help="그 모델로 만든 색인 폴더")
    ap.add_argument("--explain", action="store_true", help="--llm과 함께: 문장 고르기 뒤 AI 설명까지 만들어 시간을 잰다(앞부분 재사용 확인)")
    a = ap.parse_args()
    cases = json.loads((ROOT / a.cases).read_text(encoding="utf-8"))["cases"]
    api = make_api(Path(tempfile.mkdtemp(prefix="da-eval-qa-")))
    api.session = api.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False).json()["data"]["session"]
    db = api.c.app.state.da.require(api.session).db
    adapter = None
    if a.llm:
        from app.inference.kanana import KananaAdapter  # noqa: PLC0415
        adapter = KananaAdapter(Path(os.environ.get("DA_EVAL_MANIFEST") or ROOT / "models/ax4/model-manifest.json"))  # 모델 파일 비교용
        print("Kanana:", adapter.status())
        from app.dialogue import qa  # noqa: PLC0415
    sem = None
    if a.semantic:
        from app.retrieval import semantic as S  # noqa: PLC0415
        sem = S.SemanticSearch(Path(a.embed_manifest) if a.embed_manifest else ROOT / "models/e5/model-manifest.json",
                               Path(a.embed_index) if a.embed_index else None)
    hits, ok, times, rows = 0, 0, [], []
    for c in cases:
        src = A.find_sources(db, c["q"], semantic=sem)
        got = [f"{s['doc_id']}:{s['article_locator']}" for s in src]
        hit = any(g in c["expect"] for g in got)
        hits += hit
        line = {"q": c["q"], "hit": hit, "top3": got}
        if adapter is not None and src:
            t = time.time()
            r = qa.select(adapter, c["q"], src)
            dt = round(time.time() - t, 1)
            if a.explain:
                from app.inference import explainer as X  # noqa: PLC0415
                t2 = time.time()
                e = X.Explainer(None, complete=lambda s_, u_: adapter.complete_text(s_, u_, X.MAX_TOKENS)).explain(c["q"], qa.fit(adapter, c["q"], src))
                line_ex = {"explain_state": e["state"], "explain_seconds": round(time.time() - t2, 1), "explain": e["text"][:120]}
            else:
                line_ex = {}
            times.append(dt)
            picked = " ".join(p["text"] for p in r.get("picks", []))
            key_ok = r["state"] == "ok" and c.get("key", "") in picked
            ok += key_ok
            line.update({"select": r.get("state"), "key_hit": key_ok, "seconds": dt, "picks": [p["label"] + " " + p["text"][:60] for p in r.get("picks", [])],
                         **line_ex})
        rows.append(line)
        if not a.quiet or not hit:
            print(json.dumps(line, ensure_ascii=False))
    res = {"retrieval_hit": f"{hits}/{len(cases)}"}
    if adapter is not None:
        res.update({"key_sentence_hit": f"{ok}/{len(times)}", "seconds_avg": round(sum(times) / len(times), 1) if times else None,
                    "seconds_max": max(times) if times else None})
    print(json.dumps(res, ensure_ascii=False))
    need = len(cases) - 1 if a.min is None else a.min * len(cases)
    return 0 if hits >= need else 1


if __name__ == "__main__":
    raise SystemExit(main())
