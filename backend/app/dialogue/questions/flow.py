"""단계에 속하지 않는 흐름용 질문(되묻기·확인 대기)과, 묻지는 않지만 코드에 이름이 남은 것."""
from __future__ import annotations

from .spec import QuestionSpec as Q


SPECS = (
    Q("done", reask_free=True),
    Q("which_act", read_skip=True, reask_free=True),
    Q("correction", read_skip=True, reask_free=True),
    Q("confirm_place", read_skip=True, reask_free=True),
    Q("confirm_answer", reask_free=True),
    Q("confirm_snapshot", read_skip=True, reask_free=True),
    Q("changes", asked=False),  # 만드는 곳이 없고 엔진의 비교에만 남은 첫 구현 때의 이름
    Q("points", asked=False, indirect=True),  # 삭제된 질문 "조사할 점"(2026-12-05): 예전 판이 저장한 대화에 남아 있을 수 있다
)
