"""서식 배치 추출: HWPX → 쪽·문단·표 JSON (사용자 결정: 우측 초안은 '서식 파일 직접 그리기').

- 값은 모두 HWPX 원래 단위(HWPUNIT = 1/7200 inch, 글자 크기는 1/100 pt)로 돌려준다. 화면 환산은 웹이 한다(px = HWPUNIT / 75).
- 원본 문단은 한글이 저장해 둔 줄 나눔(hp:lineseg)을 그대로 넘긴다. 값을 쓴 문단은 official.py가 줄 나눔을 지우므로 lines=None.
- XML은 defusedxml로 읽고, 이름공간 접두사와 무관하게 요소의 로컬 이름으로 찾는다.
"""
from __future__ import annotations

from typing import Iterator

import defusedxml.ElementTree as DET

from . import hwpx

HWPUNIT_PER_PX = 75


def _ln(el) -> str:
    return el.tag.rsplit("}", 1)[-1]


def _kids(el, name):
    return [c for c in el if _ln(c) == name]


def _kid(el, name):
    for c in el:
        if _ln(c) == name:
            return c
    return None


def _find(el, name):
    """깊이 우선으로 첫 번째 같은 이름 요소(hp:switch의 case가 default보다 먼저 나온다)."""
    for c in el.iter():
        if c is not el and _ln(c) == name:
            return c
    return None


def _int(v, d=0) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return d


class _Styles:
    def __init__(self, header: bytes):
        root = DET.fromstring(header)
        self.fonts: dict[str, str] = {}
        for ff in root.iter():
            if _ln(ff) == "fontface" and ff.get("lang") == "HANGUL":
                for f in _kids(ff, "font"):
                    self.fonts[f.get("id")] = f.get("face")
        self.chars: dict[str, dict] = {}
        self.paras: dict[str, dict] = {}
        self.borders: dict[str, dict] = {}
        for el in root.iter():
            n = _ln(el)
            if n == "charPr":
                fr, ra, sp, ul = _kid(el, "fontRef"), _kid(el, "ratio"), _kid(el, "spacing"), _kid(el, "underline")
                self.chars[el.get("id")] = {
                    "font": self.fonts.get(fr.get("hangul") if fr is not None else "", ""),
                    "size": _int(el.get("height"), 1000), "color": el.get("textColor") or "#000000",
                    "bold": _kid(el, "bold") is not None, "italic": _kid(el, "italic") is not None,
                    "underline": ul is not None and ul.get("type", "NONE") != "NONE",
                    "spacing": _int(sp.get("hangul")) if sp is not None else 0,
                    "ratio": _int(ra.get("hangul"), 100) if ra is not None else 100}
            elif n == "paraPr":
                al, mg, ls, bk = _kid(el, "align"), _find(el, "margin"), _find(el, "lineSpacing"), _kid(el, "breakSetting")
                m = {}
                if mg is not None:
                    for c in mg:
                        key = {"intent": "indent"}.get(_ln(c), _ln(c))
                        m[key] = _int(c.get("value"))
                self.paras[el.get("id")] = {
                    "align": (al.get("horizontal") if al is not None else "LEFT") or "LEFT",
                    "margin": {k: m.get(k, 0) for k in ("left", "right", "indent", "prev", "next")},
                    "line_spacing": {"type": ls.get("type", "PERCENT") if ls is not None else "PERCENT",
                                     "value": _int(ls.get("value"), 160) if ls is not None else 160},
                    # 한글 낱말 줄 나눔: KEEP_WORD(어절 단위, 한글 기본) / BREAK_WORD(글자 단위)
                    "keep_word": (bk.get("breakNonLatinWord") if bk is not None else "KEEP_WORD") != "BREAK_WORD"}
            elif n == "borderFill":
                b = {}
                for side in ("left", "right", "top", "bottom"):
                    s = _kid(el, side + "Border")
                    w = (s.get("width") or "0.1 mm").split()[0] if s is not None else "0.1"
                    b[side] = {"type": s.get("type", "NONE") if s is not None else "NONE",
                               "width_mm": float(w) if w.replace(".", "", 1).isdigit() else 0.1,
                               "color": s.get("color", "#000000") if s is not None else "#000000"}
                brush = _find(el, "winBrush")
                face = brush.get("faceColor") if brush is not None else None
                self.borders[el.get("id")] = {"border": b, "fill": face if face and face.lower() != "none" else None}


