"""출석통지서 도달 기한 계산 하나(2026-12-05 코드 점검: 규칙·대화·기한 표가 따로 계산해 기준이 달랐음).

기한 = 개최일과 도달일을 모두 빼고 그 사이에 온전한 3일이 남는 마지막 날의 끝(군인 징계령 제9조제1항, 사용자 결정 2026-12-31 —
'개최 일시 − 72시간'(12-05)을 대신함). 근거: 법제처 21-0074(행정기본법 제6조제1항에 따라 민법 준용 — 초일 불산입 제157조, 말일 종료
제159조, 토요일·공휴일도 기간에 셈)를 개최일부터 거꾸로 적용. 예: 12. 10. 개최 → 12. 9.·8.·7.을 빼고 12. 6.까지.
개최 일시는 실제 개최 일시가 기록되어 있으면 그 값을, 없으면 개최 예정 일시를 쓴다. 기한 날짜를 새로 만들어 저장하지 않고,
기록한 값으로 그때그때 계산한다.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from ..domain.util import known

DAYS = 3
# 받은 일시를 비교하는 문서: (사건 칸, 이름). 3일 기준 조문은 출석통지서에만 있다.
DOCS = (("attend_received_at", "출석통지서"), ("notice_received_at", "요구 고지서"))


def _known(case: dict, key: str):
    return known((case.get("case_fields") or {}).get(key))


def parse(v) -> datetime | None:
    """'YYYY-MM-DD HH:MM'만 일시로 본다(시각이 없는 값은 기한 비교에 쓰지 않음)."""
    try:
        return datetime.strptime(str(v)[:16], "%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return None


def hearing_at(case: dict) -> datetime | None:
    return parse(_known(case, "hearing_held_at")) or parse(_known(case, "hearing_datetime"))


def last_day(case: dict) -> date | None:
    """이 날이 끝날 때까지 도달하면 된다."""
    h = hearing_at(case)
    return h.date() - timedelta(days=DAYS + 1) if h else None


def late_docs(case: dict) -> list[tuple[str, str, datetime]]:
    """기한보다 늦게 받은 문서: [(사건 칸, 이름, 받은 일시)]."""
    d = last_day(case)
    if not d:
        return []
    out = []
    for key, label in DOCS:
        got = parse(_known(case, key))
        if got and got.date() > d:
            out.append((key, label, got))
    return out


def attend_late(case: dict) -> bool:
    return any(k == "attend_received_at" for k, _l, _g in late_docs(case))
