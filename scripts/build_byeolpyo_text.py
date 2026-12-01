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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hwp5proc", default=None)
    a = ap.parse_args()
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
