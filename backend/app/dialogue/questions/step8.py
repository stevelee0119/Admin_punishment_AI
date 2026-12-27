"""8단계(처분·교부). 서면경고 경로는 경고장."""
from __future__ import annotations

from .spec import QuestionSpec as Q

SPECS = (
    Q("disposition_date", steps=(8,), date_only="disposition_date"),
    Q("delivery", steps=(8,), guide="s08_delivery"),
    Q("victim_result", steps=(8,), guide="s08_victim"),
    Q("subject_duty", steps=(8,), advice="w08_warning"),
    Q("future_attitude", steps=(8,)),
    Q("warning_date", steps=(8,)),
)
