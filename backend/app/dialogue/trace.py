"""대화 한 턴의 결정 기록(2026-12-15 구조 부채 해소 2단계).

기본은 꺼져 있다(프로그램 동작·속도에 영향 없음). 평가·골든 도구와 시험이 `collect()`로 켜면 그 턴에서
- 어떤 함수가 어느 줄의 return으로 끝났는지(엔진의 갈림길: 고치기·되묻기·자리 고르기·질문 판정 등),
- AI를 어떤 지시문으로 몇 번, 몇 초 불렀는지
를 모은다. 사건 내용·말은 담지 않는다(함수 이름·줄 번호·지시문 이름·시간만).

쓰는 법
    with trace.collect() as t:
        engine.handle(...)
    t.exits  # [("handle", 5021), ("_place_step", 4410), ...]
    t.ai     # [("interpret", 0.0, 5.1), ...]
"""
from __future__ import annotations

import contextlib
import contextvars
import hashlib
import logging
import sys
import threading
from dataclasses import dataclass, field

# 갈림길을 기록할 함수(대화 엔진의 턴 처리 함수들). 이름으로 찾는다.
WATCH = {"handle", "_handle", "_edit", "_place_step", "_change_ai_first", "_change_by_ai", "_value_fixes", "_split_question",
         "_says_act", "_reask", "_unread_ask", "_finish", "_polish_acts", "answer", "verify", "decide", "route_with",
         "_turn_begin", "_turn_gap", "_turn_commands", "_turn_pending", "_turn_other", "_turn_interpret", "_turn_slot", "_turn_settle", "_turn_apply", "_turn_next"}


@dataclass
class Trace:
    exits: list[tuple[str, int]] = field(default_factory=list)
    ai: list[tuple[str, float, float]] = field(default_factory=list)
    marks: list[str] = field(default_factory=list)


_CUR: contextvars.ContextVar[Trace | None] = contextvars.ContextVar("da_trace", default=None)
_SINK: list | None = None  # 켜면 대화 턴마다 Trace를 여기에 더한다(평가·골든 도구: 요청이 다른 스레드에서 처리되므로)


def enable(sink: list | None) -> None:
    """대화 턴마다 결정 기록을 모아 sink에 더한다(None이면 끔). 도구·시험 전용."""
    global _SINK
    _SINK = sink


def on() -> bool:
    return _SINK is not None


def emit(t: Trace) -> None:
    if _SINK is not None:
        with _LOCK:
            _SINK.append(t)


_NAMES: dict[str, str] = {}
_LOCK = threading.Lock()


def active() -> Trace | None:
    return _CUR.get()


def mark(tag: str) -> None:
    """코드가 직접 남기는 표지(켜져 있을 때만). 사건 내용을 넣지 않는다."""
    t = _CUR.get()
    if t is not None:
        t.marks.append(tag)


DROPS = frozenset({"호출 실패", "형식 오류", "검사에 걸림", "원문에 없음", "목록 밖"})


def dropped(task: str, why: str) -> None:
    """AI 결과를 쓰지 않은 까닭을 로그에 남긴다(2027-01-01). 정해진 종류만 적는다 — 까닭 글에는 담당자 말이 섞일 수 있다."""
    why = why if why in DROPS else "기타"
    logging.getLogger("da").info("AI 결과 버림 [%s] %s", task, why)
    mark(f"drop:{task}:{why}")


_AI_TURN: contextvars.ContextVar[list | None] = contextvars.ContextVar("da_ai_turn", default=None)  # 이 턴에서 모델을 부른 횟수


def turn_began() -> None:
    _AI_TURN.set([])


def ai_used() -> bool:
    """이 턴에서 지금까지 모델을 불렀는가."""
    return bool(_AI_TURN.get())


def saved(source: str, n: int) -> None:
    """사건 정보를 저장한 길과 칸 수를 로그에 남긴다(2027-01-01). 값·칸 이름은 적지 않는다."""
    logging.getLogger("da").info("사건 정보 저장 [%s] %d칸", source, n)
    mark(f"save:{source}")


def ai_call(system: str, waited: float, used: float) -> None:
    seen = _AI_TURN.get()
    if seen is not None:
        seen.append(1)
    t = _CUR.get()
    if t is not None:
        t.ai.append((prompt_name(system), round(waited, 2), round(used, 2)))


def prompt_name(system: str) -> str:
    """지시문 → 모듈 이름(예: interpret.SYSTEM). 모르는 지시문은 짧은 해시."""
    h = hashlib.sha256(system.encode("utf-8")).hexdigest()[:8]
    with _LOCK:
        if not _NAMES:
            _NAMES.update(_known())
    return _NAMES.get(h, h)


def _known() -> dict[str, str]:
    import importlib  # noqa: PLC0415
    out = {}
    for mod in ("interpret", "structure", "recommend", "polish", "change", "kinds", "choose", "intent", "place", "where", "qa"):
        try:
            m = importlib.import_module(f"app.dialogue.{mod}")
        except Exception:  # noqa: BLE001
            continue
        for k, v in vars(m).items():
            if k.isupper() and "SYSTEM" in k and isinstance(v, str):
                out[hashlib.sha256(v.encode("utf-8")).hexdigest()[:8]] = f"{mod}.{k}"
    return out


@contextlib.contextmanager
def collect():
    """이 스레드에서 이 블록 동안 결정 기록을 켠다."""
    t = Trace()
    token = _CUR.set(t)

    def local(frame, event, _arg):
        if event == "return":
            t.exits.append((frame.f_code.co_name, frame.f_lineno))
        return local

    def glob(frame, event, _arg):
        if event == "call" and frame.f_code.co_name in WATCH and frame.f_code.co_filename.replace("\\", "/").find("/app/dialogue/") >= 0:
            frame.f_trace_lines = False
            return local
        return None

    old = sys.gettrace()
    sys.settrace(glob)
    try:
        yield t
    finally:
        sys.settrace(old)
        _CUR.reset(token)
