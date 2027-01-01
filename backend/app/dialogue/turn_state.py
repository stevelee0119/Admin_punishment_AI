"""대화 한 턴의 상태(_Turn)와 모든 턴 단계가 함께 쓰는 보내기 도우미."""
from __future__ import annotations

from dataclasses import dataclass, field as _dc_field
from typing import Any

from ..repositories.db import Database
from ..retrieval import knowledge
from . import intent as I, interpret as R, place as P, structure as SU
from .engine_base import Extractor
from .turn_send import _answer_msg, _current, _msg, _question_msg


def _later():
    """단계가 넣는 값: 만들 때는 비워 둔다(넣기 전에 읽으면 AttributeError)."""
    return _dc_field(init=False)


@dataclass(slots=True)
class _Turn:
    """대화 한 턴의 상태: 단계 함수(_turn_*)가 차례로 읽고 고친다. 단계 사이에 건네는 값만 담는다 — 한 단계 안에서만 쓰는 값은 그 함수의
    지역 변수로 둔다. 여기에 없는 이름은 담을 수 없다(slots). 단계가 값을 넣기 전에 읽으면 AttributeError(넣는 단계는 이름 옆에 적었다).
    차례: begin → commands → pending → other → interpret → slot → settle → apply → next (_TURN_STAGES)."""

    # ---- 입력: 호출한 쪽이 준 것. 고쳐 쓰는 것은 넷(text·case·router·placer)뿐이다
    db: Database
    case: dict                      # 저장한 뒤에는 새로 읽은 사건으로 바꾼다(pending·apply·next) — 뒤 단계는 늘 저장된 값을 본다
    step: int
    text: str                       # begin: 정규화한 글자로(화면에는 원문). pending: 숫자만 한 답을 풀어 쓴 글·되묻기 전의 말로 바꾼다
    extractor: Extractor
    rid: Any
    can_summarize: bool = False
    router: "I.Router | None" = None    # interpret: 말 해석기(reader)가 있으면 그 해석을 읽는 함수로 바꾸고, 해석기가 처리를 정했으면 None으로
    placer: "P.Placer | None" = None    # interpret: 말 해석기가 있으면 그 해석을 읽는 함수로 바꾼다
    reader: "R.Reader | None" = None
    read_all: bool = False
    read_wide: bool = False
    structurer: "SU.Asker | None" = None
    polisher: Any = None
    recommender: Any = None
    polish_later: bool = False
    kinder: Any = None
    changer: Any = None
    locator: Any = None

    # ---- 턴의 바탕(begin이 넣는다)
    rev0: int = _later()               # 이 턴을 시작할 때의 사건 판 번호(next: 값이 반영됐는지 본다)
    st: dict = _later()                # 이 단계의 대화 상태(flags·pending·asked_acts …). 단계들이 고쳐 쓰고 _save로 저장한다
    u: dict = _later()                 # 저장한 사용자 메시지
    out: list = _later()               # 이 턴에 보낼 메시지(사용자 메시지부터). 단계마다 덧붙인다

    # ---- 말 가르기(pending이 넣는다)
    pend0: dict = _later()             # 턴을 시작할 때의 되묻기 대기 상태(st["pending"])
    force_answer: bool = _later()      # 되묻기('질문인가요, 답인가요?')에 '답'이라고 했다: 질문으로 가르지 않는다
    confirm: "bool | None" = _later()  # '…인가요?' 되묻기의 답: True 넣는다 / False 넣지 않는다 / None 다른 말(새 말로 받는다)
    cur: Any = _later()                # 지금 질문(Question). slot: 고치기를 끝내면 원래 질문으로 바꾼다
    qtext: "str | None" = _later()     # 프로그램에 묻는 부분. interpret·settle: AI가 질문으로 판정한 말을 여기로 옮긴다
    ftext: str = _later()              # 지금 질문의 답으로 읽을 부분. interpret·slot·by_topic이 고쳐 말한 마디·다른 질문의 답을 떼며 좁힌다

    # ---- 읽기 결과(interpret가 넣는다)
    said: str = _later()               # 해석기가 읽는 말(질문 문장을 뗀 나머지). ftext를 좁혀도 원문 구절 검사는 이 말로 한다
    read: dict = _later()              # 말 해석기 결과를 한 번만 부르기 위한 보관(_turn_read)
    fix_extra: list = _later()         # 답에 섞인 고쳐 말하기에서 얻은 항목(다른 칸)
    extra: "tuple | None" = _later()   # 지금 질문 밖의 자리로 간 조각: (항목, 알림, 되물을 것, 버린 수). by_topic도 넣는다
    structural: bool = _later()        # 되묻기 답·읽기를 건너뛰는 질문 등: 말 해석기를 부르지 않는다
    settled: bool = _later()           # 해석기 결과로 이 말의 처리를 정했다(옛 의도 판별·자리 고르기를 다시 부르지 않는다)
    answered: bool = _later()          # 해석기가 지금 질문의 답으로 표시한 부분을 읽는 중(묻는 꼴만으로는 빼지 않는다)
    hold: bool = _later()              # 답도 질문도 아닌 말: 저장하지 않고 기다린다
    ai_unknown: bool = _later()        # 해석기가 '아직 모른다'로 읽은 말(꼴로 확인됨)
    lost: bool = _later()              # 다른 자리 조각만 있었는데 넣을 수 있는 것이 없었다. settle도 정한다
    routed: "tuple[str, str] | None" = _later()  # 의도 판별이 다른 항목의 정보로 본 (항목, 구절)
    used_router: bool = _later()       # 의도 판별(AI)을 이미 불렀다. settle: 자리 고르기로 처리했으면 다시 부르지 않게 켠다
    search_q: str = _later()           # AI가 고른 핵심어(질문으로 판정된 말의 법령·규정 검색어). other가 먼저, settle도 넣는다
    placer_fb: Any = _later()          # 넓게 읽기: 해석기가 다른 칸 값을 얻지 못했을 때 쓸 예전 자리 고르기

    # ---- 저장할 값(slot이 넣고 settle·apply가 고친다)
    items: list = _later()             # 사건 정보에 넣을 값
    cands: list = _later()             # AI 추출 후보(원문 근거 검증 뒤 반영)
    follow: "str | None" = _later()    # 이어서 물을 말(있으면 값을 넣고 같은 질문에 머문다). next가 비운다
    slot: str = _later()               # 이어서 물을 질문의 이름(되묻기면 그 되묻기 이름)
    flags_before: set = _later()       # 답을 읽기 전의 단계 표시(flags)
    misfit: list = _later()            # 모양 검사(place.fits)에 걸려 넣지 않은 값: (칸, 값, 까닭)
    pre_note: Any = _later()           # 앞서 연도·시각이 빠졌던 다른 칸 일시를 이번 답으로 채웠다는 알림. settle도 넣는다

    # ---- 응답 준비(settle이 넣는다)
    flagged: set = _later()            # 이 답으로 켜진 단계 표시(있으면 못 알아들은 것이 아니다)
    place_note: Any = _later()         # 다른 칸에 넣은 값을 알리는 문구


def _law(tn: "_Turn", *cites: str) -> list:
    return knowledge.get_articles(tn.db, list(cites))


def _notice(tn: "_Turn", text: str, **extra) -> None:
    """알림 하나를 보낼 메시지에 더한다."""
    tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {"text": text, **extra}, tn.rid))


def _ask_current(tn: "_Turn") -> None:
    """지금 단계에서 물을 질문이 남아 있으면 그 질문을 다시 보낸다."""
    nq = _current(tn.case, tn.step, tn.st)
    if nq:
        tn.out.append(_question_msg(tn.db, tn.case, tn.step, nq, tn.rid))


def _to_question(tn: "_Turn") -> None:
    """답으로 읽을 부분을 프로그램에 묻는 말로 돌린다."""
    tn.qtext, tn.ftext = " ".join(x for x in (tn.qtext, tn.ftext) if x), ""


def _answer_question(tn: "_Turn") -> None:
    """함께 물은 말이 있으면 그 답(규정 원문·단계 안내)을 보낼 메시지에 더한다."""
    if tn.qtext:
        tn.out.append(_answer_msg(tn.db, tn.case, tn.step, tn.qtext, tn.rid, tn.can_summarize))
