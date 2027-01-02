"""별표 원본(HWPX·HWP) 표 → 검색용 글자(RAG 점검 개선안 A, 2026-12-01).

입력: packages/content/raw/forms/<문서>/별표*.hwpx (훈령), 별표*.hwp (시행규칙, 구형 HWP)
출력: packages/content/raw/byeolpyo/<문서>_<별표번호>.json  {doc_id, number, title, lines, source_file, method}

- 표의 칸 합치기(행·열 병합)를 풀어 한 줄에 '행 이름 / 열 이름: 값'이 모두 들어가게 쓴다(행만 떼어 읽어도 뜻이 서게).
- 글자는 원본 그대로 쓴다(요약·바꿔 쓰기 없음). 변환 결과는 법무 검토 전이며, 표 배치는 원본과 다르다.
- 구형 HWP는 pyhwp(hwp5proc, AGPL)를 이 스크립트를 돌리는 PC에서만 쓴다. 설치본에는 넣지 않는다.
  사용: python3 -I scripts/build_byeolpyo_text.py [--hwp5proc <경로>]
- 군무원 징계양정기준(훈령 별표 13)은 군인 징계 범위 밖이라 뺀다.
"""
from __future__ import annotations

import argparse
import functools
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
FORMS = ROOT / "packages/content/raw/forms"
OUT = ROOT / "packages/content/raw/byeolpyo"
SKIP = {("ADM_3084", "별표13")}
_WS = re.compile(r"\s+")


_SPACED = re.compile(r"(?<![가-힣])((?:[가-힣] ){2,}[가-힣])(?![가-힣])")


def _t(s: str) -> str:
    """공백 정리. 칸 제목의 자간 띄우기('처 리 기 준')는 붙인다(검색 낱말이 맞도록, 글자는 그대로)."""
    s = _WS.sub(" ", s or "").strip()
    toks = s.split(" ")
    if len(toks) >= 2 and all(len(t) == 1 and "가" <= t <= "힣" for t in toks):  # 칸 전체가 한 글자씩 띄운 제목(가 중, 처 리 기 준)
        return "".join(toks)
    return _SPACED.sub(lambda m: m.group(1).replace(" ", ""), s)


# ---- 표 모형: [{"rows": n, "cols": m, "cells": [{row, col, rowspan, colspan, text}]}] + 표 밖 문단 ----
def from_hwpx(path: Path) -> tuple[list[str], list[dict]]:
    """표 안의 표(바깥 틀 표 안에 본 표가 든 별표)는 따로 꺼내고, 바깥 칸 글자에는 넣지 않는다."""
    from app.documents import layout  # noqa: PLC0415
    lay = layout.extract(path.read_bytes())
    paras, tables = [], []

    def ptext(blocks) -> str:
        return _t(" ".join("".join(r["text"] for r in b["runs"]) for b in blocks if b["type"] == "p"))

    def table(b):
        tables.append({"cells": [{k: c[k] for k in ("row", "col", "rowspan", "colspan")} | {"text": ptext(c["blocks"])} for c in b["cells"]]})
        for c in b["cells"]:
            for x in c["blocks"]:
                if x["type"] == "table":
                    table(x)

    for b in lay["blocks"]:
        if b["type"] == "p":
            s = ptext([b])
            if s:
                paras.append(s)
        else:
            table(b)
    return paras, tables


def from_hwp(path: Path, hwp5proc: str) -> tuple[list[str], list[dict]]:
    xml = subprocess.run([hwp5proc, "xml", str(path)], capture_output=True, check=True, timeout=120).stdout
    root = ET.fromstring(xml)
    parent = {c: p for p in root.iter() for c in p}

    def owner(e, tag):
        e = parent.get(e)
        while e is not None and e.tag != tag:
            e = parent.get(e)
        return e

    def ptext(p) -> str:
        return _t("".join(t.text or "" for t in p.iter("Text") if owner(t, "Paragraph") is p))

    paras, tables = [], []
    for p in root.iter("Paragraph"):
        if owner(p, "TableCell") is None and ptext(p):
            paras.append(ptext(p))
    for tb in root.iter("TableControl"):  # 문서 순서: 바깥 표 다음 안쪽 표
        cells = []
        for tc in tb.iter("TableCell"):
            if owner(tc, "TableControl") is not tb:
                continue
            a = tc.attrib
            cells.append({"row": int(a["row"]), "col": int(a["col"]), "rowspan": int(a.get("rowspan", 1)), "colspan": int(a.get("colspan", 1)),
                          "text": _t(" ".join(ptext(p) for p in tc.iter("Paragraph") if owner(p, "TableCell") is tc))})
        tables.append({"cells": cells})
    return paras, tables


