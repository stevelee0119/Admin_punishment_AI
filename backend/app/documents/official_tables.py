"""서식 표의 모양 고치기: 결재칸·칸 합치기·줄 더하기·구역 바꾸기."""
from __future__ import annotations

import copy

from .official_xml import FormMappingError, HP, Ops, _cells, _norm, _owner_table, _parents, _set_text, _split_nth, _text


def _cell_width(tc) -> int:
    return int(tc.find(HP + "cellSz").get("width"))


def _set_cell_geom(tc, col: int, width: int) -> None:
    tc.find(HP + "cellAddr").set("colAddr", str(col))
    tc.find(HP + "cellSz").set("width", str(width))
    for p in tc.iter(HP + "p"):
        for lsa in [c for c in p if c.tag == HP + "linesegarray"]:
            p.remove(lsa)  # 칸 너비가 바뀌어 저장된 줄 나눔은 맞지 않는다(한글이 열 때 다시 계산)


def _single_line(tc, label) -> None:
    """결재 머리 칸을 한 줄로: 직책 글이 든 문단만 남기고(표지만 있던 줄 삭제), 칸 안에서 위아래 가운데로 둔다.
    표지 줄을 비워 두면 다른 결재자 칸의 직책이 한 줄 아래로 처져 보인다(2026-12-04 사용자 점검)."""
    sub = tc.find(HP + "subList")
    if sub is None:
        return
    keep = next((p for p in sub if p.tag == HP + "p" and label in list(p.iter(HP + "t"))), None)
    if keep is None:
        return
    for p in [p for p in sub if p.tag == HP + "p" and p is not keep]:
        sub.remove(p)
    for lsa in [c for c in keep if c.tag == HP + "linesegarray"]:
        keep.remove(lsa)
    sub.set("vertAlign", "CENTER")


def _find_cell(tables, text: str):
    for tbl in tables:
        for tc in _cells(tbl).values():
            if _norm(_text(tc)) == _norm(text):
                return tc
    return None


def _replace_cells(rows: list, old: list, new: list) -> None:
    tr = next(tr for tr in rows if old[0] in list(tr))
    at = list(tr).index(old[0])
    for o in old:
        tr.remove(o)
    for i, x in enumerate(new):
        tr.insert(at + i, x)


def _title_cell(head, title: str, mark: str):
    """결재칸 머리 하나: 표지 기호(첫 칸만)와 직책을 한 줄로(2026-12-04 사용자 요청)."""
    tc = copy.deepcopy(head)
    ts = [t for t in tc.iter(HP + "t") if "".join(t.itertext()).strip()]
    for t in ts[:-1]:
        t.text = ""
    ts[-1].text = mark + title.lstrip("★")
    _single_line(tc, ts[-1])
    return tc


def _merge_other_rows(rows: list, skip: tuple[int, int], c0: int, first_width: int, total: int, n: int) -> None:
    """그 밖의 줄(예: '협 조'): 첫 칸은 첫 결재 칸 너비, 나머지는 한 칸으로 합친다."""
    for tr in rows:
        mine = sorted(((int(tc.find(HP + "cellAddr").get("colAddr")), tc) for tc in tr if tc.tag == HP + "tc"
                       and int(tc.find(HP + "cellAddr").get("rowAddr")) not in skip
                       and int(tc.find(HP + "cellAddr").get("colAddr")) >= c0), key=lambda x: x[0])
        if not mine:
            continue
        if len(mine) == 1 or n == 1:
            _set_cell_geom(mine[0][1], c0, total)
            mine[0][1].find(HP + "cellSpan").set("colSpan", str(n))
            continue
        first, rest = mine[0][1], mine[-1][1]
        for _, extra in mine[1:-1]:
            tr.remove(extra)
        _set_cell_geom(first, c0, first_width)
        first.find(HP + "cellSpan").set("colSpan", "1")
        _set_cell_geom(rest, c0 + 1, total - first_width)
        rest.find(HP + "cellSpan").set("colSpan", str(n - 1))


def _cells_from(cells: dict, row: int, col: int) -> list:
    """한 줄에서 col 열부터 오른쪽 끝까지의 칸 [(열, 칸)]."""
    return sorted((c, tc) for (c, r), tc in cells.items() if r == row and c >= col)


def _head_mark(head, anchor: str) -> str:
    """표지 칸에서 표지 글이 아닌 기호(★)."""
    texts = ("".join(t.itertext()) for t in head.iter(HP + "t"))
    return next((x.strip() for x in texts if x.strip() and _norm(x) != _norm(anchor).lstrip("★")), "")


