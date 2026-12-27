"""경로 모듈이 나누는 공용 상태(ApiContext)와 AI 사용 설정(잠금 해제 전에도 읽는 preferences.json)."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from ..inference.base import UnavailableAdapter


log = logging.getLogger("da")


class ApiContext:
    """create_app이 경로 모듈(routes_*)과 나누는 공용 상태. 지금 AI(adapter)는 모델을 늦게 찾으면 바뀐다."""

    def __init__(self, *, adapter, **kw):
        self.model = adapter  # 실제로 불러온 AI(사용자가 꺼 두어도 그대로 둔다 — 다시 켜면 바로 씀)
        self.ai_off = False
        self.__dict__.update(kw)

    @property
    def adapter(self):
        """대화·규정 질문이 쓰는 AI. 사용자가 설정에서 AI 사용을 껐으면 '사용 불가'로 답해 모든 경로가 규칙만으로 처리한다
        (2026-12-25, 공공 AI 서비스 UI/UX 가이드라인 UJ 1-4-a: 이용자가 AI 이용 여부를 선택)."""
        return _USER_OFF if self.ai_off else self.model

    @adapter.setter
    def adapter(self, value) -> None:
        self.model = value


USER_OFF_REASON = "설정에서 AI 사용을 꺼 두었습니다. 대화는 규칙으로만 읽고, 문장 정리·추천·AI 설명은 만들지 않습니다."
_USER_OFF = UnavailableAdapter(USER_OFF_REASON)
PREFS_FILE = "preferences.json"  # 사건 내용이 아닌 사용 설정(잠금 해제 전에도 읽는다)


def load_ai_off(data_dir: Path) -> bool:
    try:
        return json.loads((data_dir / PREFS_FILE).read_text("utf-8")).get("ai_off") is True
    except (OSError, ValueError, AttributeError):
        return False


def save_ai_off(data_dir: Path, off: bool) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / PREFS_FILE).write_text(json.dumps({"ai_off": bool(off)}), "utf-8")
