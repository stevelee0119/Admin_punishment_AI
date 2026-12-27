"""서식 XML 다루기: 채움 작업(Ops), 글자 읽고 쓰기, 칸·머리글 찾기."""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET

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


def _drop_line_breaks(p) -> None:
    """저장된 줄 나눔을 지운다(글이나 칸 너비가 바뀌면 맞지 않는다 — 한글이 열 때 다시 계산한다)."""
    for lsa in [c for c in p if c.tag == HP + "linesegarray"]:
        p.remove(lsa)


def _drop_linesegs(el) -> None:
    """값을 쓴 문단의 저장된 줄 나눔(hp:linesegarray)을 지운다. 한글은 열 때 다시 계산하고, 화면 렌더러는 칸 너비로 줄을 바꾼다."""
    paras = [el] if el.tag == HP + "p" else list(el.iter(HP + "p"))
    if not paras:
        p = _para_of(el)
        paras = [p] if p is not None else []
    for p in paras:
        _drop_line_breaks(p)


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


@dataclass(slots=True)
class _CellFill:
    """머리글 옆 칸 하나에 채울 것. 앵커가 짧게 적은 묶음을 이름으로 읽는다."""
    header: str
    where: str
    value: str | None
    guide: str | None = None            # 지우고 쓸 작성요령 글
    guide_lines: list | None = None
    same_char: bool = False             # 값 글자 크기를 머리글 칸과 같게
    align: str | None = None
    char_like: str | None = None        # 이 머리글의 값 칸과 같은 글자 모양
    sign: bool = False                  # 자필 서명 칸(예: 의결기록 표지 '징계권자' 결재란): 비워 두는 것이 정상이므로 화면의 '빈 칸' 강조에서 뺀다(2026-12-05 사용자 점검)
    para_shape: dict | None = None      # 값 칸 문단 모양(정렬·한글 줄나눔 기준·들여쓰기, 2026-12-06 사용자 요청: 별지 제1호 징계건명 칸)


def _find_header(tables, header: str) -> tuple[int, dict, tuple[int, int], object]:
    """머리글 칸: (표 번호, 그 표의 칸들, (열, 행), 칸). 'N번째'가 붙으면 그 차례의 칸."""
    name, nth = _split_nth(header)
    seen = 0
    for ti, tbl in enumerate(tables):
        cells = _cells(tbl)
        for at, tc in cells.items():
            if _norm(_text(tc)) == _norm(name):
                seen += 1
                if seen >= nth:
                    return ti, cells, at, tc
    raise FormMappingError(f"서식에서 '{header}' 칸을 찾지 못했습니다.")


def _next_cell(cells: dict, at: tuple[int, int], where: str = "right"):
    """같은 행(오른쪽)·같은 열(아래)에서 가장 가까운 칸. 없으면 None."""
    col, row = at
    if where == "below":
        cand = sorted(((r, c), t) for (c, r), t in cells.items() if c == col and r > row)
    else:
        cand = sorted(((c, r), t) for (c, r), t in cells.items() if r == row and c > col)
    return cand[0][1] if cand else None


def _beside(cells: dict, at: tuple[int, int], where: str, header: str):
    """병합 칸을 고려해 같은 행(오른쪽)·같은 열(아래)에서 가장 가까운 칸을 찾는다."""
    tc = _next_cell(cells, at, where)
    if tc is None:
        raise FormMappingError(f"'{header}' 옆 칸이 없습니다(서식 구조 확인 필요).")
    return tc


def _retag(target, ops: Ops, tag: str, shape) -> None:
    """칸 문단의 모양을 바꾸도록 표시한다(실제 모양은 _apply_realign이 만든다)."""
    for p in target.iter(HP + "p"):
        name = f"{tag}_{p.get('paraPrIDRef', '0')}"
        ops.realign[name] = shape
        p.set("paraPrIDRef", name)
