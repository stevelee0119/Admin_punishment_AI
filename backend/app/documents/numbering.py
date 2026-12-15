"""항 번호 간격·문단 들여쓰기 통일(2026-12-05 사용자 요청, 이 프로그램이 만드는 모든 문서 공통).

- '1.'·'2.'처럼 숫자 항이 바뀔 때는 앞에 빈 줄 2개, '가.'·'나.'처럼 한글 항이 바뀔 때는 빈 줄 1개.
  앞 항에 내용이 있을 때만 띄운다(항 제목만 이어지는 서식 칸·선택지 목록은 그대로). 이미 있는 빈 줄은 센다(더 넣지 않음).
  상위 항('3. 심사개요') 바로 뒤의 첫 하위 항('가.')은 띄우지 않는다.
- 항 제목(1. 가. (1) ① ※ 등)이 아닌 문단은 첫머리에 2칸 들여쓰기. 서식 원본에 있던 글(바뀌지 않은 문단)은 건드리지 않고
  앱이 채운 문단에만 넣는다. 이미 빈칸으로 시작하면 그대로.
같은 상자(본문 또는 표 칸 하나) 안의 문단끼리만 본다. 한컴 한글 화면은 Windows에서 확인해야 한다(Linux 시험으로 통과 처리하지 않음).
"""
from __future__ import annotations

import copy
import io
import re
import xml.etree.ElementTree as ET

from defusedxml import ElementTree as DET

from . import hwpx

HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
_SECTION = hwpx._SECTION  # 본문 구역 파일 이름(한 곳 정의: documents/hwpx)
H1 = re.compile(r"^\s*\d{1,2}\.\s*\S")
H2 = re.compile(r"^\s*[가-하]\.\s*\S")
_MARKER = re.compile(r"^(?:\d{1,2}\.|[가-하]\.|\(\d{1,2}\)|\([가-하]\)|[①-⑳]|[㉠-㉭]|※|■|□|▣|◆|◇|○|●|◦|▶|►|-|·|•|\*|「|붙임|\d{4}\.\s*\d)")
_OBJ = ("tbl", "pic", "container", "ole", "equation", "rect", "line", "ellipse", "polygon", "curve", "textart")
INDENT = "  "


def _runs(p):
    return p.findall(HP + "run")


def _text(p) -> str:
    return "".join("".join(t.itertext()) for r in _runs(p) for t in r.findall(HP + "t"))


def _after_break(p) -> str:
    """제목 문단 안 줄바꿈(<hp:lineBreak/>) 뒤의 글(제목과 내용이 한 문단인 항)."""
    out, seen = [], False
    for r in _runs(p):
        for t in r.findall(HP + "t"):
            if seen and t.text:
                out.append(t.text)
            for ch in t:
                if ch.tag == HP + "lineBreak":
                    seen = True
                elif seen:
                    out.append(ch.tail or "")
                if ch.tail and seen and ch.tag == HP + "lineBreak":
                    out.append(ch.tail)
    return "".join(out)


def _has_obj(p) -> bool:
    return any(r.find(HP + o) is not None for r in _runs(p) for o in _OBJ)


def _blank(p) -> bool:
    return not _has_obj(p) and not _text(p).strip()


def _all_bold(p) -> bool:
    from .devtemplate import bold_char_id  # noqa: PLC0415
    rs = [r for r in _runs(p) if r.find(HP + "t") is not None]
    return bool(rs) and all(r.get("charPrIDRef") == str(bold_char_id()) for r in rs)


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s)


def _blank_clone(p):
    c = copy.deepcopy(p)
    for r in _runs(c):
        for ch in list(r):
            r.remove(ch)
    rs = _runs(c)
    for r in rs[1:]:
        c.remove(r)
    for la in c.findall(HP + "linesegarray"):
        c.remove(la)
    return c


def _drop_lineseg(p) -> None:
    for la in p.findall(HP + "linesegarray"):
        p.remove(la)


def _indent(p) -> bool:
    for r in _runs(p):
        for t in r.findall(HP + "t"):
            if t.text is not None or len(t):
                t.text = INDENT + (t.text or "")
                _drop_lineseg(p)
                return True
    return False


def _container(parent, keep: set[str], seed: list[int], body_all: bool = False) -> bool:
    changed = False
    last = None  # 마지막 항 수준(1|2)
    content = False
    for p in list(parent.findall(HP + "p")):
        if _has_obj(p):
            content = True
            continue
        txt = _text(p)
        lv = 1 if H1.match(txt) else 2 if H2.match(txt) else 0
        if lv:
            need = 0
            if last is not None and content:
                need = 2 if lv == 1 else (1 if last == 2 else 0)
            if need:
                kids = list(parent)
                i = kids.index(p)
                have, j = 0, i - 1
                while j >= 0 and kids[j].tag == HP + "p" and _blank(kids[j]):
                    have, j = have + 1, j - 1
                for _ in range(need - have):
                    b = _blank_clone(p)
                    seed[0] += 1
                    b.set("id", str(seed[0]))
                    parent.insert(i, b)
                    changed = True
            last = lv
            body = _after_break(p)
            content = bool(body.strip())  # 제목과 내용이 한 문단(줄바꿈)이면 그 내용도 앞 항의 내용으로 센다
        elif txt.strip():
            content = True
            s = txt.lstrip("\u0001")
            if body_all and _all_bold(p):  # 앱 붙임 문서의 굵은 소제목 줄은 제목처럼 둔다
                continue
            if (last is None and not body_all) or s[:1].isspace() or _MARKER.match(s) or _norm(txt) in keep:  # 항 안의 문단만
                continue
            changed |= _indent(p)
    return changed


def _template_texts(template: bytes | None) -> set[str]:
    if not template:
        return set()
    out = set()
    for name, data in hwpx.read_package(template).items():
        if _SECTION.match(name):
            root = DET.fromstring(data)
            for p in root.iter(HP + "p"):
                t = _norm(_text(p))
                if t:
                    out.add(t)
    return out


def apply(data: bytes, template: bytes | None = None, body_all: bool = False) -> bytes:
    """body_all: 앱이 만든 붙임 문서처럼 본문 전체가 앱의 글이면 항 밖 문단도 들여쓴다(공식 서식은 항 안만, 표 칸 값은 건드리지 않음)."""
    keep = _template_texts(template)
    entries = hwpx.read_package(data)
    seed = [2_100_000_000]
    changed = False
    for name in sorted(n for n in entries if _SECTION.match(n)):
        xml = entries[name]
        for _e, (prefix, uri) in DET.iterparse(io.BytesIO(xml), events=("start-ns",)):
            ET.register_namespace(prefix, uri)
        root = DET.fromstring(xml)
        hit = False
        for parent in [root, *root.iter(HP + "subList")]:
            hit |= _container(parent, keep, seed, body_all and parent is root)
        if hit:
            entries[name] = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            changed = True
    if not changed:
        return data
    out = hwpx.write_package(entries)
    hwpx.read_package(out)
    return out
