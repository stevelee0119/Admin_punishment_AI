"""국가법령정보센터 수집본(markdown) → 개발용 근거·서식 패키지 (PRD §9.4, §11).

입력: packages/content/raw/*.md (law.go.kr 화면을 수집한 원문)
출력: packages/content/dev-package/{package.json, articles.json, attachments.json}

- 조문 단위로 분리하고 법령명·조문 위치·제목·원문·출처 URL·수집일·공포/시행 정보를 붙인다.
- 같은 조문의 시행예정 버전([시행일: ...] 표시)은 별도 레코드로 두고 시행일을 기록한다.
- review_state는 모두 'under_review'다. 원문 수집이며 법무 검토 완료가 아니다.
- 별표·별지 서식은 번호·제목·HWP/PDF 다운로드 주소만 목록화한다(서식 파일 자체는 별도 확보).

사용: python3 -I scripts/build_content_package.py
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "packages/content/raw"
OUT = ROOT / "packages/content/dev-package"
RETRIEVED_AT = "2026-11-29"

SOURCES = [
    {"file": "군인사법.md", "doc_id": "LAW_MPA", "name": "군인사법", "kind": "법률",
     "issuer": "국방부", "url": "https://www.law.go.kr/법령/군인사법"},
    {"file": "군인복무기본법.md", "doc_id": "LAW_MSB", "name": "군인의 지위 및 복무에 관한 기본법", "kind": "법률",
     "issuer": "국방부", "url": "https://www.law.go.kr/법령/군인의지위및복무에관한기본법", "retrieved_at": "2026-12-01"},
    {"file": "도로교통법_제44조.md", "doc_id": "LAW_RTA", "name": "도로교통법", "kind": "법률",
     "issuer": "경찰청", "url": "https://www.law.go.kr/법령/도로교통법", "retrieved_at": "2026-12-01"},
    {"file": "행정절차법_제21조_제27조.md", "doc_id": "LAW_APA", "name": "행정절차법", "kind": "법률",
     "issuer": "행정안전부", "url": "https://www.law.go.kr/법령/행정절차법", "retrieved_at": "2026-12-13"},
    {"file": "군인징계령.md", "doc_id": "DEC_MDD", "name": "군인 징계령", "kind": "대통령령",
     "issuer": "국방부", "url": "https://www.law.go.kr/법령/군인징계령", "retrieved_at": "2027-01-01"},
    {"file": "군인징계령시행규칙.md", "doc_id": "RUL_MDD", "name": "군인 징계령 시행규칙", "kind": "국방부령",
     "issuer": "국방부", "url": "https://www.law.go.kr/법령/군인징계령시행규칙"},
    {"file": "징계업무처리훈령.md", "doc_id": "ADM_3084", "name": "국방부 군인·군무원 징계업무처리 훈령", "kind": "국방부훈령(행정규칙)",
     "issuer": "국방부", "url": "https://www.law.go.kr/행정규칙/국방부군인·군무원징계업무처리훈령/(3084,20250919)"},
    {"file": "적극행정소명지원지침.md", "doc_id": "ADM_2795",
     "name": "(국방부) 적극행정공무원의 징계절차에서의 소명 또는 소송 등에 관한 지원 지침", "kind": "국방부훈령(행정규칙)",
     "issuer": "국방부", "url": "https://www.law.go.kr/행정규칙/(국방부)적극행정공무원의징계절차에서의소명또는소송등에관한지원지침/(2795,20230414)"},
]

ART = re.compile(r"^(제(\d+)조(?:의(\d+))?)\s*(?:\(([^)]*)\))?\s*(.*)$")
FUTURE = re.compile(r"^\[시행일:\s*(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})\.\]\s*(제\d+조(?:의\d+)?)")
HEADER = re.compile(r"\[시행\s*(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})\.\]\s*\[([^\]]+)\]")
CHAPTER = re.compile(r"^제\d+장(?:의\d+)?\s|^제\d+절\s")
ATTACH = re.compile(r"\\\[(별[표지])\s*([^\]]*?)\\\]\s*([^\]]+?)\]\(")
FILE_LINK = re.compile(r"\[!\[(HWP|PDF)파일 다운로드\]\([^)]*\)\]\((https://www\.law\.go\.kr/[^)\s]*flDownload\.do[^)\s]*)\)")


def clean(line: str) -> str:
    url = r"\((?:[^()\s]|\([^()]*\))*(?:\s+\"[^\"]*\")?\)"  # URL 안의 (3084,20250919) 같은 괄호와 title 허용
    line = re.sub(r"!\[[^\]]*\]" + url, "", line)  # 이미지
    line = re.sub(r"\[([^\]]*)\]" + url, r"\1", line)  # 링크 → 텍스트
    line = line.replace("\\", "")
    return line.strip()


def parse(src: dict) -> tuple[dict, list[dict], list[dict]]:
    text = (RAW / src["file"]).read_text("utf-8")
    raw_lines = text.splitlines()
    hm = None
    for ln in raw_lines[:60]:
        hm = HEADER.search(ln.replace("\\", ""))
        if hm:
            break
    if not hm:
        raise SystemExit(f"header not found: {src['file']}")
    in_force = date(int(hm.group(1)), int(hm.group(2)), int(hm.group(3))).isoformat()
    meta = {**{k: src[k] for k in ("doc_id", "name", "kind", "issuer", "url")},
            "in_force_as_of": in_force, "promulgation": hm.group(4).strip(),
            "raw_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(), "retrieved_at": src.get("retrieved_at", RETRIEVED_AT)}

    # 본문: '## 법령명' 이후부터 부칙 전까지
    start = next(i for i, ln in enumerate(raw_lines) if ln.startswith("## "))
    end = next((i for i, ln in enumerate(raw_lines)
                if i > start and ("부      칙" in ln or "![부칙" in ln)), len(raw_lines))
    attach_start = next((i for i, ln in enumerate(raw_lines) if i > start and ATTACH.search(ln)), len(raw_lines))
    end = min(end, attach_start)

    articles: list[dict] = []
    cur: dict | None = None
    chapter = None
    for ln in raw_lines[start + 1 : end]:
        c = clean(ln)
        if not c or c in ("-",) or c.startswith("- ") and len(c) < 3:
            continue
        if re.fullmatch(r"-\s*", c):
            continue
        if CHAPTER.match(c) and not ART.match(c):
            chapter = c
            continue
        fm = FUTURE.match(c)
        if fm and cur is not None:
            cur["effective_from"] = date(int(fm.group(1)), int(fm.group(2)), int(fm.group(3))).isoformat()
            continue
        am = ART.match(c)
        if am and (am.group(4) is not None or am.group(5).startswith(("삭제", "①", "<"))):
            cur = {"locator": am.group(1), "title": am.group(4) or "", "chapter": chapter, "lines": [am.group(5)] if am.group(5) else [],
                   "effective_from": None}
            articles.append(cur)
            continue
        if cur is not None:
            cur["lines"].append(c)

    out = []
    seen: dict[str, dict] = {}
    for a in articles:
        body = "\n".join(x for x in a["lines"] if x and not x.startswith("- "))
        rec = {
            "id": f"{src['doc_id']}:{a['locator']}" + (f"@{a['effective_from']}" if a["effective_from"] else ""),
            "doc_id": src["doc_id"], "document_name": src["name"], "document_kind": src["kind"],
            "article_locator": a["locator"], "title": a["title"], "chapter": a["chapter"], "text": body,
            "effective_from": a["effective_from"], "effective_to": None,
            "source_url": src["url"], "source_origin": "law.go.kr 화면 수집", "retrieved_at": src.get("retrieved_at", RETRIEVED_AT),
            "review_state": "under_review", "deleted": body.startswith("삭제"),
        }
        prev = seen.get(a["locator"])
        if prev and rec["effective_from"]:
            prev["effective_to"] = (date.fromisoformat(rec["effective_from"]) - timedelta(days=1)).isoformat()
        elif prev:
            continue  # 동일 조문 중복 표기
        seen.setdefault(a["locator"], rec)
        out.append(rec)

    attachments = []
    for ln in raw_lines[attach_start:]:
        m = ATTACH.search(ln)
        if not m:
            continue
        files = {k.lower(): unquote(u) for k, u in FILE_LINK.findall(ln)}
        attachments.append({
            "id": f"{src['doc_id']}:{m.group(1)}{m.group(2).replace(' ', '')}",
            "doc_id": src["doc_id"], "document_name": src["name"], "kind": m.group(1),
            "number": m.group(2).strip(), "title": m.group(3).strip(), "files": files,
            "retrieved_at": src.get("retrieved_at", RETRIEVED_AT), "review_state": "under_review",
        })
    return meta, out, attachments


BYEOLPYO = RAW / "byeolpyo"  # scripts/build_byeolpyo_text.py 결과(별표 표 → 글자, 개선안 A)


def byeolpyo_articles(src: dict) -> list[dict]:
    """별표를 조문처럼 검색되게 넣는다. 한 줄이 표의 한 행(행 이름 / 열 이름: 값)이다. 법무 검토 전."""
    out = []
    for f in sorted(BYEOLPYO.glob(f"{src['doc_id']}_별표*.json")):
        b = json.loads(f.read_text("utf-8"))
        out.append({
            "id": f"{src['doc_id']}:{b['number']}", "doc_id": src["doc_id"], "document_name": src["name"], "document_kind": src["kind"],
            "article_locator": b["number"], "title": b["title"], "chapter": "별표", "text": "\n".join(b["lines"]),
            "effective_from": None, "effective_to": None, "source_url": src["url"],
            "source_origin": f"law.go.kr 별표 원본 {b['method']}(표 배치는 원본과 다름)",
            "retrieved_at": src.get("retrieved_at", RETRIEVED_AT), "review_state": "under_review", "deleted": False,
        })
    return out


def main() -> int:
    import argparse  # noqa: PLC0415
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="0.1.0-dev", help="패키지 버전. 법령 개정을 업데이트(.daup)로 보낼 때마다 올린다(앱은 더 높은 버전만 받는다)")
    version = ap.parse_args().version
    OUT.mkdir(parents=True, exist_ok=True)
    docs, arts, atts = [], [], []
    for s in SOURCES:
        m, a, t = parse(s)
        a += byeolpyo_articles(s)
        docs.append({**m, "article_count": len(a), "attachment_count": len(t)})
        arts += a
        atts += t
    pkg = {
        "package_id": "dev-public-law-2026-11-29", "version": version, "profile": "development",
        "review_state": "under_review",
        "notice": "공개 법령 원문을 수집한 개발용 패키지다. 조문 분리·시행일 표시는 자동 처리 결과이며 법무 검토 전이다. "
                  "육군 규정 등 비공개 내부 규정은 포함하지 않는다.",
        "documents": docs,
    }
    (OUT / "package.json").write_text(json.dumps(pkg, ensure_ascii=False, indent=2), "utf-8")
    (OUT / "articles.json").write_text(json.dumps(arts, ensure_ascii=False, indent=1), "utf-8")
    (OUT / "attachments.json").write_text(json.dumps(atts, ensure_ascii=False, indent=1), "utf-8")
    for d in docs:
        print(f"{d['name']}: 조문 {d['article_count']}개, 별표·별지 {d['attachment_count']}개, 시행 {d['in_force_as_of']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
