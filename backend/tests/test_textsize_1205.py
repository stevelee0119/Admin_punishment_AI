"""별지 제16호의2 수령증: 표 안 글자 14pt 통일, 제목 '수령증' 16pt 유지(2026-12-05 사용자 요청). 가상 값만."""
from __future__ import annotations

import re

from app.documents import service as S
from app.documents import package
from app.documents import templates
from app.documents import versions
from tests.conftest import new_case
from tests.test_dialogue_engine import _case, _db


def _sizes(data: bytes) -> list[tuple[int, str]]:
    e = package.read_package(data)
    hd = e["Contents/header.xml"].decode()
    h = {m.group(1): int(m.group(2)) for m in re.finditer(r'<hh:charPr id="(\d+)" height="(\d+)"', hd)}
    sec = e["Contents/section0.xml"].decode()
    out, depth = [], 0
    for m in re.finditer(r'<hp:tc\b|</hp:tc>|<hp:run charPrIDRef="(\d+)"[^>]*>(?:<hp:t>([^<]*)</hp:t>)?', sec):
        t = m.group(0)
        if t.startswith("<hp:tc"):
            depth += 1
        elif t == "</hp:tc>":
            depth -= 1
        elif depth > 0 and (m.group(2) or "").strip():
            out.append((h[m.group(1)], m.group(2)))
    return out


def test_receipt_table_text_is_14pt_title_16pt(api):
    c = new_case(api)
    t = templates.CATALOG["D22"]
    vals, _missing = t.build_values(_case(api, c))
    sizes = _sizes(versions._render(t, vals))
    assert sizes
    title = [s for s, x in sizes if re.sub(r"\s+", "", x) == "수령증"]
    assert title == [1600]
    assert all(s == 1400 for s, x in sizes if re.sub(r"\s+", "", x) != "수령증"), sizes


def test_case_record_secretary_from_settings(api):
    """별지 제24호 '간사' 칸에 설정의 징계업무담당자 계급·성명(징계간사는 보통 징계업무담당자, 2026-12-05 사용자 결정)."""
    assert "secretary.rank" not in versions.SETTINGS_KEYS and "secretary.name" not in versions.SETTINGS_KEYS
    c = new_case(api)
    case = _case(api, c)
    case["settings"] = {**(case.get("settings") or {}), "writer.rank": "중사", "writer.name": "가상간사"}
    t = templates.CATALOG["D38"]
    vals, _missing = t.build_values(case)
    e = package.read_package(versions._render(t, vals))
    sec = e["Contents/section0.xml"].decode()
    i = sec.index("간  사")
    assert "중사 가상간사" in sec[i: i + 4000]
    assert sec.count("중사 가상간사") == 1  # 항고심 쪽 간사 칸은 비움
