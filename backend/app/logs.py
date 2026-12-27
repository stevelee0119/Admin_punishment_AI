"""운영 로그(2026-12-12 감사 T5): 배포 PC에서 멈춤·지연·오류를 진단할 수 있게 데이터 폴더에 남긴다.

남기는 것: 요청 경로(쿼리 문자열 제외)·상태·걸린 시간, AI 호출의 대기·생성 시간·재시도·실패 종류, 모델 불러오기 결과, 처리되지 않은 오류의 위치.
남기지 않는 것: 사건 내용, 사용자가 쓴 말, 검색어, 비밀번호·키(CLAUDE.md '반드시 지킬 것'). 로그 파일은 암호화되지 않으므로 값을 넣지 않는다.
오류 문장(str(exc))에는 입력 값이나 AI 출력이 섞일 수 있어 종류와 코드 위치만 남긴다(2026-12-17 점검).

파일(모두 크기 제한): backend.log(여기) · backend-crash.log(강제 종료 때 스레드 위치, faulthandler) · desktop.log(창·백엔드 종료·재시작, Electron main).
"""
from __future__ import annotations

import faulthandler
import logging
import platform
import re
import sys
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOGGER = "da"
MAX_BYTES = 1024 * 1024
BACKUPS = 3
CRASH_LOG = "backend-crash.log"
CRASH_MAX = 256 * 1024
_crash_file = None  # faulthandler가 쓰는 동안 열어 둔다


def log_dir(data_dir: Path) -> Path:
    return data_dir / "logs"


class _Formatter(logging.Formatter):
    """오류 기록에서 문장을 뺀다: 종류와 코드 위치(파일·줄·함수)만."""

    def format(self, record) -> str:
        kept, record.exc_text = record.exc_text, None  # 다른 처리기가 문장째 만들어 둔 글을 쓰지 않는다
        try:
            return super().format(record)
        finally:
            record.exc_text = kept

    def formatException(self, ei) -> str:  # noqa: N802 — logging의 이름
        out, te, seen = [], traceback.TracebackException(*ei, lookup_lines=False), 0
        while te is not None and seen < 5:
            for fr in te.stack:
                out.append(f'  File "{fr.filename}", line {fr.lineno}, in {fr.name}')
            out.append(te.exc_type_str if hasattr(te, "exc_type_str") else te.exc_type.__name__)
            te, seen = te.__cause__ or (None if te.__suppress_context__ else te.__context__), seen + 1
            if te is not None:
                out.append("앞선 오류:")
        return "\n".join(out)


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
    handler.setFormatter(_Formatter("%(asctime)s %(levelname)s %(threadName)s %(message)s"))
    if not any(isinstance(h, RotatingFileHandler) and Path(h.baseFilename) == path.resolve() for h in logger.handlers):
        logger.addHandler(handler)
    logger.info("백엔드 시작: Python %s, %s, CPU %s", sys.version.split()[0], platform.platform(), platform.processor() or "?")
    return path


_seen: set[str] = set()


def once(where: str, exc: BaseException | None = None, level: int = logging.WARNING) -> None:
    """예전에는 기록 없이 넘기던 실패를 남긴다(2026-12-27): '어디서: 오류 종류' 한 줄. 오류 문장은 남기지 않는다(입력·AI 출력이 섞일 수 있음).
    같은 자리의 같은 종류는 프로그램을 켠 동안 한 번만 — 질문마다 되풀이되는 실패가 로그를 채우지 않게.
    기능이 줄어드는 실패는 WARNING(기본), 정리·기록 실패는 INFO."""
    kind = type(exc).__name__ if exc is not None else "-"
    key = f"{where}|{kind}"
    if key in _seen:
        return
    _seen.add(key)
    logging.getLogger(LOGGER).log(level, "%s: %s", where, kind)


def watch_crash(data_dir: Path) -> None:
    """AI 엔진 등 네이티브 코드가 강제로 끝나면 그때의 스레드 위치를 파일에 남긴다(값은 남지 않음)."""
    global _crash_file  # noqa: PLW0603
    path = log_dir(data_dir) / CRASH_LOG
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        big = path.exists() and path.stat().st_size > CRASH_MAX
        _crash_file = open(path, "w" if big else "a", encoding="utf-8")  # noqa: SIM115
        faulthandler.enable(file=_crash_file, all_threads=True)
    except OSError:
        _crash_file = None


# --- 진단 정보에 넣을 로그(예전 판이 남긴 줄에도 오류 문장이 있을 수 있어 한 번 더 거른다) ---
_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}")
_FRAME = re.compile(r'^\s*File "[^"]*", line \d+(, in |  in )\S+')
_EXC = re.compile(r"^([A-Za-z_][\w.]*(?:Error|Exception|Interrupt|Exit|Warning|InvalidTag))\b")
_FIXED = re.compile(r"^(Traceback \(most recent call last\):|앞선 오류:|(Current thread|Thread) 0x[0-9a-f]+.*\(most recent call first\):"
                    r"|Fatal Python error: [\w :.-]+$|Windows fatal exception: [\w :.-]+$)")


def scrub(lines: list[str]) -> list[str]:
    """아는 꼴의 줄만 남긴다: 시각으로 시작하는 기록, 코드 위치, 오류 종류."""
    out = []
    for ln in lines:
        ln = ln.rstrip()
        m = _EXC.match(ln)
        if _STAMP.match(ln) or _FRAME.match(ln) or _FIXED.match(ln):
            out.append(ln)
        elif m:
            out.append(m.group(1))
    return out


def tail(path: Path, n: int) -> list[str]:
    try:
        with open(path, "rb") as fh:
            fh.seek(0, 2)
            fh.seek(max(0, fh.tell() - 200_000))
            return scrub(fh.read().decode("utf-8", "replace").splitlines())[-n:]
    except OSError:
        return []
