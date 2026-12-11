"""imatrix 보정 텍스트 만들기(P1, 2026-12-06): 양자화 때 어떤 가중치가 중요한지 재는 데 쓰는 한국어 글.

- 앱이 실제로 다루는 글과 같은 갈래만 쓴다: 공개 법령·훈령 원문(자료 패키지), 징계혐의사실 기재례, 참고 판례 요지.
- 평가 세트(tests/eval/*, 특히 봉인 세트)는 넣지 않는다 — 평가 문장에 맞춘 양자화가 되지 않도록.
- 결과: 한 줄에 한 덩어리, 덩어리 사이 빈 줄(llama-imatrix가 그대로 토큰화한다).

사용: python3 -I scripts/build_imatrix_calib.py <출력 파일>
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTENT = ROOT / "packages/content"


def chunks() -> list[str]:
    out: list[str] = []
    for pkg in sorted(CONTENT.glob("dev-package*/articles.json")):
        for a in json.loads(pkg.read_text(encoding="utf-8")):
            if a.get("deleted") or not a.get("text"):
                continue
            out.append(f"{a['document_name']} {a['article_locator']}({a.get('title') or ''})\n{a['text']}")
    ex = json.loads((CONTENT / "examples/allegation_examples.json").read_text(encoding="utf-8"))
    for c in ex["cases"]:
        out.append("\n".join(s["text"] for s in c["sections"]))
    pr = json.loads((CONTENT / "precedents/precedents.json").read_text(encoding="utf-8"))
    for p in pr.get("precedents", pr if isinstance(pr, list) else []):
        body = " ".join(str(p.get(k) or "") for k in ("title", "summary", "holding", "facts") if p.get(k))
        if body.strip():
            out.append(body)
    return out


def main() -> int:
    dest = Path(sys.argv[1])
    cs = chunks()
    random.Random(20261206).shuffle(cs)  # 문서 종류가 고르게 섞이도록(고정 씨앗으로 재현 가능)
    dest.write_text("\n\n".join(cs) + "\n", encoding="utf-8")
    print(f"{dest}: 덩어리 {len(cs)}개, {sum(len(c) for c in cs):,}자")
    return 0


if __name__ == "__main__":
    sys.exit(main())