def _text_of(t) -> str:
    out = [t.text or ""]
    for c in t:
        n = _ln(c)
        out.append({"lineBreak": "\n", "tab": "\t", "fwSpace": " ", "nbSpace": " "}.get(n, ""))
        out.append(c.tail or "")
    return "".join(out)


def _para(p, st: _Styles, fonts: set) -> list[dict]:
    """문단 하나 → [문단 블록] + 그 안의 표 블록들(나온 순서)."""
    pp = st.paras.get(p.get("paraPrIDRef"), {"align": "LEFT", "margin": {k: 0 for k in ("left", "right", "indent", "prev", "next")},
                                              "line_spacing": {"type": "PERCENT", "value": 160}, "keep_word": True})
    runs, tables, has_ctrl = [], [], False
    ctrl_at: list[int] = []  # 구역·단 정의 같은 조판 부호의 글자 위치(한글 줄 나눔 위치 textpos에서 8글자로 센다)
    for r in _kids(p, "run"):
        ch = st.chars.get(r.get("charPrIDRef"), {"font": "", "size": 1000, "color": "#000000", "bold": False, "italic": False,
                                                 "underline": False, "spacing": 0, "ratio": 100})
        for c in r:
            n = _ln(c)
            if n == "t":
                txt = _text_of(c)
                if txt:
                    runs.append({"text": txt, **ch})
                    if ch["font"]:
                        fonts.add(ch["font"])
            elif n == "tbl":
                has_ctrl = True
                tables.append(_table(c, st, fonts))
            elif n in ("secPr", "ctrl"):
                ctrl_at.append(sum(len(x["text"]) for x in runs))
            else:
                has_ctrl = has_ctrl or n in ("pic", "rect", "line", "container", "equation")
    if not runs:  # 빈 문단도 높이를 차지하므로 글자 모양 하나는 남긴다
        r0 = _kid(p, "run")
        ch = st.chars.get(r0.get("charPrIDRef") if r0 is not None else None, {"font": "", "size": 1000})
        runs = [{"text": "", **{"font": "", "size": 1000, "color": "#000000", "bold": False, "italic": False,
                                "underline": False, "spacing": 0, "ratio": 100, **ch}}]
    text_len = sum(len(r["text"]) for r in runs)
    lines = None
    lsa = _kid(p, "linesegarray")
    if lsa is not None and not has_ctrl:
        def idx(pos: int) -> int:
            for at in ctrl_at:  # 앞에 있는 조판 부호마다 8글자씩 뺀다
                if pos >= at + 8:
                    pos -= 8
            return pos
        segs = [{"start": idx(_int(s.get("textpos"))), "vertsize": _int(s.get("vertsize")), "spacing": _int(s.get("spacing"))}
                for s in _kids(lsa, "lineseg")]
        if segs and all(0 <= s["start"] <= text_len for s in segs):
            lines = segs
    blocks = []
    # 표를 담은 문단의 공백뿐인 글자(표 뒤 '  ')는 한글에서 표와 같은 줄에 있다. 따로 그리면 표 앞에 빈 줄이 생긴다
    # (2026-12-03 사용자 점검: '징계혐의자 및 징계혐의사실'과 표 사이 빈칸).
    if any((r["text"].strip() if tables else r["text"]) for r in runs) or not tables:
        blocks.append({"type": "p", **pp, "runs": runs, "lines": lines})
    out = blocks + tables
    if p.get("pageBreak") == "1" and out:  # 서식이 쪽을 나눈 자리(한글 '쪽 나누기'): 화면 초안도 여기서 새 쪽을 시작한다(2026-12-05)
        out[0] = {**out[0], "page_break": True}
    return out


