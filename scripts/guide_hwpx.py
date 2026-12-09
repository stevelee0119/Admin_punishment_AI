"""HWPX 교재(해설서) → 검색 단위. 목차 경로·쪽 번호를 지닌 절 조각으로 나눈다(2026-12-09 사용자 요청).

- 표준 라이브러리만 쓴다(zipfile·ElementTree). 설치본에는 들어가지 않는 제작 도구다.
- 제목 판별은 두 방식 중 문서에 많은 쪽을 쓴다: ① 한글 '개요' 문단(문단 모양의 개요 수준·'개요 N' 스타일)
  ② 번호 꼴('제1편·제1장·제1절·Ⅰ.·1.·가.'). ②의 '1.'·'가.'는 본문 목록에도 쓰이므로 본문보다 굵거나 큰 문단일 때만 제목이다.
- 쪽 번호는 HWPX에 적혀 있지 않다. 한글이 마지막으로 저장한 줄 위치(lineseg vertpos)가 앞 문단보다 작아지는 곳과
  '쪽 나누기' 표시를 쪽 경계로 센 **추정값**이다(표가 쪽을 넘으면 적게 센다). 원고의 쪽 번호와 어긋나면 page_offset으로 맞춘다.
- 표는 행마다 한 줄('머리: 값 | 머리: 값'), 글상자는 본문 문단으로, 각주는 '(각주: …)'로 붙인다. 머리말·꼬리말은 버린다.
"""
from __future__ import annotations

import re
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET  # noqa: S405 — 운영자가 건넨 교재 파일을 제작 PC에서 읽는다

MAX_CHARS = 1200       # 검색 단위(절 조각) 글자 한도. 넘으면 문단 경계에서 나눈다
MIN_SECTION_CHARS = 15  # 이보다 짧은 절은 버린다(표제만 남은 조각)
HEADING_MAX = 60       # 번호 꼴 제목으로 볼 문단 길이 한도
MAX_ENTRY = 64 * 1024 * 1024

_ROMAN = "ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ"
# 번호 꼴: (이름, 정규식, 모양 증거 없이도 제목인가). 순서가 곧 위아래 관계다.
MARKERS = (
    ("편", re.compile(r"^제\s*\d+\s*편(?![가-힣])"), True),
    ("장", re.compile(r"^제\s*\d+\s*장(?![가-힣])"), True),
    ("절", re.compile(r"^제\s*\d+\s*절(?![가-힣])"), True),
    ("로마", re.compile(rf"^[{_ROMAN}]+\s*[.．]?\s+\S"), True),
    ("숫자", re.compile(r"^\d{1,2}\s*[.．]\s+(?!\d{1,2}\s*[.．])\S"), False),  # '2026. 12.' 같은 날짜는 아니다
    ("가나", re.compile(r"^[가-하]\s*[.．]\s+\S"), False),
)
_TOC_LINE = re.compile(r"(?:[·.…‥∙]\s*){3,}\s*\d{1,4}\s*$|\t\s*\d{1,4}\s*$")
_SENTENCE_END = re.compile(r"(?:다|요|음|함|임|됨)[.。]\s*$")
_WS = re.compile(r"[ \t 　]+")


def _ln(el) -> str:
    return el.tag.rsplit("}", 1)[-1]


def _kids(el, name: str):
    return [c for c in el if _ln(c) == name]


def _int(v, d: int = 0) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


@dataclass
class Block:
    kind: str                 # p | table
    text: str = ""
    rows: list[list[str]] = field(default_factory=list)
    outline: int | None = None  # 개요 수준(0부터). 없으면 None
    size: int = 0
    bold: bool = False
    page: int = 1
    boxed: bool = False


def _styles(header: bytes) -> tuple[dict, dict, dict]:
    root = ET.fromstring(header)  # noqa: S314
    para_outline: dict[str, int] = {}
    chars: dict[str, tuple[int, bool]] = {}
    style_outline: dict[str, int] = {}
    for el in root.iter():
        n = _ln(el)
        if n == "paraPr":
            for h in el.iter():
                if _ln(h) == "heading" and h.get("type") == "OUTLINE":
                    para_outline[el.get("id")] = _int(h.get("level"))
        elif n == "charPr":
            chars[el.get("id")] = (_int(el.get("height"), 1000), any(_ln(c) == "bold" for c in el))
        elif n == "style":
            m = re.fullmatch(r"(?:개요|Outline)\s*(\d+)", (el.get("name") or "").strip()) or \
                re.fullmatch(r"Outline\s*(\d+)", (el.get("engName") or "").strip())
            if m:
                style_outline[el.get("id")] = int(m.group(1)) - 1
    return para_outline, chars, style_outline


def _t(t) -> str:
    out = [t.text or ""]
    for c in t:
        out.append({"lineBreak": " ", "tab": "\t", "fwSpace": " ", "nbSpace": " "}.get(_ln(c), ""))
        out.append(c.tail or "")
    return "".join(out)


def _clean(s: str) -> str:
    return _WS.sub(" ", s.replace("\r", " ").replace("\n", " ")).strip()


