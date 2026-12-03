"""서식 배치 추출(HWPX → 쪽·문단·표 JSON) 시험. 공개 별지 원본 파일을 그대로 읽는다."""
from __future__ import annotations

from pathlib import Path

from app.documents import layout as L

FORMS = Path(__file__).resolve().parents[2] / "packages/content/raw/forms/ADM_3084"


def _d(name):
    return L.extract((FORMS / name).read_bytes())


def test_page_and_margins_from_form1():
    d = _d("별지1.hwpx")
    assert d["page"]["width"] == 59528 and d["page"]["height"] == 84188
    assert d["page"]["margin"] == {"left": 5669, "right": 5669, "top": 5669, "bottom": 2834}


def test_title_run_font_and_size_from_form1():
    d = _d("별지1.hwpx")
    runs = [r for b in L.walk(d) if b["type"] == "p" for r in b["runs"] if "징계혐의 사실조사결과 보고" in r["text"]]
    assert runs and runs[0]["font"] == "돋움체" and runs[0]["size"] == 1600


def test_tables_and_widths_from_form1():
    d = _d("별지1.hwpx")
    tables = [b for b in L.walk(d) if b["type"] == "table"]
    assert [t["width"] for t in tables] == [47905, 44803, 43607, 44886]


def test_merged_cells_keep_span():
    d = _d("별지2.hwpx")
    t = [b for b in L.walk(d) if b["type"] == "table"][0]
    assert len(t["rows"]) == 32 and len(t["cols"]) == 10
    assert any(c["colspan"] > 1 for c in t["cells"]) and any(c["rowspan"] > 1 for c in t["cells"])
    assert sum(t["cols"]) == t["width"]


def test_original_paragraph_keeps_saved_line_breaks():
    d = _d("별지1.hwpx")
    ps = [b for b in L.walk(d) if b["type"] == "p" and b["lines"]]
    assert ps and all(ln["start"] >= 0 for p in ps for ln in p["lines"])


def test_fonts_listed():
    d = _d("별지2.hwpx")
    assert "돋움체" in d["fonts"] and "한양견고딕" in d["fonts"]


def test_all_public_forms_extract():
    for f in sorted(FORMS.glob("별지*.hwpx")):
        d = L.extract(f.read_bytes())
        assert d["blocks"], f.name
