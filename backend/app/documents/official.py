"""공식 서식 원본(HWPX)에 값을 채우는 엔진 (PRD §10.2~10.3).

- 원본 서식의 배치를 바꾸지 않는다. 서식에 있는 '머리글·표지 문구'(앵커)를 찾아 그 옆 빈칸이나 자리 표시 문구만 바꾼다.
- 앵커는 서식 묶음 선언(packages/content/form-sets/<묶음>/formset.json)에 적고, 채울 값은 역할별 채움 함수가 만든다.
- 글자 모양을 지키려고 값은 자리 표시 문구가 있던 그 글자 묶음(run)에 쓴다. 서식 문단 전체를 코드 문자열로 바꿔 쓰지 않는다.
- 빈칸 점검: 값을 쓸 칸은 비어 있거나(날짜 틀·※작성요령 포함) 선언에 적힌 원래 안내 문구와 같아야 한다. 아니면 오류(서식 개정 감지).
- 값이 없으면 칸을 비워 두거나 서식의 자리 표시 문구를 그대로 둔다. '[미입력]' 같은 표시는 서식에 넣지 않는다(화면에서만 알림).
- XML은 defusedxml로 파싱하고 텍스트 노드만 수정한다. 문자열 치환으로 XML을 고치지 않는다.
"""
from __future__ import annotations

import copy
import re
import threading
import unicodedata
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET

import defusedxml.ElementTree as DET

from . import hwpx

HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
_WS = re.compile(r"[\s\ue000-\uf8ff]+")  # 공백과 기호 글꼴 글자(사용자 정의 영역: 서식의 글머리 기호)
# 값 칸으로 써도 되는 '빈 자리' 문구(빈칸·날짜 틀·작성요령 ※). 다른 머리글 칸을 덮어쓰지 않도록 점검한다.
_PLACEHOLDER = re.compile(r"^(?:[년월일.:0-9·]*|※.*)$")
_BOX = re.compile(r"\[\s*\]")


class FormMappingError(Exception):
    pass


@dataclass
class Ops:
    # (머리글[#n], 'below'|'right', 값, 원래 안내 문구 또는 None). 값 칸이 빈칸이 아니면 안내 문구와 같아야 한다.
    cells: list[tuple] = field(default_factory=list)
    # (머리말 문구, 줄들): 머리말 바로 뒤의 빈 문단(같은 칸·같은 본문)에 줄을 쓴다.
    paras: list[tuple[str, list[str]]] = field(default_factory=list)
    # (표지 문구, 값, 뒤 간격): 표지 문구 뒤의 빈칸(공백)에 값을 쓴다. 표지와 값은 같은 글자 묶음에 있다.
    after: list[tuple[str, str, str]] = field(default_factory=list)
    # (자리 표시 문구, 값, 문단 표지 또는 ""): 한 글자 묶음 안의 자리 표시 문구를 값으로 바꾼다.
    substr: list[tuple] = field(default_factory=list)
    # (표지 문구, 고를 칸 번호 0부터): 표지 문구가 있는 칸·문단의 '[ ]' 중 하나에 √를 넣는다.
    boxes: list[tuple[str, int]] = field(default_factory=list)
    # (표지 칸 문구, 직책 목록 또는 None): 결재칸(별지 제1호 상단)을 결재자 수만큼 다시 나눈다(2026-12-03 사용자 요청).
    approvals: list[tuple[str, list[str] | None]] = field(default_factory=list)
    blank_cells: list[tuple[int, int, int]] = field(default_factory=list)  # 결과: 비워 둔 값 칸(표 순번, 열, 행) — 화면 강조용
    # 값 칸 문단 정렬 바꾸기(앵커 "align"): 문단에 임시 표지를 달고 render()가 header의 문단 모양을 복제해 정렬만 바꾼다.
    realign: dict[str, str] = field(default_factory=dict)
    # (시작 표지, 끝 표지, 값): 시작 표지 문단부터 끝 표지 문단까지를 한 문단으로 합쳐 값을 쓴다(첫 문단 모양·글자 모양 하나).
    merges: list[tuple[str, str, str]] = field(default_factory=list)
    # (머리 칸 문구, 행 수, 값): 머리 칸부터 표 오른쪽 끝까지, 아래로 행 수만큼을 한 칸으로 합쳐 값을 쓴다(2026-12-05 사용자 요청:
    # 확인서 '감경 대상 공적 유무 및 처벌전력'의 공적·징계 표를 합쳐 '붙임 「상벌발췌확인서」 참조'). 합친 행은 표에서 지운다.
    blocks: list[tuple[str, int, str]] = field(default_factory=list)
    # (머리말 문구, 빈 줄 수): 머리말 바로 앞의 빈 문단을 이 수만큼 둔다(앵커 "gap_before"; 2026-12-05 사용자 요청:
    # 의결서 '2. 징계등 혐의사실'·'3. 심사개요' 앞에 두 줄씩 띄워 항을 구분).
    gaps: list[tuple[str, int]] = field(default_factory=list)
    # (표 안 표지 칸 문구, 같은 모양 줄의 첫 칸 문구, 더할 줄 수): 표지 칸이 있는 표에서 첫 칸이 같은 줄(예: '위원')을
    # 더 만든다(앵커 "add_rows"; 2026-12-05 사용자 요청: 의결기록 위원 표를 위원 수만큼). 끝에서 두 번째 같은 줄을 복제해
    # 마지막 같은 줄 앞에 넣는다(마지막 줄의 아래 테두리 모양 유지). 표의 행 번호·행 수·높이를 다시 맞춘다.
    rows: list[tuple[str, str, int]] = field(default_factory=list)


