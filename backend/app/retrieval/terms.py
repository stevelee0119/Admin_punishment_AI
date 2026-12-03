"""구법 용어 안내(계획 4 Task 4).

- 출처가 확인된 대응만 둔다. 새 대응을 지어내지 않는다.
- 법적 내용이므로 review_state == "reviewed"일 때만 검색어를 넓힌다. 그 전에는 안내만 하고 '법무 검토 전'을 표시한다.
- 구법 용어와 현행 용어는 처분의 성격이 같다는 뜻이 아니다(안내 문구에 밝힌다).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

SOURCE = "군인사법 제57조제2항(현행) · 2020. 2. 4. 공포, 2020. 8. 5. 시행 개정"


@dataclass(frozen=True)
class Term:
    term: str
    current: str
    kind: str  # 구법
    note: str
    source: str
    review_state: str  # draft | under_review | reviewed | retired


TERMS: list[Term] = [
    Term("영창", "군기교육", "구법",
         "2020. 8. 5. 시행된 개정 군인사법으로 영창이 없어지고 군기교육이 생겼어요. 두 처분의 성격은 같지 않아요.", SOURCE, "under_review"),
    Term("휴가제한", "휴가단축", "구법",
         "같은 개정으로 병 징계의 휴가제한이 휴가단축으로 바뀌었어요.", SOURCE, "under_review"),
]


def hints(q: str) -> list[dict]:
    t = (q or "").replace(" ", "")
    return [asdict(x) for x in TERMS if x.term in t and x.review_state != "retired"]


def reviewed_expansions(q: str) -> list[tuple[str, str]]:
    """검토를 마친 대응만: (구법 용어, 현행 용어)."""
    t = (q or "").replace(" ", "")
    return [(x.term, x.current) for x in TERMS if x.term in t and x.review_state == "reviewed"]
