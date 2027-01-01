"""질문 하나의 정의(2026-12-27 질문 단위 재편).

질문 이름(slot)마다 그 질문의 성질을 한곳에 적는다. 엔진은 질문 이름을 알지 못하고 여기 적힌 성질만 읽는다.
문구(질문 글·예시·이유)는 `copy.py`에 질문 이름으로 둔다 — 화면에 보이는 말을 한 파일에서 읽고 고치기 위해서다.
질문 이름은 저장된 대화에 남아 있으므로 바꾸지 않는다.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, NamedTuple

from ..engine_text import _it


class Answer(NamedTuple):
    """답 읽기의 결과: 사건 정보에 넣을 값, AI 후보, 이어서 물을 말(있으면 값을 넣고 같은 질문에 머문다), 대화 상태 표시."""
    items: list[dict]
    cands: list
    follow: str | None
    flags: list[str]


def ans(items=(), follow: str | None = None, flags=(), cands=()) -> Answer:
    """읽은 값 → 답 읽기의 결과. 이어 물을 말·표시·후보는 있을 때만 적는다."""
    return Answer(list(items), list(cands), follow, list(flags))


class Claim(NamedTuple):
    """일반 읽기보다 먼저 그 질문이 직접 받은 답: 사건 정보에 넣을 값. send(메시지 종류, 내용)가 있으면 엔진이 대화 상태를 저장하고
    그 메시지를 보낸 뒤 턴을 끝낸다(질문을 다시 보낼 때 — 보내기는 엔진이 한다)."""
    items: list[dict]
    send: tuple[str, dict] | None = None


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
    # 다른 질문의 답 읽기를 앞 처리부터 다시 부를 때(questions.answer와 같은 인수). read_answer가 넣어 준다
    again: Callable | None = None

    @property
    def act(self) -> dict | None:
        """지금 묻는 일(행위)."""
        return next((a for a in self.case["acts"] if a["id"] == self.q.act_id), None)

    @property
    def act_id(self) -> str | None:
        return self.act["id"] if self.act else None

    def put(self, key: str, value, state: str = "known") -> dict:
        """지금 묻는 일의 칸에 넣을 값."""
        return _it(f"/acts/{self.act_id}/{key}", value, state)


ACT_FACTS = ("act/when", "act/location", "act/target", "act/circumstance")  # 비위사실을 말하면 함께 나오는 항목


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
    free: bool = False            # 긴 말을 자유롭게 받는 질문(행위): '모름'·미루는 말·짧은 답 꼴 규칙을 적용하지 않는다
    one_field: bool = False       # 2~4단계의 한 칸 질문: 모든 문장이 '아직 모른다·나중에'면 모름으로 둔다
    own_fix: bool = False         # 고쳐 말하기를 제 읽기로 받는다(달라진 점): 엔진이 답에서 고쳐 말한 마디를 미리 떼지 않는다
    per_act: bool = False         # 일마다 따로 묻는 질문(질문에 일 번호가 붙는다)
    # 사용자가 지금 질문에 모른다고 답했을 때의 특례: (AnswerCtx, 되묻기 대기 상태) → (넣을 값, 표시). 해당 없으면 None(unknown대로)
    unknown_said: Callable[[AnswerCtx, dict], tuple[list[dict], list[str]] | None] | None = None
    # 일반 읽기보다 먼저 그 질문이 직접 받는 답(의무 조항: 추천 번호·조문 번호·항·호 고르기). 해당 없으면 None을 돌려준다
    claim: Callable[[AnswerCtx], Claim | None] | None = None
    date_only: str | None = None  # 날짜만 받는 칸(사건 칸 이름): 시각까지 말하면 일시 칸과 겹치는지 본다
    read_skip: bool = False       # 되묻기·확인 대기: 말 해석기와 '고쳐 말하기' 읽기를 거치지 않는다
    reask_free: bool = False      # 같은 질문 되풀이를 세지 않는다
    reread: int | None = None     # 앞서 답한 질문으로 다시 읽을 수 있다(작은 수부터 본다)
    late: bool = False            # 5~10단계 질문(칸 모양 검사·혼잣말 거르기 등 5~10단계의 처리를 받는다)
    # ---- 답 읽기(questions.read_answer가 이 순서로 본다) ----
    takes_filler: bool = False    # 되묻기: 군말만 한 답('음', '어')도 거르지 않고 읽는다
    period_words: bool = False    # 읽기 전에 고유어 기간('열흘')을 숫자로 바꾼다
    recount: bool = False         # 위원 수 질문 뒤의 질문: 위원 수를 다시 말한 답이면 위원을 더하거나 뺀다(답 읽기보다 먼저)
    spoken_digits: bool = False   # 읽기 전에 말로 한 시각('오후 두시')을 숫자로 바꾼다
    not_a_count: bool = False     # 횟수만 말한 답('한 번이요')은 이 칸의 값이 아니다: 횟수로 적고 다시 묻는다
    read: Callable[[AnswerCtx], Answer] | None = None
    # ---- '모름'이라고 답했을 때 ----
    # unknown: 칸들(사건 칸 이름 또는 '/…' 경로 — 비어 있는 칸만 '모름'으로, 다 차 있으면 첫 칸) 또는 처리 함수 (q, case, st) → (값들, 표시들)
    unknown: tuple[str, ...] | Callable | None = None
    unknown_act: str | None = None        # 행위마다 묻는 질문: 그 행위의 이 칸을 '모름'으로
    unknown_flags: tuple[str, ...] = ()   # 칸에 적지 않고 대화 상태에만 남기는 '모름'(건너뛰기 표시)
    # 같은 질문의 되풀이로 넘어갈 때 알림에 쓸 이름. '모름'으로 둘 칸이 없거나 칸 이름이 화면 말로 어색한 질문에만 적는다
    topic: str | None = None
    half_key: str | None = None   # 일부만 들어(월·일만) 아직 적지 못한 말을 두는 대화 상태 열쇠: 들은 것이 있으면 같은 질문의 되풀이로 세지 않는다
    # '모름'으로 둔 칸의 값을 나중에 말했는가: (case, st, text) → 참이면 지금 질문 대신 이 질문의 답으로 읽는다
    late_said: Callable[[dict, dict, str], bool] | None = None
    covers: tuple[str, ...] = ()  # 이 질문의 답에 함께 들어 있는 항목('범위/칸'): 그 항목을 말해도 앞 답을 고친 것이 아니다(고치기 dialogue/amend)
    new_act: bool = False         # 답이 비위사실(일)이다: 개조식으로 적은 말도 한 문장으로 이어 읽는다
    creates: str | None = None    # 답하면 새 항목이 생기는 질문('모름'으로 채울 칸이 없다): 그 항목 종류(칸 이름으로 가리킬 때 씀)
