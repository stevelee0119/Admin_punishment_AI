"""인사혁신처 「2022 징계업무편람」 PDF → 검색용 참고자료 패키지.

입력: packages/content/raw/manual/source.pdf (사용자 제공 파일)
출력: packages/content/dev-package-manual/{package.json, articles.json, attachments.json}

- 편람 본문을 목차 제목(01. … / 가. …) 단위로 나누고 PDF 쪽 번호를 붙인다. 긴 절은 문단 경계로 나눈다.
- 이 자료는 국가공무원 징계업무 참고·보조 자료이며 편람 스스로 '법적 효력이 없다'고 밝힌다.
  군인 사건(군인사법·군인 징계령)에 바로 적용되는 근거가 아니므로 document_kind와 notice로 구분 표시한다.
- 2022년 9월 발간 기준이며 이후 법령 개정은 반영되어 있지 않다.

사용: python3 -I scripts/build_manual_package.py   (poppler의 pdftotext 필요)
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "packages/content/raw/manual/source.pdf"
OUT = ROOT / "packages/content/dev-package-manual"
DOC_ID = "REF_MPM2022"
DOC_NAME = "2022 징계업무편람(인사혁신처)"
DOC_KIND = "참고자료(국가공무원 대상·법적 효력 없음)"
RETRIEVED_AT = "2026-11-29"
MAX_CHARS = 2400

MAJOR = re.compile(r"^(\d{2})\.\s+(\S.{1,60})$")
MINOR = re.compile(r"^([가-하])\.\s+(\S.{1,60})$")
NOISE = re.compile(r"^(2022\s*징계업무\s*편람|2022\s*징계업무처리요령|MINISTRY OF PERSONNEL|MANAGEMENT|[ivxlc]+|\d{1,3})$", re.I)


def page_count() -> int:
    out = subprocess.run(["pdfinfo", str(SRC)], capture_output=True, text=True, check=False).stdout
    return int(re.search(r"^Pages:\s+(\d+)", out, re.M).group(1))


def page_text(n: int) -> list[str]:
    out = subprocess.run(["pdftotext", "-f", str(n), "-l", str(n), str(SRC), "-"], capture_output=True, text=True, check=False).stdout
    lines = [ln.replace("\x08", " ").strip() for ln in out.splitlines()]
    return [ln for ln in lines if ln]


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s)


def main() -> int:
    if not SRC.exists():
        print(f"missing {SRC}", file=sys.stderr)
        return 1
    pages = page_count()
    texts = {n: page_text(n) for n in range(1, pages + 1)}
    # 1) 목차 쪽 판별: '번호. 제목 쪽수' 형태 줄이 많은 쪽. 본문 표제는 목차에 있는 제목만 인정한다.
    toc_major: set[str] = set()
    toc_minor: set[str] = set()
    toc_pages: set[int] = set()
    entry = re.compile(r"^(\d{2}|[가-하])\.\s*(.+?)\s*(\d{1,3})?$")
    for n, lines in texts.items():
        hits = []
        for i, ln in enumerate(lines):
            m = entry.match(ln)
            if not m:
                continue
            has_page = bool(m.group(3)) or (i + 1 < len(lines) and re.fullmatch(r"\d{1,3}", lines[i + 1] or ""))
            if has_page:
                hits.append((m.group(1), m.group(2)))
        if len(hits) >= 6:
            toc_pages.add(n)
            for ln in lines:  # 목차 쪽의 모든 항목(쪽수 표기가 떨어진 줄 포함)
                m = entry.match(ln)
                if m:
                    (toc_major if m.group(1).isdigit() else toc_minor).add(_norm(m.group(2)))
    body_start = min(toc_pages) if toc_pages else 1
    chunks: list[dict] = []
    major = minor = None
    cur: dict | None = None

    def flush():
        if cur and cur["lines"]:
            chunks.append(cur.copy())

    first_toc = min(toc_pages) if toc_pages else 1
    head_major = re.compile(r"^(\d{2})\.?\s+(\S.{1,80})$")
    for n in range(first_toc, pages + 1):
        if n in toc_pages:
            continue
        lines = texts[n]
        skip_next = False
        for idx, ln in enumerate(lines):
            if skip_next:
                skip_next = False
                continue
            # 본문 장 표제: '01' 줄 다음에 제목 줄이 오는 형태
            if re.fullmatch(r"\d{2}", ln) and idx + 1 < len(lines) and _norm(lines[idx + 1]) in toc_major:
                flush()
                major, minor = f"{ln}. {lines[idx + 1]}", None
                cur = {"major": major, "minor": None, "page_from": n, "page_to": n, "lines": []}
                skip_next = True
                continue
            m1, m2 = head_major.match(ln), MINOR.match(ln)
            if m1 and _norm(m1.group(2)) in toc_major:
                flush()
                major, minor = f"{m1.group(1)}. {m1.group(2)}", None
                cur = {"major": major, "minor": None, "page_from": n, "page_to": n, "lines": []}
                continue
            if m2 and major and _norm(m2.group(2)) in toc_minor:
                flush()
                minor = f"{m2.group(1)}. {m2.group(2)}"
                cur = {"major": major, "minor": minor, "page_from": n, "page_to": n, "lines": []}
                continue
            if major is None:
                continue  # 발간사 등 목차 이전 부분은 제외
            if cur is None:
                cur = {"major": "머리말", "minor": None, "page_from": n, "page_to": n, "lines": []}
            if not NOISE.match(ln):
                cur["lines"].append(ln)
            cur["page_to"] = n
    flush()

    articles = []
    for i, c in enumerate(chunks):
        text = "\n".join(c["lines"])
        parts, buf = [], ""
        for para in re.split(r"\n(?=[○•▶①-⑳□■\-※]|\d+\)|[가-하]\))", text):
            if len(buf) + len(para) > MAX_CHARS and buf:
                parts.append(buf)
                buf = para
            else:
                buf = (buf + "\n" + para) if buf else para
        if buf:
            parts.append(buf)
        # 문단 기호가 없어 길게 남은 덩어리는 줄 경계에서 다시 나눈다.
        hard: list[str] = []
        for p in parts:
            while len(p) > MAX_CHARS:
                cut = p.rfind("\n", 0, MAX_CHARS)
                cut = cut if cut > MAX_CHARS // 2 else MAX_CHARS
                hard.append(p[:cut])
                p = p[cut:].lstrip("\n")
            if p:
                hard.append(p)
        parts = hard
        title = c["minor"] or c["major"]
        for j, p in enumerate(parts):
            loc = f"{c['major']}" + (f" > {c['minor']}" if c["minor"] else "") + f" (PDF {c['page_from']}~{c['page_to']}쪽)"
            articles.append({
                "id": f"{DOC_ID}:{i:04d}-{j:02d}", "doc_id": DOC_ID, "document_name": DOC_NAME, "document_kind": DOC_KIND,
                "article_locator": loc, "title": title + (f" ({j + 1})" if len(parts) > 1 else ""), "chapter": c["major"],
                "text": p, "effective_from": None, "effective_to": None,
                "source_url": "사용자 제공 PDF(인사혁신처 발간, 2022. 9.)", "source_origin": "사용자 제공 파일",
                "retrieved_at": RETRIEVED_AT, "review_state": "under_review",
            })
    raw = SRC.read_bytes()
    pkg = {
        "package_id": "dev-reference-mpm-2022", "version": "0.1.0-dev", "profile": "development", "review_state": "under_review",
        "notice": "인사혁신처 「2022 징계업무편람」은 국가공무원 징계업무 참고·보조 자료이며 편람 스스로 법적 효력이 없다고 밝힌다. "
                  "군인 사건은 군인사법·군인 징계령 등을 기준으로 하며, 이 자료는 개념·절차 이해와 판례·질의회신 참고에만 사용한다. "
                  "2022년 9월 기준으로 이후 법령 개정은 반영되어 있지 않다.",
        "documents": [{"doc_id": DOC_ID, "name": DOC_NAME, "kind": DOC_KIND, "issuer": "인사혁신처",
                       "url": "사용자 제공 PDF", "in_force_as_of": "2022-09", "promulgation": "발간등록번호 11-1760000-000016-14",
                       "raw_sha256": hashlib.sha256(raw).hexdigest(), "retrieved_at": RETRIEVED_AT,
                       "article_count": len(articles), "attachment_count": 0, "pages": pages, "body_start_page": body_start}],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "package.json").write_text(json.dumps(pkg, ensure_ascii=False, indent=2), "utf-8")
    (OUT / "articles.json").write_text(json.dumps(articles, ensure_ascii=False, indent=1), "utf-8")
    (OUT / "attachments.json").write_text("[]", "utf-8")
    print(f"{DOC_NAME}: {pages}쪽, 본문 시작 PDF {body_start}쪽, 검색 단위 {len(articles)}개 (절 {len(chunks)}개)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
