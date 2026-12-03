"""사용자 제공 통계 CSV → 검색용 통계 참고자료 패키지.

입력: packages/content/raw/stats/dismissal_by_year_20251231.csv (연도, 파면, 해임; UTF-8로 변환본)
출력: packages/content/dev-package-stats/{package.json, articles.json, attachments.json}

- 원 파일명은 업로드 과정에서 확인되지 않았고, 파일 안에 대상 집단(국가공무원·군인 등)·출처 기관이 없다.
  따라서 출처와 대상 범위를 '확인 필요'로 기록하고 화면에 그대로 표시한다.
- 통계는 개별 사건의 징계 양정 근거로 사용하지 않는다(PRD: 자동 징계 여부·양정 결정 제외).
- 숫자는 원본 그대로 옮기며 합계·증감률 등 파생값은 만들지 않는다.

사용: python3 -I scripts/build_stats_package.py
"""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "packages/content/raw/stats/dismissal_by_year_20251231.csv"
OUT = ROOT / "packages/content/dev-package-stats"
DOC_ID = "STAT_DISMISSAL"
DOC_NAME = "연도별 파면·해임 인원 통계(사용자 제공 CSV)"
DOC_KIND = "통계 참고자료(출처·대상 범위 확인 필요)"
RETRIEVED_AT = "2026-11-29"


def main() -> int:
    raw = SRC.read_bytes()
    rows = list(csv.DictReader(raw.decode("utf-8").splitlines()))
    if not rows or set(rows[0]) != {"연도", "파면", "해임"}:
        print("unexpected columns", file=sys.stderr)
        return 1
    for r in rows:
        int(r["연도"]), int(r["파면"]), int(r["해임"])  # 형식 검증
    years = sorted(int(r["연도"]) for r in rows)
    table = "\n".join(f"{r['연도']}년: 파면 {r['파면']}명, 해임 {r['해임']}명" for r in sorted(rows, key=lambda x: x["연도"], reverse=True))
    caveat = ("출처 기관과 대상 집단(국가공무원·군인 등)이 파일에 표시되어 있지 않아 확인이 필요합니다. "
              "통계는 추세 참고용이며 개별 사건의 징계 종류를 정하는 근거로 사용하지 않습니다.")
    articles = [{
        "id": f"{DOC_ID}:table", "doc_id": DOC_ID, "document_name": DOC_NAME, "document_kind": DOC_KIND,
        "article_locator": f"연도별 표 ({years[0]}~{years[-1]})", "title": "연도별 파면·해임 인원",
        "chapter": None, "text": table + "\n\n※ " + caveat,
        "effective_from": None, "effective_to": None,
        "source_url": "사용자 제공 CSV(파일명 끝 표기 20251231, 원 파일명 미확인)", "source_origin": "사용자 제공 파일",
        "retrieved_at": RETRIEVED_AT, "review_state": "under_review",
    }]
    for r in rows:
        articles.append({
            "id": f"{DOC_ID}:{r['연도']}", "doc_id": DOC_ID, "document_name": DOC_NAME, "document_kind": DOC_KIND,
            "article_locator": f"{r['연도']}년", "title": f"{r['연도']}년 파면·해임 인원", "chapter": None,
            "text": f"{r['연도']}년 파면 {r['파면']}명, 해임 {r['해임']}명.\n※ {caveat}",
            "effective_from": None, "effective_to": None,
            "source_url": articles[0]["source_url"], "source_origin": "사용자 제공 파일",
            "retrieved_at": RETRIEVED_AT, "review_state": "under_review",
        })
    pkg = {
        "package_id": "dev-stats-dismissal-20251231", "version": "0.1.0-dev", "profile": "development", "review_state": "under_review",
        "notice": caveat,
        "documents": [{"doc_id": DOC_ID, "name": DOC_NAME, "kind": DOC_KIND, "issuer": "확인 필요",
                       "url": "사용자 제공 CSV", "in_force_as_of": "2025-12-31(파일명 표기 기준, 확인 필요)",
                       "promulgation": "", "raw_sha256": hashlib.sha256(raw).hexdigest(), "retrieved_at": RETRIEVED_AT,
                       "article_count": len(articles), "attachment_count": 0,
                       "data": [{"year": int(r["연도"]), "pamyeon": int(r["파면"]), "haeim": int(r["해임"])} for r in rows]}],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "package.json").write_text(json.dumps(pkg, ensure_ascii=False, indent=2), "utf-8")
    (OUT / "articles.json").write_text(json.dumps(articles, ensure_ascii=False, indent=1), "utf-8")
    (OUT / "attachments.json").write_text("[]", "utf-8")
    print(f"{DOC_NAME}: {len(rows)}개 연도({years[0]}~{years[-1]}), 검색 단위 {len(articles)}개")
    return 0


if __name__ == "__main__":
    sys.exit(main())
