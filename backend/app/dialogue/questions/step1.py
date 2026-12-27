"""1단계(사건 접수): 대상자·행위·행위 유형별 요소·징계번호·수사기관 통보."""
from __future__ import annotations

from .spec import QuestionSpec as Q


SPECS = (
    Q("subject", steps=(1,), guide="s01_subject"),
    Q("service_number", steps=(1,), reread=0),
    Q("position", steps=(1,), reread=1),
    Q("at_act", steps=(1,), verbatim=True, reread=2),
    Q("acts", steps=(1,), why_from="s01_acts", advice="s01_privacy"),
    Q("specific", steps=(1,), verbatim=True),
    Q("target", steps=(1,), verbatim=True),
    Q("when", steps=(1,), guide="s01_acts"),
    Q("location", steps=(1,), verbatim=True),
    Q("circumstance", steps=(1,), verbatim=True),
    Q("body_part", steps=(1,)),
    Q("force", steps=(1,), verbatim=True),
    Q("leave_time", steps=(1,)),
    Q("bac", steps=(1,)),
    Q("distance", steps=(1,)),
    Q("classified", steps=(1,), verbatim=True),
    Q("device", steps=(1,), verbatim=True),
    Q("gamble_kind", steps=(1,), verbatim=True),
    Q("amount", steps=(1,), verbatim=True),
    Q("count", steps=(1,)),
    Q("document", steps=(1,), verbatim=True),
    Q("doc_author", steps=(1,), verbatim=True),
    Q("doc_permission", steps=(1,), verbatim=True),
    Q("used_for", steps=(1,), verbatim=True),
    Q("before_text", steps=(1,), verbatim=True),
    Q("after_text", steps=(1,), verbatim=True),
    Q("more_acts", steps=(1,)),
    Q("number", steps=(1,), reread=8),
    Q("notice", steps=(1,), guide="s01_notice", reread=3),
    Q("proceed", steps=(1,)),
    Q("stop_reason", steps=(1,), verbatim=True),
    Q("vehicle", asked=False, verbatim=True),  # 묻는 곳이 없다(문구와 읽기 가지만 남음)
)
