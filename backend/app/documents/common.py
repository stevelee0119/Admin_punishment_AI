"""서식 채움 함수가 함께 쓰는 도우미: 빠진 항목, 칸·설정 값, 날짜 표기, 부대 이름·징계권자."""
from __future__ import annotations

import re

from ..domain.casefields import case_value
from ..domain.util import known as v


_SUBJECT_LABEL = {"unit": "소속", "position": "직책", "rank": "계급", "name": "성명", "service_number": "군번"}


class Missing:
    def __init__(self):
        self.items: list[dict] = []

    def need(self, path: str, label: str, val):
        """값이 없으면 빠진 항목에 올리고 빈 문자열을 돌려준다(서식에는 아무 표시도 넣지 않는다)."""
        if val in (None, "", []):
            self.items.append({"path": path, "label": label})
            return ""
        return val

    def subject(self, case, *keys: str) -> list:
        """징계혐의자 칸들(빠지면 말한 순서대로 빠진 항목에 올린다)."""
        return [self.need(f"/subject/{k}", _SUBJECT_LABEL[k], v(case["subject"].get(k))) for k in keys]


def _fmt_date(d: str | None) -> str | None:
    if not d:
        return None
    y, m, dd = d.split("-")
    return f"{y}. {int(m)}. {int(dd)}."


def _join(*parts) -> str:
    return " ".join(p for p in parts if p)


def _set(case, k):
    return case.get("settings", {}).get(k)


def approval_line(case) -> list[str] | None:
    """설정 › 부대 정보의 결재권자 직책(징계간사부터 징계권자 순). 없으면 서식 결재칸 그대로.
    쉼표로만 나눈다: 직책 이름에 '/'·'·'가 들어가는 경우가 있다('징계/행정심판과장', 2026-12-12 사용자 요청)."""
    raw = _set(case, "approval.line") or ""
    parts = [x.strip() for x in re.split(r"[,，]", raw) if x.strip()]
    return parts or None


# 각 군 참모총장 → 그 군 본부(2026-12-06 사용자 요청: '참모총장' → '육군본부'). 군 이름이 없으면 육군.
_CHIEF = re.compile(r"^(육군|해군|공군)?\s*참모총장$")
_STAFF = re.compile(r"(?:차장|(?<!본)부장|과장|실장|처장|국장|참모장|계장|팀장)$")


def unit_of(case) -> str | None:
    """문서 하단·위원회 이름에 쓸 부대 이름(2026-12-06 사용자 결정): 설정 › 부대 정보의 부대명이 기준.
    부대명이 없을 때만 징계권자 직위에서 만든다(command_unit, 지휘관 직위만)."""
    return _set(case, "unit.name") or command_unit(case_value(case, "authority_title") or authority(case)["title"])


def command_unit(title: str | None) -> str | None:
    """징계권자 직위 → 지휘하는 부대 이름(문서 하단 중앙, 2026-12-03·12-06 사용자 요청).
    '본부근무대장' → '본부근무대', '3대대 8중대장' → '3대대 8중대', '참모총장' → '육군본부'('해군참모총장' → '해군본부'),
    '○○사령관' → '○○사령부'. 그 밖의 직위(끝이 '장'·'사령관'이 아닌 것)는 추정하지 않는다."""
    t = re.sub(r"\s+", " ", (title or "").strip())
    if _STAFF.search(t):
        return None  # 지휘관이 아닌 직위('참모차장' → '참모차'가 되던 오류, 2026-12-06): 짐작하지 않고 부대 정보를 쓴다
    m = _CHIEF.match(t)
    if m:
        return (m.group(1) or "육군") + "본부"
    if len(t) > 3 and t.endswith("사령관"):
        return t[:-1] + "부"
    if len(t) < 2 or not t.endswith("장"):
        return None
    return t[:-1].rstrip() or None


def authority(case) -> dict:
    return {k: _set(case, "authority." + k) or "" for k in ("title", "rank", "name")}


def duty_word(case) -> str | None:
    """개요 '000의무 등을 위반한'의 000 자리(예: 품위유지의무위반(기타) → 품위유지). '의무 등'은 서식 고정 문구다."""
    for a in case["acts"]:
        cat = v(a["fields"].get("charge_category")) or ""
        m = re.match(r"^(.+?)의무", cat)
        if m:
            return m.group(1)
    return None
