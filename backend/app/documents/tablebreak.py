"""서식 표가 1쪽을 넘으면 다음 쪽으로 이어지게 표 속성을 정리한다(2026-12-05 사용자 요청, 모든 문서 공통).

사용자가 한글에서 바꾼 설정(별지 제9호 '표설정 변경 전/후' 비교)을 HWPX 속성으로 옮긴 것:
- 표 속성 '글자처럼 취급' 해제        → <hp:pos treatAsChar="0">
- 표 탭 '쪽 경계에서 나눔'(셀 단위)   → <hp:tbl pageBreak="CELL">
- 표 탭 '제목 줄 자동 반복'           → <hp:tbl repeatHeader="1">
- '자동으로 나눈 표의 경계선 설정'     → 표 테두리(borderFill)의 breakCellSeparateLine="1"(복제본을 만들어 표에만 연결)
본문 흐름에 놓인 맨 바깥 표만 바꾼다(칸 안에 든 표는 그대로). '글자처럼 취급'을 풀면 문단 정렬을 따르지 않으므로,
가운데·오른쪽 정렬 문단에 있던 표는 같은 가로 정렬을 표 위치에 옮긴다.
한컴 한글에서 실제 쪽 나눔이 어떻게 보이는지는 Windows에서 확인해야 한다(Linux 시험으로 통과 처리하지 않음).
"""
from __future__ import annotations

import re

from . import package

_TOKEN = re.compile(r"<hp:tbl\b[^>]*>|</hp:tbl>|<hp:tc\b[^>]*>|</hp:tc>|<hp:pos\b[^>]*?/?>|<hp:p\b[^>]*>")
_SECTION = package._SECTION  # 본문 구역 파일 이름(한 곳 정의: documents/hwpx)


def _attr(tag: str, name: str) -> str | None:
    m = re.search(r'\s' + name + r'="([^"]*)"', tag)
    return m.group(1) if m else None


def _set(tag: str, name: str, value: str) -> str:
    if _attr(tag, name) is not None:
        return re.sub(r'(\s' + name + r'=")[^"]*(")', r"\g<1>" + value + r"\2", tag, count=1)
    end = -2 if tag.endswith("/>") else -1
    return tag[:end].rstrip() + f' {name}="{value}"' + tag[end:]


def _para_align(header: str) -> dict[str, str]:
    out = {}
    for m in re.finditer(r'<hh:paraPr id="(\d+)"[^>]*>(.*?)</hh:paraPr>', header, re.S):
        a = re.search(r'<hh:align horizontal="([A-Z_]+)"', m.group(2))
        out[m.group(1)] = a.group(1) if a else "JUSTIFY"
    return out


def _split_border(header: str, bid: str, cache: dict[str, str]) -> tuple[str, str]:
    """표 테두리 id의 복제본(breakCellSeparateLine="1")을 만들어 그 id를 돌려준다."""
    if bid in cache:
        return header, cache[bid]
    m = re.search(r'<hh:borderFill id="' + re.escape(bid) + r'"[^>]*>.*?</hh:borderFill>', header, re.S)
    if m is None:
        return header, bid
    if _attr(m.group(0)[: m.group(0).index(">") + 1], "breakCellSeparateLine") == "1":
        cache[bid] = bid
        return header, bid
    ids = [int(x) for x in re.findall(r'<hh:borderFill id="(\d+)"', header)]
    nid = str(max(ids) + 1)
    head_end = m.group(0).index(">") + 1
    open_tag = _set(m.group(0)[:head_end], "breakCellSeparateLine", "1")
    open_tag = re.sub(r'id="\d+"', f'id="{nid}"', open_tag, count=1)
    clone = open_tag + m.group(0)[head_end:]
    end = header.index("</hh:borderFills>")
    header = header[:end] + clone + header[end:]
    cnt = re.search(r'<hh:borderFills itemCnt="(\d+)"', header)
    if cnt:
        header = header.replace(cnt.group(0), f'<hh:borderFills itemCnt="{int(cnt.group(1)) + 1}"', 1)
    cache[bid] = nid
    return header, nid


def paginate_section(section: str, header: str) -> tuple[str, str]:
    align = _para_align(header)
    cache: dict[str, str] = {}
    out, last = [], 0
    tc_depth = 0
    para_pr = None  # 맨 바깥(칸 밖) 문단의 문단 모양
    pending_pos = False  # 바로 앞에서 맨 바깥 표를 열었고 아직 그 표의 위치(pos)를 못 만남
    pos_align = None
    for m in _TOKEN.finditer(section):
        tag = m.group(0)
        new = tag
        if tag.startswith("<hp:tbl"):
            if tc_depth == 0:
                new = _set(new, "pageBreak", "CELL")
                new = _set(new, "repeatHeader", "1")
                bid = _attr(new, "borderFillIDRef")
                if bid is not None:
                    header, nb = _split_border(header, bid, cache)
                    new = _set(new, "borderFillIDRef", nb)
                pending_pos = True
                pos_align = align.get(para_pr or "", "JUSTIFY")
        elif tag.startswith("<hp:pos"):
            if pending_pos:
                if _attr(new, "treatAsChar") == "1":
                    new = _set(new, "treatAsChar", "0")
                    if pos_align in ("CENTER", "RIGHT") and _attr(new, "horzAlign") == "LEFT" and _attr(new, "horzOffset") in (None, "0"):
                        new = _set(new, "horzAlign", pos_align)
                pending_pos = False
        elif tag.startswith("<hp:tc"):
            tc_depth += 1
            pending_pos = False
        elif tag == "</hp:tc>":
            tc_depth -= 1
        elif tag.startswith("<hp:p") and tc_depth == 0:
            para_pr = _attr(tag, "paraPrIDRef")
        if new != tag:
            out.append(section[last:m.start()])
            out.append(new)
            last = m.end()
    out.append(section[last:])
    return "".join(out), header


def paginate(data: bytes) -> bytes:
    """HWPX 묶음의 모든 본문(section) 맨 바깥 표에 쪽 나눔 설정을 적용한다."""
    entries = package.read_package(data)
    header = entries["Contents/header.xml"].decode("utf-8")
    changed = False
    for name in sorted(n for n in entries if _SECTION.match(n)):
        sec = entries[name].decode("utf-8")
        new, header = paginate_section(sec, header)
        if new != sec:
            entries[name] = new.encode("utf-8")
            changed = True
    if not changed:
        return data
    entries["Contents/header.xml"] = header.encode("utf-8")
    out = package.write_package(entries)
    package.read_package(out)
    return out
