"""7단계(징계권자 조치). 서면경고 경로는 제출 의견과 유지·철회."""
from __future__ import annotations

from .spec import QuestionSpec as Q

SPECS = (
    Q("legality", steps=(7,), guide="s07_legality"),
    Q("legality_reply", steps=(7,)),
    Q("final", steps=(7,), guide="s07_final"),
    Q("action_date", asked=False, date_only="action_date"),  # 7단계 조치 질문(final)이 일자를 함께 받으면서 따로 묻지 않는다(2026-12-05)
    Q("approval", steps=(7,), guide="s07_approval"),
    Q("approval_reply", steps=(7,), guide="s07_approval"),
    Q("deferral_reason", steps=(7,)),
    Q("opinion", steps=(7,), advice="w07_opinion"),
    Q("warning_decision", steps=(7,)),
)