def _rows(words: list[dict]) -> list[list[dict]]:
    """낱말을 줄로 묶는다(높이가 살짝 어긋난 글자도 같은 줄), 줄 안은 왼쪽부터."""
    rows: list[list[dict]] = []
    for w in sorted(words, key=lambda w: (w["top"] + w["bottom"]) / 2):
        mid = (w["top"] + w["bottom"]) / 2
        if rows and mid - sum((x["top"] + x["bottom"]) / 2 for x in rows[-1]) / len(rows[-1]) < (w["bottom"] - w["top"]) * 0.6:
            rows[-1].append(w)
        else:
            rows.append([w])
    return [sorted(r, key=lambda w: w["x0"]) for r in rows]


@functools.cache
def _vocab() -> frozenset[str]:
    """지금 자료의 낱말(띄어 쓴 그대로). 줄 끝에서 잘린 낱말인지 가리는 데만 쓴다."""
    arts = json.loads((ROOT / "packages/content/dev-package/articles.json").read_text("utf-8"))
    return frozenset(w for a in arts for w in _bare(a["text"]).split())


def _bare(s: str) -> str:
    return re.sub(r"[「」()\[\]‘’“”\"',.:;~～∼·ㆍ-]+", " ", s)


def _wrapped(a: str, b: str) -> str:
    """줄 끝 낱말과 다음 줄 첫 낱말 사이: 붙인 꼴이 자료에 있거나 둘 중 하나가 낱말이 아니면 잘린 낱말이다."""
    tail, head = (_bare(a).split() or [""])[-1], (_bare(b).split() or [""])[0]
    if not tail or not head or _bare(a[-1:]).strip() == "" or _bare(b[:1]).strip() == "":
        return " "
    return "" if tail + head in _vocab() or not (tail in _vocab() and head in _vocab()) else " "


def _joined(words: list[dict]) -> str:
    out = ""
    for r in _rows(words):
        line = " ".join(w["text"] for w in r)
        out += (_wrapped(out, line) if out else "") + line
    return _t(out)


def _near(a: float, b: float) -> bool:
    return abs(a - b) < 3


def _continue(before: list[dict], cells: list[dict]) -> None:
    """쪽을 넘어 이어진 표를 잇는다. 새 쪽 첫 행의 빈 칸은 앞 쪽 칸이 이어진 것이고, 첫 열 밖에도 빈 칸이 있으면 행이 중간에서 잘린 것이다."""
    base = max(c["row"] + c["rowspan"] for c in before)
    ends = [c for c in before if c["row"] + c["rowspan"] == base]
    left = min(c["x0"] for c in cells)
    top = [c for c in cells if c["row"] == 0]
    above = {id(c): next((e for e in ends if _near(e["x0"], c["x0"])), None) for c in top}
    cut = any(not c["text"] for c in top if not _near(c["x0"], left)) and any(c["text"] for c in top) and all(above.values())
    for c in top:
        up = above[id(c)]
        if cut:
            up["text"] = _t(up["text"] + " " + c["text"])
            up["rowspan"] += c["rowspan"] - 1
        elif not c["text"] and up:
            up["rowspan"] += c["rowspan"]
    shift = base - 1 if cut else base
    before += [{**c, "row": c["row"] + shift} for c in cells if c["row"] > 0 or not (cut or (not c["text"] and above[id(c)]))]


def _columns(cells: list[dict]) -> None:
    """칸의 가로 자리 → 열 번호(쪽마다 열 수가 달라도 표 전체에서 하나로)."""
    xs: list[float] = []
    for v in sorted([c["x0"] for c in cells] + [c["x1"] for c in cells]):
        if not xs or not _near(v, xs[-1]):
            xs.append(v)
    at = lambda v: min(range(len(xs)), key=lambda i: abs(xs[i] - v))  # noqa: E731
    for c in cells:
        c["col"], c["colspan"] = at(c["x0"]), at(c["x1"]) - at(c["x0"])


def _page_cells(table, words: list[dict], used: set[int]) -> list[dict]:
    ys: list[float] = []
    for v in sorted([c[1] for c in table.cells] + [c[3] for c in table.cells]):
        if not ys or v - ys[-1] > 2:
            ys.append(v)
    at = lambda v: min(range(len(ys)), key=lambda i: abs(ys[i] - v))  # noqa: E731
    out = []
    for x0, top, x1, bottom in table.cells:
        mine = [i for i, w in enumerate(words) if x0 <= (w["x0"] + w["x1"]) / 2 < x1 and top <= (w["top"] + w["bottom"]) / 2 < bottom]
        used |= set(mine)
        out.append({"row": at(top), "rowspan": at(bottom) - at(top), "x0": x0, "x1": x1, "text": _joined([words[i] for i in mine])})
    return out


