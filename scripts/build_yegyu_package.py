"""인사혁신처 「국가공무원 복무·징계 관련 예규」(제225호, 2026. 10. 1. 시행) 제12장 징계 → 검색용 참고자료 패키지.

입력: packages/content/raw/국가공무원복무징계예규_본문.md (law.go.kr 첨부 PDF를 Firecrawl PDF 파서로 추출한 본문)
출력: packages/content/dev-package-yegyu/{package.json, articles.json, attachments.json}

- 징계업무 보조 목적에 맞춰 제12장(징계)만 포함한다. 복무(근무시간·휴가·출장 등) 장은 넣지 않는다.
- 국가공무원 대상 행정규칙이다. 군인 사건은 군인사법·군인 징계령·국방부 훈령을 기준으로 하며 이 자료는 비교·참고용이다.
- PDF 텍스트 추출본이라 일부 글자 오인식이 있을 수 있다(예: 머리말 '인사형신처'). 인용 전 원문 확인이 필요하다.

사용: python3 -I scripts/build_yegyu_package.py
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "packages/content/raw/국가공무원복무징계예규_본문.md"
OUT = ROOT / "packages/content/dev-package-yegyu"
DOC_ID = "REF_MPM_YEGYU225"
DOC_NAME = "국가공무원 복무·징계 관련 예규(인사혁신처예규 제225호) 제12장 징계"
DOC_KIND = "인사혁신처예규(국가공무원 대상·참고)"
URL = "https://www.law.go.kr/행정규칙/국가공무원복무·징계관련예규/(225,20261001)"
MAX = 2400
HEAD = re.compile(r"^(#{2,6})\s+(.*\S)\s*$")


def main() -> int:
    raw = SRC.read_text("utf-8")
    lines = raw.splitlines()
    start = next(i for i, ln in enumerate(lines) if re.match(r"^#+\s*제12장\s*$", ln))
    path: dict[int, str] = {}
    chunks: list[dict] = []
    cur = {"path": ["제12장 징계"], "lines": []}

    def flush():
        if any(x.strip() for x in cur["lines"]):
            chunks.append({"path": list(cur["path"]), "text": "\n".join(x for x in cur["lines"] if x.strip())})

    for ln in lines[start + 1 :]:
        if ln.strip() == "---" or ln.startswith("[Image:"):
            continue
        m = HEAD.match(ln)
        if m and len(m.group(2)) <= 80:
            level, title = len(m.group(1)), m.group(2).replace("**", "").strip()
            if title in ("징 계", "징계"):
                continue
            flush()
            path[level] = title
            for k in list(path):
                if k > level:
                    del path[k]
            cur = {"path": ["제12장 징계"] + [path[k] for k in sorted(path)], "lines": []}
            continue
        cur["lines"].append(ln.replace("<u>", "").replace("</u>", ""))
    flush()

    articles = []
    for i, c in enumerate(chunks):
        text = c["text"]
        parts = []
        while len(text) > MAX:
            cut = text.rfind("\n", 0, MAX)
            cut = cut if cut > MAX // 2 else MAX
            parts.append(text[:cut])
            text = text[cut:].lstrip("\n")
        parts.append(text)
        for j, p in enumerate(parts):
            articles.append({
                "id": f"{DOC_ID}:{i:04d}-{j:02d}", "doc_id": DOC_ID, "document_name": DOC_NAME, "document_kind": DOC_KIND,
                "article_locator": " > ".join(c["path"]), "title": c["path"][-1] + (f" ({j + 1})" if len(parts) > 1 else ""),
                "chapter": c["path"][1] if len(c["path"]) > 1 else c["path"][0], "text": p,
                "effective_from": "2026-10-01", "effective_to": None, "source_url": URL,
                "source_origin": "law.go.kr 첨부 PDF 텍스트 추출", "retrieved_at": "2026-11-29", "review_state": "under_review",
            })
    pkg = {
        "package_id": "dev-reference-yegyu-225", "version": "0.1.0-dev", "profile": "development", "review_state": "under_review",
        "notice": "인사혁신처 「국가공무원 복무·징계 관련 예규」 제12장(징계)의 PDF 텍스트 추출본이다. 국가공무원 대상 행정규칙으로 "
                  "군인 사건에 바로 적용되는 근거가 아니며 비교·참고용이다. 글자 오인식이 있을 수 있어 인용 전 원문 확인이 필요하다.",
        "documents": [{"doc_id": DOC_ID, "name": DOC_NAME, "kind": DOC_KIND, "issuer": "인사혁신처", "url": URL,
                       "in_force_as_of": "2026-10-01", "promulgation": "인사혁신처예규 제225호, 2026. 10. 1., 일부개정",
                       "raw_sha256": hashlib.sha256(raw.encode("utf-8")).hexdigest(), "retrieved_at": "2026-11-29",
                       "article_count": len(articles), "attachment_count": 0}],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "package.json").write_text(json.dumps(pkg, ensure_ascii=False, indent=2), "utf-8")
    (OUT / "articles.json").write_text(json.dumps(articles, ensure_ascii=False, indent=1), "utf-8")
    (OUT / "attachments.json").write_text("[]", "utf-8")
    print(f"{DOC_NAME}: 절 {len(chunks)}개, 검색 단위 {len(articles)}개")
    return 0


if __name__ == "__main__":
    sys.exit(main())
