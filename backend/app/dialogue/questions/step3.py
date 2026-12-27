"""3단계(조사): 피해자 의사·권리 고지, 핵심 자료와 작성일."""
from __future__ import annotations

from .spec import QuestionSpec as Q


SPECS = (
    Q("victim_prefs", steps=(3,), guide="s03_prefs"),
    Q("victim_request", steps=(3,), why_from="s03_prefs"),
    Q("materials", steps=(3,), why_from="s03_materials", advice="s03_materials"),
    Q("material_dates", steps=(3,)),
)
