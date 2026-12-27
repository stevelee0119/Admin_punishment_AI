"""HWPX(OWPML) 템플릿 결합기 (PRD §10.2~10.3).

- 템플릿 HWPX를 복사해 섹션 XML의 텍스트 노드 값만 교체한다. XML 문자열 정규식 치환을 하지 않는다.
- defusedxml로 파싱해 DTD·외부 엔티티를 거절한다.
- ZIP 엔트리 경로·크기·중복 이름을 검증한다.
- 자리표시자는 한 텍스트 노드 전체가 `{{key}}`인 경우만 인식한다.
  값이 list이면 해당 문단(hp:p)을 항목 수만큼 복제하고 문단 id를 다시 발급한다.
"""
from __future__ import annotations

from xml.etree import ElementTree as ET
import copy
import defusedxml.ElementTree as DET
import re

from .package import HP, HwpxError, _SECTION, _register_namespaces, read_package, to_xml, write_package

# 다른 모듈·시험이 이 모듈 이름으로 부르는 것(정의는 각 조각에 있다)
from .package import check_xml  # noqa: F401
from .devtemplate import BOLD_MARK, bold_char_id


_PLACEHOLDER = re.compile(r"^\{\{([a-z0-9_]+)\}\}$")


def set_t(t, text: str) -> None:
    """텍스트 노드에 값을 쓴다. 줄바꿈(\\n)은 한글이 인식하는 <hp:lineBreak/>로 바꾼다."""
    for c in list(t):
        t.remove(c)
    lines = str(text).split("\n")
    t.text = lines[0]
    for ln in lines[1:]:
        br = ET.SubElement(t, f"{{{HP}}}lineBreak")
        br.tail = ln




def fill_section(xml: bytes, values: dict, id_seed: list[int]) -> tuple[bytes, set[str]]:
    _register_namespaces(xml)
    root = DET.fromstring(xml)
    used: set[str] = set()
    parent_of = {c: p for p in root.iter() for c in p}
    t_tag = f"{{{HP}}}t"
    p_tag = f"{{{HP}}}p"

    def paragraph_of(el):
        while el is not None and el.tag != p_tag:
            el = parent_of.get(el)
        return el

    for t in list(root.iter(t_tag)):
        m = _PLACEHOLDER.match((t.text or "").strip())
        if not m:
            continue
        key = m.group(1)
        used.add(key)
        val = values.get(key, "")  # 값이 없으면 비워 둔다(서식 안에 '미입력' 표시를 넣지 않음, 사용자 결정 2026-12-02)
        if isinstance(val, list):
            para = paragraph_of(t)
            container = parent_of.get(para)
            if para is None or container is None:
                raise HwpxError("list placeholder must be inside a paragraph")
            idx = list(container).index(para)
            container.remove(para)
            items = [ln for it in (val or [""]) for ln in str(it).split("\n")]  # 여러 줄 항목은 문단으로 나눈다
            for offset, item in enumerate(items):
                clone = copy.deepcopy(para)
                bold = str(item).startswith(BOLD_MARK)  # 줄 앞 표시: 그 줄을 굵게(앱이 만든 붙임 문서의 굵은 글자 모양 id)
                for ct in clone.iter(t_tag):
                    if _PLACEHOLDER.match((ct.text or "").strip()):
                        ct.text = str(item)[1:] if bold else str(item)
                if bold:
                    for run in clone.iter(f"{{{HP}}}run"):
                        run.set("charPrIDRef", str(bold_char_id()))
                id_seed[0] += 1
                clone.set("id", str(id_seed[0]))
                container.insert(idx + offset, clone)
            parent_of = {c: p for p in root.iter() for c in p}
        else:
            set_t(t, str(val))  # ElementTree가 & < > 를 이스케이프한다.
    out = to_xml(root)
    return out, used


def render(template: bytes, values: dict) -> bytes:
    entries = read_package(template)
    seed = [2_000_000_000]
    for name in sorted(entries):
        if _SECTION.match(name):
            entries[name], _ = fill_section(entries[name], values, seed)
    out = write_package(entries)
    read_package(out)  # 생성 결과 자체 검증
    return out
