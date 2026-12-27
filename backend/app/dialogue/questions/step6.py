"""6단계(위원회 심의·의결)."""
from __future__ import annotations

from .spec import QuestionSpec as Q

SPECS = (
    Q("held_at", steps=(6,), prior_example=("hearing_datetime", "{}에 열렸어요")),
    Q("participation", steps=(6,)),
    Q("admission", steps=(6,)),
    Q("record", steps=(6,), guide="s06_record"),
    Q("vote", steps=(6,), guide="s06_vote"),
    Q("decision_result", steps=(6,), guide="s06_vote"),
)
