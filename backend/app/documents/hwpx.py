"""HWPX(OWPML) 템플릿 결합기 (PRD §10.2~10.3).

- 템플릿 HWPX를 복사해 섹션 XML의 텍스트 노드 값만 교체한다. XML 문자열 정규식 치환을 하지 않는다.
- defusedxml로 파싱해 DTD·외부 엔티티를 거절한다.
- ZIP 엔트리 경로·크기·중복 이름을 검증한다.
- 자리표시자는 한 텍스트 노드 전체가 `{{key}}`인 경우만 인식한다.
  값이 list이면 해당 문단(hp:p)을 항목 수만큼 복제하고 문단 id를 다시 발급한다.
"""
from __future__ import annotations

import copy
import io
import re
import zipfile
from xml.etree import ElementTree as ET

import defusedxml.ElementTree as DET

from ..domain.util import clean_chars

HP = "http://www.hancom.co.kr/hwpml/2011/paragraph"
MAX_ENTRY = 20 * 1024 * 1024
MAX_TOTAL = 80 * 1024 * 1024
MAX_ENTRIES = 500
REQUIRED = ("mimetype", "META-INF/container.xml", "Contents/content.hpf", "Contents/header.xml")
_PLACEHOLDER = re.compile(r"^\{\{([a-z0-9_]+)\}\}$")
_SECTION = re.compile(r"^Contents/section\d+\.xml$")


class HwpxError(Exception):
    pass


def _check_name(name: str) -> None:
    if name.startswith("/") or "\\" in name or ".." in name.split("/") or name == "" or ":" in name:
        raise HwpxError(f"unsafe zip entry: {name!r}")


def read_package(data: bytes) -> dict[str, bytes]:
    zf = zipfile.ZipFile(io.BytesIO(data))
    infos = zf.infolist()
    if len(infos) > MAX_ENTRIES:
        raise HwpxError("too many entries")
    names: dict[str, bytes] = {}
    total = 0
    for info in infos:
        _check_name(info.filename)
        if info.filename in names:
            raise HwpxError("duplicate entry")
        if info.file_size > MAX_ENTRY:
            raise HwpxError("entry too large")
        total += info.file_size
        if total > MAX_TOTAL:
            raise HwpxError("package too large")
        names[info.filename] = zf.read(info)
    if infos[0].filename != "mimetype" or names["mimetype"] != b"application/hwp+zip":
        raise HwpxError("mimetype must be first and application/hwp+zip")
    for req in REQUIRED:
        if req not in names:
            raise HwpxError(f"missing {req}")
    if not any(_SECTION.match(n) for n in names):
        raise HwpxError("no section")
    return names


def write_package(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(zipfile.ZipInfo("mimetype"), entries["mimetype"], compress_type=zipfile.ZIP_STORED)
        for name, data in entries.items():
            if name == "mimetype":
                continue
            _check_name(name)
            zf.writestr(name, data, compress_type=zipfile.ZIP_DEFLATED)
    return buf.getvalue()


def _register_namespaces(xml: bytes) -> None:
    for _event, (prefix, uri) in DET.iterparse(io.BytesIO(xml), events=("start-ns",)):
        ET.register_namespace(prefix, uri)


def to_xml(root) -> bytes:
    """문서 XML로 쓴다. 예전에 저장된 값에 남은 제어 문자도 여기서 빼, 열 수 없는 파일을 만들지 않는다(2026-12-17)."""
    for el in root.iter():
        if el.text:
            el.text = clean_chars(el.text)
        if el.tail:
            el.tail = clean_chars(el.tail)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def check_xml(data: bytes) -> None:
    """저장하기 전에 본문 XML을 다시 읽어 본다(깨진 파일을 문서로 저장하지 않음)."""
    for name, xml in read_package(data).items():
        if _SECTION.match(name):
            try:
                DET.fromstring(xml)
            except ET.ParseError as exc:
                raise HwpxError(f"broken xml: {name}") from exc


def set_t(t, text: str) -> None:
    """텍스트 노드에 값을 쓴다. 줄바꿈(\\n)은 한글이 인식하는 <hp:lineBreak/>로 바꾼다."""
    for c in list(t):
        t.remove(c)
    lines = str(text).split("\n")
    t.text = lines[0]
    for ln in lines[1:]:
        br = ET.SubElement(t, f"{{{HP}}}lineBreak")
        br.tail = ln


BOLD_MARK = "\u0001"  # devtemplate.BOLD_MARK와 같은 값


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
                    from .devtemplate import bold_char_id  # noqa: PLC0415 - 붙임 문서 바탕 서식의 굵은 글자 모양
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


