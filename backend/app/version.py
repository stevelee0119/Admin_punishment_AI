"""프로그램 버전. packages/content/app-version.json 한 곳에서만 읽는다(빌드 때 scripts/stamp_version.py가 적음)."""
from __future__ import annotations

import json

from .resources import content_root

APP_VERSION: str = json.loads((content_root() / "app-version.json").read_text("utf-8"))["version"]


def parts(v: str) -> tuple[int, ...]:
    """견줄 수 있는 수 묶음('0.1.10' > '0.1.9'). '-' 뒤는 버리고, 읽을 수 없으면 가장 낮은 것으로 본다."""
    try:
        return tuple(int(x) for x in str(v).split("-")[0].split("."))
    except ValueError:
        return (0,)
