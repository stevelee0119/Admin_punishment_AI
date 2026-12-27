"""서식 표의 칸 채우기."""
from __future__ import annotations

from .official_xml import (
    FormMappingError, HP, Ops, _CellFill, _PLACEHOLDER, _beside, _cells, _drop_linesegs, _find_header, _norm, _plain, _retag, _set_text, _text,
)


def _shape_value(tables, target, header_cell, c: _CellFill, ops: Ops) -> None:
    """채운 값의 문단·글자 모양."""
    if c.align:  # 예: 별지 제6호 '징계사유'는 가운데가 아니라 왼쪽 정렬(2026-12-04 사용자 요청)
        _retag(target, ops, f"__ALIGN_{c.align.upper()}", c.align.upper())
    if c.para_shape:
        _retag(target, ops, "__PARA_" + "_".join(f"{k}{c.para_shape[k]}" for k in sorted(c.para_shape)), dict(c.para_shape))
    refs = []
    if c.char_like:  # 다른 값 칸(예: '소 속' 옆 칸)과 같은 글자 모양(2026-12-04 사용자 요청: 고지서 징계사유)
        refs.append(_value_cell_char(tables, c.char_like))
    if c.same_char:  # 값 글자 크기를 머리글 칸과 같게(2026-12-03 사용자 요청, 별지 제1호 징계혐의자 표)
        head_run = next(header_cell.iter(HP + "run"), None)
        refs.append(None if head_run is None else head_run.get("charPrIDRef"))
    for ref in refs:
        if ref is not None:
            for run in target.iter(HP + "run"):
                run.set("charPrIDRef", ref)


def _fill_cells(root, tables, ops: Ops) -> None:
    for entry in ops.cells:
        c = _CellFill(*entry)
        if c.where not in ("below", "right"):
            raise FormMappingError(f"알 수 없는 칸 위치: {c.where}")
        ti, cells, at, head = _find_header(tables, c.header)
        target = _beside(cells, at, c.where, c.header)
        a = target.find(HP + "cellAddr")
        blank = not c.value if c.guide_lines else c.value in (None, "") and not c.sign
        if blank:
            ops.blank_cells.append((ti, int(a.get("colAddr")), int(a.get("rowAddr"))))
        if c.guide_lines:
            _fill_cell_lines(target, c.header, c.guide_lines, c.value)
            continue
        orig = _norm(_text(target))
        has_guide = bool(c.guide) and orig == _norm(c.guide)
        if not _PLACEHOLDER.match(orig) and not has_guide:
            raise FormMappingError(f"'{c.header}' 옆 칸이 비어 있지 않습니다(서식 구조 확인 필요).")
        if c.value in (None, ""):
            if has_guide:
                _set_text(target, "")  # 작성요령 문구는 지운다(빈칸으로 둠)
            continue
        guide_paras = _guide_paras(target) if has_guide else []
        _set_text(target, c.value)
        _drop_emptied(guide_paras)
        _shape_value(tables, target, head, c, ops)


def _value_cell_char(tables, header: str) -> str | None:
    """머리글 칸 오른쪽 값 칸의 첫 글자 모양 번호."""
    for tbl in tables:
        cells = _cells(tbl)
        for (col, row), tc in cells.items():
            if _norm(_text(tc)) == _norm(header):
                cand = sorted(((c, r), t) for (c, r), t in cells.items() if r == row and c > col)
                if cand:
                    run = next(cand[0][1].iter(HP + "run"), None)
                    return run.get("charPrIDRef") if run is not None else None
    return None


def _guide_paras(target) -> list:
    """작성요령 문구가 든 칸의 문단들(글자가 있던 것만)."""
    sub = target.find(HP + "subList")
    out = [p for p in (sub if sub is not None else []) if p.tag == HP + "p" and _text(p).strip()]
    return [(sub, p) for p in out]


def _drop_emptied(paras: list) -> None:
    """작성요령 문구를 값으로 바꾼 뒤 글자가 사라진 문단은 지운다(여러 줄 안내 문구를 한 줄 값으로 바꿀 때 빈 줄이 남지 않게,
    2026-12-12 사용자 요청: 확인서 '(현재)/(혐의 당시)' 칸에 현재 값만)."""
    if len(paras) < 2:
        return
    for sub, p in paras:
        if not _text(p).strip() and p in list(sub):
            sub.remove(p)


def _fill_cell_lines(target, header: str, guide_lines: list[str], value) -> None:
    """칸 안 문단마다 안내 문구가 있는 서식(예: '(현재)', '(혐의 당시)'): 각 문단 끝에 값을 잇는다. 문단·글자 모양은 그대로."""
    sub = target.find(HP + "subList")
    ps = [p for p in (sub if sub is not None else []) if p.tag == HP + "p"]
    if [_norm(_text(p)) for p in ps] != [_norm(g) for g in guide_lines]:
        raise FormMappingError(f"'{header}' 옆 칸의 안내 문구가 선언과 다릅니다(서식 구조 확인 필요).")
    vals = value if isinstance(value, list) else ([value] if value else [])
    for p, v in zip(ps, vals):
        if v in (None, ""):
            continue
        ts = [t for t in p.iter(HP + "t") if "".join(t.itertext()).strip()]
        t = ts[-1]
        if not _plain(t):
            raise FormMappingError(f"'{header}' 칸의 문단에 값을 이을 수 없습니다.")
        t.text = t.text.rstrip() + " " + str(v)
        _drop_linesegs(p)
