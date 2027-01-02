"""낱말 검색에 Kiwi+BM25 점수를 결합하면 나아지는지 실제 경로(의미 검색 + 재정렬)로 잰다(2027-01-01). 제품 코드는 바꾸지 않는다.

사용: python -I scripts/eval_lexical_blend.py --out 결과.json [--lexical-only]
- 개발 147건으로 구성 하나를 고르고, 판정 62건은 현행과 그 구성만 한 번 잰다(합계와 바뀐 사례 id만 냄).
- 기준: docs/eval/2027-01-01-낱말검색-BM25결합/사전기준.md
"""
from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from tests.conftest import PASSWORD, make_api  # noqa: E402

from app.dialogue import morph  # noqa: E402
from app.inference.llm import pinned  # noqa: E402
from app.retrieval import answer as A  # noqa: E402
from app.retrieval import rerank as R  # noqa: E402
from app.retrieval import semantic as S  # noqa: E402
from app.retrieval.synonyms import expand  # noqa: E402

DEV = ["qa_cases", "qa_paraphrase_cases", "rerank_dev"]
JUDGE = ["qa_unseen_cases", "rerank_holdout"]
CONFIGS = {f"a{a}{'+감점' if m else ''}": (a, m) for a in (0.5, 0.3) for m in (False, True)}
CONTENT = {"NNG", "NNP", "NNB", "NR", "SN", "SL", "SH", "VV", "VA", "XR", "MAG"}
STOP = {"하", "되", "있", "없", "경우", "것", "수", "때", "등", "어떻게", "언제", "얼마나", "그", "안", "좀"}
K1, B = 1.2, 0.75


