"""별지 제9호서식을 5단계 '징계등 의결기록'(D17R)과 6단계 '징계등 의결서'(D17)로 나눔(2026-12-06 사용자 요청). 가상 자료만."""
from __future__ import annotations

import io
import re
import zipfile

from app.documents import part, service as S
from app.documents import package
from app.documents import templates
from app.documents import versions
from tests.conftest import new_case
from tests.test_dialogue_review import _case, _db


def _sec_text(data: bytes) -> tuple[str, str]:
    x = zipfile.ZipFile(io.BytesIO(data)).read("Contents/section0.xml").decode()
    return x, re.sub(r"\s+", "", "".join(re.findall(r"<hp:t>([^<]*)</hp:t>", x)))


def test_catalog_split_steps():
    assert templates.CATALOG["D17R"].step == 5 and templates.CATALOG["D17R"].also_steps == (7,) and templates.CATALOG["D17R"].title == "징계등 의결기록"
    assert templates.CATALOG["D17"].step == 6 and templates.CATALOG["D17"].also_steps == ()
    assert "member_rows" in templates.CATALOG["D17R"].anchors and "member_rows" not in templates.CATALOG["D17"].anchors


def test_rendered_parts_keep_page_setup_and_valid_hwpx(api):
    c = new_case(api)
    ctx = versions._with_context(_db(api), _case(api, c))
    out = {}
    for t in ("D17", "D17R"):
        T = templates.CATALOG[t]
        vals, _ = T.build_values(ctx)
        data = versions._render(T, vals)
        package.read_package(data)
        out[t] = _sec_text(data)
    x17, t17 = out["D17"]
    xr, tr = out["D17R"]
    assert "의결주문" in t17 and "이면1" not in t17 and "의결기록" not in t17
    assert tr.startswith("(이면1)징계등의결기록") and "의결주문" not in tr
    assert xr.count("<hp:secPr") == 1 and x17.count("<hp:secPr") == 1  # 용지·여백 설정을 새 첫 문단으로 옮김


def test_part_missing_marker_keeps_document():
    data = templates.CATALOG["D17"].file.read_bytes()
    assert part.apply(data, {"from": "없는 문구"}) == data and part.apply(data, None) == data