class _Reader:
    def __init__(self, header: bytes):
        self.para_outline, self.chars, self.style_outline = _styles(header)
        self.page = 1
        self.last_v = -1
        self.blocks: list[Block] = []

    def _sub_text(self, el) -> str:
        """표 칸·각주 안의 글자(문단을 한 줄로 잇는다)."""
        parts = []
        for p in el.iter():
            if _ln(p) == "p":
                s = _clean("".join(_t(t) for r in _kids(p, "run") for t in _kids(r, "t")))
                if s:
                    parts.append(s)
        return " ".join(parts)

    def _table(self, tbl) -> list[list[str]]:
        rows = []
        for tr in _kids(tbl, "tr"):
            rows.append([self._sub_text(tc) for tc in _kids(tr, "tc")])
        return [r for r in rows if any(c for c in r)]

    def para(self, p, boxed: bool = False, top: bool = True) -> None:
        if top:  # 쪽 추정: 맨 바깥 문단의 줄 위치만 본다(표·글상자 안은 제 기준점이 따로 있다)
            if p.get("pageBreak") == "1":
                self.page += 1
                self.last_v = -1
            for lsa in _kids(p, "linesegarray"):
                for seg in _kids(lsa, "lineseg"):
                    v = _int(seg.get("vertpos"), -1)
                    if v < 0:
                        continue
                    if self.last_v >= 0 and v < self.last_v:
                        self.page += 1
                    self.last_v = v
        start_page = self.page
        texts, notes, tables, boxes = [], [], [], []
        size_w: Counter = Counter()
        bold_chars = total = 0
        for r in _kids(p, "run"):
            height, bold = self.chars.get(r.get("charPrIDRef"), (1000, False))
            for c in r:
                n = _ln(c)
                if n == "t":
                    s = _t(c)
                    texts.append(s)
                    k = len(s.strip())
                    size_w[height] += k
                    total += k
                    bold_chars += k if bold else 0
                elif n == "tbl":
                    tables.append(self._table(c))
                elif n == "ctrl":
                    for x in c:
                        if _ln(x) in ("footNote", "endNote"):
                            s = self._sub_text(x)
                            if s:
                                notes.append(s)
                        # header·footer·쪽 번호 등은 버린다
                elif n in ("rect", "container", "ellipse", "polygon", "textart"):
                    for sub in c.iter():
                        if _ln(sub) == "subList":
                            boxes.append(sub)
        text = _clean("".join(texts))
        if notes:
            text = (text + " " if text else "") + " ".join(f"(각주: {s})" for s in notes)
        if text:
            outline = self.para_outline.get(p.get("paraPrIDRef"))
            if outline is None:
                outline = self.style_outline.get(p.get("styleIDRef"))
            self.blocks.append(Block("p", text, outline=outline, size=size_w.most_common(1)[0][0] if size_w else 0,
                                     bold=bool(total) and bold_chars * 2 > total, page=start_page, boxed=boxed))
        for rows in tables:
            if rows:
                self.blocks.append(Block("table", rows=rows, page=start_page))
        for sub in boxes:
            for q in _kids(sub, "p"):
                self.para(q, boxed=True, top=False)


def read_blocks(path: Path) -> list[Block]:
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            if info.file_size > MAX_ENTRY:
                raise ValueError(f"{info.filename}: 너무 큰 항목")
        names = sorted((n for n in z.namelist() if re.fullmatch(r"Contents/section\d+\.xml", n)),
                       key=lambda n: int(re.search(r"\d+", n).group()))
        rd = _Reader(z.read("Contents/header.xml"))
        for n in names:
            root = ET.fromstring(z.read(n))  # noqa: S314
            for p in _kids(root, "p"):
                rd.para(p)
    return rd.blocks


def table_lines(rows: list[list[str]]) -> list[str]:
    """표 → 행마다 한 줄. 첫 행이 머리글 꼴(칸 수가 같고 모두 짧은 글)이면 '머리: 값'으로 잇는다."""
    if len(rows) >= 2 and len(rows[0]) >= 2 and all(c and len(c) <= 20 for c in rows[0]) and all(len(r) == len(rows[0]) for r in rows[1:]):
        head = rows[0]
        return [" | ".join(f"{h}: {c}" for h, c in zip(head, r) if c) for r in rows[1:]]
    return [" | ".join(c for c in r if c) for r in rows]


def _marker(text: str) -> tuple[int, bool] | None:
    for i, (_n, rx, strong) in enumerate(MARKERS):
        if rx.match(text):
            return i, strong
    return None


def is_toc_line(text: str) -> bool:
    """목차 줄: 점선·탭 뒤 쪽 번호, 또는 번호 꼴 제목 끝에 쪽 번호만 붙은 줄('제2장 징계위원회 15')."""
    return bool(_TOC_LINE.search(text)) or (_marker(text) is not None and bool(re.search(r"\S\s+\d{1,4}$", text)) and len(text) <= HEADING_MAX)


