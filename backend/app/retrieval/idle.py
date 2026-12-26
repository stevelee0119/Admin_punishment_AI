"""쓰지 않는 검색 모델 내리기(2026-12-21) — 근거 재정렬 모델과 의미 검색 모델이 같이 쓴다.

규정 질문이 IDLE_SECONDS 동안 없으면 모델을 내려 메모리를 돌려주고, 다음 질문에 다시 올린다
(실측 이 PC: 재정렬 약 0.65GB·다시 올리기 +0.5초, 의미 검색 약 0.2GB·+0.17초; 결과는 내리기 전과 같다).
메모리가 넉넉한 PC(KEEP_LOADED_RAM_GB 이상)는 내리지 않는다.
"""
from __future__ import annotations

import threading
import time

IDLE_SECONDS = 300.0
LOW_RAM_GB = 2.0
LOW_RAM_IDLE_SECONDS = 30.0
KEEP_LOADED_RAM_GB = 24.0


def roomy() -> bool:
    """메모리가 넉넉한 PC인가(모델을 올려 둔다). 알 수 없으면 아니라고 본다."""
    try:
        from ..services.system import _ram_gb  # noqa: PLC0415
        return (_ram_gb() or 0) >= KEEP_LOADED_RAM_GB
    except Exception:  # noqa: BLE001
        return False


def available_ram_gb() -> float | None:
    """현재 바로 쓸 수 있는 여유 물리 메모리(GB). 알 수 없으면 None."""
    try:
        import platform  # noqa: PLC0415
        if platform.system() == "Windows":
            import ctypes  # noqa: PLC0415

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                            ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MS()
            m.dwLength = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))  # type: ignore[attr-defined]
            return round(m.ullAvailPhys / 1024**3, 2)
        from pathlib import Path  # noqa: PLC0415
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return round(int(line.split()[1]) / 1024**2, 2)
    except Exception:  # noqa: BLE001
        pass
    return None


def _effective_idle(base_idle: float, avail_fn=available_ram_gb) -> float:
    """여유 물리 메모리가 LOW_RAM_GB 미만이면 유휴 해제 대기 시간을 LOW_RAM_IDLE_SECONDS로 줄인다."""
    avail = avail_fn()
    if avail is not None and avail < LOW_RAM_GB:
        return min(base_idle, LOW_RAM_IDLE_SECONDS)
    return base_idle


class IdleRelease:
    """touch() 뒤 idle초 동안 다시 touch가 없으면 release()를 부른다(idle이 None이면 아무것도 하지 않음).

    lock은 모델을 쓰는 쪽과 같은 잠금이다: touch는 그 잠금을 잡은 채 부르고, release도 그 잠금을 잡은 채 불린다 —
    그래서 모델을 쓰는 동안에는 내리지 않는다.
    """

    def __init__(self, lock, idle: float | None, release, avail_fn=available_ram_gb):
        self.lock, self.idle, self.release = lock, idle, release
        self._avail_fn = avail_fn
        self._used = 0.0
        self._timer: threading.Timer | None = None

    def _wait_seconds(self) -> float | None:
        if self.idle is None:
            return None
        return _effective_idle(self.idle, self._avail_fn)

    def touch(self) -> None:
        self._used = time.monotonic()
        wait = self._wait_seconds()
        if wait is not None and self._timer is None:
            self._arm(wait)

    def _arm(self, delay: float) -> None:
        t = self._timer = threading.Timer(max(delay, 0.01), self._fire)
        t.daemon = True
        t.start()

    def _fire(self) -> None:
        with self.lock:
            self._timer = None
            wait = self._wait_seconds()
            if wait is None:
                return
            left = wait - (time.monotonic() - self._used)
            if left > 0:  # 그사이 쓰였거나 여유 메모리가 충분하다 — 남은 시간만큼 다시 기다린다
                self._arm(left)
                return
            self.release()


def close_model(m) -> None:
    close = getattr(m, "close", None)
    if close:
        try:
            close()
        except Exception:  # noqa: BLE001
            pass
