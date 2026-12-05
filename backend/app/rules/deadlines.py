"""출석통지서 도달 기한 계산 하나(2026-12-05 코드 점검: 규칙·대화·기한 표가 따로 계산해 기준이 달랐음).

기한 = 위원회 개최 일시 − 3일(군인 징계령 제9조제1항, 사용자 결정 2026-12-05). 개최 일시는 실제 개최 일시가 기록되어 있으면
그 값을, 없으면 개최 예정 일시를 쓴다. 기한 날짜를 새로 만들어 저장하지 않고, 기록한 값으로 그때그때 계산한다.
"""
from __future__ import annotations

from datetime import datetime, timedelta

DAYS = 3
# 받은 일시를 비교하는 문서: (사건 칸, 이름). 3일 기준 조문은 출석통지서에만 있다.
DOCS = (("attend_received_at", "출석통지서"), ("notice_received_at", "요구 고지서"))


def _known(case: dict, key: str):
    c = (case.get("case_fields") or {}).get(key) or {}
    return c.get("value") if c.get("knowledge_state") == "known" else None


def parse(v) -> datetime | None:
    """'YYYY-MM-DD HH:MM'만 일시로 본다(시각이 없는 값은 기한 비교에 쓰지 않음)."""
    try:
        return datetime.strptime(str(v)[:16], "%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return None


def hearing_at(case: dict) -> datetime | None:
    return parse(_known(case, "hearing_held_at")) or parse(_known(case, "hearing_datetime"))


def due(case: dict) -> datetime | None:
    h = hearing_at(case)
    return h - timedelta(days=DAYS) if h else None


def late_docs(case: dict) -> list[tuple[str, str, datetime]]:
    """기한보다 늦게 받은 문서: [(사건 칸, 이름, 받은 일시)]."""
    d = due(case)
    if not d:
        return []
    out = []
    for key, label in DOCS:
        got = parse(_known(case, key))
        if got and got > d:
            out.append((key, label, got))
    return out


def attend_late(case: dict) -> bool:
    return any(k == "attend_received_at" for k, _l, _g in late_docs(case))
