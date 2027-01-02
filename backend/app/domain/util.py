from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from datetime import datetime, timezone
from typing import Any


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def new_id() -> str:
    return str(uuid.uuid4())


def dumps(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


# XML 1.0이 허용하지 않는 글자(제어 문자·짝 없는 대리 문자 등). 이 글자가 든 HWPX는 한글이 열지 못한다.
_BAD_CHAR = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


def clean_chars(s: str) -> str:
    """문서에 쓸 수 없는 글자를 뺀다. 워드·한글에서 붙여 넣은 세로 탭·쪽 나눔은 줄바꿈이었으므로 줄바꿈으로 둔다."""
    return _BAD_CHAR.sub("", s.replace("\x0b", "\n").replace("\x0c", "\n")) if _BAD_CHAR.search(s) else s


def clean_text(v: Any) -> Any:
    """요청 본문처럼 겹친 값 안의 글자를 모두 clean_chars로 다듬는다."""
    if isinstance(v, str):
        return clean_chars(v)
    if isinstance(v, list):
        return [clean_text(x) for x in v]
    if isinstance(v, dict):
        return {k: clean_text(x) for k, x in v.items()}
    return v


ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")              # 저장된 날짜 꼴
ISO_DAY_TIME = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}")  # 저장된 일시 꼴


def squash(s: str | None) -> str:
    """띄어쓰기를 모두 뺀 글(견줄 때만 쓴다)."""
    return re.sub(r"\s+", "", s or "")


def known(cell: dict | None) -> Any:
    """칸의 확인된 값. 비었거나 '모름'이면 None(여러 곳에 따로 적혀 있던 같은 식을 모음, 2026-12-18)."""
    return cell.get("value") if cell and cell.get("knowledge_state") == "known" else None


def loads(s: str | None) -> Any:
    return None if s is None else json.loads(s)


def fingerprint(v: Any) -> str:
    return hashlib.sha256(dumps(v).encode("utf-8")).hexdigest()


def is_uuid(s: str) -> bool:
    try:
        return str(uuid.UUID(s)) == s.lower()
    except (ValueError, AttributeError):
        return False


def write_synced(path, data: bytes) -> None:
    """파일로 쓰고 디스크에 내려간 것까지 확인한다(그 뒤 os.replace로 이름을 바꾸면 반쯤 쓴 파일이 남지 않는다)."""
    with open(path, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())


def replace_synced(path, data: bytes | str) -> None:
    """작은 상태 파일을 통째로 바꿔 쓴다: 옆에 쓰고 디스크에 내린 뒤 이름을 바꾼다. 도중에 꺼져도 앞 내용이나 새 내용 중 하나다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    write_synced(tmp, data.encode("utf-8") if isinstance(data, str) else data)
    os.replace(tmp, path)


def load_json(path, kind: type):
    """상태 파일을 읽는다. 없으면 (None, False). 깨졌거나 모양이 다르면 옆으로 치우고('.damaged') (None, True)."""
    try:
        value = json.loads(path.read_bytes().decode("utf-8"))
    except FileNotFoundError:
        return None, False
    except ValueError:
        value = None
    if isinstance(value, kind):
        return value, False
    os.replace(path, path.with_name(path.name + ".damaged"))
    return None, True


def free_path(folder, base: str, suffix: str):
    """폴더에서 비어 있는 이름: '이름.확장자', 이미 있으면 '이름(2).확장자'… 기존 파일(열려 있을 수 있음)을 덮어쓰지 않는다."""
    path, i = folder / f"{base}{suffix}", 2
    while path.exists():
        path = folder / f"{base}({i}){suffix}"
        i += 1
    return path
