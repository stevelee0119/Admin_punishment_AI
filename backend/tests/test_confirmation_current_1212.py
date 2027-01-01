"""확인서(별지 제2호) 소속·계급란은 현재 값만(2026-12-12 사용자 요청).

예전: '(현재) 정보작전참모부 부대계획과 / (혐의 당시) 인사참모부 인사기획과', '(현재) 중령(03-12345) / (혐의 당시) 중령'.
지금: 안내 문구 두 줄을 지우고 '…과', '중령(03-12345)' 한 줄.
"""
from __future__ import annotations

import json
from pathlib import Path

import defusedxml.ElementTree as DET

from app.documents import catalog_forms, official
from app.documents import package
from app.documents import official_xml

ROOT = Path(__file__).resolve().parents[2] / "packages/content"
FORM = next(f for f in json.loads((ROOT / "form-sets/mnd-hunryeong-3084/formset.json").read_text(encoding="utf-8"))["forms"]
            if f.get("title") == "확인서")
HP = official_xml.HP


def _cell_with(root, value):
    cells = [tc for tc in root.iter(HP + "tc") if value in official_xml._text(tc)]
    return min(cells, key=lambda tc: len(official_xml._text(tc)))  # 값이 든 가장 안쪽 칸


def _paras(tc):
    sub = tc.find(HP + "subList")
    return [official_xml._text(p) for p in sub if p.tag == HP + "p"]


def test_unit_and_rank_cells_hold_current_value_only():
    anchors = {n: a for n, a in FORM["anchors"].items() if "cell_block" not in a}
    vals = {"unit": "정보작전참모부 부대계획과", "rank": "중령(03-12345)", "name": "홍길동"}
    out = official.render((ROOT / FORM["file"]).read_bytes(), official.ops_from(anchors, vals))
    root = DET.fromstring(package.read_package(out)["Contents/section0.xml"])
    assert _paras(_cell_with(root, "부대계획과")) == ["정보작전참모부 부대계획과"]
    assert _paras(_cell_with(root, "03-12345")) == ["중령(03-12345)"]
    text = official_xml._text(root)
    assert "(현재)" not in text and "(혐의 당시)" not in text


def test_catalog_uses_current_values_not_at_act():
    v = lambda x: {"value": x, "knowledge_state": "known"}
    case = {"subject": {"unit": v("정보작전참모부 부대계획과"), "rank": v("중령"), "name": v("홍길동"),
                        "service_number": v("03-12345"), "unit_at_act": v("인사참모부 인사기획과"), "rank_at_act": v("소령")},
            "case_fields": {}, "acts": [], "parties": [], "materials": [], "awards": []}
    _, fields, _ = catalog_forms.confirmation(case)
    assert fields["unit"] == "정보작전참모부 부대계획과" and fields["rank"] == "중령(03-12345)"
