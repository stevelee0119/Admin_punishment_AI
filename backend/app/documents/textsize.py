"""서식 표 안 글자 크기 통일(서식 묶음 선언 'text_size', 2026-12-05 사용자 요청: 별지 제16호의2 수령증 표 안 14pt, 제목 '수령증'은 16pt 유지).

선언: {"tables_pt": 14, "except": ["수령증"]}
- 표 칸 안 문단 중 글자가 있는 문단의 글자 모양을 같은 모양의 복제본(크기만 바꿈)으로 바꾼다.
- except의 글(띄어쓰기 무시)과 같은 문단은 그대로 둔다.
- 바꾼 문단의 저장된 줄 배치(linesegarray)는 지워 한글이 새 크기로 다시 배치하게 한다.
"""
from __future__ import annotations

import re

from . import package

_INNER_P = re.compile(r"<hp:p\b[^>]*>(?:(?!<hp:p\b).)*?</hp:p>", re.S)
_TC = re.compile(r"<hp:tc\b|</hp:tc>")
_SECTION = package._SECTION  # 본문 구역 파일 이름(한 곳 정의: documents/hwpx)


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
    depth = 0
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
    entries = package.read_package(data)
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
    out = package.write_package(entries)
    package.read_package(out)
    return out


# ---- 문단 굵게(서식 묶음 앵커 "bold": true, 2026-12-05 사용자 요청: 별지 제1호 맨 아래 부대명 굵게) ----
def _clone_bold(header: str, cid: str, cache: dict[str, str]) -> tuple[str, str]:
    if cid in cache:
        return header, cache[cid]
    m = re.search(r'<hh:charPr id="' + re.escape(cid) + r'"[^>]*>.*?</hh:charPr>', header, re.S)
    if m is None or "<hh:bold/>" in m.group(0):
        cache[cid] = cid
        return header, cid
    nid = str(max(int(x) for x in re.findall(r'<hh:charPr id="(\d+)"', header)) + 1)
    body = re.sub(r'id="\d+"', f'id="{nid}"', m.group(0), count=1)
    body = re.sub(r"(<hh:offset\b[^>]*/>)", r"\1<hh:bold/>", body, count=1) if "<hh:offset" in body else body.replace("</hh:charPr>", "<hh:bold/></hh:charPr>")
    end = header.index("</hh:charProperties>")
    header = header[:end] + body + header[end:]
    cnt = re.search(r'<hh:charProperties itemCnt="(\d+)"', header)
    if cnt:
        header = header.replace(cnt.group(0), f'<hh:charProperties itemCnt="{int(cnt.group(1)) + 1}"', 1)
    cache[cid] = nid
    return header, nid


def bold_paras(data: bytes, markers: list[str]) -> bytes:
    """서식 파일에서 글 전체가 표시 문구(띄어쓰기 무시)와 같은 문단의 글자를 굵게(같은 모양의 굵은 복제본) 바꾼다. 채우기 전에 적용해
    문구 자리에 들어갈 값도 굵게 나온다. 표시 문구가 없으면 그대로."""
    keys = [re.sub(r"\s+", "", x) for x in markers if x and x.strip()]
    if not keys:
        return data
    entries = package.read_package(data)
    header = entries["Contents/header.xml"].decode("utf-8")
    cache: dict[str, str] = {}
    changed = False
    for name in sorted(n for n in entries if _SECTION.match(n)):
        sec = entries[name].decode("utf-8")
        out, last = [], 0
        for m in _INNER_P.finditer(sec):
            para = m.group(0)
            text = re.sub(r"\s+", "", "".join(re.findall(r"<hp:t>([^<]*)</hp:t>", para)))
            if text not in keys:  # 문단 글 전체가 표시 문구와 같을 때만(다른 문단의 '00 000' 등과 섞이지 않게)
                continue
            new = para
            for cid in sorted(set(re.findall(r'<hp:run charPrIDRef="(\d+)"', para))):
                header, nid = _clone_bold(header, cid, cache)
                if nid != cid:
                    new = new.replace(f'<hp:run charPrIDRef="{cid}"', f'<hp:run charPrIDRef="{nid}"')
            if new != para:
                out += [sec[last:m.start()], new]
                last = m.end()
        if out:
            out.append(sec[last:])
            entries[name] = "".join(out).encode("utf-8")
            changed = True
    if not changed:
        return data
    entries["Contents/header.xml"] = header.encode("utf-8")
    res = package.write_package(entries)
    package.read_package(res)
    return res