def _fill_approvals(root, tables, ops: Ops) -> None:
    """결재칸: 표지 칸(예: '★징계간사')부터 오른쪽 끝까지의 열을 결재자 수만큼 같은 너비로 다시 나눈다.
    머리 칸 위에는 직책, 서명 칸은 비운다. 첫 칸의 표지 기호(★)는 서식 그대로 둔다. 표 전체 너비는 바꾸지 않는다."""
    for anchor, titles in ops.approvals:
        head = _find_cell(tables, anchor)
        if head is None:
            raise FormMappingError(f"서식에서 결재칸 '{anchor}'을 찾지 못했습니다.")
        titles = [t.strip() for t in (titles or []) if t and t.strip()]
        if not titles:
            continue
        tbl = _owner_table(head)
        cells = _cells(tbl)
        a = head.find(HP + "cellAddr")
        c0, r0 = int(a.get("colAddr")), int(a.get("rowAddr"))
        rows = [tr for tr in tbl if tr.tag == HP + "tr"]
        heads = _cells_from(cells, r0, c0)
        total = sum(_cell_width(tc) for _, tc in heads)
        n = len(titles)
        widths = [total // n] * n
        widths[-1] += total - sum(widths)
        r_sign = r0 + int(head.find(HP + "cellSpan").get("rowSpan"))
        signs = _cells_from(cells, r_sign, c0)
        blank_sign = next((tc for _, tc in signs if not _norm(_text(tc))), signs[-1][1] if signs else None)
        sym = _head_mark(head, anchor)
        new_heads = [_title_cell(head, title, sym if i == 0 else "") for i, title in enumerate(titles)]
        new_signs = [copy.deepcopy(blank_sign) for _ in range(n)] if blank_sign is not None else []
        for made in (new_heads, new_signs):
            for i, tc in enumerate(made):
                _set_cell_geom(tc, c0 + i, widths[i])
        _replace_cells(rows, [tc for _, tc in heads], new_heads)
        if new_signs:
            _replace_cells(rows, [tc for _, tc in signs], new_signs)
        _merge_other_rows(rows, (r0, r_sign), c0, widths[0], total, n)
        tbl.set("colCnt", str(c0 + n))


def _holds_para(el) -> bool:
    """안에 다른 문단(표의 칸 등)을 품었는가."""
    return any(c is not el and c.tag == HP + "p" for c in el.iter())


def _fill_merges(root, ops: Ops) -> None:
    """여러 문단에 나뉜 서식 문장을 한 문단으로(예: 별지 제16호의2 수령증 본문, 2026-12-04 사용자 요청).
    시작·끝 문단은 같은 부모 아래 있어야 하고, 사이 문단(번호 목록·빈 줄)은 지운다. 글자 모양은 첫 글자 묶음 하나로 통일."""
    for start, end, value in ops.merges:
        # 표를 품은 바깥 문단도 글자를 포함하므로, 안에 다른 문단이 없는 가장 안쪽 문단만 고른다.
        paras = [p for p in root.iter(HP + "p") if _norm(start) in _norm(_text(p)) and not _holds_para(p)]
        if not paras:
            raise FormMappingError(f"서식에서 '{start}' 문단을 찾지 못했습니다.")
        first = paras[0]
        parent = _parents.get(first)
        sibs = [c for c in parent if c.tag == HP + "p"]
        i = sibs.index(first)
        j = next((k for k in range(i, len(sibs)) if _norm(end) in _norm(_text(sibs[k]))), None)
        if any(_holds_para(x) for x in sibs[i:(j or i) + 1]):
            raise FormMappingError(f"'{start}'~'{end}' 사이에 표가 있어 합칠 수 없습니다.")
        if j is None:
            raise FormMappingError(f"서식에서 '{end}' 문단을 찾지 못했습니다.")
        for extra in sibs[i + 1:j + 1]:
            parent.remove(extra)
        runs = [r for r in first if r.tag == HP + "run"]
        keep = next((r for r in runs if "".join("".join(t.itertext()) for t in r.iter(HP + "t")).strip()), runs[0] if runs else None)
        for r in runs:
            if r is not keep:
                first.remove(r)
        _set_text(first, value)


def _row_height(tr) -> int:
    """한 행의 높이(그 행에만 걸친 칸 가운데 가장 높은 것)."""
    return max((int(tc.find(HP + "cellSz").get("height")) for tc in tr.findall(HP + "tc")
                if int(tc.find(HP + "cellSpan").get("rowSpan")) == 1), default=0)


def _close_rows(tbl, r0: int, gone: set[int]) -> None:
    """지운 행만큼 아래 행 번호를 당기고, 지운 행을 지나던 칸의 행 병합을 줄인다."""
    for tr in tbl.findall(HP + "tr"):
        for tc in tr.findall(HP + "tc"):
            ad, sp = tc.find(HP + "cellAddr"), tc.find(HP + "cellSpan")
            r, span = int(ad.get("rowAddr")), int(sp.get("rowSpan"))
            covered = len([g for g in gone if r <= g < r + span]) if r < r0 + 1 else 0
            if covered:
                sp.set("rowSpan", str(span - covered))
            if r > r0:
                ad.set("rowAddr", str(r - len(gone)))
    tbl.set("rowCnt", str(int(tbl.get("rowCnt")) - len(gone)))


def _fill_blocks(root, tables, ops: Ops) -> None:
    for header, nrows, value in ops.blocks:
        name, nth = _split_nth(header)
        found = [(tbl, tc) for tbl in tables for tc in _cells(tbl).values() if _norm(_text(tc)) == _norm(name)]
        if len(found) < nth:
            raise FormMappingError(f"합칠 칸의 머리 문구를 찾지 못했습니다: {header}")
        tbl, head = found[nth - 1]
        a = head.find(HP + "cellAddr")
        r0, c0 = int(a.get("rowAddr")), int(a.get("colAddr"))
        rows = [tr for tr in tbl if tr.tag == HP + "tr"]
        gone = set(range(r0 + 1, r0 + nrows))
        height = sum(_row_height(rows[r]) for r in range(r0, r0 + nrows))
        width = sum(_cell_width(tc) for tc in rows[r0].findall(HP + "tc") if int(tc.find(HP + "cellAddr").get("colAddr")) >= c0)
        cols = int(tbl.get("colCnt")) - c0
        for tc in [tc for tc in rows[r0].findall(HP + "tc") if tc is not head and int(tc.find(HP + "cellAddr").get("colAddr")) > c0]:
            rows[r0].remove(tc)
        for r in sorted(gone):
            if any(int(tc.find(HP + "cellAddr").get("colAddr")) < c0 for tc in rows[r].findall(HP + "tc")):
                raise FormMappingError(f"합칠 행에 왼쪽 칸이 따로 있어 합칠 수 없습니다: {header}")
        for r in sorted(gone, reverse=True):
            tbl.remove(rows[r])
        head.find(HP + "cellSpan").set("colSpan", str(cols))
        head.find(HP + "cellSz").set("width", str(width))
        head.find(HP + "cellSz").set("height", str(height))
        _close_rows(tbl, r0, gone)
        sub = head.find(HP + "subList")
        paras = [p for p in sub if p.tag == HP + "p"]
        for p in paras[1:]:
            sub.remove(p)
        sub.set("vertAlign", "CENTER")
        _set_text(paras[0], value)


def _rows_like(tbl, anchor: str, like: str) -> list:
    """첫 칸이 like인 줄들. 위아래로 합친 칸이 있는 표는 줄을 더할 수 없다."""
    trs = tbl.findall(HP + "tr")
    same = [tr for tr in trs if tr.find(HP + "tc") is not None and _norm(_text(tr.find(HP + "tc"))) == _norm(like)]
    if not same:
        raise FormMappingError(f"'{anchor}' 표에 첫 칸이 '{like}'인 줄이 없습니다.")
    if any(int(tc.find(HP + "cellSpan").get("rowSpan", "1")) != 1 for tr in trs for tc in tr.findall(HP + "tc")):
        raise FormMappingError(f"'{anchor}' 표에 위아래로 합친 칸이 있어 줄을 더할 수 없습니다(서식 구조 확인 필요).")
    return same


def _fill_rows(root, tables, ops: Ops) -> None:
    for anchor, like, n in ops.rows:
        tbl = next((t for t in tables if any(_norm(_text(tc)) == _norm(anchor) for tc in _cells(t).values())), None)
        if tbl is None:
            raise FormMappingError(f"서식에서 '{anchor}' 칸이 있는 표를 찾지 못했습니다.")
        same = _rows_like(tbl, anchor, like)
        if n <= 0:
            continue
        model = same[-2] if len(same) >= 2 else same[-1]
        at = list(tbl).index(same[-1])
        add_h = 0
        for i in range(n):
            tr = copy.deepcopy(model)
            for p in tr.iter(HP + "p"):
                for lsa in p.findall(HP + "linesegarray"):
                    p.remove(lsa)
            tbl.insert(at + i, tr)
            add_h += int(tr.find(HP + "tc").find(HP + "cellSz").get("height"))
        for r, tr in enumerate(tbl.findall(HP + "tr")):
            for tc in tr.findall(HP + "tc"):
                tc.find(HP + "cellAddr").set("rowAddr", str(r))
        tbl.set("rowCnt", str(int(tbl.get("rowCnt")) + n))
        sz = tbl.find(HP + "sz")
        if sz is not None and sz.get("height"):
            sz.set("height", str(int(sz.get("height")) + add_h))
