"""질문 자료형과 칸 값 읽기 — 대화 모듈의 바탕(2026-12-27 질문 단위 재편에서 plan.py에서 내림).

읽기 도우미(engine_read·revise 등)와 질문 정의(questions/)가 함께 쓰므로 그 아래에 둔다. plan이 이 이름들을 그대로 다시 내보낸다.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..domain.util import known


@dataclass
class Question:
    slot: str
    text: str
    why: str | None = None
    act_id: str | None = None


def _cell(d: dict, k: str) -> dict:
    return d.get(k) or {}


def rec(d: dict, k: str) -> bool:
    return bool(_cell(d, k))


def val(d: dict, k: str):
    return known(_cell(d, k))


def material_date_names(case: dict) -> dict[str, str]:
    """자료마다의 작성일 칸 → 알림에 쓸 이름('피해자 A 진술서 작성일')."""
    return {f"/materials/{m['id']}/made_date": f"{val(m['fields'], 'name')} 작성일" for m in case["materials"] if val(m["fields"], "name")}
