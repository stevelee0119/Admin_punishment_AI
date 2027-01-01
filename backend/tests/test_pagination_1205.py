"""표 쪽 나눔 설정·의결서 항 사이 두 줄·화면 쪽 나눔 표지(2026-12-05 사용자 요청). 가상 값만."""
from __future__ import annotations

import re

from app.documents import layout, official, tablebreak
from app.documents.templates import CATALOG, _template_bytes
from app.documents import package
from app.documents import official_xml


def _section(data: bytes) -> str:
    return package.read_package(data)["Contents/section0.xml"].decode("utf-8")


def _top_tables(sec: str) -> list[tuple[str, str]]:
    """(맨 바깥 표 여는 태그, 그 표의 pos 태그)."""
    out, depth = [], 0
    toks = list(re.finditer(r"<hp:tbl\b[^>]*>|</hp:tbl>|<hp:tc\b[^>]*>|</hp:tc>|<hp:pos\b[^>]*>", sec))
    for i, m in enumerate(toks):
        t = m.group(0)
        if t.startswith("<hp:tc"):
            depth += 1
        elif t == "</hp:tc>":
            depth -= 1
        elif t.startswith("<hp:tbl") and depth == 0:
            pos = next(x.group(0) for x in toks[i + 1:] if x.group(0).startswith("<hp:pos"))
            out.append((t, pos))
    return out


def test_every_official_form_tables_break_across_pages():
    for t in CATALOG.values():
        if t.origin != "official_public":
            continue
        data = tablebreak.paginate(_template_bytes(t))
        sec = _section(data)
        header = package.read_package(data)["Contents/header.xml"].decode("utf-8")
        for tbl, pos in _top_tables(sec):
            assert 'pageBreak="CELL"' in tbl and 'repeatHeader="1"' in tbl, t.type_id
            assert 'treatAsChar="0"' in pos, t.type_id
            bid = re.search(r'borderFillIDRef="(\d+)"', tbl).group(1)
            bf = re.search(r'<hh:borderFill id="' + bid + r'"[^>]*>', header).group(0)
            assert 'breakCellSeparateLine="1"' in bf, t.type_id


def test_resolution_has_two_blank_lines_between_items():
    t = CATALOG["D17"]
    ops = official_xml.Ops(paras=[("1. 비행건명", ["품위유지의무위반"]), ("2. 징계등 혐의사실", ["사실 한 줄"])],
                       gaps=[("2. 징계등 혐의사실", 2), ("3. 심사개요", 2)])
    sec = _section(official.render(_template_bytes(t), ops))
    texts = [("".join(re.findall(r"<hp:t>([^<]*)</hp:t>", p))).strip() for p in re.findall(r"<hp:p [^>]*>.*?</hp:p>", sec, re.S)]
    for head in ("2. 징계등 혐의사실", "3. 심사개요"):
        i = next(k for k, x in enumerate(texts) if x.startswith(head))
        assert texts[i - 1] == "" and texts[i - 2] == "" and texts[i - 3] != "", head


def test_layout_marks_form_page_breaks():
    lay = layout.extract(_template_bytes(CATALOG["D17"]))
    assert any(b.get("page_break") for b in lay["blocks"])  # 별지 제9호: 의결서 뒤 의결기록(이면)은 새 쪽
