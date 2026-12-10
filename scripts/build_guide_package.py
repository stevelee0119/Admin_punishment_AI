"""HWPX 교재(보충교재·해설서)를 자료 패키지로 만든다(2026-12-09 사용자 요청).

사용:
  python3 -I scripts/build_guide_package.py <교재.hwpx> --name "징계업무 보충교재(2026)" [--doc-id REF_GUIDE]
      [--issuer 발간처] [--as-of 2026-12] [--page-offset 0] [--dry-run]

출력: packages/content/dev-package-guide/{package.json, articles.json, attachments.json}
다음: `backend/.venv/bin/python -I scripts/build_semantic_index.py`(의미 색인에 교재 조각을 더한다) →
      `scripts/eval_guide.py`(교재 검색 평가).

- 교재가 바뀌면(추가·삭제·수정) 고친 HWPX로 --version을 올려 다시 만들고 scripts/sign_update.py로 서명해 .daup으로 보낸다.
  앱은 패키지를 통째로 바꾸고(없어진 대목은 지워짐) 바뀐 문단의 검색 색인을 그 PC에서 스스로 보충한다(retrieval/semantic.sync).
- 문서 id는 'REF_GUIDE'로 시작해야 한다(교재 검색 `retrieval/guide.py`가 이 머리의 자료를 찾는다; 여러 권이면 REF_GUIDE2 …).
- 끝에 나오는 보고(제목 방식·절 수·쪽 추정·앞부분 글자 수)를 보고 목차가 제대로 잡혔는지 확인한다.
  절이 지나치게 적거나 '(앞부분)'이 크면 원고가 개요·번호 꼴 제목을 쓰지 않은 것이다(scripts/guide_hwpx.py 머리말 참고).
- 교재 원본은 저장소에 넣지 않는다(패키지의 글자만 커밋한다). 비공개 자료면 패키지도 커밋하지 않는다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import guide_hwpx as G  # noqa: E402

OUT = ROOT / "packages/content/dev-package-guide"
KIND = "참고자료(보충교재·법적 효력 없음)"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("hwpx")
    ap.add_argument("--name", required=True)
    ap.add_argument("--doc-id", default="REF_GUIDE")
    ap.add_argument("--issuer", default="")
    ap.add_argument("--as-of", default="")
    ap.add_argument("--kind", default=KIND)
    ap.add_argument("--notice", default="")
    ap.add_argument("--page-offset", type=int, default=0)
    ap.add_argument("--version", default="0.1.0", help="패키지 버전. 교재를 고쳐 업데이트(.daup)로 보낼 때마다 올린다(앱은 더 높은 버전만 받는다)")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    src = Path(a.hwpx)
    if not a.doc_id.startswith("REF_GUIDE"):
        print("문서 id는 REF_GUIDE로 시작해야 합니다.", file=sys.stderr)
        return 2
    today = date.today().isoformat()
    arts, report = G.articles(src, a.doc_id, a.name, a.kind, f"사용자 제공 HWPX({src.name})", today, a.page_offset)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    if not arts:
        print("본문을 찾지 못했습니다.", file=sys.stderr)
        return 1
    if a.dry_run:
        for x in arts[:8]:
            print("-", x["article_locator"], "|", x["text"][:60].replace("\n", " / "))
        return 0
    pkg = {
        "package_id": "dev-reference-guide-" + a.doc_id.lower().removeprefix("ref_"), "version": a.version, "profile": "development",
        "review_state": "under_review",
        "notice": a.notice or f"「{a.name}」은 업무 참고 자료이며 근거 법령이 아니다. 법령과 다르면 법령 원문을 따른다. 쪽 번호는 원고 파일에서 추정한 값이다.",
        "documents": [{"doc_id": a.doc_id, "name": a.name, "kind": a.kind, "issuer": a.issuer, "url": "사용자 제공 HWPX",
                       "in_force_as_of": a.as_of, "promulgation": "", "raw_sha256": hashlib.sha256(src.read_bytes()).hexdigest(),
                       "retrieved_at": today, "article_count": len(arts), "attachment_count": 0,
                       "pages": report["pages_estimated"], "heading_mode": report["heading_mode"]}],
    }
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "package.json").write_text(json.dumps(pkg, ensure_ascii=False, indent=2), "utf-8")
    (out / "articles.json").write_text(json.dumps(arts, ensure_ascii=False, indent=1), "utf-8")
    (out / "attachments.json").write_text("[]", "utf-8")
    print(f"{a.name}: 검색 단위 {len(arts)}개 → {out}")
    return 0


if __name__ == "__main__":
    # Windows 콘솔(cp1252 등)에서 한글 출력 오류가 나지 않게(-I는 PYTHONIOENCODING을 무시한다)
    for _s in (sys.stdout, sys.stderr):
        if hasattr(_s, "reconfigure"):
            _s.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
