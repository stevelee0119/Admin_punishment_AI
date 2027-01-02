"""별지 제1호 상단 결재칸(2026-12-03 사용자 요청): 설정의 결재권자 직책(간사→징계권자) 수만큼 칸을 만들고 직책을 위에 적는다."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.documents import official
from app.documents import package

FORM = Path(__file__).resolve().parents[2] / "packages/content/raw/forms/ADM_3084/별지1.hwpx"
ANCH = {"approval": {"approval": "★징계간사"}}


def _approval_table(xml: str):
    i = xml.index("징계간사") if "징계간사" in xml else xml.index("중대장")
    start = xml.rfind("<hp:tbl ", 0, i)
    return xml[start:]


def _row0_titles(xml: str) -> list[tuple[int, int, str]]:
    t = _approval_table(xml)
    tr = re.search(r"<hp:tr>(.*?)</hp:tr>", t, re.S).group(1)
    out = []
    for c in re.findall(r"<hp:tc [^>]*>(.*?)</hp:tc>", tr, re.S):
        col = int(re.search(r'colAddr="(\d+)"', c).group(1))
        w = int(re.search(r'<hp:cellSz width="(\d+)"', c).group(1))
        out.append((col, w, "".join(re.findall(r"<hp:t>([^<]*)</hp:t>", c))))
    return out


def _render(titles):
    out = official.render(FORM.read_bytes(), official.ops_from(ANCH, {"approval": titles}))
    return package.read_package(out)["Contents/section0.xml"].decode("utf-8")


@pytest.mark.parametrize("titles", [["징계간사", "중대장", "대대장"], ["징계간사", "인사과장", "참모장", "부사단장", "사단장"]])
def test_columns_match_approvers(titles):
    xml = _render(titles)
    cols = [c for c in _row0_titles(xml) if c[0] >= 3]
    assert [c[2] for c in cols] == ["★" + titles[0]] + titles[1:]
    assert [c[0] for c in cols] == list(range(3, 3 + len(titles)))
    assert sum(c[1] for c in cols) == 4 * 8201  # 표 전체 너비는 그대로
    t = _approval_table(xml)
    assert f'colCnt="{3 + len(titles)}"' in t[:t.index(">")]
    body = t[:t.index("</hp:tbl>")]
    sign = [c for c in re.findall(r"<hp:tc [^>]*>(.*?)</hp:tc>", body, re.S) if 'rowAddr="2"' in c and int(re.search(r'colAddr="(\d+)"', c).group(1)) >= 3]
    assert len(sign) == len(titles) and not any(re.findall(r"<hp:t>([^<]+)</hp:t>", c) for c in sign)  # 서명 칸은 비움('00 000' 없음)


def test_empty_keeps_form():
    xml = _render(None)
    assert [c[2] for c in _row0_titles(xml) if c[0] >= 3] == ["★징계간사", "0000", "0000", "0000"]


def test_check_anchors_ok():
    assert official.check_anchors(FORM.read_bytes(), ANCH) == []


def test_settings_approval_line_reaches_fact_report(api):
    from app.documents import service as S
    from tests.conftest import new_case
    from tests.test_dialogue_engine import _case, _db
    r = api.patch("/v1/settings", {"values": {"approval.line": "징계간사, 인사과장, 대대장"}})
    assert r.status_code == 200, r.text
    c = new_case(api)
    lay = S.layout_for(_db(api), _case(api, c), "D09", True)["layout"]
    text = str(lay)
    assert "인사과장" in text and "대대장" in text and "0000" not in text.replace("00000", "")


def test_approval_line_splits_only_on_commas():
    """2026-12-12 사용자 점검: 직책에 '/'·'·'가 들어갈 수 있어 결재칸은 쉼표로만 나눈다('징계/행정심판과장'이 두 칸이 되던 결함)."""
    from app.documents.common import approval_line
    case = {"settings": {"approval.line": "징계간사, 징계/행정심판과장, 법무실장"}}
    assert approval_line(case) == ["징계간사", "징계/행정심판과장", "법무실장"]
    case = {"settings": {"approval.line": "징계간사，인사·군수과장,대대장"}}
    assert approval_line(case) == ["징계간사", "인사·군수과장", "대대장"]
    assert approval_line({"settings": {"approval.line": " , "}}) is None
