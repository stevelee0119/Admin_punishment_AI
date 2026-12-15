"""한 서식 파일을 여러 문서로 나눌 때 그 문서에 해당하는 부분만 남긴다(서식 묶음 선언 'part').

2026-12-06 사용자 요청: 별지 제9호서식은 '징계등 의결서'와 '징계등 의결기록'(이면)이 한 파일이지만, 의결기록은 의결서보다
먼저 작성하므로 5단계 별도 문서로, 6단계는 의결서만 보인다. 채운 뒤 본문 맨 바깥 문단 중
- until: 글(띄어쓰기 무시)이 이 문구로 시작하는 첫 문단부터 끝까지 지운다(의결서: '(이면1)' 앞까지).
- from: 이 문구로 시작하는 첫 문단 앞을 지운다(의결기록: '(이면1)'부터). 지운 첫 문단에 있던 구역 설정(secPr: 용지·여백)과
  단 설정은 새 첫 문단으로 옮기고, 새 첫 문단의 쪽 나눔은 끈다.
문구를 못 찾으면 그대로 둔다(서식이 바뀌어도 내용이 사라지지 않게)."""
from __future__ import annotations

import io
import re
import xml.etree.ElementTree as ET

from defusedxml import ElementTree as DET

from . import hwpx

HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
_SECTION = hwpx._SECTION  # 본문 구역 파일 이름(한 곳 정의: documents/hwpx)


def _key(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def _ptext(p) -> str:
    return _key("".join(t.text or "" for t in p.iter(HP + "t")))


def _cut(root, start: str | None, end: str | None) -> bool:
    ps = root.findall(HP + "p")
    idx = lambda k: next((i for i, p in enumerate(ps) if _ptext(p).startswith(k)), None)  # noqa: E731
    changed = False
    if end:
        j = idx(_key(end))
        if j is not None and j > 0:
            for p in ps[j:]:
                root.remove(p)
            ps, changed = ps[:j], True
    if start:
        i = idx(_key(start))
        if i is not None and i > 0:
            first, new = ps[0], ps[i]
            carry = []  # 구역 설정·단 설정(첫 문단 첫 run 안의 secPr, colPr를 담은 ctrl)
            for r in first.findall(HP + "run"):
                for ch in list(r):
                    if ch.tag == HP + "secPr" or (ch.tag == HP + "ctrl" and ch.find(HP + "colPr") is not None):
                        carry.append(ch)
            for p in ps[:i]:
                root.remove(p)
            runs = new.findall(HP + "run")
            if runs:
                run = runs[0]
            else:
                run = ET.Element(HP + "run", {"charPrIDRef": "0"})
                new.insert(0, run)
            for k, ch in enumerate(carry):
                run.insert(k, ch)
            new.set("pageBreak", "0")
            for la in new.findall(HP + "linesegarray"):
                new.remove(la)
            changed = True
    return changed


def apply(data: bytes, part: dict | None) -> bytes:
    if not part or not (part.get("from") or part.get("until")):
        return data
    entries = hwpx.read_package(data)
    changed = False
    for name in sorted(n for n in entries if _SECTION.match(n))[:1]:  # 서식 본문은 첫 구역
        xml = entries[name]
        for _e, (prefix, uri) in DET.iterparse(io.BytesIO(xml), events=("start-ns",)):
            ET.register_namespace(prefix, uri)
        root = DET.fromstring(xml)
        if _cut(root, part.get("from"), part.get("until")):
            entries[name] = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            changed = True
    if not changed:
        return data
    out = hwpx.write_package(entries)
    hwpx.read_package(out)
    return out
