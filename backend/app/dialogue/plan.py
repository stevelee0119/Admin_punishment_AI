"""질문 계획: 사건 정보를 보고 '다음에 물을 것' 하나를 정한다(대본 3차안 §4~§7 순서, 빈 칸만, 한 번에 하나).

- 값이 이미 기록된 칸(known·explicitly_none·unknown)은 다시 묻지 않는다. 대화 상태(state)의 skipped·flags도 본다.
- 행위마다 기재례 수준의 사실 요소를 빠짐없이 묻는다. 상대방·경위·횟수는 상대가 있는 행위(말·폭행·괴롭힘 등)에서만 묻는다.
"""
from __future__ import annotations

from . import questions as QS
from .cells import (  # noqa: F401
    Question,
    _cell,
    rec,
    val,
)
from .frames import (  # noqa: F401
    TARGET_KINDS,
    _AI_FRAMED,
    _COMMON_KEYS,
    _CONTACT,
    _HAS_AMOUNT,
    _HAS_BAC,
    _HAS_BODY,
    _HAS_CLASSIFIED,
    _HAS_DEVICE,
    _HAS_DOCUMENT,
    _HAS_FORCE,
    _HAS_GAME,
    _KIND_KEYS,
    _MD_ONLY,
    _RULE_FRAMED,
    _rule_kind,
    act_kind,
    ai_kinds,
    frame_keys,
    needs_ai_kind,
    needs_target,
    needs_time,
    yearless_md,
)


from .questions.ask import A_josa, _act_prefix, _q, _why, short_title, when_where  # noqa: E402, F401
from .questions.common_late import final_kind, sexual_charge  # noqa: E402, F401
from .questions.step1 import _act_question, _frame_question, _kind_question  # noqa: E402, F401
from .questions.step2 import surcharge_guess  # noqa: E402, F401
from .questions.step3 import material_dates_text  # noqa: E402, F401


def next_question(case: dict, step: int, state: dict) -> Question | None:
    """다음에 물을 질문 하나(없으면 None). 순서는 단계 모듈의 order에 있다(questions/stepN.py)."""
    return QS.next_question(case, step, state)