def from_pdf(path: Path) -> tuple[list[str], list[dict]]:
    """PDF(옛 판은 이 꼴로만 받는다, 2027-01-02): 그어진 선으로 칸을 찾아 병합을 되살린다. 쪽을 넘는 표는 좌우 끝이 같으면 잇는다."""
    import pdfplumber  # noqa: PLC0415 — 이 스크립트를 돌리는 PC에서만 쓴다(MIT)
    paras: list[str] = []
    tables: list[dict] = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            words = page.extract_words()
            used: set[int] = set()
            first = True
            for t in sorted((t for t in page.find_tables() if len(t.cells) > 1), key=lambda t: t.bbox[1]):
                cells = _page_cells(t, words, used)
                old = tables[-1]["cells"] if tables and first else []
                first = False
                if old and _near(min(c["x0"] for c in old), t.bbox[0]) and _near(max(c["x1"] for c in old), t.bbox[2]):
                    _continue(old, cells)
                else:
                    tables.append({"cells": cells})
            for r in _rows([w for i, w in enumerate(words) if i not in used]):
                t = _t(" ".join(w["text"] for w in r))
                # 새 항목으로 시작하지 않는 줄은 앞 줄의 이어짐이다(PDF는 문단이 줄마다 끊긴다)
                if paras and not re.match(r"[■※【\[]|[-‘“∙•*○]|\d+[.)]|\d+의\d+\.|[가-하][.)]|[①-⑳]", t):
                    paras[-1] += _wrapped(paras[-1], t) + t
                else:
                    paras.append(t)
    for t in tables:
        _columns(t["cells"])
    return paras, tables


_LEVELS = (re.compile(r"^\d+\.\s*"), re.compile(r"^[가-하]\.\s*"), re.compile(r"^\d+\)\s*"), re.compile(r"^[가-하]\)\s*"))


def _level(label: str) -> int | None:
    return next((i for i, rx in enumerate(_LEVELS) if rx.match(label)), None)


def linearize(table: dict) -> list[str]:
    """병합을 풀어 행마다 '행 이름 / 열 이름: 값; …'으로. 전체 폭 한 칸 행은 제목 줄로 그대로."""
    cells = table["cells"]
    if not cells:
        return []
    nrow = max(c["row"] + c["rowspan"] for c in cells)
    ncol = max(c["col"] + c["colspan"] for c in cells)
    grid: list[list[int | None]] = [[None] * ncol for _ in range(nrow)]
    for i, c in enumerate(cells):
        for r in range(c["row"], c["row"] + c["rowspan"]):
            for k in range(c["col"], c["col"] + c["colspan"]):
                grid[r][k] = i
    out: list[str] = []
    r = 0
    while r < nrow and len({x for x in grid[r] if x is not None}) <= 1:  # 위쪽 전체 폭 칸(제목·안내)
        i = grid[r][0]
        if i is not None and cells[i]["text"] and (not out or out[-1] != cells[i]["text"]):
            out.append(cells[i]["text"])
        r += 1
    if r >= nrow:
        return out
    tl = cells[grid[r][0]]
    head_rows = range(r, r + tl["rowspan"])
    label_cols = tl["colspan"]
    if ncol - label_cols < 1 or (ncol == 1):
        label_cols, head_rows = 0, range(r, r)

    def uniq(ids):
        seen, res = set(), []
        for i in ids:
            if i is not None and i not in seen and cells[i]["text"]:
                seen.add(i)
                res.append(cells[i]["text"])
        return res

    heads = {k: " ".join(uniq(grid[h][k] for h in head_rows)) for k in range(label_cols, ncol)}
    if label_cols and list(head_rows):
        out.append(" / ".join(uniq([grid[r][0]])) + " | " + " | ".join(dict.fromkeys(v for v in heads.values() if v)))
    prev_label = None
    ctx: dict[int, str] = {}  # 값 없는 위 단계 행(1. 최초 음주운전을 한 경우 → 가. … → 1) …)을 아래 행 앞에 붙인다
    shared: dict[int, str] = {}  # 여러 행에 걸친 긴 칸(비고 등)은 행마다 되풀이하지 않고 표 끝에 한 번
    for rr in range(head_rows.stop if label_cols else r, nrow):
        row = grid[rr]
        if len({x for x in row if x is not None}) == 1:
            t = cells[row[0]]["text"] if row[0] is not None else ""
            if t:
                out.append(t)
                lv = _level(t)
                if lv is not None:
                    ctx = {k: v for k, v in ctx.items() if k < lv}
                    ctx[lv] = t
            continue
        label = " / ".join(uniq(row[:label_cols])) if label_cols else ""
        vals, seen = [], set()
        for k in range(label_cols, ncol):
            i = row[k]
            if i is None or i in seen or not cells[i]["text"]:
                continue
            seen.add(i)
            if cells[i]["rowspan"] > 2 and len(cells[i]["text"]) > 60:
                h0 = heads.get(k, "")
                shared.setdefault(i, f"{h0}: {cells[i]['text']}" if h0 else cells[i]["text"])
                continue
            span = range(cells[i]["col"], cells[i]["col"] + cells[i]["colspan"])
            h = " 또는 ".join(dict.fromkeys(heads[x] for x in span if heads.get(x)))  # 여러 열을 합친 칸은 열 이름을 모두
            vals.append(f"{h}: {cells[i]['text']}" if h and h != cells[i]["text"] else cells[i]["text"])
        lv = _level(label) if label else None
        if lv is not None:
            ctx = {k: v for k, v in ctx.items() if k < lv}
            if not vals:
                ctx[lv] = label
                continue
            label = " / ".join([ctx[k] for k in sorted(ctx)] + [label])
        line = (label + " — " if label else "") + "; ".join(vals)
        if line and line != prev_label:
            out.append(line)
            prev_label = line
    return out + list(shared.values())