# ---- 쪽 나누기·위원회 이름 줄(2026-12-05 사용자 점검: 별지 제9호 (이면2)는 새 쪽, '○○부대 징계위원회'는 같은 크기·굵게) ----
def page_breaks(data: bytes, markers: list[str]) -> bytes:
    """글(띄어쓰기 무시)이 표시 문구로 시작하는 문단 앞에서 쪽을 나눈다(pageBreak="1")."""
    keys = [re.sub(r"\s+", "", x) for x in markers if x and x.strip()]
    if not keys:
        return data
    entries = package.read_package(data)
    changed = False
    for name in sorted(n for n in entries if _SECTION.match(n)):
        sec = entries[name].decode("utf-8")

        def fix(m):
            para = m.group(0)
            text = re.sub(r"\s+", "", "".join(re.findall(r"<hp:t>([^<]*)</hp:t>", para)))
            if not any(text.startswith(k) for k in keys):
                return para
            return re.sub(r'pageBreak="0"', 'pageBreak="1"', para, count=1)
        new = _INNER_P.sub(fix, sec)
        new = _break_before_tables(new, keys)
        if new != sec:
            entries[name] = new.encode("utf-8")
            changed = True
    if not changed:
        return data
    out = package.write_package(entries)
    package.read_package(out)
    return out


def _break_before_tables(sec: str, keys: list[str]) -> str:
    """첫 칸 글이 표시 문구로 시작하는 표(별지 제24호 '징계(항고심)사건기록' 등)는 그 표를 담은 문단에서 쪽을 나눈다."""
    out, last = [], 0
    for m in re.finditer(r"<hp:tbl\b", sec):
        cell_end = sec.find("</hp:tc>", m.start())
        first = re.sub(r"\s+", "", "".join(re.findall(r"<hp:t>([^<]*)</hp:t>", sec[m.start():cell_end])))
        if not any(first.startswith(k) for k in keys):
            continue
        ps = sec.rfind("<hp:p ", 0, m.start())
        pe = sec.find(">", ps)
        if ps < last or ps < 0:
            continue
        head = re.sub(r'pageBreak="0"', 'pageBreak="1"', sec[ps:pe], count=1)
        out += [sec[last:ps], head]
        last = pe
    if not out:
        return sec
    out.append(sec[last:])
    return "".join(out)


_COMMITTEE = re.compile(r"징\s*계\s*위\s*원\s*회$")


def committee_lines(data: bytes) -> bytes:
    """'(부대명) 징계위원회'처럼 위원회 이름으로 끝나는 짧은 줄은 앞의 부대명도 '징계위원회' 글자와 같은 크기로, 줄 전체를 굵게."""
    entries = package.read_package(data)
    header = entries["Contents/header.xml"].decode("utf-8")
    cache: dict[str, str] = {}
    changed = False
    for name in sorted(n for n in entries if _SECTION.match(n)):
        sec = entries[name].decode("utf-8")
        out, last = [], 0
        for m in _INNER_P.finditer(sec):
            para = m.group(0)
            runs = re.findall(r'<hp:run charPrIDRef="(\d+)"[^>]*>(?:<hp:t>([^<]*)</hp:t>)?', para)
            text = "".join(t for _c, t in runs).replace("\xa0", " ").strip()
            if not _COMMITTEE.search(text) or len(text) > 40 or text.startswith("「"):
                continue
            ref = next((c for c, t in reversed(runs) if t and "회" in t), None)
            if ref is None:
                continue
            header, bold = _clone_bold(header, ref, cache)
            new = re.sub(r'<hp:run charPrIDRef="\d+"', f'<hp:run charPrIDRef="{bold}"', para)
            new = re.sub(r"<hp:linesegarray>.*?</hp:linesegarray>", "", new, flags=re.S)
            if new != para:
                out += [sec[last:m.start()], new]
                last = m.end()
        if out:
            out.append(sec[last:])
            entries[name] = "".join(out).encode("utf-8")
            changed = True
    if not changed:
        return data
    entries["Contents/header.xml"] = header.encode("utf-8")
    res = package.write_package(entries)
    package.read_package(res)
    return res
