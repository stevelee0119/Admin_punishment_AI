"""질문 하나의 정의(2026-12-27 질문 단위 재편).

질문 이름(slot)마다 그 질문의 성질을 한곳에 적는다. 엔진은 질문 이름을 알지 못하고 여기 적힌 성질만 읽는다.
문구(질문 글·예시·이유)는 `copy.py`에 질문 이름으로 둔다 — 화면에 보이는 말을 한 파일에서 읽고 고치기 위해서다.
질문 이름은 저장된 대화에 남아 있으므로 바꾸지 않는다.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, NamedTuple


class Answer(NamedTuple):
    """답 읽기의 결과: 사건 정보에 넣을 값, AI 후보, 이어서 물을 말(있으면 값을 넣고 같은 질문에 머문다), 대화 상태 표시."""
    items: list[dict]
    cands: list
    follow: str | None
    flags: list[str]


@dataclass
class AnswerCtx:
    """답 읽기의 입력: 질문 이름·질문·사건 정보·사용자 말·단계 대화 상태."""
    slot: str
    q: Any
    case: dict
    text: str
    st: dict
    extractor: Callable | None = None
    db: Any = None


@dataclass(frozen=True)
class QuestionSpec:
    slot: str
    steps: tuple[int, ...] = ()   # 묻는 단계(흐름용 질문은 비움)
    asked: bool = True            # False: 지금은 묻지 않지만 읽는 코드나 저장된 대화에 이름이 남아 있다
    # ---- 안내 ----
    # guide: 질문과 함께 보일 단계 유의사항이자 '못 알아들었어요' 전 AI 추출 틀(services/procedure의 항목 id).
    # why_from: 이유 문장만 빌릴 항목. guide에 넣으면 유의사항이 앞 질문으로 당겨지거나(행위 질문에 시효 안내) 자기 해석 규칙이
    #   있는 질문에 AI 추출이 붙는 경우에 쓴다. '특별한 사정'은 유의사항(수령 거부 안내)은 교부 항목과 함께, 이유는 s05_special.
    # advice: 유의사항만 고르는 항목(AI 추출 틀은 붙이지 않음).
    guide: str | None = None
    why_from: str | None = None
    advice: str | None = None
    prior_example: tuple[str, str] | None = None  # 예시를 앞 단계에서 들은 값으로: (사건 칸, 예시 꼴)
    # ---- 답을 다루는 방식 ----
    verbatim: bool = False        # 말을 그대로 값으로 받는다: 질문·딴말의 흔적이 있을 때만 AI로 확인
    indirect: bool = False        # 짧은 답도 의도 판별에 넘기지 않는다
    date_only: str | None = None  # 날짜만 받는 칸(사건 칸 이름): 시각까지 말하면 일시 칸과 겹치는지 본다
    read_skip: bool = False       # 되묻기·확인 대기: 말 해석기와 '고쳐 말하기' 읽기를 거치지 않는다
    reask_free: bool = False      # 같은 질문 되풀이를 세지 않는다
    reread: int | None = None     # 앞서 답한 질문으로 다시 읽을 수 있다(작은 수부터 본다)
    late: bool = False            # 5~10단계 질문: 답 읽기·'모름'·칸 모양 검사를 이 정의로 한다(1~4단계는 과제 4에서 옮긴다)
    # ---- 답 읽기 ----
    period_words: bool = False    # 읽기 전에 고유어 기간('열흘')을 숫자로 바꾼다
    recount: bool = False         # 위원 수 질문 뒤의 질문: 위원 수를 다시 말한 답이면 위원을 더하거나 뺀다(답 읽기보다 먼저)
    read: Callable[[AnswerCtx], Answer] | None = None
    # '모름'이라고 답했을 때: 칸 이름들(비어 있는 칸만 '모름'으로, 다 차 있으면 첫 칸) 또는 처리 함수 (q, case, st) → (값들, 표시들)
    unknown: tuple[str, ...] | Callable | None = None
    unknown_flags: tuple[str, ...] = ()   # 칸에 적지 않고 대화 상태에만 남기는 '모름'(건너뛰기 표시)
