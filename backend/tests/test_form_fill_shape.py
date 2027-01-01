"""서식 모양 보존 시험(사용자 의견 30: 우측 초안이 서식과 달라지지 않게).

모든 공식 서식에 긴 값을 채워도 표·칸 구조(행·열·병합·칸 크기·여백·테두리), 문단·글자 모양 번호, 머리글 문구(칸 맞춤 빈칸 포함)가
원본과 같아야 한다. 같은 줄에 머리글이 이어지는 칸은 값을 넣어도 뒤 머리글의 자리(빈칸으로 맞춘 열)가 그대로여야 한다.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import defusedxml.ElementTree as DET
import pytest

from app.documents import layout, official
from app.documents import package
from app.documents import official_paras
from app.documents import official_xml

ROOT = Path(__file__).resolve().parents[2] / "packages/content"
FORMSET = json.loads((ROOT / "form-sets/mnd-hunryeong-3084/formset.json").read_text(encoding="utf-8"))
FORMS = [f for f in FORMSET["forms"] if f.get("file")]
HP = official_xml.HP

LONG = "제1군단 제9보병사단 제28보병연대 제1대대 본부중대"
CHARGE = "복종의무위반(근무지이탈금지의무 위반)"
FACTS = ("혐의자는 2026. 10. 3. 22:10경 위병소에서 불침번 근무 중 근무 장소를 이탈하여 생활관으로 가 약 40분 동안 "
         "휴대전화로 게임을 하였다. 이로써 혐의자는 근무지이탈금지의무를 위반하였다.")


def _value(name: str, a: dict):
    if "box" in a:
        return 0
    if "approval" in a:  # 결재칸은 설정한 결재권자 수만큼 칸을 새로 만든다(test_approval_line.py). 여기서는 원본 유지
        return []
    if a.get("guide_lines"):
        return [LONG] * len(a["guide_lines"])
    if "lines_after" in a:
        return [FACTS, "증거 2: 근무일지 사본"]
    if name in ("facts", "reason", "conduct", "mitigation"):
        return FACTS
    if name in ("charge", "record_charge"):
        return CHARGE
    if name in ("rank",):
        return "병장"
    if "date" in name or name in ("received_at", "hearing", "when", "held_at"):
        return "2026. 12. 10. 14:00"
    return LONG


def _filled(f):
    tpl = (ROOT / f["file"]).read_bytes()
    # 칸 합치기(cell_block: 확인서 공적·징계 표 → 한 칸, 2026-12-05)는 표 구조를 일부러 바꾸므로 여기서 빼고
    # test_feedback_1205_install.test_confirmation_award_cells_merged_in_hwpx에서 따로 확인한다.
    anchors = {n: a for n, a in f["anchors"].items() if "cell_block" not in a}
    vals = {n: _value(n, a) for n, a in anchors.items()}
    out = official.render(tpl, official.ops_from(anchors, vals))
    return tpl, out


def _root(data: bytes):
    return DET.fromstring(package.read_package(data)["Contents/section0.xml"])


def _tables(root):
    out = []
    for tbl in root.iter(HP + "tbl"):
        sz = tbl.find(HP + "sz")
        cells = []
        for tc in tbl.iter(HP + "tc"):
            if official_xml._owner_table(tc) is not tbl:  # noqa: SLF001 - 아래 parents 준비 후 사용
                continue
            a, sp, cs, cm = (tc.find(HP + k) for k in ("cellAddr", "cellSpan", "cellSz", "cellMargin"))
            cells.append((a.get("colAddr"), a.get("rowAddr"), sp.get("colSpan"), sp.get("rowSpan"), cs.get("width"), cs.get("height"),
                          tuple(sorted(cm.attrib.items())) if cm is not None else None, tc.get("borderFillIDRef"), tc.get("hasMargin")))
        out.append((tbl.get("rowCnt"), tbl.get("colCnt"), sz.get("width"), tbl.get("borderFillIDRef"), sorted(cells)))
    return out


def _with_parents(root):
    official_xml._parents.clear()  # noqa: SLF001
    official_xml._parents.update({c: p for p in root.iter() for c in p})  # noqa: SLF001
    return root


@pytest.mark.parametrize("f", FORMS, ids=[f["doc"] for f in FORMS])
def test_filled_form_keeps_table_grid(f):
    tpl, out = _filled(f)
    a = _tables(_with_parents(_root(tpl)))
    b = _tables(_with_parents(_root(out)))
    assert a == b, f"{f['label']}: 표·칸 구조가 바뀜"


@pytest.mark.parametrize("f", FORMS, ids=[f["doc"] for f in FORMS])
def test_filled_form_keeps_para_and_char_shapes(f):
    tpl, out = _filled(f)
    ra, rb = _root(tpl), _root(out)
    # 문단 모양: 원본 문단 모양은 모두 남고(줄을 더 쓰면 같은 모양 문단이 늘 수 있음), 새 모양 번호는 생기지 않는다.
    pa = Counter(p.get("paraPrIDRef") for p in ra.iter(HP + "p"))
    pb = Counter(p.get("paraPrIDRef") for p in rb.iter(HP + "p"))
    shaped = [a for a in f["anchors"].values() if a.get("para_shape")]
    if shaped:
        # 문단 모양을 바꾸는 값 칸(앵커 para_shape, 2026-12-06 사용자 요청: 별지 제1호 징계건명 칸)은 그 칸 문단만 원래 모양의
        # 복제본(새 번호)을 쓴다. 빠지는 원래 번호는 그 칸 수 이하이고, 그 밖의 원래 번호는 모두 남는다(칸별 확인은 test_feedback_1203).
        gone, new = set(pa) - set(pb), set(pb) - set(pa)
        assert len(gone) <= len(shaped) and len(new) >= 1, f["label"]
        assert all(pb[k] >= v for k, v in pa.items() if k not in gone), f["label"]
    elif any(a.get("align") for a in f["anchors"].values()):
        # 정렬을 바꾸는 값 칸(앵커 align, 예: 별지 제6호 '징계사유' 왼쪽 정렬)은 원래 모양을 복제한 새 번호를 쓴다.
        assert set(pa) <= set(pb) and sum(pb.values()) >= sum(pa.values()), f["label"]
    elif any("merge" in a for a in f["anchors"].values()) or f["title"] == "확인서":
        # 확인서 소속·계급란(2026-12-12 사용자 요청)은 '(현재)/(혐의 당시)' 두 줄 안내를 현재 값 한 줄로 바꾸며 둘째 문단이 빠진다.
        # 문단을 합치는 서식(수령증 본문, 2026-12-04)은 사이 문단(번호 목록·빈 줄)이 빠진다. 새 모양 번호는 생기지 않는다.
        assert set(pb) <= set(pa), f["label"]
    else:
        assert set(pb) == set(pa) and all(pb[k] >= v for k, v in pa.items()), f["label"]
    ca = {r.get("charPrIDRef") for r in ra.iter(HP + "run")}
    cb = {r.get("charPrIDRef") for r in rb.iter(HP + "run")}
    # 값 칸 글자를 머리글 칸과 같게 맞추는 서식(same_char_as_header)은 값 칸의 원래 글자 모양이 쓰이지 않을 수 있다.
    same = any(a.get("same_char_as_header") for a in f["anchors"].values())
    assert cb <= ca | {"0"} and (same or ca <= cb), f["label"]


@pytest.mark.parametrize("f", FORMS, ids=[f["doc"] for f in FORMS])
def test_filled_form_keeps_label_text_and_spacing(f):
    """머리글 문구는 칸 맞춤 빈칸까지 원래 글자 그대로 남는다(예: '소    속 :', '군    번(순    번) :')."""
    tpl, out = _filled(f)
    text_b = "\n".join("".join(t.itertext()) for t in _root(out).iter(HP + "t"))
    raw_a = ["".join(t.itertext()) for t in _root(tpl).iter(HP + "t")]
    for name, a in f["anchors"].items():
        label = a.get("after")
        if label:
            assert label in text_b, f"{f['label']} {name}: 표지 '{label}'이 바뀜"
        if "cell" in a:
            head = official_xml._split_nth(a["cell"])[0]  # noqa: SLF001
            if any(head in t for t in raw_a):
                assert head in text_b, f"{f['label']} {name}: 머리글 '{head}'이 바뀜"


def _col(text: str, needle: str) -> int:
    return official_paras._width(text[:text.index(needle)])  # noqa: SLF001


def _para_text(root, needle):
    for p in root.iter(HP + "p"):
        s = "".join("".join(t.itertext()) for t in p.iter(HP + "t"))
        if needle in s and not any(True for _ in p.iter(HP + "tbl")):
            return s
    raise AssertionError(needle)


def test_d21_next_label_stays_in_its_column():
    """별지 제16호: '계급(직급) : 값' 뒤의 '군번(순번) :'이 원본과 같은 열에 남는다(빈칸을 값만큼만 줄임)."""
    f = next(x for x in FORMS if x["doc"] == "D21")
    tpl, out = _filled(f)
    a, b = _para_text(_root(tpl), "군    번(순    번)"), _para_text(_root(out), "군    번(순    번)")
    assert "병장" in b
    assert _col(a, "군    번(순    번)") == _col(b, "군    번(순    번)")
    # 문장 안 빈칸(tail '')은 값으로 메운다: '상기자를 근신 5일에 처함.'
    f2 = dict(f["anchors"])
    vals = {n: None for n in f2}
    vals["disposition"] = "근신 5일"
    out2 = official.render((ROOT / f["file"]).read_bytes(), official.ops_from(f2, vals))
    assert "상기자를 근신 5일에 처함." in _para_text(_root(out2), "상기자를")


def test_d33_name_in_next_run_stays_in_place():
    """별지 제4호: '계급 : 값' 뒤 다른 글자 묶음의 성명 자리(○ ○ ○)가 밀려오지 않는다."""
    f = next(x for x in FORMS if x["doc"] == "D33")
    tpl, out = _filled(f)
    a = _para_text(_root(tpl), "계     급 :")
    b = _para_text(_root(out), "계     급 :")
    assert "병장" in b
    assert _col(b, LONG[:3]) == _col(a, "○")  # 성명 값이 원래 '○ ○ ○' 자리에서 시작


def test_bullet_line_keeps_space_after_symbol():
    f = next(x for x in FORMS if x["doc"] == "D09")
    _tpl, out = _filled(f)
    s = _para_text(_root(out), "증거 2")
    assert s.rstrip().endswith("증거 2: 근무일지 사본")
    lead = s[: s.index("증거 2")]
    assert lead.endswith(" ") and lead.strip(), "글머리 기호와 값 사이 한 칸"


# ---- 배치 추출(화면 그리기 자료) ----
FORMDIR = ROOT / "raw/forms/ADM_3084"


def test_cell_without_own_margin_uses_table_inner_margin():
    """칸에 hasMargin이 없으면 표의 안쪽 여백을 쓴다(별지 제1호 결재란 표: inMargin 좌우 510)."""
    d = layout.extract((FORMDIR / "별지1.hwpx").read_bytes())
    tables = [b for b in layout.walk(d) if b["type"] == "table"]
    assert any(c["margin"]["left"] == 510 for t in tables for c in t["cells"])


def test_paragraph_reports_korean_word_break():
    d = layout.extract((FORMDIR / "별지16.hwpx").read_bytes())
    ps = [b for b in layout.walk(d) if b["type"] == "p"]
    assert ps and all("keep_word" in p for p in ps)
    assert any(p["keep_word"] for p in ps)


def test_saved_line_breaks_kept_after_control_codes():
    """조판 부호(단 정의 등)가 앞에 있는 문단도 한글이 저장한 줄 나눔을 쓴다(부호는 8글자로 센다)."""
    d = layout.extract((FORMDIR / "별지4.hwpx").read_bytes())
    p = next(b for b in layout.walk(d) if b["type"] == "p" and "타당하지" in "".join(r["text"] for r in b["runs"]))
    assert p["lines"] and len(p["lines"]) == 2
    text = "".join(r["text"] for r in p["runs"])
    assert text[p["lines"][1]["start"]:].startswith("제51조")


@pytest.mark.parametrize("f", FORMS, ids=[f["doc"] for f in FORMS])
def test_filled_layout_keeps_table_widths(f):
    """채운 서식의 배치에서도 표 너비·열 너비가 원본과 같다(화면이 표를 넓히거나 좁히지 않게)."""
    tpl, out = _filled(f)
    ta = [(b["width"], b["cols"]) for b in layout.walk(layout.extract(tpl)) if b["type"] == "table"]
    tb = [(b["width"], b["cols"]) for b in layout.walk(layout.extract(out)) if b["type"] == "table"]
    assert ta == tb
