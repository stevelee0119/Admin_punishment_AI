"""PC 사양 점검과 권장 사양 안내 (PRD §13.3~13.4, 사용자 결정: AI를 기본 사용하고 권장 사양을 안내).

권장값은 개발 컨테이너 실측에 여유를 둔 잠정값이다(처음 값은 예전 Kanana 2.1B 실측, A.X 4.0 Light 통합 뒤
최소 메모리 16GB — CLAUDE.md 2026-12-01). 실제 Windows 11 PC 실측으로 확정해야 한다(미실시).
사건 정보는 다루지 않는다.
"""
from __future__ import annotations

import os
import platform
import shutil
from pathlib import Path

# 사용자 결정(2026-11-30): 모델은 Q4_K_M 하나로 유지하고 실측 기반 최소·권장 사양을 안내한다.
# 사용 가능 속도 기준: 첫 응답 30초 이내, 같은 단계 이후 응답 15초 이내.
# 근거(대상자 질문, 첫/반복): AVX2 엔진 8.5/3.7초(로컬 4코어)·8.9/3.0~5.4초(Windows 2코어),
# AVX 엔진 19.9/7.3초(로컬 4코어), 기본(SSE) 엔진 50.0/11.8초(로컬 4코어)·120초 초과(Windows 2코어).
# (2026-12-01 사용자 결정) AI 설명에 A.X 4.0 Light(메모리 약 7.6GB)를 쓰고, 메모리가 부족한 PC에서는 이 프로그램을 쓰지 않는다.
# (같은 날 통합) A.X 하나가 추출·문장 고르기·설명을 맡는다. e5(약 0.55GB)와 함께 약 8~9GB를 쓰므로 메모리 16GB를 최소로 한다.
MINIMUM = {"cpu_level": "AVX", "threads": 4, "ram_gb": 16, "free_disk_gb": 15,
           "text": "AVX 지원 CPU(Intel 2세대·2011년 이후) · 4스레드 이상 · 메모리 16GB · 여유 공간 15GB"}
RECOMMENDED = {"os": "Windows 11 64비트", "cpu_level": "AVX2", "cpu_cores": 4, "avx2": True, "ram_gb": 16, "min_ram_gb": 16,
               "free_disk_gb": 15, "minimum": MINIMUM,
               "text": "AVX2 지원 CPU(Intel 4세대·2013년 이후) · 4코어 이상 · 메모리 16GB · 여유 공간 15GB",
               "note": "개발 환경과 GitHub Windows 서버 실측 기반입니다. 운영 PC 실측 후 다시 확인합니다."}


def _ram_gb() -> float | None:
    try:
        if platform.system() == "Windows":
            import ctypes  # noqa: PLC0415 — 무거운 모듈·OS별 모듈은 쓸 때 부른다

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
            import ctypes  # noqa: PLC0415 — 무거운 모듈·OS별 모듈은 쓸 때 부른다
            return bool(ctypes.windll.kernel32.IsProcessorFeaturePresent(40))  # PF_AVX2_INSTRUCTIONS_AVAILABLE
        txt = Path("/proc/cpuinfo").read_text()
        return " avx2" in txt
    except Exception:  # noqa: BLE001
        return None


def _avx() -> bool | None:
    try:
        if platform.system() == "Windows":
            import ctypes  # noqa: PLC0415 — 무거운 모듈·OS별 모듈은 쓸 때 부른다
            return bool(ctypes.windll.kernel32.IsProcessorFeaturePresent(39))  # PF_AVX_INSTRUCTIONS_AVAILABLE
        return " avx " in Path("/proc/cpuinfo").read_text().replace("\n", " ")
    except Exception:  # noqa: BLE001
        return None


def check(data_dir: Path, ai: dict) -> dict:
    ram = _ram_gb()
    threads = os.cpu_count()
    avx2, avx = _avx2(), _avx()
    data_dir.mkdir(parents=True, exist_ok=True)
    free = round(shutil.disk_usage(data_dir).free / 1024**3, 1)
    level = "AVX2" if avx2 else ("AVX" if avx else ("기본" if avx is False else None))

    def grade(value, minimum, recommended):
        if value is None:
            return None, None
        return value >= minimum, value >= recommended

    lv = {"기본": 0, "AVX": 1, "AVX2": 2}
    cpu_min, cpu_rec = grade(lv.get(level) if level else None, 1, 2)
    thr_min, thr_rec = grade(threads, MINIMUM["threads"], RECOMMENDED["cpu_cores"])
    ram_min, ram_rec = grade(ram, MINIMUM["ram_gb"] - 0.5, RECOMMENDED["ram_gb"] - 0.5)
    disk_min, disk_rec = grade(free, MINIMUM["free_disk_gb"], RECOMMENDED["free_disk_gb"])
    items = [
        {"key": "cpu_level", "label": "CPU 명령어", "value": level, "minimum": "AVX", "recommended": "AVX2", "meets_min": cpu_min, "ok": cpu_rec},
        {"key": "cpu_cores", "label": "CPU 스레드", "value": threads, "minimum": f"{MINIMUM['threads']}개", "recommended": f"{RECOMMENDED['cpu_cores']}코어 이상",
         "meets_min": thr_min, "ok": thr_rec},
        {"key": "ram_gb", "label": "메모리", "value": ram, "minimum": f"{MINIMUM['ram_gb']}GB", "recommended": f"{RECOMMENDED['ram_gb']}GB",
         "meets_min": ram_min, "ok": ram_rec, "below_min": None if ram_min is None else not ram_min},
        {"key": "free_disk_gb", "label": "저장 공간 여유", "value": free, "minimum": f"{MINIMUM['free_disk_gb']}GB", "recommended": f"{RECOMMENDED['free_disk_gb']}GB",
         "meets_min": disk_min, "ok": disk_rec},
        {"key": "avx2", "label": "CPU AVX2 지원", "value": avx2, "minimum": "-", "recommended": "지원", "meets_min": True, "ok": avx2},
    ]
    meets_min = all(i["meets_min"] is not False for i in items)
    meets_rec = meets_min and all(i["ok"] is not False for i in items)
    if meets_rec:
        msg = "권장 사양을 충족합니다."
    elif meets_min:
        msg = "최소 사양은 충족합니다. 권장 사양보다 낮은 항목이 있어 AI 응답이 다소 느릴 수 있습니다."
    else:
        msg = ("최소 사양 미달 — AI 응답이 매우 느릴 수 있습니다(1분 이상). AI는 그대로 사용할 수 있고, "
               "기다리기 어려우면 ‘설정 › AI·PC 사양’에서 ‘AI 사용’을 끄고 규칙만으로 진행할 수 있습니다.")
    return {"os": f"{platform.system()} {platform.release()}", "items": items, "meets_minimum": meets_min,
            "meets_recommended": meets_rec, "message": msg, "recommended": RECOMMENDED, "minimum": MINIMUM, "ai": ai}
