"""쓰지 않는 검색 모델 내리기(2026-12-21) — 근거 재정렬 모델과 의미 검색 모델이 같이 쓴다.

규정 질문이 IDLE_SECONDS 동안 없으면 모델을 내려 메모리를 돌려주고, 다음 질문에 다시 올린다
(실측 이 PC: 재정렬 약 0.65GB·다시 올리기 +0.5초, 의미 검색 약 0.2GB·+0.17초; 결과는 내리기 전과 같다).
메모리가 넉넉한 PC(KEEP_LOADED_RAM_GB 이상)는 내리지 않는다.
"""
from __future__ import annotations

import threading
import time
import logging
from .. import logs
from ..services import system

IDLE_SECONDS = 300.0
KEEP_LOADED_RAM_GB = 24.0


def roomy() -> bool:
    """메모리가 넉넉한 PC인가(모델을 올려 둔다). 알 수 없으면 아니라고 본다."""
    try:
        return (system._ram_gb() or 0) >= KEEP_LOADED_RAM_GB
    except Exception:  # noqa: BLE001
        return False


class IdleRelease:
    """touch() 뒤 idle초 동안 다시 touch가 없으면 release()를 부른다(idle이 None이면 아무것도 하지 않음).

    lock은 모델을 쓰는 쪽과 같은 잠금이다: touch는 그 잠금을 잡은 채 부르고, release도 그 잠금을 잡은 채 불린다 —
    그래서 모델을 쓰는 동안에는 내리지 않는다.
    """

    def __init__(self, lock, idle: float | None, release):
        self.lock, self.idle, self.release = lock, idle, release
        self._used = 0.0
        self._timer: threading.Timer | None = None

    def touch(self) -> None:
        self._used = time.monotonic()
        if self.idle is not None and self._timer is None:
            self._arm(self.idle)

    def _arm(self, delay: float) -> None:
        t = self._timer = threading.Timer(max(delay, 0.01), self._fire)
        t.daemon = True
        t.start()

    def _fire(self) -> None:
        with self.lock:
            self._timer = None
            if self.idle is None:
                return
            left = self.idle - (time.monotonic() - self._used)
            if left > 0:  # 그사이 쓰였다 — 남은 시간만큼 다시 기다린다
                self._arm(left)
                return
            self.release()


def unload(owner) -> None:
    """owner가 든 모델(owner._llm)을 내린다."""
    m, owner._llm = owner._llm, None
    close = getattr(m, "close", None)
    if close:
        try:
            close()
        except Exception as exc:  # noqa: BLE001
            logs.once("검색 모델 내리기 실패", exc, logging.INFO)
