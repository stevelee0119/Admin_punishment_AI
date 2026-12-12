"""운영 로그(2026-12-12 감사 T5): 배포 PC에서 멈춤·지연·오류를 진단할 수 있게 데이터 폴더에 남긴다.

남기는 것: 요청 경로(쿼리 문자열 제외)·상태·걸린 시간, AI 호출의 대기·생성 시간·재시도·실패 종류, 모델 불러오기 결과, 처리되지 않은 오류의 위치.
남기지 않는 것: 사건 내용, 사용자가 쓴 말, 검색어, 비밀번호·키(CLAUDE.md '반드시 지킬 것'). 로그 파일은 암호화되지 않으므로 값을 넣지 않는다.
"""
from __future__ import annotations

import logging
import platform
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOGGER = "da"
MAX_BYTES = 1024 * 1024
BACKUPS = 3


def log_dir(data_dir: Path) -> Path:
    return data_dir / "logs"


def setup(data_dir: Path) -> Path | None:
    """`<데이터 폴더>/logs/backend.log`(1MB × 4개 돌려 씀)에 INFO 이상을 적는다. 폴더를 만들 수 없으면 로그 없이 계속한다."""
    logger = logging.getLogger(LOGGER)
    logger.setLevel(logging.INFO)
    path = log_dir(data_dir) / "backend.log"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(path, maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding="utf-8")
    except OSError:
        return None
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(threadName)s %(message)s"))
    if not any(isinstance(h, RotatingFileHandler) and Path(h.baseFilename) == path.resolve() for h in logger.handlers):
        logger.addHandler(handler)
    logger.info("백엔드 시작: Python %s, %s, CPU %s", sys.version.split()[0], platform.platform(), platform.processor() or "?")
    return path
