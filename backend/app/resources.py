"""설치본·개발 환경 공통 자원 경로 (PRD §13.1: 초기 자료 패키지·서식 원본을 오프라인 설치본에 포함).

- 개발: 저장소의 packages/content
- 설치본(PyInstaller onedir): 실행 폴더 안 content/ (DisciplineAssistantBackend.spec의 datas)
"""
from __future__ import annotations

import sys
from pathlib import Path


def content_root() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "content"  # noqa: SLF001
    return Path(__file__).resolve().parents[2] / "packages" / "content"
