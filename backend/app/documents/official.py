"""공식 서식 원본(HWPX)에 값을 채우는 엔진 (PRD §10.2~10.3).

- 원본 서식의 배치를 바꾸지 않는다. 서식에 있는 '머리글·표지 문구'(앵커)를 찾아 그 옆 빈칸이나 자리 표시 문구만 바꾼다.
- 앵커는 서식 묶음 선언(packages/content/form-sets/<묶음>/formset.json)에 적고, 채울 값은 역할별 채움 함수가 만든다.
- 글자 모양을 지키려고 값은 자리 표시 문구가 있던 그 글자 묶음(run)에 쓴다. 서식 문단 전체를 코드 문자열로 바꿔 쓰지 않는다.
- 빈칸 점검: 값을 쓸 칸은 비어 있거나(날짜 틀·※작성요령 포함) 선언에 적힌 원래 안내 문구와 같아야 한다. 아니면 오류(서식 개정 감지).
- 값이 없으면 칸을 비워 두거나 서식의 자리 표시 문구를 그대로 둔다. '[미입력]' 같은 표시는 서식에 넣지 않는다(화면에서만 알림).
- XML은 defusedxml로 파싱하고 텍스트 노드만 수정한다. 문자열 치환으로 XML을 고치지 않는다.
"""
from __future__ import annotations

import defusedxml.ElementTree as DET
import re

from . import package
from .official_cells import _fill_cells
from .official_paras import _fill_after, _fill_boxes, _fill_gaps, _fill_paras, _fill_substr
from .official_tables import _fill_approvals, _fill_blocks, _fill_merges, _fill_rows
from .official_xml import FormMappingError, HP, Ops, _FILL_LOCK, _parents


def fill_section(xml: bytes, ops: Ops) -> bytes:
    with _FILL_LOCK:
        return _fill_section(xml, ops)


def _fill_section(xml: bytes, ops: Ops) -> bytes:
    package._register_namespaces(xml)  # noqa: SLF001
    root = DET.fromstring(xml)
    _parents.clear()
    _parents.update({c: p for p in root.iter() for c in p})
    tables = list(root.iter(HP + "tbl"))
    ops.blank_cells.clear()
    _fill_rows(root, tables, ops)
    _parents.clear()
    _parents.update({c: p for p in root.iter() for c in p})
    _fill_approvals(root, tables, ops)
    _parents.clear()
    _parents.update({c: p for p in root.iter() for c in p})
    _fill_blocks(root, tables, ops)
    _parents.clear()
    _parents.update({c: p for p in root.iter() for c in p})
    _fill_boxes(root, tables, ops)  # 칸 비교 전에 선택란부터(머리글 문구는 바뀌지 않는다)
    _fill_cells(root, tables, ops)
    for step in (_fill_after, _fill_substr, _fill_paras, _fill_merges, _fill_gaps):
        _parents.clear()  # 앞 단계가 만든 글자 노드까지 부모를 다시 잡는다
        _parents.update({c: p for p in root.iter() for c in p})
        step(root, ops)
    return package.to_xml(root)


_BREAK = {"글자": "BREAK_WORD", "어절": "KEEP_WORD"}


def _apply_realign(header: bytes, section: bytes, realign: dict) -> tuple[bytes, bytes]:
    """임시 표지 문단 모양(__ALIGN_LEFT_<원래 id>, __PARA_…_<원래 id>)을 원래 문단 모양 복제본으로 바꾼다.

    값이 문자열이면 정렬만, 사전이면 align(정렬)·break_non_latin(한글 줄나눔 기준 '글자'/'어절')·indent(들여쓰기, HWPUNIT)·
    left(왼쪽 여백)만 바꾼다. 다른 속성은 그대로.
    """
    h, sec = header.decode("utf-8"), section.decode("utf-8")
    m = package.PARA_COUNT.search(h)
    ids = [int(x) for x in re.findall(r'<hh:paraPr id="(\d+)"', h)]
    nxt = max(ids) + 1 if ids else 0
    added = 0
    for tag, align in realign.items():
        orig = tag.rsplit("_", 1)[1]
        pm = re.search(r'<hh:paraPr id="' + re.escape(orig) + r'"[^>]*>.*?</hh:paraPr>', h, re.S)
        if pm is None:
            sec = sec.replace(f'paraPrIDRef="{tag}"', f'paraPrIDRef="{orig}"')
            continue
        clone = re.sub(r'^<hh:paraPr id="\d+"', f'<hh:paraPr id="{nxt}"', pm.group(0))
        spec = {"align": align} if isinstance(align, str) else align
        if spec.get("align"):
            clone = re.sub(r'(<hh:align horizontal=")[A-Z_]+(")', r"\g<1>" + spec["align"].upper() + r"\2", clone)
        if spec.get("break_non_latin"):
            clone = re.sub(r'(breakNonLatinWord=")[A-Z_]+(")', r"\g<1>" + _BREAK[spec["break_non_latin"]] + r"\2", clone)
        for k, el in (("indent", "intent"), ("left", "left")):
            if k in spec:  # hp:case·hp:default 두 곳 모두
                clone = re.sub(r'(<hc:' + el + r' value=")-?\d+(")', r"\g<1>" + str(int(spec[k])) + r"\2", clone)
        end = h.index("</hh:paraProperties>")
        h = h[:end] + clone + h[end:]
        sec = sec.replace(f'paraPrIDRef="{tag}"', f'paraPrIDRef="{nxt}"')
        nxt += 1
        added += 1
    if m and added:
        h = h.replace(m.group(0), f'<hh:paraProperties itemCnt="{int(m.group(1)) + added}">', 1)
    return h.encode("utf-8"), sec.encode("utf-8")