def _norm(s: str) -> str:
    return _WS.sub("", s or "")


def _text(el) -> str:
    # hp:t 안의 고정폭 빈칸·줄바꿈 요소 뒤 글자(tail)까지 포함한다(머리글 문구 비교용).
    return "".join("".join(t.itertext()) for t in el.iter(HP + "t"))


def _plain(t) -> bool:
    """하위 요소(탭·줄바꿈 등)가 없는 글자 노드인지 — 부분 치환은 이런 노드에서만 한다."""
    return len(t) == 0


_parents: dict = {}
# 채움 단계들이 함께 쓰는 부모 표(_parents)는 모듈 하나에 있으므로 서식 채움은 한 번에 하나씩 한다.
# 작업 스레드(한글 저장 반영·문서 묶음 내려받기)와 다른 요청이 동시에 채우면 서로의 표를 지워 엉뚱한 문단에 쓸 수 있다(2026-12-15 외부 감사).
_FILL_LOCK = threading.RLock()


def _para_of(el):
    p = el if el.tag == HP + "p" else _parents.get(el)
    while p is not None and p.tag != HP + "p":
        p = _parents.get(p)
    return p


def _drop_linesegs(el) -> None:
    """값을 쓴 문단의 저장된 줄 나눔(hp:linesegarray)을 지운다. 한글은 열 때 다시 계산하고, 화면 렌더러는 칸 너비로 줄을 바꾼다."""
    paras = [el] if el.tag == HP + "p" else list(el.iter(HP + "p"))
    if not paras:
        p = _para_of(el)
        paras = [p] if p is not None else []
    for p in paras:
        for lsa in [c for c in p if c.tag == HP + "linesegarray"]:
            p.remove(lsa)


def _set_text(el, value: str) -> None:
    """빈 칸·빈 문단에 값을 쓴다. 글자가 있던(자리 표시) 노드가 있으면 그 노드의 글자 모양을 쓴다."""
    _drop_linesegs(el)
    ts = list(el.iter(HP + "t"))
    if ts:
        keep = next((t for t in ts if "".join(t.itertext()).strip()), ts[0])
        hwpx.set_t(keep, value)
        for t in ts:
            if t is keep:
                continue
            t.text = ""
            for c in list(t):
                t.remove(c)  # 탭·줄바꿈 등 하위 요소 정리
        return
    run = next(el.iter(HP + "run"), None)
    if run is None:
        p = next(el.iter(HP + "p"), None)
        if p is None:
            raise FormMappingError("값을 쓸 문단이 없습니다.")
        run = ET.SubElement(p, HP + "run", {"charPrIDRef": "0"})
    t = ET.SubElement(run, HP + "t")
    hwpx.set_t(t, value)


