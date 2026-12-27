"""단계에 속하지 않는 흐름용 질문(되묻기·확인 대기)과, 묻지는 않지만 코드에 이름이 남은 것."""
from __future__ import annotations

from ...inference.base import Candidate
from ..engine_base import _SNAP_NO, _YES
from ..engine_text import _is_no
from .step1 import read_person
from .spec import Answer, AnswerCtx, QuestionSpec as Q


def read_confirm_snapshot(c: AnswerCtx) -> Answer:
    text, st = c.text, c.st
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    flags.append("confirm_snapshot")
    # '확정하지 말아 주세요'는 확정 아님. '확정'이라고 말했으면 다른 부정어('다른 내용은 없어요')가 섞여도 확정한다(2026-12-03 사용자 점검)
    if _SNAP_NO.search(text) or (_is_no(text) and "확정" not in text and not _YES.search(text)):
        pass
    elif "확정" in text or _YES.search(text):
        st["do_snapshot"] = True
    return Answer(items, cands, follow, flags)


SPECS = (
    Q("done", reask_free=True),
    Q("which_act", read_skip=True, reask_free=True, takes_filler=True),
    Q("correction", read_skip=True, reask_free=True, read=read_person),
    Q("confirm_place", read_skip=True, reask_free=True, takes_filler=True),
    Q("confirm_answer", reask_free=True, takes_filler=True),
    Q("confirm_snapshot", read_skip=True, reask_free=True, read=read_confirm_snapshot, unknown_flags=("confirm_snapshot",)),
    Q("changes", asked=False, own_fix=True),  # 만드는 곳이 없고 엔진의 비교에만 남은 첫 구현 때의 이름
    Q("points", asked=False, indirect=True),  # 삭제된 질문 "조사할 점"(2026-12-05): 예전 판이 저장한 대화에 남아 있을 수 있다
)