def render(template: bytes, ops: Ops) -> bytes:
    entries = package.read_package(template)
    entries["Contents/section0.xml"] = fill_section(entries["Contents/section0.xml"], ops)
    if ops.realign:
        entries["Contents/header.xml"], entries["Contents/section0.xml"] = _apply_realign(
            entries["Contents/header.xml"], entries["Contents/section0.xml"], ops.realign)
    out = package.write_package(entries)
    package.read_package(out)
    return out


# ---- 서식 묶음 선언의 앵커 → 채움 작업 ----
def _table_op(ops: Ops, a: dict, val) -> None:
    """표의 칸·줄·문단 짜임을 바꾸는 앵커(합치기·줄 더하기·결재칸)."""
    if "merge" in a:
        ops.merges.append((a["merge"], a["until"], _str(val) or ""))
    elif "cell_block" in a:
        ops.blocks.append((a["cell_block"], int(a.get("rows", 1)), _str(val) or a.get("text", "")))
    elif "add_rows" in a:
        ops.rows.append((a["add_rows"], a["like"], int(val) if isinstance(val, int) else 0))
    else:
        ops.approvals.append((a["approval"], [str(x) for x in val] if isinstance(val, list) else ([val] if val else None)))


def ops_from(anchors: dict, fields: dict) -> Ops:
    """앵커 선언({이름: {종류: 문구, ...}})과 채움 함수가 만든 값({이름: 값})으로 채움 작업을 만든다.

    값이 None·""·[]이면 칸을 비워 두고(자리 표시 문구는 그대로) 서식 앵커 존재만 점검한다.
    앵커에 없는 값 이름은 오류다(선언과 채움 함수가 어긋남).
    """
    unknown = set(fields) - set(anchors)
    if unknown:
        raise FormMappingError(f"서식 묶음 선언에 없는 값 이름: {sorted(unknown)}")
    ops = Ops()
    for name, a in anchors.items():
        val = fields.get(name)
        if "cell" in a:
            v = (val or None) if a.get("guide_lines") else _str(val)
            ops.cells.append((a["cell"], a.get("dir", "below"), v, a.get("guide"), a.get("guide_lines"), a.get("same_char_as_header"), a.get("align"), a.get("char_like"), a.get("sign"), a.get("para_shape")))
        elif "gap_before" in a:
            ops.gaps.append((a["gap_before"], int(a.get("lines", 2))))
        elif "merge" in a or "cell_block" in a or "add_rows" in a or "approval" in a:
            _table_op(ops, a, val)
        elif "after" in a:
            ops.after.append((a["after"], _str(val), a.get("tail", "  "), a.get("para", ""), a.get("within", ""), bool(a.get("newline")), int(a.get("lead", 0))))
        elif "token" in a:
            empty = val in (None, "")
            ops.substr.append((a["token"], ("" if a.get("blank_if_empty") else None) if empty else _str(val) + a.get("suffix", ""),
                               a.get("para", ""), a.get("within", "")))
        elif "lines_after" in a:
            ops.paras.append((a["lines_after"], [str(x) for x in (val or []) if x not in (None, "")]))
        elif "box" in a:
            ops.boxes.append((a["box"], val if isinstance(val, int) else None))
        else:
            raise FormMappingError(f"알 수 없는 앵커 종류: {name}")
    return ops


def _str(v):
    if v is None:
        return None
    if isinstance(v, list):
        return "\n".join(str(x) for x in v if x not in (None, ""))
    return str(v)


def check_anchors(template: bytes, anchors: dict) -> list[str]:
    """선언의 앵커가 모두 서식 파일에 있는지 점검한다(빈 값·시험 값 두 번 채워 봄). 문제 목록을 돌려준다."""
    problems = []
    for probe in (None, "가"):
        vals = {}
        for n, a in anchors.items():
            if "box" in a:
                vals[n] = 0 if probe else None
            elif a.get("guide_lines"):
                vals[n] = [probe] * len(a["guide_lines"]) if probe else None
            elif "lines_after" in a:
                vals[n] = [probe] if probe else []
            else:
                vals[n] = probe
        try:
            render(template, ops_from(anchors, vals))
        except (FormMappingError, package.HwpxError) as e:
            problems.append(str(e))
    return sorted(set(problems))