def body_size(blocks: list[Block]) -> int:
    c: Counter = Counter()
    for b in blocks:
        if b.kind == "p" and b.size:
            c[b.size] += len(b.text)
    return c.most_common(1)[0][0] if c else 1000


def heading_levels(blocks: list[Block]) -> tuple[str, list[int | None]]:
    """문단마다 제목 수준(없으면 None)과 쓴 방식('outline'|'marker'|'none')."""
    base = body_size(blocks)
    by_outline, by_marker = [], []
    for b in blocks:
        o = m = None
        if b.kind == "p" and not b.boxed and len(b.text) <= HEADING_MAX * 2 and not is_toc_line(b.text):
            if b.outline is not None:
                o = b.outline
            mk = _marker(b.text)
            if mk and len(b.text) <= HEADING_MAX and not _SENTENCE_END.search(b.text):
                rank, strong = mk
                if strong or b.bold or b.size > base:
                    m = rank
        by_outline.append(o)
        by_marker.append(m)
    n_o, n_m = sum(x is not None for x in by_outline), sum(x is not None for x in by_marker)
    if not n_o and not n_m:
        return "none", by_marker
    return ("outline", by_outline) if n_o >= n_m else ("marker", by_marker)


@dataclass
class Section:
    path: list[str]
    lines: list[str] = field(default_factory=list)
    page_from: int = 1
    page_to: int = 1


def sections(blocks: list[Block]) -> tuple[str, list[Section]]:
    mode, levels = heading_levels(blocks)
    stack: list[tuple[int, str]] = []
    out: list[Section] = []
    cur: Section | None = None
    for b, lv in zip(blocks, levels):
        if b.kind == "p" and is_toc_line(b.text):
            continue  # 목차 줄('… ···· 12')
        if lv is not None:
            while stack and stack[-1][0] >= lv:
                stack.pop()
            stack.append((lv, b.text))
            cur = Section([t for _l, t in stack], page_from=b.page, page_to=b.page)
            out.append(cur)
            continue
        if cur is None:
            cur = Section(["(앞부분)"], page_from=b.page, page_to=b.page)
            out.append(cur)
        cur.lines += table_lines(b.rows) if b.kind == "table" else [b.text]
        cur.page_to = max(cur.page_to, b.page)
    # 글자가 거의 없는 조각(목차 줄을 지운 뒤 남은 '차 례' 같은 표제)은 검색 단위로 만들지 않는다
    return mode, [s for s in out if sum(len(x) for x in s.lines) >= MIN_SECTION_CHARS]


def split_lines(lines: list[str], limit: int = MAX_CHARS) -> list[str]:
    parts, buf = [], ""
    for ln in lines:
        while len(ln) > limit:  # 한 문단이 한도를 넘으면 문장 끝에서 자른다
            cut = max(ln.rfind(". ", 0, limit), ln.rfind("다. ", 0, limit) + 1)
            cut = cut + 1 if cut > limit // 2 else limit
            head, ln = ln[:cut].strip(), ln[cut:].strip()
            if buf:
                parts.append(buf)
                buf = ""
            parts.append(head)
        if buf and len(buf) + 1 + len(ln) > limit:
            parts.append(buf)
            buf = ln
        else:
            buf = f"{buf}\n{ln}" if buf else ln
    if buf:
        parts.append(buf)
    return parts


def articles(path: Path, doc_id: str, name: str, kind: str, source: str, retrieved_at: str, page_offset: int = 0) -> tuple[list[dict], dict]:
    blocks = read_blocks(path)
    mode, secs = sections(blocks)
    out = []
    for i, s in enumerate(secs):
        parts = split_lines(s.lines)
        a, b = s.page_from + page_offset, s.page_to + page_offset
        pages = f"{a}쪽" if a == b else f"{a}~{b}쪽"
        for j, text in enumerate(parts):
            out.append({
                "id": f"{doc_id}:{i:04d}-{j:02d}", "doc_id": doc_id, "document_name": name, "document_kind": kind,
                "article_locator": " > ".join(s.path) + f" ({pages})",
                "title": s.path[-1] + (f" ({j + 1})" if len(parts) > 1 else ""), "chapter": s.path[0],
                "text": text, "effective_from": None, "effective_to": None, "source_url": source, "source_origin": "사용자 제공 파일",
                "retrieved_at": retrieved_at, "review_state": "under_review",
            })
    depth = Counter(len(s.path) for s in secs)
    report = {
        "heading_mode": mode, "blocks": len(blocks), "tables": sum(b.kind == "table" for b in blocks),
        "boxed_paragraphs": sum(b.boxed for b in blocks), "pages_estimated": max((b.page for b in blocks), default=0),
        "sections": len(secs), "sections_by_depth": dict(sorted(depth.items())), "articles": len(out),
        "front_matter_chars": sum(len(x) for s in secs if s.path == ["(앞부분)"] for x in s.lines),
        "longest_section_chars": max((sum(len(x) for x in s.lines) for s in secs), default=0),
        "chars": sum(len(a["text"]) for a in out),
    }
    return out, report