def build(path: Path, doc_id: str, hwp5proc: str | None) -> dict | None:
    number = path.stem
    if (doc_id, number) in SKIP:
        return None
    if path.suffix == ".hwpx":
        paras, tables = from_hwpx(path)
        method = "HWPX 표 구조 변환"
    elif path.suffix == ".pdf":
        paras, tables = from_pdf(path)
        method = "PDF 표 선 변환(pdfplumber)"
    else:
        if not hwp5proc:
            print(f"건너뜀(구형 HWP, --hwp5proc 필요): {path}", file=sys.stderr)
            return None
        paras, tables = from_hwp(path, hwp5proc)
        method = "HWP 표 구조 변환(pyhwp)"
    lines = list(paras)
    for t in tables:
        lines += linearize(t)
    lines = [x for x in lines if x]
    head = next((x for x in lines if "별표" in x), lines[0] if lines else number)
    # 제목: '【별표 7】 장교…기준(…관련)', 시행규칙은 '■ 군인 징계령 시행규칙 [별표 1] <개정 …>장교, … 기준(…관련)' 또는 다음 줄
    title = re.sub(r"^.*?[【\[]\s*별표\s*[\d의]+\s*[】\]]\s*(?:<[^>]*>)?\s*", "", head).strip()
    if not title:
        i = lines.index(head)
        title = lines[i + 1] if i + 1 < len(lines) else number
    return {"doc_id": doc_id, "number": number, "title": title, "lines": lines,
            "source_file": str(path.relative_to(ROOT)), "method": method}


HISTORY = ROOT / "packages/content/raw/history/byeolpyo"  # 옛 판 PDF: <문서>_<별표번호>@<시행일>.pdf


def build_history() -> int:
    """옛 판 별표 PDF → 같은 꼴의 JSON. 글자가 빠지지 않았는지 PDF의 글자 수와 견준다."""
    import pdfplumber  # noqa: PLC0415
    chars = lambda t: sorted(re.sub(r"\s+", "", t))  # noqa: E731
    bad = 0
    for f in sorted(HISTORY.glob("*.pdf")):
        name, day = f.stem.split("@")
        doc, number = name.rsplit("_", 1)
        rec = {**build(f, doc, None), "number": number, "effective_from": day}
        paras, tables = from_pdf(f)
        with pdfplumber.open(f) as pdf:
            want = chars("".join(w["text"] for p in pdf.pages for w in p.extract_words()))
        if chars("".join(paras) + "".join(c["text"] for t in tables for c in t["cells"])) != want:
            print(f"글자가 맞지 않음: {f.name}", file=sys.stderr)
            bad += 1
        f.with_suffix(".json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), "utf-8")
        print(f"{doc} {number} {day}: {rec['title'][:40]} — {len(rec['lines'])}줄")
    return bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hwp5proc", default=None)
    ap.add_argument("--history", action="store_true", help="옛 판 PDF만 바꾼다(pdfplumber 필요)")
    a = ap.parse_args()
    if a.history:
        return build_history()
    OUT.mkdir(parents=True, exist_ok=True)
    n = 0
    for doc in ("ADM_3084", "RUL_MDD"):
        files = sorted(FORMS.glob(f"{doc}/별표*.hwpx")) or sorted(FORMS.glob(f"{doc}/별표*.hwp"))
        for f in files:
            rec = build(f, doc, a.hwp5proc)
            if rec is None:
                continue
            (OUT / f"{doc}_{rec['number']}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), "utf-8")
            print(f"{doc} {rec['number']}: {rec['title'][:40]} — {len(rec['lines'])}줄")
            n += 1
    print(f"별표 {n}개")
    return 0


if __name__ == "__main__":
    sys.exit(main())
