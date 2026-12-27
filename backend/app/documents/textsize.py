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
_SECTION = package._SECTION  # 본문 구역 파일 이름
_LINES = re.compile(r"<hp:linesegarray>.*?</hp:linesegarray>", re.S)
_TEXT = re.compile(r"<hp:t>([^<]*)</hp:t>")
_RUN_CHAR = re.compile(r'<hp:run charPrIDRef="(\d+)"')
_CHAR_COUNT = re.compile(r'<hh:charProperties itemCnt="(\d+)"')


def _bare(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _plain(xml: str) -> str:
    """문단·칸의 글(띄어쓰기 무시)."""
    return _bare("".join(_TEXT.findall(xml)))


# ---- 서식 파일 한 벌 고치기: 구역마다 고치고, 바뀐 것이 있을 때만 다시 쓴다
def _rewrite(data: bytes, fix) -> bytes:
    """fix(구역 글, 머리 정보 글) → (새 구역 글, 새 머리 정보 글)을 본문 구역마다 적용한다."""
    entries = package.read_package(data)
    header = first = entries["Contents/header.xml"].decode("utf-8")
    changed = False
    for name in sorted(n for n in entries if _SECTION.match(n)):
        sec = entries[name].decode("utf-8")
        new, header = fix(sec, header)
        if new != sec:
            entries[name] = new.encode("utf-8")
            changed = True
    if not changed:
        return data
    if header != first:
        entries["Contents/header.xml"] = header.encode("utf-8")
    out = package.write_package(entries)
    package.read_package(out)
    return out


def _replace_spans(text: str, spans: list[tuple[int, int, str]]) -> str:
    """[(시작, 끝, 새 글)](앞에서부터)로 바꾼 글."""
    out, last = [], 0
    for a, b, new in spans:
        out += [text[last:a], new]
        last = b
    return "".join(out) + text[last:]


# ---- 글자 모양 복제
def _char_pr(header: str, cid: str) -> str | None:
    m = re.search(r'<hh:charPr id="' + re.escape(cid) + r'"[^>]*>.*?</hh:charPr>', header, re.S)
    return m.group(0) if m else None


def _add_char(header: str, body: str) -> tuple[str, str]:
    """글자 모양 하나를 새 번호로 더한다. 반환: (머리 정보, 새 번호)."""
    nid = str(max(int(x) for x in re.findall(r'<hh:charPr id="(\d+)"', header)) + 1)
    end = header.index("</hh:charProperties>")
    header = header[:end] + re.sub(r'id="\d+"', f'id="{nid}"', body, count=1) + header[end:]
    cnt = _CHAR_COUNT.search(header)
    if cnt:
        header = header.replace(cnt.group(0), f'<hh:charProperties itemCnt="{int(cnt.group(1)) + 1}"', 1)
    return header, nid


def _sized(body: str, height: int) -> str | None:
    """크기만 바꾼 글자 모양. 이미 그 크기면 None."""
    head_end = body.index(">")
    if re.search(r'\sheight="' + str(height) + r'"', body[:head_end]):
        return None
    return re.sub(r'(\sheight=")\d+(")', r"\g<1>" + str(height) + r"\2", body[:head_end], count=1) + body[head_end:]


def _bolded(body: str) -> str | None:
    """굵게 바꾼 글자 모양. 이미 굵으면 None."""
    if "<hh:bold/>" in body:
        return None
    if "<hh:offset" in body:
        return re.sub(r"(<hh:offset\b[^>]*/>)", r"\1<hh:bold/>", body, count=1)
    return body.replace("</hh:charPr>", "<hh:bold/></hh:charPr>")


def _clone(header: str, cid: str, change, cache: dict[str, str]) -> tuple[str, str]:
    """글자 모양 cid를 change로 바꾼 복제본의 번호(바꿀 것이 없으면 cid). 같은 모양은 한 번만 만든다."""
    if cid not in cache:
        body = _char_pr(header, cid)
        new = change(body) if body is not None else None
        if new is None:
            cache[cid] = cid
        else:
            header, cache[cid] = _add_char(header, new)
    return header, cache[cid]


def _restyle(para: str, header: str, change, cache: dict[str, str]) -> tuple[str, str]:
    """문단의 글자 모양을 모두 change로 바꾼 것으로."""
    new = para
    for cid in sorted(set(_RUN_CHAR.findall(para))):
        header, nid = _clone(header, cid, change, cache)
        if nid != cid:
            new = new.replace(f'<hp:run charPrIDRef="{cid}"', f'<hp:run charPrIDRef="{nid}"')
    return new, header


# ---- 표 안 글자 크기
def _cell_paras(section: str):
    """표 칸 안의 문단만."""
    tcs = [(m.start(), m.group(0)) for m in _TC.finditer(section)]
    depth = ti = 0
    for m in _INNER_P.finditer(section):
        while ti < len(tcs) and tcs[ti][0] < m.start():
            depth += 1 if tcs[ti][1].startswith("<hp:tc") else -1
            ti += 1
        if depth > 0:
            yield m


def apply_section(section: str, header: str, spec: dict) -> tuple[str, str]:
    pt = spec.get("tables_pt")
    if not pt:
        return section, header
    height = int(round(float(pt) * 100))
    keep = {_bare(x) for x in spec.get("except", [])}
    cache: dict[str, str] = {}
    spans = []
    for m in _cell_paras(section):
        text = _plain(m.group(0))
        if text and text not in keep:
            new, header = _restyle(m.group(0), header, lambda b: _sized(b, height), cache)
            spans.append((m.start(), m.end(), _LINES.sub("", new)))
    return _replace_spans(section, spans), header


def apply(data: bytes, spec: dict | None) -> bytes:
    return _rewrite(data, lambda sec, header: apply_section(sec, header, spec)) if spec else data


# ---- 문단 굵게(서식 묶음 앵커 "bold": true, 2026-12-05 사용자 요청: 별지 제1호 맨 아래 부대명 굵게) ----
def bold_paras(data: bytes, markers: list[str]) -> bytes:
    """서식 파일에서 글 전체가 표시 문구(띄어쓰기 무시)와 같은 문단의 글자를 굵게(같은 모양의 굵은 복제본) 바꾼다. 채우기 전에 적용해
    문구 자리에 들어갈 값도 굵게 나온다. 표시 문구가 없으면 그대로."""
    keys = [_bare(x) for x in markers if x and x.strip()]
    if not keys:
        return data
    cache: dict[str, str] = {}

    def fix(sec: str, header: str) -> tuple[str, str]:
        spans = []
        for m in _INNER_P.finditer(sec):
            if _plain(m.group(0)) in keys:  # 문단 글 전체가 표시 문구와 같을 때만(다른 문단의 '00 000' 등과 섞이지 않게)
                new, header = _restyle(m.group(0), header, _bolded, cache)
                spans.append((m.start(), m.end(), new))
        return _replace_spans(sec, spans), header
    return _rewrite(data, fix)


# ---- 쪽 나누기·위원회 이름 줄(2026-12-05 사용자 점검: 별지 제9호 (이면2)는 새 쪽, '○○부대 징계위원회'는 같은 크기·굵게) ----
def _new_page(head: str) -> str:
    return head.replace('pageBreak="0"', 'pageBreak="1"', 1)


def page_breaks(data: bytes, markers: list[str]) -> bytes:
    """글(띄어쓰기 무시)이 표시 문구로 시작하는 문단 앞에서 쪽을 나눈다(pageBreak="1")."""
    keys = tuple(_bare(x) for x in markers if x and x.strip())
    if not keys:
        return data

    def fix(sec: str, header: str) -> tuple[str, str]:
        new = _INNER_P.sub(lambda m: _new_page(m.group(0)) if _plain(m.group(0)).startswith(keys) else m.group(0), sec)
        return _break_before_tables(new, keys), header
    return _rewrite(data, fix)


def _break_before_tables(sec: str, keys: tuple[str, ...]) -> str:
    """첫 칸 글이 표시 문구로 시작하는 표(별지 제24호 '징계(항고심)사건기록' 등)는 그 표를 담은 문단에서 쪽을 나눈다."""
    spans: list[tuple[int, int, str]] = []
    for m in re.finditer(r"<hp:tbl\b", sec):
        if not _plain(sec[m.start():sec.find("</hp:tc>", m.start())]).startswith(keys):
            continue
        ps = sec.rfind("<hp:p ", 0, m.start())
        pe = sec.find(">", ps)
        if ps < (spans[-1][1] if spans else 0):
            continue
        spans.append((ps, pe, _new_page(sec[ps:pe])))
    return _replace_spans(sec, spans)


_COMMITTEE = re.compile(r"징\s*계\s*위\s*원\s*회$")


def committee_lines(data: bytes) -> bytes:
    """'(부대명) 징계위원회'처럼 위원회 이름으로 끝나는 짧은 줄은 앞의 부대명도 '징계위원회' 글자와 같은 크기로, 줄 전체를 굵게."""
    cache: dict[str, str] = {}

    def fix(sec: str, header: str) -> tuple[str, str]:
        spans = []
        for m in _INNER_P.finditer(sec):
            runs = re.findall(r'<hp:run charPrIDRef="(\d+)"[^>]*>(?:<hp:t>([^<]*)</hp:t>)?', m.group(0))
            text = "".join(t for _c, t in runs).replace("\xa0", " ").strip()
            if not _COMMITTEE.search(text) or len(text) > 40 or text.startswith("「"):
                continue
            ref = next((c for c, t in reversed(runs) if t and "회" in t), None)
            if ref is None:
                continue
            header, bold = _clone(header, ref, _bolded, cache)
            spans.append((m.start(), m.end(), _LINES.sub("", _RUN_CHAR.sub(f'<hp:run charPrIDRef="{bold}"', m.group(0)))))
        return _replace_spans(sec, spans), header
    return _rewrite(data, fix)
