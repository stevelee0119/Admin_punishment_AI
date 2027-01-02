"""HWPX 묶음(ZIP) 읽기·쓰기와 XML 직렬화·검사. 엔트리 경로·크기·중복 이름을 검증한다."""
from __future__ import annotations

import defusedxml.ElementTree as DET
import io
import re
import zipfile
from xml.etree import ElementTree as ET

from ..domain.util import clean_chars


HP = "http://www.hancom.co.kr/hwpml/2011/paragraph"
MAX_ENTRY = 20 * 1024 * 1024
MAX_TOTAL = 80 * 1024 * 1024
MAX_ENTRIES = 500
REQUIRED = ("mimetype", "META-INF/container.xml", "Contents/content.hpf", "Contents/header.xml")
_SECTION = re.compile(r"^Contents/section\d+\.xml$")
PARA_COUNT = re.compile(r'<hh:paraProperties itemCnt="(\d+)">')  # 머리 정보의 문단 모양 개수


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


def parse_section(xml: bytes):
    """본문 XML → 뿌리. 이름공간 접두어를 등록해 다시 쓸 때 원본과 같은 접두어가 나오게 한다."""
    _register_namespaces(xml)
    return DET.fromstring(xml)


def edit_sections(data: bytes, edit, first_only: bool = False) -> bytes:
    """본문 구역마다 edit(뿌리)를 부르고, 바꿨다고(True) 한 구역만 다시 쓴다. 바뀐 것이 없으면 받은 파일 그대로."""
    entries = read_package(data)
    names = sorted(n for n in entries if _SECTION.match(n))
    changed = False
    for name in names[:1] if first_only else names:
        root = parse_section(entries[name])
        if edit(root):
            entries[name] = to_xml(root)
            changed = True
    if not changed:
        return data
    out = write_package(entries)
    read_package(out)
    return out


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
