"""서식 표 안 글자 크기 통일(서식 묶음 선언 'text_size', 2026-12-05 사용자 요청: 별지 제16호의2 수령증 표 안 14pt, 제목 '수령증'은 16pt 유지).

선언: {"tables_pt": 14, "except": ["수령증"]}
- 표 칸 안 문단 중 글자가 있는 문단의 글자 모양을 같은 모양의 복제본(크기만 바꿈)으로 바꾼다.
- except의 글(띄어쓰기 무시)과 같은 문단은 그대로 둔다.
- 바꾼 문단의 저장된 줄 배치(linesegarray)는 지워 한글이 새 크기로 다시 배치하게 한다.
"""
from __future__ import annotations

import re

from . import hwpx

_INNER_P = re.compile(r"<hp:p\b[^>]*>(?:(?!<hp:p\b).)*?</hp:p>", re.S)
_TC = re.compile(r"<hp:tc\b|</hp:tc>")
_SECTION = re.compile(r"^Contents/section\d+\.xml$")


def _clone_char(header: str, cid: str, height: int, cache: dict[str, str]) -> tuple[str, str]:
    if cid in cache:
        return header, cache[cid]
    m = re.search(r'<hh:charPr id="' + re.escape(cid) + r'"[^>]*>.*?</hh:charPr>', header, re.S)
    if m is None:
        return header, cid
    if re.search(r'\sheight="' + str(height) + r'"', m.group(0)[: m.group(0).index(">")]):
        cache[cid] = cid
        return header, cid
    nid = str(max(int(x) for x in re.findall(r'<hh:charPr id="(\d+)"', header)) + 1)
    head_end = m.group(0).index(">") + 1
    tag = re.sub(r'id="\d+"', f'id="{nid}"', m.group(0)[:head_end], count=1)
    tag = re.sub(r'(\sheight=")\d+(")', r"\g<1>" + str(height) + r"\2", tag, count=1)
    end = header.index("</hh:charProperties>")
    header = header[:end] + tag + m.group(0)[head_end:] + header[end:]
    cnt = re.search(r'<hh:charProperties itemCnt="(\d+)"', header)
    if cnt:
        header = header.replace(cnt.group(0), f'<hh:charProperties itemCnt="{int(cnt.group(1)) + 1}"', 1)
    cache[cid] = nid
    return header, nid


def apply_section(section: str, header: str, spec: dict) -> tuple[str, str]:
    pt = spec.get("tables_pt")
    if not pt:
        return section, header
    height = int(round(float(pt) * 100))
    keep = {re.sub(r"\s+", "", x) for x in spec.get("except", [])}
    cache: dict[str, str] = {}
    out, last = [], 0
    depth, dpos = 0, 0
    tcs = [(m.start(), m.group(0)) for m in _TC.finditer(section)]
    ti = 0
    for m in _INNER_P.finditer(section):
        while ti < len(tcs) and tcs[ti][0] < m.start():
            depth += 1 if tcs[ti][1].startswith("<hp:tc") else -1
            ti += 1
        if depth <= 0:
            continue
        para = m.group(0)
        text = re.sub(r"\s+", "", "".join(re.findall(r"<hp:t>([^<]*)</hp:t>", para)))
        if not text or text in keep:
            continue
        new = para
        for cid in sorted(set(re.findall(r'<hp:run charPrIDRef="(\d+)"', para))):
            header, nid = _clone_char(header, cid, height, cache)
            if nid != cid:
                new = new.replace(f'<hp:run charPrIDRef="{cid}"', f'<hp:run charPrIDRef="{nid}"')
        new = re.sub(r"<hp:linesegarray>.*?</hp:linesegarray>", "", new, flags=re.S)
        if new != para:
            out.append(section[last:m.start()])
            out.append(new)
            last = m.end()
    out.append(section[last:])
    return "".join(out), header


def apply(data: bytes, spec: dict | None) -> bytes:
    if not spec:
        return data
    entries = hwpx.read_package(data)
    header = entries["Contents/header.xml"].decode("utf-8")
    changed = False
    for name in sorted(n for n in entries if _SECTION.match(n)):
        sec = entries[name].decode("utf-8")
        new, header = apply_section(sec, header, spec)
        if new != sec:
            entries[name] = new.encode("utf-8")
            changed = True
    if not changed:
        return data
    entries["Contents/header.xml"] = header.encode("utf-8")
    out = hwpx.write_package(entries)
    hwpx.read_package(out)
    return out
