"""2단계 추천 미리 계산(2026-12-14 사용자 요청: 기다리는 시간 줄이기).

의무 조항·징계건명 AI 추천은 입력(지시문 + 조문/건명 목록 + 행위 글)이 같으면 결과도 같은 호출이다. 그래서
① 1단계가 끝나 갈 때와 2단계 질문을 보인 뒤(사용자가 읽고 답하는 동안) 앞으로 물을 일들의 추천 호출을 뒤에서 미리 돌려 결과를 보관하고,
② 실제로 질문을 보일 때 같은 호출이면 보관한 결과를 바로 쓴다(AI를 다시 부르지 않음).

규칙:
- 뒤 작업은 사용자 요청이 모델을 기다리고 있지 않을 때만 시작한다(adapter.waiting). 이미 시작한 한 건은 끝까지 간다(llama.cpp는 중간에 멈출 수 없음).
- 보관하는 것은 AI가 돌려준 JSON뿐이다. 후보 목록을 만드는 일(목록 밖 답 버리기·규칙 후보 합치기)은 지금처럼 질문을 보일 때 코드가 한다.
- 행위 글이 바뀌면 입력이 달라져 보관한 결과를 쓰지 않는다(키 = 지시문 + 입력 글 전체).
- 사건 정보는 메모리에만 두고(프로그램을 끄면 사라짐) 로그에 남기지 않는다.
"""
from __future__ import annotations

import collections
import threading
import time
from .. import logs

MAX_KEEP = 64               # 보관 결과 수(사건 여러 건을 오가도 넉넉하게)
DEFAULT_SECONDS = 8.0       # 걸린 시간 기록이 없을 때의 예상(지시문을 이미 읽은 뒤 추천 한 번, Windows 실측 5~8초)
COLD_SECONDS = 40.0         # 추천 지시문을 처음 읽을 때(Windows 실측 약 40초)
SHOW_WAIT_AT = 3.0          # 예상 시간이 이 이상이면 화면이 '추천하고 있어요' 애니메이션을 보인다(사용자 지정 2026-12-14)


class Ahead:
    def __init__(self, ai):
        self.ai = ai
        self._lock = threading.Lock()
        self._done: collections.OrderedDict = collections.OrderedDict()   # 키 → AI 결과(JSON)
        self._queue: collections.deque = collections.deque()              # (키, system, user, schema, max_tokens)
        self._busy: tuple | None = None                                    # 뒤에서 지금 돌리는 키
        self._wake = threading.Event()
        self._times: dict[str, collections.deque] = {}                    # 지시문별 최근 호출 시간(초, 처음 읽은 호출은 빼고)
        self._busy_since = 0.0                                             # 뒤 작업을 시작한 때
        self._seen_systems: set[str] = set()                               # 한 번이라도 처리한 지시문(처음이면 느림)
        self._thread: threading.Thread | None = None

    # ── 보관한 결과를 쓰는 AI(엔진의 추천 호출이 이것을 통해 부른다) ──
    def complete_json(self, system: str, user: str, schema: dict, max_tokens: int = 320) -> dict:
        key = (system, user, max_tokens)
        with self._lock:
            if key in self._done:
                self._done.move_to_end(key)
                return dict(self._done[key])
            try:
                self._queue.remove(next(j for j in self._queue if j[0] == key))  # 지금 직접 부르니 뒤 목록에서 뺀다
            except StopIteration:
                pass
        while True:  # 같은 호출을 뒤에서 돌리는 중이면 끝나기를 기다려 그 결과를 쓴다(두 번 돌리지 않음)
            with self._lock:
                if key in self._done:
                    return dict(self._done[key])
                if self._busy != key:
                    break
            time.sleep(0.1)
        return self._call(key, system, user, schema, max_tokens)

    def _call(self, key, system, user, schema, max_tokens) -> dict:
        t0 = time.monotonic()
        raw = self.ai.complete_json(system, user, schema, max_tokens)
        took = time.monotonic() - t0
        with self._lock:
            if system in self._seen_systems:  # 지시문을 처음 읽은 호출(수십 초)은 다음 예상에 넣지 않는다
                self._times.setdefault(system, collections.deque(maxlen=8)).append(took)
            self._seen_systems.add(system)
            self._done[key] = dict(raw) if isinstance(raw, dict) else raw
            while len(self._done) > MAX_KEEP:
                self._done.popitem(last=False)
        return raw

    # ── 예상 시간 ──
    def ready(self, system: str, user: str, max_tokens: int) -> bool:
        with self._lock:
            return (system, user, max_tokens) in self._done

    def estimate(self, system: str, user: str, max_tokens: int) -> float:
        """이 호출이 지금 걸릴 예상 시간(초): 보관한 결과가 있으면 0, 지시문을 처음 읽으면 COLD_SECONDS,
        그 밖에는 최근 호출 시간의 중앙값(기록이 없으면 DEFAULT_SECONDS). 뒤에서 다른 작업이 돌고 있으면 그만큼 더한다."""
        def took(sys_: str) -> float:
            t = sorted(self._times.get(sys_, ()))
            if sys_ not in self._seen_systems:
                return COLD_SECONDS
            return t[(len(t) - 1) // 2] if t else DEFAULT_SECONDS
        with self._lock:
            key = (system, user, max_tokens)
            if key in self._done:
                return 0.0
            if self._busy is None:
                return took(system)
            left = max(0.0, took(self._busy[0]) - (time.monotonic() - self._busy_since))  # 뒤 작업의 남은 시간
            return left if self._busy == key else left + took(system)

    # ── 뒤에서 미리 돌리기 ──
    def plan(self, jobs: list[tuple[str, str, dict, int]]) -> None:
        """앞으로 물을 순서대로 추천 호출을 미리 돌린다(이미 있거나 줄에 있는 것은 빼고). 앞 계획은 새 계획으로 바꾼다."""
        with self._lock:
            want = []
            for system, user, schema, mt in jobs:
                key = (system, user, mt)
                if key in self._done or key == self._busy or any(j[0] == key for j in want):
                    continue
                want.append((key, system, user, schema, mt))
            self._queue = collections.deque(want)
        if want:
            self._ensure_thread()
            self._wake.set()

    def _ensure_thread(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run, name="recommend-ahead", daemon=True)
            self._thread.start()

    def _idle(self) -> bool:
        return not getattr(self.ai, "waiting", 0)

    def _run(self) -> None:
        while True:
            self._wake.wait(timeout=30)
            self._wake.clear()
            while True:
                while not self._idle():   # 사용자 요청이 모델을 기다리면 양보한다
                    time.sleep(0.2)
                with self._lock:
                    if not self._queue:
                        break
                    key, system, user, schema, mt = self._queue.popleft()
                    if key in self._done:
                        continue
                    self._busy = key
                    self._busy_since = time.monotonic()
                try:
                    self._call(key, system, user, schema, mt)
                except Exception as exc:  # noqa: BLE001 — 미리 계산 실패는 기능에 영향 없음(질문을 보일 때 다시 부름)
                    logs.once("추천 미리 계산 실패(질문을 보일 때 다시 부름)", exc)
                finally:
                    with self._lock:
                        self._busy = None
