"""진단 정보(2026-12-17 점검): 문제가 생겼을 때 담당자에게 건넬 글 하나. 사건 내용·이름·비밀번호는 넣지 않는다.

화면에서 먼저 내용을 보여 주고(preview), 사용자가 본 그 글을 그대로 파일로 저장한다(save).
"""
from __future__ import annotations

import os
import re
import time
from datetime import datetime
from pathlib import Path

from .. import logs
from ..domain.errors import ApiError
from ..domain.util import new_id

FILE_NAME = "징계업무보조AI 진단정보"
_KEPT: dict[str, tuple[str, float]] = {}  # 미리 본 글(메모리에만, 30분)
KEEP_SECONDS = 1800


def _private(text: str) -> str:
    """Windows 사용자 이름이 든 경로를 가린다."""
    home = str(Path.home())
    for h in {home, home.replace("\\", "/"), home.replace("\\", "\\\\")}:
        text = text.replace(h, "~")
    return re.sub(r"(?i)([a-z]:[\\/]+users[\\/]+)[^\\/\"\r\n]+", r"\1(사용자)", text)


def preview(data_dir: Path, system: dict, versions: dict) -> dict:
    out = [FILE_NAME, f"만든 때: {datetime.now():%Y-%m-%d %H:%M:%S}", "사건 내용·이름·비밀번호는 들어 있지 않습니다.", "", "[프로그램]"]
    out += [f"{k}: {v}" for k, v in versions.items()]
    out += ["", "[이 PC]", f"운영체제: {system['os']}"]
    out += [f"{i['label']}: {i['value']}" for i in system["items"]]
    ai = system["ai"]
    out += [f"AI 모델: {'사용 가능' if ai['available'] else '사용 불가'} · {ai['kind']} · {ai['build_id']}", f"참고: {ai['reason'] or '-'}"]
    for title, name, n in (("창·백엔드 종료 기록", "desktop.log", 150), ("백엔드 기록", "backend.log", 300), ("강제 종료 위치", logs.CRASH_LOG, 150)):
        rows = logs.tail(logs.log_dir(data_dir) / name, n)
        out += ["", f"[{title} · 최근 {len(rows)}줄]", *(rows or ["기록 없음"])]
    text = _private("\n".join(out)) + "\n"
    now = time.time()
    for k in [k for k, v in _KEPT.items() if v[1] < now]:
        _KEPT.pop(k, None)
    did = new_id()
    _KEPT[did] = (text, now + KEEP_SECONDS)
    return {"diagnostic_id": did, "text": text}


def file_name() -> str:
    return f"{datetime.now():%y%m%d} {FILE_NAME}.txt"


def save(diagnostic_id, dest: Path) -> dict:
    kept = _KEPT.get(str(diagnostic_id or ""))
    if not kept or kept[1] < time.time():
        raise ApiError(409, "DIAGNOSTIC_EXPIRED", "진단 정보를 다시 확인한 뒤 저장해 주세요.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".partial")
    try:
        tmp.write_text(kept[0], "utf-8-sig", newline="\r\n")  # 메모장에서 한글이 깨지지 않게
        os.replace(tmp, dest)
    except PermissionError as e:
        tmp.unlink(missing_ok=True)
        raise ApiError(409, "FILE_LOCKED", "같은 이름의 파일이 열려 있어 저장하지 못했습니다. 다른 이름으로 저장해 주세요.") from e
    return {"file_name": dest.name}
