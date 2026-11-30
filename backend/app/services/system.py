"""PC 사양 점검과 권장 사양 안내 (PRD §13.3~13.4, 사용자 결정: Kanana를 기본 사용하고 권장 사양을 안내).

권장값은 개발 컨테이너 실측(Linux, 4 vCPU Xeon 2.3GHz, 16GB, Kanana 1.5 2.1B Q4_K_M: 메모리 약 2.6GB,
질문별 추출 중앙값 4.7초·95백분위 9.5초)에 여유를 둔 잠정값이다. 실제 Windows 11 PC 실측으로 확정해야 한다(미실시).
사건 정보는 다루지 않는다.
"""
from __future__ import annotations

import os
import platform
import shutil
from pathlib import Path

RECOMMENDED = {"os": "Windows 11 64비트", "cpu_cores": 4, "avx2": True, "ram_gb": 16, "min_ram_gb": 8, "free_disk_gb": 10,
               "note": "개발 환경 실측 기반 잠정 권장 사양입니다. 운영 PC(Windows 11) 실측 후 확정합니다."}


def _ram_gb() -> float | None:
    try:
        if platform.system() == "Windows":
            import ctypes  # noqa: PLC0415

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                            ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MS()
            m.dwLength = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))  # type: ignore[attr-defined]
            return round(m.ullTotalPhys / 1024**3, 1)
        return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024**3, 1)
    except Exception:  # noqa: BLE001
        return None


def _avx2() -> bool | None:
    try:
        if platform.system() == "Windows":
            import ctypes  # noqa: PLC0415
            return bool(ctypes.windll.kernel32.IsProcessorFeaturePresent(40))  # PF_AVX2_INSTRUCTIONS_AVAILABLE
        txt = Path("/proc/cpuinfo").read_text()
        return " avx2" in txt
    except Exception:  # noqa: BLE001
        return None


def _avx() -> bool | None:
    try:
        if platform.system() == "Windows":
            import ctypes  # noqa: PLC0415
            return bool(ctypes.windll.kernel32.IsProcessorFeaturePresent(39))  # PF_AVX_INSTRUCTIONS_AVAILABLE
        return " avx " in Path("/proc/cpuinfo").read_text().replace("\n", " ")
    except Exception:  # noqa: BLE001
        return None


def check(data_dir: Path, ai: dict) -> dict:
    ram = _ram_gb()
    cores = os.cpu_count()
    avx2 = _avx2()
    data_dir.mkdir(parents=True, exist_ok=True)
    free = round(shutil.disk_usage(data_dir).free / 1024**3, 1)
    items = [
        {"key": "cpu_cores", "label": "CPU 코어", "value": cores, "recommended": f"{RECOMMENDED['cpu_cores']}개 이상",
         "ok": None if cores is None else cores >= RECOMMENDED["cpu_cores"]},
        {"key": "avx2", "label": "CPU AVX2 지원", "value": avx2, "recommended": "지원(미지원 PC는 호환 엔진으로 느리게 동작)", "ok": avx2},
        {"key": "ram_gb", "label": "메모리", "value": ram, "recommended": f"{RECOMMENDED['ram_gb']}GB 권장(최소 {RECOMMENDED['min_ram_gb']}GB)",
         "ok": None if ram is None else ram >= RECOMMENDED["ram_gb"], "below_min": None if ram is None else ram < RECOMMENDED["min_ram_gb"] - 0.5},
        {"key": "free_disk_gb", "label": "저장 공간 여유", "value": free, "recommended": f"{RECOMMENDED['free_disk_gb']}GB 이상",
         "ok": free >= RECOMMENDED["free_disk_gb"]},
    ]
    meets = all(i["ok"] is not False for i in items)
    msg = ("권장 사양을 충족합니다." if meets else
           "권장 사양보다 낮은 항목이 있습니다. AI 정리 응답이 느려질 수 있습니다. 응답이 늦거나 실패해도 입력·저장·규칙 점검·문서 초안은 계속 쓸 수 있습니다.")
    return {"os": f"{platform.system()} {platform.release()}", "items": items, "meets_recommended": meets, "message": msg,
            "recommended": RECOMMENDED, "ai": ai}
