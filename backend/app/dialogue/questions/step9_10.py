"""9단계(집행)·10단계(결과 정리)."""
from __future__ import annotations

from .spec import QuestionSpec as Q

SPECS = (
    Q("order", steps=(9,), guide="s09_order"),
    Q("order_date", steps=(9,), date_only="order_date"),
    Q("edu", steps=(9,), guide="s09_edu"),
    Q("edu_recipient", steps=(9,)),
    Q("remaining", steps=(10,)),
    Q("recipient_report", steps=(10,)),
    Q("report_date", steps=(10,), date_only="report_date"),
    Q("result_summary", steps=(10,), guide="s10_result"),
)
