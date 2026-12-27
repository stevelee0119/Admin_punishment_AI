"""2단계(의무 조항·징계건명 정리): 일마다 의무 조항 → 징계건명."""
from __future__ import annotations

from .spec import QuestionSpec as Q


SPECS = (
    Q("duty", steps=(2,), why_from="s04_allegation", reread=10),
    Q("charge", steps=(2,), guide="s02_narrative", reread=11),
)
