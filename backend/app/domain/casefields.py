"""사건 정보에서 바로 읽는 값: 사건 칸, 행위 일자, 피해자, 기준 처분(규칙·대화·문서·안내가 함께 쓴다)."""
from __future__ import annotations

from .util import known


def case_value(case: dict, key: str):
    """사건 칸의 확인된 값(모름·해당 없음이면 None)."""
    return known((case.get("case_fields") or {}).get(key))


def final_kind(case: dict) -> str | None:
    """7단계 조건의 기준 처분: 최종 조치(감경 뒤)가 있으면 그것, 없으면 위원회 의결 결과."""
    return case_value(case, "final_disposition") or case_value(case, "decision_disposition")


def victims(case: dict) -> list[dict]:
    """관련자 가운데 피해자로 적은 사람들."""
    return [p for p in case.get("parties") or [] if known(p["fields"].get("relation")) == "피해자"]


def act_day(act: dict | None) -> str | None:
    """행위의 확인된 일자(기간이면 시작일)."""
    f = act["fields"] if act else {}
    return known(f.get("date_exact")) or known(f.get("date_start"))


def schedule_victims(case: dict) -> list[dict]:
    """위원회 개최일시 안내를 신청한 피해자(훈령 제27조제1항, 3단계에서 기록)."""
    return [p for p in victims(case) if known(p["fields"].get("schedule_notice")) == "yes"]
