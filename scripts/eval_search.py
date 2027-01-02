"""근거 검색 평가(계획 4 Task 3). 개발 자료 패키지를 임시 암호화 DB에 설치하고 평가 세트를 돌린다.

contains: 낱말이 모두 들어 있거나, 띄어쓰기를 지운 구문(3글자 이상)이 들어 있는 조문을 모두 찾았는지(재현율).
locator: 첫 결과의 위치값. hint: 구법 용어 안내(retrieval/terms.py, 없으면 건너뜀).
전체 재현율이 1.0 미만이거나 locator·hint가 하나라도 틀리면 종료 코드 1.
사용: backend/.venv/bin/python -I scripts/eval_search.py
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.retrieval import knowledge as K  # noqa: E402
from tests.conftest import PASSWORD, make_api  # noqa: E402


def truth(db, q: str) -> set:
    terms = [t for t in q.split() if t]
    whole = re.sub(r"\s+", "", q)
    out = set()
    for r in db.q("SELECT id, title, text FROM source_articles WHERE effective_to IS NULL OR effective_to >= date('now')"):  # 끝난 옛 판은 검색 대상이 아니다
        hay = r["title"] + "\n" + r["text"]
        # 띄어쓰기 무시는 3글자 이상만: 2글자는 '것의 결과'가 '의결'로 잡히는 오탐이 생긴다
        if all(t in hay for t in terms) or (len(whole) >= 3 and whole in re.sub(r"\s+", "", r["title"] + r["text"])):
            out.add(r["id"])
    return out


def main() -> int:
    cases = json.loads((ROOT / "tests/eval/search_cases.json").read_text(encoding="utf-8"))["cases"]
    api = make_api(Path(tempfile.mkdtemp(prefix="da-eval-search-")))
    api.session = api.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False).json()["data"]["session"]
    db = api.c.app.state.da.require(api.session).db
    try:
        from app.retrieval import terms as T  # Task 4
    except ImportError:
        T = None
    found = want = 0
    bad = []
    for c in cases:
        q = c["q"]
        if c["type"] == "contains":
            t = truth(db, q)
            got = {r["id"] for r in K.search(db, q, limit=100000)}
            hit = len(t & got)
            found, want = found + hit, want + len(t)
            print(f"contains  {q:<14} {hit}/{len(t)}")
            if hit < len(t):
                bad.append(q)
        elif c["type"] == "locator":
            r = K.search(db, q, limit=1)
            loc = r[0]["article_locator"] if r else None
            print(f"locator   {q:<14} {loc} (기대 {c['expect']})")
            if loc != c["expect"]:
                bad.append(q)
        elif c["type"] == "hint":
            if T is None:
                print(f"hint      {q:<14} 건너뜀(terms 미구현)")
                continue
            h = T.hints(q)
            cur = h[0]["current"] if h else None
            print(f"hint      {q:<14} {cur} (기대 {c['expect']})")
            if cur != c["expect"]:
                bad.append(q)
    recall = found / want if want else 1.0
    print(json.dumps({"recall": round(recall, 4), "found": found, "want": want, "failed": bad}, ensure_ascii=False))
    return 0 if recall == 1.0 and not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