class Blend:
    """A.lexical_scores 자리에 끼우는 함수. 현행이 근거를 찾은 질문에서만 BM25를 더한다."""

    def __init__(self, rows):
        self.orig, self.k = A.lexical_scores, morph._kiwi()
        if self.k is None:
            raise SystemExit("형태소 분석기를 열 수 없습니다.")
        self.ids = [r["id"] for r in rows]
        self.tf = [Counter(self.toks(((r["title"] or "") + " ") * 3 + (r["text"] or ""))) for r in rows]
        self.len = [sum(t.values()) for t in self.tf]
        self.avg = sum(self.len) / max(len(rows), 1)
        self.df = Counter(w for t in self.tf for w in t)
        self.cfg, self.ms = None, []

    def toks(self, text):
        return [t.form for t in self.k.tokenize(text) if t.tag.split("-")[0] in CONTENT and t.form not in STOP]

    def bm25(self, q):
        n = len(self.tf)
        ws = [(w, math.log(1 + (n - self.df[w] + 0.5) / (self.df[w] + 0.5))) for w in set(self.toks(q)) if w in self.df]
        return [sum(i * t[w] * (K1 + 1) / (t[w] + K1 * (1 - B + B * ln / self.avg)) for w, i in ws if w in t) for t, ln in zip(self.tf, self.len)]

    def __call__(self, question, rows):
        kws, idf, scored = self.orig(question, rows)
        if self.cfg is None or not scored:
            return kws, idf, scored
        assert [r["id"] for r in rows] == self.ids
        t0 = time.perf_counter()
        a, penal = self.cfg
        q = (question or "")[:200]
        bm = self.bm25(q + " " + " ".join(expand(q)))
        if penal:  # 현행 점수의 감점(징계 장 밖 군인사법, 처분 수준 질문이 아닐 때의 별표)을 똑같이 준다
            sizing = "양정" in kws or bool(re.search(r"기준|처리기준|가중|감경|수위|얼마|퍼센트|금액", question or ""))
            for i, r in enumerate(rows):
                if r["doc_id"] == "LAW_MPA" and not (r["chapter"] or "").startswith("제10장"):
                    bm[i] *= 0.5
                if r["chapter"] == "별표" and not sizing:
                    bm[i] *= 0.4
        cur = {r["id"]: s for s, r in scored}
        mc, mb = max(cur.values()), max(bm) or 1.0
        order = {d: i for i, d in enumerate(A.LEGAL_DOCS)}
        out = [(a * cur.get(r["id"], 0.0) / mc + (1 - a) * b / mb, r) for r, b in zip(rows, bm)]
        out = sorted((x for x in out if x[0] > 0), key=lambda x: (-x[0], order.get(x[1]["doc_id"], 9), x[1]["article_locator"] or ""))
        self.ms.append((time.perf_counter() - t0) * 1000)
        return kws, idf, out


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--lexical-only", action="store_true", help="모델 없이 낱말 검색만(도구 확인용, 판정에 쓰지 않음)")
    a = ap.parse_args()
    api = make_api(Path(tempfile.mkdtemp(prefix="da-eval-lex-")))
    api.session = api.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False).json()["data"]["session"]
    db = api.c.app.state.da.require(api.session).db
    sem = rr = None
    if not a.lexical_only:
        em, rm = ROOT / "models/e5/model-manifest.json", ROOT / "models/rerank/model-manifest.json"
        for p, name in ((em, "embed"), (rm, "rerank")):
            m = json.loads(p.read_text("utf-8"))
            import hashlib  # noqa: PLC0415
            if not pinned(m, name) or hashlib.sha256((p.parent / m["file"]).read_bytes()).hexdigest() != m["sha256"]:
                raise SystemExit(f"{name}: 배포되는 모델 파일이 아닙니다.")
        raw_sem, simc = S.SemanticSearch(em, None), {}

        def sem(q, rows):  # 같은 질문의 유사도는 구성과 무관하다 — 한 번만 계산
            if q not in simc:
                simc[q] = raw_sem(q, rows)
            return simc[q]
        sem.sem_min, sem.sem_only_min = raw_sem.sem_min, raw_sem.sem_only_min
        scorer, pairs = R.Reranker(rm)._precise, {}

        def precise(q, docs):  # 같은 (질문, 글)의 점수도 구성과 무관하다
            for d in docs:
                if (q, d) not in pairs:
                    pairs[(q, d)] = scorer(q, [d])[0]
            return [pairs[(q, d)] for d in docs]
        rr = R.Reranker(rm, precise=precise)
    blend = Blend(A.legal_rows(db))
    A.lexical_scores = blend

    def run(names, cfg):
        blend.cfg = CONFIGS.get(cfg)
        out = {}
        for n in names:
            for i, c in enumerate(json.loads((ROOT / f"tests/eval/{n}.json").read_text("utf-8"))["cases"]):
                got = [f"{s['doc_id']}:{s['article_locator']}" for s in A.find_sources(db, c["q"], semantic=sem, reference=False, rerank=rr)]
                out[f"{n}:{c.get('id', i + 1)}"] = next((k + 1 for k, g in enumerate(got[:3]) if g in c["expect"]), 0 if got else -1)
        return out

    def summ(v, n=None):
        xs = [r for k, r in v.items() if n is None or k.startswith(n + ":")]
        return {"건수": len(xs), "첫 결과": sum(r == 1 for r in xs), "상위 3개": sum(r > 0 for r in xs), "근거 없음": sum(r < 0 for r in xs)}

    def diff(b, c, hit):
        up, dn = [k for k in b if not hit(b[k]) and hit(c[k])], [k for k in b if hit(b[k]) and not hit(c[k])]
        return {"좋아짐": len(up), "나빠짐": len(dn), "좋아진 id": up, "나빠진 id": dn}

    rep = {"모드": "낱말만" if a.lexical_only else "실제 경로", "개발": {}, "판정": {}}
    t0, dev = time.time(), {}
    for cfg in ["현행", *CONFIGS]:
        dev[cfg] = run(DEV, cfg)
        rep["개발"][cfg] = {"합계": summ(dev[cfg]), **{n: summ(dev[cfg], n) for n in DEV}}
        print("개발", cfg, json.dumps(rep["개발"][cfg], ensure_ascii=False), f"{time.time() - t0:.0f}초", flush=True)
    pick = max(CONFIGS, key=lambda c: (summ(dev[c])["상위 3개"], summ(dev[c])["첫 결과"], CONFIGS[c][0], not CONFIGS[c][1]))
    rep["고른 구성"] = pick
    print("고른 구성", pick, flush=True)
    both = {"현행": dict(dev["현행"]), pick: dict(dev[pick])}
    if not a.lexical_only:  # 도구 확인 때는 판정 세트를 열지 않는다
        for cfg in ("현행", pick):
            v = run(JUDGE, cfg)
            both[cfg].update(v)
            rep["판정"][cfg] = {"합계": summ(v), **{n: summ(v, n) for n in JUDGE}}
            print("판정", cfg, json.dumps(rep["판정"][cfg], ensure_ascii=False), f"{time.time() - t0:.0f}초", flush=True)
    for name, hit in (("상위 3개", lambda r: r > 0), ("첫 결과", lambda r: r == 1)):
        rep[f"전체 짝 비교({name})"] = diff(both["현행"], both[pick], hit)
    rep["BM25 추가 시간(ms)"] = {"중앙값": round(statistics.median(blend.ms), 2), "최대": round(max(blend.ms), 2)}
    print(json.dumps({k: v for k, v in rep.items() if k not in ("개발", "판정")}, ensure_ascii=False, indent=1))
    Path(a.out).write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