def _cells(tbl):
    out = {}
    for tc in tbl.iter(HP + "tc"):
        if _owner_table(tc) is not tbl:
            continue
        a = tc.find(HP + "cellAddr")
        if a is not None:
            out[(int(a.get("colAddr")), int(a.get("rowAddr")))] = tc
    return out


def _owner_table(el):
    p = _parents.get(el)
    while p is not None and p.tag != HP + "tbl":
        p = _parents.get(p)
    return p


def _split_nth(anchor: str) -> tuple[str, int]:
    """'결  과#2' → ('결  과', 2): 같은 머리글이 여러 번 나오면 문서 순서로 n번째."""
    m = re.match(r"^(.*)#(\d+)$", anchor)
    return (m.group(1), int(m.group(2))) if m else (anchor, 1)


def _fill_cells(root, tables, ops: Ops) -> None:
    for entry in ops.cells:
        header, where, value = entry[0], entry[1], entry[2]
        guide = entry[3] if len(entry) > 3 else None
        guide_lines = entry[4] if len(entry) > 4 else None
        same_char = bool(entry[5]) if len(entry) > 5 else False
        align = entry[6] if len(entry) > 6 else None
        char_like = entry[7] if len(entry) > 7 else None
        # 자필 서명 칸(예: 의결기록 표지 '징계권자' 결재란)은 비워 두는 것이 정상이므로 화면의 '빈 칸' 강조에서 뺀다(2026-12-05 사용자 점검)
        sign = bool(entry[8]) if len(entry) > 8 else False
        # 값 칸 문단 모양(정렬·한글 줄나눔 기준·들여쓰기) 바꾸기(앵커 "para_shape", 2026-12-06 사용자 요청: 별지 제1호 징계건명 칸)
        para_shape = entry[9] if len(entry) > 9 else None
        if where not in ("below", "right"):
            raise FormMappingError(f"알 수 없는 칸 위치: {where}")
        name, nth = _split_nth(header)
        seen, done = 0, False
        for ti, tbl in enumerate(tables):
            cells = _cells(tbl)
            for (col, row), tc in cells.items():
                if _norm(_text(tc)) != _norm(name):
                    continue
                seen += 1
                if seen < nth:
                    continue
                # 병합 칸을 고려해 같은 행(오른쪽)·같은 열(아래)에서 가장 가까운 칸을 찾는다.
                if where == "below":
                    cand = sorted(((r, c), t) for (c, r), t in cells.items() if c == col and r > row)
                else:
                    cand = sorted(((c, r), t) for (c, r), t in cells.items() if r == row and c > col)
                if not cand:
                    raise FormMappingError(f"'{header}' 옆 칸이 없습니다(서식 구조 확인 필요).")
                target = cand[0][1]
                a = target.find(HP + "cellAddr")
                where_blank = (ti, int(a.get("colAddr")), int(a.get("rowAddr")))
                if guide_lines:
                    _fill_cell_lines(target, header, guide_lines, value)
                    if not value:
                        ops.blank_cells.append(where_blank)
                    done = True
                    break
                orig = _norm(_text(target))
                if not _PLACEHOLDER.match(orig) and not (guide and orig == _norm(guide)):
                    raise FormMappingError(f"'{header}' 옆 칸이 비어 있지 않습니다(서식 구조 확인 필요).")
                if value in (None, ""):
                    if guide and orig == _norm(guide):
                        _set_text(target, "")  # 작성요령 문구는 지운다(빈칸으로 둠)
                    if not sign:
                        ops.blank_cells.append(where_blank)
                else:
                    guide_paras = _guide_paras(target) if guide and orig == _norm(guide) else []
                    _set_text(target, value)
                    _drop_emptied(guide_paras)
                    if align:  # 예: 별지 제6호 '징계사유'는 가운데가 아니라 왼쪽 정렬(2026-12-04 사용자 요청)
                        for p in target.iter(HP + "p"):
                            orig_id = p.get("paraPrIDRef", "0")
                            tag = f"__ALIGN_{align.upper()}_{orig_id}"
                            ops.realign[tag] = align.upper()
                            p.set("paraPrIDRef", tag)
                    if para_shape:
                        key = "_".join(f"{k}{para_shape[k]}" for k in sorted(para_shape))
                        for p in target.iter(HP + "p"):
                            orig_id = p.get("paraPrIDRef", "0")
                            tag = f"__PARA_{key}_{orig_id}"
                            ops.realign[tag] = dict(para_shape)
                            p.set("paraPrIDRef", tag)
                    if char_like:  # 다른 값 칸(예: '소 속' 옆 칸)과 같은 글자 모양(2026-12-04 사용자 요청: 고지서 징계사유)
                        ref = _value_cell_char(tables, char_like)
                        if ref is not None:
                            for run in target.iter(HP + "run"):
                                run.set("charPrIDRef", ref)
                    if same_char:  # 값 글자 크기를 머리글 칸과 같게(2026-12-03 사용자 요청, 별지 제1호 징계혐의자 표)
                        head_run = next(tc.iter(HP + "run"), None)
                        if head_run is not None:
                            for run in target.iter(HP + "run"):
                                run.set("charPrIDRef", head_run.get("charPrIDRef"))
                done = True
                break
            if done:
                break
        if not done:
            raise FormMappingError(f"서식에서 '{header}' 칸을 찾지 못했습니다.")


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


