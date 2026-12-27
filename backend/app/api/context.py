"""경로 모듈이 나누는 공용 상태(ApiContext)와 AI 사용 설정(잠금 해제 전에도 읽는 preferences.json)."""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

from ..domain.errors import ApiError
from ..inference.base import UnavailableAdapter


log = logging.getLogger("da")


class ApiContext:
    """create_app이 경로 모듈(routes_*)과 나누는 공용 상태. 지금 AI(adapter)는 모델을 늦게 찾으면 바뀐다."""

    def __init__(self, *, adapter, **kw):
        self.model = adapter  # 실제로 불러온 AI(사용자가 꺼 두어도 그대로 둔다 — 다시 켜면 바로 씀)
        self.ai_off = False
        self.__dict__.update(kw)

    def chosen_path(self, cap_id, kinds: tuple[str, ...] | None, what: str = "저장 위치") -> dict:
        """저장·열기 대화상자에서 고른 위치(main이 짧은 시간 동안만 내준 표). 만료됐거나 다른 용도의 표면 오류."""
        cap = self.capabilities.get(cap_id or "")
        if not cap or cap["expires"] < time.time() or (kinds and cap["kind"] not in kinds):
            raise ApiError(409, "CAPABILITY_EXPIRED", f"{what}를 다시 선택해 주세요.")
        return cap

    def save_path(self, cap_id, kinds: tuple[str, ...] | None, dev_path) -> Path:
        """저장할 곳: 고른 위치, 개발 실행에서 고르지 않았으면 dev_path()."""
        if cap_id:
            return Path(self.chosen_path(cap_id, kinds)["path"])
        if self.settings.is_development:
            return dev_path()
        raise ApiError(400, "CAPABILITY_REQUIRED", "저장 위치를 먼저 선택해 주세요.")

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
