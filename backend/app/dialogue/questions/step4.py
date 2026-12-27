"""4단계(조사결과 보고): 달라진 점·확인서(비위 유형·형사처벌)·건의·징계권자 결정·집행 여건."""
from __future__ import annotations

from .spec import QuestionSpec as Q


SPECS = (
    Q("change", steps=(4,), why_from="s04_change"),
    Q("more_times", steps=(4,)),  # 달라진 점에서 날짜를 여럿 말했을 때만
    Q("violation", steps=(4,), reread=9),
    Q("decision", steps=(4,), guide="s04_decision", reread=4),
    Q("authority_referral", steps=(4,)),
    Q("not_required_reason", steps=(4,), reread=5),
    Q("warning", steps=(4,), reread=6),  # 건의가 불요구인데 경고 여부가 비어 있을 때만
    Q("execution", steps=(4,), guide="s04_schedule", reread=7),
)