def _spread(n: int, items: list[tuple[int, int, int]], total: int) -> list[int]:
    """칸들의 (시작, 길이, 크기)로 n개 트랙 크기를 정한다. 병합 칸만 있는 트랙은 남는 크기를 나눠 준다."""
    tr = [None] * n
    for start, span, size in items:
        if span == 1 and tr[start] is None:
            tr[start] = size
    for _ in range(n):
        changed = False
        for start, span, size in items:
            seg = tr[start:start + span]
            unknown = [i for i, x in enumerate(seg) if x is None]
            if span > 1 and unknown:
                rest = size - sum(x for x in seg if x is not None)
                if rest > 0:
                    for i in unknown:
                        tr[start + i] = rest // len(unknown)
                    changed = True
        if not changed:
            break
    known = sum(x for x in tr if x is not None)
    unknown = [i for i, x in enumerate(tr) if x is None]
    for i in unknown:
        tr[i] = max(0, (total - known) // len(unknown))
    return [int(x) for x in tr]


def _table(tbl, st: _Styles, fonts: set) -> dict:
    sz = _kid(tbl, "sz")
    width = _int(sz.get("width")) if sz is not None else 0
    nrow, ncol = _int(tbl.get("rowCnt")), _int(tbl.get("colCnt"))
    im = _kid(tbl, "inMargin")
    # 칸 안 여백: 칸에 hasMargin="1"이 있을 때만 칸 자신의 cellMargin을 쓰고, 아니면 표의 안쪽 여백(inMargin)을 쓴다(한글과 같음).
    tbl_margin = ({k: _int(im.get(k)) for k in ("left", "right", "top", "bottom")} if im is not None else
                  {"left": 510, "right": 510, "top": 141, "bottom": 141})
    cells = []
    for tr in _kids(tbl, "tr"):
        for tc in _kids(tr, "tc"):
            a, sp, cs, cm, sl = (_kid(tc, k) for k in ("cellAddr", "cellSpan", "cellSz", "cellMargin", "subList"))
            bf = st.borders.get(tc.get("borderFillIDRef"), {"border": {}, "fill": None})
            blocks = []
            if sl is not None:
                for p in _kids(sl, "p"):
                    blocks += _para(p, st, fonts)
            cells.append({"row": _int(a.get("rowAddr")), "col": _int(a.get("colAddr")),
                          "rowspan": _int(sp.get("rowSpan"), 1), "colspan": _int(sp.get("colSpan"), 1),
                          "width": _int(cs.get("width")), "height": _int(cs.get("height")),
                          "margin": ({k: _int(cm.get(k)) for k in ("left", "right", "top", "bottom")}
                                     if cm is not None and tc.get("hasMargin") == "1" else dict(tbl_margin)),
                          "valign": (sl.get("vertAlign") if sl is not None else "TOP") or "TOP",
                          "border": bf["border"], "fill": bf["fill"], "blocks": blocks})
    cols = _spread(ncol, [(c["col"], c["colspan"], c["width"]) for c in cells], width)
    if cols and sum(cols) != width:
        cols[-1] += width - sum(cols)  # 칸 너비 합과 표 너비의 반올림 차이는 마지막 열에서 맞춘다
    rows = _spread(nrow, [(c["row"], c["rowspan"], c["height"]) for c in cells], sum(
        max((c["height"] for c in cells if c["row"] == r and c["rowspan"] == 1), default=0) for r in range(nrow)))
    return {"type": "table", "width": width, "cols": cols, "rows": rows, "cells": cells}


def extract(hwpx_bytes: bytes) -> dict:
    pkg = hwpx.read_package(hwpx_bytes)
    st = _Styles(pkg["Contents/header.xml"])
    sections = sorted(k for k in pkg if k.startswith("Contents/section") and k.endswith(".xml"))
    fonts: set = set()
    blocks: list[dict] = []
    page = {"width": 59528, "height": 84188, "margin": {"left": 5669, "right": 5669, "top": 5669, "bottom": 2834}}
    for i, name in enumerate(sections):
        root = DET.fromstring(pkg[name])
        if i == 0:
            pp = _find(root, "pagePr")
            if pp is not None:
                mg = _kid(pp, "margin")
                page = {"width": _int(pp.get("width")), "height": _int(pp.get("height")),
                        "margin": {k: _int(mg.get(k)) for k in ("left", "right", "top", "bottom")}}
        for p in _kids(root, "p"):
            blocks += _para(p, st, fonts)
    return {"page": page, "fonts": sorted(fonts), "blocks": blocks}


def walk(layout: dict) -> Iterator[dict]:
    def rec(blocks):
        for b in blocks:
            yield b
            if b["type"] == "table":
                for c in b["cells"]:
                    yield from rec(c["blocks"])
    yield from rec(layout["blocks"])