def _text_follows(t) -> bool:
    """같은 문단에서 이 글자 노드 뒤에 보이는 글자가 더 있는지."""
    p = _para_of(t)
    if p is None:
        return False
    seen = False
    for x in p.iter(HP + "t"):
        if x is t:
            seen = True
            continue
        if seen and "".join(x.itertext()).strip():
            return True
    return False


def _width(s: str) -> int:
    """서식 글꼴 기준 글자 너비(반각 빈칸 = 1, 한글·전각 = 2). 빈칸으로 맞춘 서식의 자리 계산용."""
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in s)


def _blankish(p) -> bool:
    return _PLACEHOLDER.match(_norm(_text(p))) is not None


def _fill_paras(root, ops: Ops) -> None:
    paras = [p for p in root.iter(HP + "p") if not any(True for _ in p.iter(HP + "tbl"))]
    seed = [1_900_000_000]
    for heading, lines in ops.paras:
        hits = [p for p in paras if _norm(_text(p)).startswith(_norm(heading))]
        if not hits:
            raise FormMappingError(f"서식에서 '{heading}' 머리말을 찾지 못했습니다.")
        head = hits[0]
        container = _parents[head]
        sibs = list(container)
        body = []
        for p in sibs[sibs.index(head) + 1:]:
            if p.tag != HP + "p" or not _blankish(p) or any(True for _ in p.iter(HP + "tbl")):
                break
            body.append(p)
        if not body:
            raise FormMappingError(f"'{heading}' 아래에 쓸 빈 문단이 없습니다.")
        if not lines:
            continue  # 값이 없으면 서식의 빈 문단을 그대로 둔다
        # 빈 문단이 여럿이면 마지막 하나는 다음 머리말과의 간격으로 남긴다. 줄이 더 많으면 첫 빈 문단을 복제해 잇는다.
        usable = body[:-1] if len(body) > 1 else body
        prefix = re.match(r"^([\s\ue000-\uf8ff]*)", _text(body[0])).group(1)  # 들여쓰기·글머리 기호는 그대로 둔다
        if prefix.strip() and not prefix[-1].isspace():
            prefix += " "  # 글머리 기호 바로 뒤에 값을 붙이지 않는다(서식의 다른 글머리 줄처럼 한 칸 띄움)
        last = None
        for i, line in enumerate(lines):
            if i < len(usable):
                target = usable[i]
            else:
                target = copy.deepcopy(usable[0])
                seed[0] += 1
                target.set("id", str(seed[0]))
                container.insert(list(container).index(last) + 1, target)
            _set_text(target, prefix + line)
            last = target
        # 쓰지 않고 남은 글머리 줄(기호만 있는 줄)은 지운다: 증거가 1건이면 글머리 줄도 1개(2026-12-06 사용자 점검).
        # 기호 없는 빈 줄(간격)은 그대로 둔다.
        for p in usable[len(lines):]:
            if re.search(r"[\ue000-\uf8ff]", _text(p)):
                container.remove(p)


