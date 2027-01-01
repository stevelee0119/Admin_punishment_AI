"""비위 유형 판정 보조(감사 6.2-2, 2026-12-12 사용자 결정 '고쳐서 다시 잰다').

규칙(`concrete.kind`·신체 접촉 꼴)이 행위에서 요소 질문 틀이 있는 유형을 하나도 찾지 못했을 때만 AI가 유형을 고른다.
- AI는 갈래 이름만 낸다. 코드는 요소 질문 틀이 있는 7갈래만 받는다. (근거 구절을 함께 내게 해 원문과 대조하는 안은 실측에서
  모델이 근거를 바꿔 쓰거나 지시문의 정의를 옮겨 적어 맞는 판정까지 버려(개발 재현율 0.46) 쓰지 않는다.)
- AI가 고른 유형은 **어떤 질문을 할지 고르는 데만** 쓴다(plan). 값을 자동으로 읽는 데(예: 근무지 이탈의 두 시각을 이탈 시작·종료로)
  쓰지 않는다 — 오탐이어도 잘못된 사실이 저장되지 않고 질문 하나가 더 나올 뿐이다. 질문에는 AI 판단임을 밝히고 '해당 없음'으로 물린다.
- 1회차 실측(docs/eval/2026-12-12-AI역할확대-실측): 봉인 재현율 0.32 → 0.92, 오탐은 '자리를 지킨 채 한 다른 잘못'을 근무지 이탈로,
  '몸에 닿지 않은 위협 동작'을 폭행으로 본 것 — 갈래 정의를 좁혔다.
"""
from __future__ import annotations

import re
from typing import Callable

from . import trace as TR

FRAMED = ("violence", "absence", "drunk_driving", "security", "contact", "gambling", "forgery")
NAMES = {
    "폭행": "violence", "근무지이탈": "absence", "음주운전": "drunk_driving", "보안위반": "security", "신체접촉": "contact",
    "도박": "gambling", "문서위변조": "forgery", "언어": "speech", "협박": "threat", "괴롭힘": "abuse", "재물": "property", "기타": "other",
}
LABEL = {"violence": "폭행", "absence": "근무지 이탈", "drunk_driving": "음주운전", "security": "보안 위반", "contact": "신체 접촉",
         "gambling": "도박", "forgery": "문서 위·변조"}

SYSTEM = """너는 군 징계업무 담당자가 말한 비위 행위 한 건을 읽고, 그 행위의 갈래를 고른다.

갈래(해당하는 것을 모두):
- 폭행: 사람의 몸에 유형력을 씀 — 몸에 닿았거나(때림·밀침·발로 참·사람에게 던진 물건이 맞음), 몸에 고통을 주는 자세·동작을 시킴(엎드려뻗쳐·머리 박기 같은 얼차려). 몸에 닿지 않은 위협 동작은 폭행이 아니라 협박.
- 근무지이탈: 근무지나 근무 장소를 허락 없이 떠남, 무단 외출, 늦은 출근·복귀. 자리를 지킨 채 한 다른 잘못(근무 중 잠·게임·허위 보고)은 근무지이탈이 아니라 기타.
- 음주운전: 술을 마시고 차량·오토바이 등을 운전함
- 보안위반: 군사 자료·비밀·보안 구역 관련 위반(무단 촬영·반출·유출·분실·비인가 기기)
- 신체접촉: 원치 않는 신체 접촉
- 도박: 돈이나 재물을 건 도박
- 문서위변조: 문서를 거짓으로 만들거나 고침(서류의 날짜·숫자를 고침 포함)
- 언어: 말로 한 비위(욕설·모욕·비하·성적 발언)
- 협박: 겁을 주는 말·행동
- 괴롭힘: 지위를 이용한 부당한 지시·사적 심부름·따돌림·강요(몸에 고통을 주지 않는 것)
- 재물: 절도·횡령·사기·금품 수수·부정 수령
- 기타: 위 어디에도 맞지 않는 비위

비위 행위가 아니면 빈 목록.
설명 없이 JSON 하나만 출력한다: {"갈래": ["..."]}"""

Asker = Callable[[str], "list[str] | None"]


def _squash(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def pick(raw: dict | None, text: str) -> list[str]:  # noqa: ARG001 — text는 호출 꼴을 맞추려고 둔다
    """AI 답에서 받을 유형만: 목록에 있는 이름(띄어쓰기 무시) 중 요소 질문 틀이 있는 7갈래. 순서는 AI 답 순서."""
    if not isinstance(raw, dict):
        return []
    rows = raw.get("갈래")
    if not isinstance(rows, list):
        return []
    out: list[str] = []
    for r in rows:
        name = r.get("이름") if isinstance(r, dict) else r
        code = NAMES.get(_squash(str(name or "")))
        if code in FRAMED and code not in out:
            out.append(code)
    return out


def ask_with(complete_json, text: str) -> list[str] | None:
    """AI에게 묻는다. 호출이 실패하면 None(규칙 결과대로 둔다)."""
    try:
        raw = complete_json(SYSTEM, "행위: " + text + "\n답:", {"required": ["갈래"]}, 200)
    except Exception:  # noqa: BLE001 — 모델 오류·대기 상한 초과는 규칙 결과로
        TR.dropped("kinds", "호출 실패")
        return None
    return pick(raw, text)
