"""공식 서식 원본(HWPX)에 값을 채우는 엔진 (PRD §10.2~10.3).

- 원본 서식의 배치를 바꾸지 않고, 표의 '머리글 칸'을 기준으로 옆·아래 칸의 텍스트만 바꾼다.
- 본문 문단은 '머리말 문단'(예: ' 증거요지')을 기준으로 바로 다음 문단(들)의 텍스트를 바꾼다.
- XML은 defusedxml로 파싱하고 텍스트 노드만 수정한다. 문자열 치환으로 XML을 고치지 않는다.
- 머리글을 찾지 못하면 조용히 넘어가지 않고 오류로 알린다(서식 개정 감지).
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET

import defusedxml.ElementTree as DET

from . import hwpx

HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
_WS = re.compile(r"\s+")
# 값 칸으로 써도 되는 '빈 자리' 문구(날짜 틀 등). 다른 머리글 칸을 덮어쓰지 않도록 점검한다.
_PLACEHOLDER = re.compile(r"^(?:[년월일.:0-9]*|※.*)$")  # 빈칸·날짜 틀·작성 요령(※) 문구


class FormMappingError(Exception):
    pass


@dataclass
class Ops:
    cells: list[tuple[str, str, str]] = field(default_factory=list)  # (머리글, 'below'|'right'|'right!'|'inline', 값)
    paras: list[tuple[str, list[str]]] = field(default_factory=list)  # (머리말 시작 문자열, 다음 문단에 쓸 줄들)
    replace_para: list[tuple[str, str]] = field(default_factory=list)  # (문단 시작 문자열, 새 문단 텍스트)
    substr: list[tuple[str, str]] = field(default_factory=list)  # (텍스트 노드 안 부분 문자열, 바꿀 값)


def _norm(s: str) -> str:
    return _WS.sub("", s or "")


def _text(el) -> str:
    # hp:t 안의 고정폭 빈칸·줄바꿈 요소 뒤 글자(tail)까지 포함한다(머리글 문구 비교용).
    return "".join("".join(t.itertext()) for t in el.iter(HP + "t"))


def _drop_linesegs(el) -> None:
    """값을 쓴 문단의 저장된 줄 나눔(hp:linesegarray)을 지운다. 한글은 열 때 다시 계산하고, 화면 렌더러는 칸 너비로 줄을 바꾼다."""
    paras = [el] if el.tag == HP + "p" else list(el.iter(HP + "p"))
    if not paras:
        p = _parents.get(el)
        while p is not None and p.tag != HP + "p":
            p = _parents.get(p)
        paras = [p] if p is not None else []
    for p in paras:
        for lsa in [c for c in p if c.tag == HP + "linesegarray"]:
            p.remove(lsa)


def _set_text(el, value: str) -> None:
    _drop_linesegs(el)
    ts = list(el.iter(HP + "t"))
    if ts:
        hwpx.set_t(ts[0], value)
        for t in ts[1:]:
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


_parents: dict = {}


def _owner_table(el):
    p = _parents.get(el)
    while p is not None and p.tag != HP + "tbl":
        p = _parents.get(p)
    return p


def fill_section(xml: bytes, ops: Ops) -> bytes:
    hwpx._register_namespaces(xml)  # noqa: SLF001
    root = DET.fromstring(xml)
    _parents.clear()
    _parents.update({c: p for p in root.iter() for c in p})
    tables = list(root.iter(HP + "tbl"))

    for header, where, value in ops.cells:
        done = False
        for tbl in tables:
            cells = _cells(tbl)
            for (col, row), tc in cells.items():
                if _norm(_text(tc)) == _norm(header):
                    if where == "inline":  # 머리글과 값이 한 칸에 있는 서식: 칸 전체를 '머리글 값'으로 쓴다.
                        _set_text(tc, value)
                        done = True
                        break
                    force = where.endswith("!")
                    where = where.rstrip("!")
                    # 병합 칸을 고려해 같은 행(오른쪽)·같은 열(아래)에서 가장 가까운 칸을 찾는다.
                    if where == "below":
                        cand = sorted((r, t) for (c, r), t in cells.items() if c == col and r > row)
                    else:
                        cand = sorted((c, t) for (c, r), t in cells.items() if r == row and c > col)
                    target = cand[0][1] if cand else None
                    if target is not None and not force and not _PLACEHOLDER.match(_norm(_text(target))):
                        raise FormMappingError(f"'{header}' 옆 칸이 비어 있지 않습니다(서식 구조 확인 필요).")
                    if target is not None:
                        _set_text(target, value)
                        done = True
                        break
            if done:
                break
        if not done:
            raise FormMappingError(f"서식에서 '{header}' 칸을 찾지 못했습니다.")

    paras = [p for p in root.iter(HP + "p") if not any(True for _ in p.iter(HP + "tbl"))]
    for start, new in ops.replace_para:
        hit = next((p for p in paras if _text(p).strip().startswith(start)), None)
        if hit is None:
            raise FormMappingError(f"서식에서 '{start}' 문단을 찾지 못했습니다.")
        _set_text(hit, new)

    seed = [1_900_000_000]
    for heading, lines in ops.paras:
        idx = next((i for i, p in enumerate(paras) if _norm(_text(p)).startswith(_norm(heading))), None)
        if idx is None:
            raise FormMappingError(f"서식에서 '{heading}' 머리말을 찾지 못했습니다.")
        body = []
        for p in paras[idx + 1:]:
            if not _text(p).strip() and body:
                break
            if _text(p).strip().startswith(""):
                break
            if _text(p).strip() or not body:
                body.append(p)
        body = [p for p in body if _text(p) or list(p.iter(HP + "t"))] or body
        if not body:
            raise FormMappingError(f"'{heading}' 아래에 쓸 문단이 없습니다.")
        prefix = re.match(r"^(\s*?\s*)", _text(body[0])).group(1) if body else ""
        container = _parents[body[0]]
        for i, line in enumerate(lines or [""]):
            if i < len(body):
                _set_text(body[i], prefix + line)
            else:
                clone = copy.deepcopy(body[-1])
                seed[0] += 1
                clone.set("id", str(seed[0]))
                _set_text(clone, prefix + line)
                container.insert(list(container).index(body[-1]) + (i - len(body) + 1), clone)
        for extra in body[len(lines or [""]):]:
            _set_text(extra, "")

    for needle, value in ops.substr:
        hit = False
        for t in root.iter(HP + "t"):
            if t.text and needle in t.text:
                t.text = t.text.replace(needle, value)
                _drop_linesegs(t)
                hit = True
        if not hit:
            raise FormMappingError(f"서식에서 '{needle}' 문구를 찾지 못했습니다.")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def render(template: bytes, ops: Ops) -> bytes:
    entries = hwpx.read_package(template)
    entries["Contents/section0.xml"] = fill_section(entries["Contents/section0.xml"], ops)
    out = hwpx.write_package(entries)
    hwpx.read_package(out)
    return out