def _t_nodes(root, para: str = "", within: str = ""):
    """글자 노드 목록. para: 그 문단 글자에 이 문구가 있는 것만, within: 그 칸(표 칸, 없으면 문단)에 이 문구가 있는 것만."""
    out = [t for t in root.iter(HP + "t")]
    if para:
        out = [t for t in out if _norm(para) in _norm(_text(_para_of(t)))]
    if within:
        def box(t):
            p = _parents.get(t)
            while p is not None and p.tag != HP + "tc":
                p = _parents.get(p)
            return p if p is not None else _para_of(t)
        out = [t for t in out if _norm(within) in _norm(_text(box(t)))]
    return out


def _fill_after(root, ops: Ops) -> None:
    for entry in ops.after:
        label, value, tail = entry[0], entry[1], entry[2]
        para, within, newline = (entry[3], entry[4], entry[5]) if len(entry) > 5 else ("", "", False)
        lead = " " * (1 + (entry[6] if len(entry) > 6 else 0))  # 머리글과 값 사이 빈칸(앵커 'lead': 더 띄울 칸 수)
        hits = [t for t in _t_nodes(root, para, within) if t.text and label in t.text]
        if len(hits) != 1:
            raise FormMappingError(f"서식에서 '{label}' 표지를 {'찾지 못했습니다' if not hits else '여러 곳에서 찾았습니다'}.")
        t = hits[0]
        if value in (None, ""):
            continue
        i = t.text.index(label) + len(label)
        rest = t.text[i:]
        gap = len(rest) - len(rest.lstrip(" "))
        after = rest[gap:]
        if newline and _plain(t) and not after:
            hwpx.set_t(t, t.text[:i] + "\n" + value)
        else:
            v = value.replace("\n", " ")
            filler = (tail if after else "") or ""
            if tail and (after or _text_follows(t)):
                # 같은 줄에 다음 머리글·글자가 이어지는 칸(예: '계급 : ____ 군번 :', 다음 글자 묶음의 '○ ○ ○'):
                # 값이 차지한 만큼만 빈칸을 줄여 뒤 글자가 원래 서식의 자리에 그대로 있게 한다. 값이 빈칸보다 길면 최소 간격(tail)만 둔다.
                room = gap - len(lead) - _width(v)
                filler = " " * room if room > len(tail) else tail
            t.text = t.text[:i] + lead + v + filler + after
        _drop_linesegs(t)


def _fill_substr(root, ops: Ops) -> None:
    for entry in ops.substr:
        needle, value = entry[0], entry[1]
        para = entry[2] if len(entry) > 2 else ""
        within = entry[3] if len(entry) > 3 else ""
        cands = [t for t in _t_nodes(root, para, within) if t.text and needle in t.text]
        if not cands:
            raise FormMappingError(f"서식에서 '{needle}' 문구를 찾지 못했습니다.")
        if value is None:
            continue  # 값이 없으면 서식의 자리 표시 문구를 그대로 둔다
        t = cands[0]
        head, _, rest = t.text.partition(needle)
        if "\n" in str(value) and _plain(t):
            hwpx.set_t(t, head + str(value) + rest)
        else:
            t.text = head + str(value) + rest
        _drop_linesegs(t)


def _slots(scope):
    """글자 칸 목록: (요소, 'text'|'tail'). 고정폭 빈칸 요소 뒤 글자(tail)도 포함한다."""
    for t in scope.iter(HP + "t"):
        yield t, t, "text"
        for c in t:
            yield t, c, "tail"


def _fill_boxes(root, tables, ops: Ops) -> None:
    for anchor, index in ops.boxes:
        scope = None
        for tbl in tables:
            for tc in _cells(tbl).values():
                if _norm(anchor) in _norm(_text(tc)) and not any(True for _ in tc.iter(HP + "tbl")):
                    scope = tc
                    break
            if scope is not None:
                break
        if scope is None:
            raise FormMappingError(f"서식에서 '{anchor}' 선택란을 찾지 못했습니다.")
        boxes = [(t, el, attr, m) for t, el, attr in _slots(scope) for m in _BOX.finditer(getattr(el, attr) or "")]
        if len(boxes) < 2:
            raise FormMappingError(f"'{anchor}' 선택란에 [ ] 칸이 없습니다.")
        if index is None:
            continue
        t, el, attr, m = boxes[index]
        txt = getattr(el, attr)
        setattr(el, attr, txt[:m.start()] + "[√]" + txt[m.end():])
        _drop_linesegs(t)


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


def _fill_approvals(root, tables, ops: Ops) -> None:
    """결재칸: 표지 칸(예: '★징계간사')부터 오른쪽 끝까지의 열을 결재자 수만큼 같은 너비로 다시 나눈다.
    머리 칸 위에는 직책, 서명 칸은 비운다. 첫 칸의 표지 기호(★)는 서식 그대로 둔다. 표 전체 너비는 바꾸지 않는다."""
    for anchor, titles in ops.approvals:
        head = None
        for tbl in tables:
            for tc in _cells(tbl).values():
                if _norm(_text(tc)) == _norm(anchor):
                    head = tc
                    break
            if head is not None:
                break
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
        heads = sorted((c, tc) for (c, r), tc in cells.items() if r == r0 and c >= c0)
        total = sum(_cell_width(tc) for _, tc in heads)
        n = len(titles)
        widths = [total // n] * n
        widths[-1] += total - sum(widths)
        r_sign = r0 + int(head.find(HP + "cellSpan").get("rowSpan"))
        signs = sorted((c, tc) for (c, r), tc in cells.items() if r == r_sign and c >= c0)
        blank_sign = next((tc for _, tc in signs if not _norm(_text(tc))), signs[-1][1] if signs else None)
        mark = next((t for t in head.iter(HP + "t") if "".join(t.itertext()).strip() and _norm("".join(t.itertext())) != _norm(anchor).lstrip("★")), None)

        def replace_row(old: list, new: list) -> None:
            tr = next(tr for tr in rows if old[0] in list(tr))
            at = list(tr).index(old[0])
            for o in old:
                tr.remove(o)
            for i, x in enumerate(new):
                tr.insert(at + i, x)

        new_heads = []
        for i, title in enumerate(titles):
            tc = copy.deepcopy(head)
            ts = [t for t in tc.iter(HP + "t") if "".join(t.itertext()).strip()]
            label = ts[-1]
            for t in ts[:-1]:
                t.text = ""
            sym = "".join(mark.itertext()).strip() if (i == 0 and mark is not None) else ""
            label.text = sym + title.lstrip("★")  # 표지(★)는 첫 칸에만, 직책과 한 줄로(2026-12-04 사용자 요청)
            _single_line(tc, label)
            _set_cell_geom(tc, c0 + i, widths[i])
            new_heads.append(tc)
        replace_row([tc for _, tc in heads], new_heads)
        if blank_sign is not None:
            new_signs = []
            for i in range(n):
                tc = copy.deepcopy(blank_sign)
                _set_cell_geom(tc, c0 + i, widths[i])
                new_signs.append(tc)
            replace_row([tc for _, tc in signs], new_signs)
        # 그 밖의 줄(예: '협 조'): 첫 칸은 첫 결재 칸 너비, 나머지는 한 칸으로 합친다.
        for tr in rows:
            mine = sorted(((int(tc.find(HP + "cellAddr").get("colAddr")), tc) for tc in tr if tc.tag == HP + "tc"
                           and int(tc.find(HP + "cellAddr").get("rowAddr")) not in (r0, r_sign)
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
            _set_cell_geom(first, c0, widths[0])
            first.find(HP + "cellSpan").set("colSpan", "1")
            _set_cell_geom(rest, c0 + 1, total - widths[0])
            rest.find(HP + "cellSpan").set("colSpan", str(n - 1))
        tbl.set("colCnt", str(c0 + n))


def _fill_merges(root, ops: Ops) -> None:
    """여러 문단에 나뉜 서식 문장을 한 문단으로(예: 별지 제16호의2 수령증 본문, 2026-12-04 사용자 요청).
    시작·끝 문단은 같은 부모 아래 있어야 하고, 사이 문단(번호 목록·빈 줄)은 지운다. 글자 모양은 첫 글자 묶음 하나로 통일."""
    for start, end, value in ops.merges:
        # 표를 품은 바깥 문단도 글자를 포함하므로, 안에 다른 문단이 없는 가장 안쪽 문단만 고른다.
        paras = [p for p in root.iter(HP + "p") if _norm(start) in _norm(_text(p))
                 and not any(c is not p and c.tag == HP + "p" for c in p.iter())]
        if not paras:
            raise FormMappingError(f"서식에서 '{start}' 문단을 찾지 못했습니다.")
        first = paras[0]
        parent = _parents.get(first)
        sibs = [c for c in parent if c.tag == HP + "p"]
        i = sibs.index(first)
        j = next((k for k in range(i, len(sibs)) if _norm(end) in _norm(_text(sibs[k]))), None)
        if any(c is not x and c.tag == HP + "p" for x in sibs[i:(j or i) + 1] for c in x.iter()):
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
        height = 0
        for r in range(r0, r0 + nrows):
            hs = [int(tc.find(HP + "cellSz").get("height")) for tc in rows[r].findall(HP + "tc")
                  if int(tc.find(HP + "cellSpan").get("rowSpan")) == 1]
            height += max(hs) if hs else 0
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
        for tr in tbl.findall(HP + "tr"):  # 지운 행만큼 아래 행 번호를 당기고, 지운 행을 지나던 칸의 행 병합을 줄인다
            for tc in tr.findall(HP + "tc"):
                ad, sp = tc.find(HP + "cellAddr"), tc.find(HP + "cellSpan")
                r, span = int(ad.get("rowAddr")), int(sp.get("rowSpan"))
                covered = len([g for g in gone if r <= g < r + span]) if r < r0 + 1 else 0
                if covered:
                    sp.set("rowSpan", str(span - covered))
                if r > r0:
                    ad.set("rowAddr", str(r - len(gone)))
        tbl.set("rowCnt", str(int(tbl.get("rowCnt")) - len(gone)))
        sub = head.find(HP + "subList")
        paras = [p for p in sub if p.tag == HP + "p"]
        for p in paras[1:]:
            sub.remove(p)
        sub.set("vertAlign", "CENTER")
        _set_text(paras[0], value)


def _fill_gaps(root, ops: Ops) -> None:
    paras = [p for p in root.iter(HP + "p") if not any(True for _ in p.iter(HP + "tbl"))]
    seed = [1_950_000_000]
    for heading, n in ops.gaps:
        hits = [p for p in paras if _norm(_text(p)).startswith(_norm(heading))]
        if not hits:
            raise FormMappingError(f"서식에서 '{heading}' 머리말을 찾지 못했습니다.")
        head = hits[0]
        container = _parents[head]
        sibs = list(container)
        i = sibs.index(head)
        blanks = []
        for p in reversed(sibs[:i]):
            if p.tag != HP + "p" or _norm(_text(p)) or any(True for _ in p.iter(HP + "tbl")):
                break
            blanks.append(p)
        for _ in range(n - len(blanks)):  # 모자라면 머리말 문단을 복제해 글자를 지운 빈 문단을 넣는다(같은 문단·글자 모양)
            blank = copy.deepcopy(head)
            seed[0] += 1
            blank.set("id", str(seed[0]))
            _set_text(blank, "")
            container.insert(list(container).index(head), blank)
        for p in blanks[n:]:  # 많으면 줄인다
            container.remove(p)


def _fill_rows(root, tables, ops: Ops) -> None:
    for anchor, like, n in ops.rows:
        tbl = next((t for t in tables if any(_norm(_text(tc)) == _norm(anchor) for tc in _cells(t).values())), None)
        if tbl is None:
            raise FormMappingError(f"서식에서 '{anchor}' 칸이 있는 표를 찾지 못했습니다.")
        trs = [tr for tr in tbl if tr.tag == HP + "tr"]

        def first(tr):
            return next((tc for tc in tr if tc.tag == HP + "tc"), None)
        same = [tr for tr in trs if first(tr) is not None and _norm(_text(first(tr))) == _norm(like)]
        if not same:
            raise FormMappingError(f"'{anchor}' 표에 첫 칸이 '{like}'인 줄이 없습니다.")
        if any(int(tc.find(HP + "cellSpan").get("rowSpan", "1")) != 1 for tr in trs for tc in tr if tc.tag == HP + "tc"):
            raise FormMappingError(f"'{anchor}' 표에 위아래로 합친 칸이 있어 줄을 더할 수 없습니다(서식 구조 확인 필요).")
        if n <= 0:
            continue
        model = same[-2] if len(same) >= 2 else same[-1]
        at = list(tbl).index(same[-1])
        add_h = 0
        for i in range(n):
            tr = copy.deepcopy(model)
            for p in tr.iter(HP + "p"):
                for lsa in [c for c in p if c.tag == HP + "linesegarray"]:
                    p.remove(lsa)
            tbl.insert(at + i, tr)
            add_h += int(first(tr).find(HP + "cellSz").get("height"))
        for r, tr in enumerate(tr for tr in tbl if tr.tag == HP + "tr"):
            for tc in tr:
                if tc.tag == HP + "tc":
                    tc.find(HP + "cellAddr").set("rowAddr", str(r))
        tbl.set("rowCnt", str(int(tbl.get("rowCnt")) + n))
        sz = tbl.find(HP + "sz")
        if sz is not None and sz.get("height"):
            sz.set("height", str(int(sz.get("height")) + add_h))


def fill_section(xml: bytes, ops: Ops) -> bytes:
    with _FILL_LOCK:
        return _fill_section(xml, ops)


def _fill_section(xml: bytes, ops: Ops) -> bytes:
    hwpx._register_namespaces(xml)  # noqa: SLF001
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
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


_BREAK = {"글자": "BREAK_WORD", "어절": "KEEP_WORD"}


def _apply_realign(header: bytes, section: bytes, realign: dict) -> tuple[bytes, bytes]:
    """임시 표지 문단 모양(__ALIGN_LEFT_<원래 id>, __PARA_…_<원래 id>)을 원래 문단 모양 복제본으로 바꾼다.

    값이 문자열이면 정렬만, 사전이면 align(정렬)·break_non_latin(한글 줄나눔 기준 '글자'/'어절')·indent(들여쓰기, HWPUNIT)·
    left(왼쪽 여백)만 바꾼다. 다른 속성은 그대로.
    """
    h, sec = header.decode("utf-8"), section.decode("utf-8")
    m = re.search(r'<hh:paraProperties itemCnt="(\d+)">', h)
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
    entries = hwpx.read_package(template)
    entries["Contents/section0.xml"] = fill_section(entries["Contents/section0.xml"], ops)
    if ops.realign:
        entries["Contents/header.xml"], entries["Contents/section0.xml"] = _apply_realign(
            entries["Contents/header.xml"], entries["Contents/section0.xml"], ops.realign)
    out = hwpx.write_package(entries)
    hwpx.read_package(out)
    return out


# ---- 서식 묶음 선언의 앵커 → 채움 작업 ----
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
        elif "after" in a:
            ops.after.append((a["after"], _str(val), a.get("tail", "  "), a.get("para", ""), a.get("within", ""), bool(a.get("newline")), int(a.get("lead", 0))))
        elif "token" in a:
            empty = val in (None, "")
            ops.substr.append((a["token"], ("" if a.get("blank_if_empty") else None) if empty else _str(val) + a.get("suffix", ""),
                               a.get("para", ""), a.get("within", "")))
        elif "merge" in a:
            ops.merges.append((a["merge"], a["until"], _str(val) or ""))
        elif "cell_block" in a:
            ops.blocks.append((a["cell_block"], int(a.get("rows", 1)), _str(val) or a.get("text", "")))
        elif "add_rows" in a:
            ops.rows.append((a["add_rows"], a["like"], int(val) if isinstance(val, int) else 0))
        elif "gap_before" in a:
            ops.gaps.append((a["gap_before"], int(a.get("lines", 2))))
        elif "lines_after" in a:
            ops.paras.append((a["lines_after"], [str(x) for x in (val or []) if x not in (None, "")]))
        elif "box" in a:
            ops.boxes.append((a["box"], val if isinstance(val, int) else None))
        elif "approval" in a:
            ops.approvals.append((a["approval"], [str(x) for x in val] if isinstance(val, list) else ([val] if val else None)))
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
        except (FormMappingError, hwpx.HwpxError) as e:
            problems.append(str(e))
    return sorted(set(problems))
