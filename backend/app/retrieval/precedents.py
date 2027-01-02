"""단계별 참고 판례(2026-12-04 사용자 제공 정리).

- 자료 묶음의 `packages/content/precedents/precedents.json`(자료 업데이트로 바뀐다). 판결 원문이 아니라 사용자가 정리한 요지·의미다.
- 해당 단계 화면의 근거 탭에만 '참고 판례 · 이 사건 판단 아님'으로 보여 준다.
- 자동 판정·규칙·AI 설명 근거로 쓰지 않는다(review_state는 needs_confirmation 그대로).
"""
from __future__ import annotations

from ..repositories.db import Database
from . import content_docs

LABEL = "참고 판례 · 이 사건 판단 아님"


def notice(db: Database) -> str:
    return content_docs.load(db, "precedents").get("notice", "")


def all_precedents(db: Database) -> list[dict]:
    return content_docs.load(db, "precedents")["precedents"]


def for_step(db: Database, step: int) -> list[dict]:
    """그 단계에 걸린 판례(대법원 → 하급심 → 참고 순, 같은 종류는 선고일 순서 그대로)."""
    order = {"대법원": 0, "하급심": 1, "참고": 2}
    hits = [p for p in all_precedents(db) if step in (p.get("steps") or [])]
    return sorted(hits, key=lambda p: order.get(p.get("kind"), 3))


MAX_IN_ANSWER = 3


def _norm(s: str) -> str:
    return "".join(s.split())


def for_question(db: Database, question: str, sources: list[dict] | None = None, limit: int = MAX_IN_ANSWER) -> list[dict]:
    """규정 질문 답변에 붙일 참고 판례(2026-12-04 사용자 요청).

    질문에 판례 쟁점 낱말(keywords)이 하나 이상 있어야 붙인다. 찾은 근거 조문과 판례의 관련 조문이 겹치면 앞에 둔다.
    AI 강조·설명의 근거(sources)에는 넣지 않는다(판례 요지는 사용자 정리이지 원문이 아님).
    """
    q = _norm(question)
    ids = {s.get("id") for s in (sources or [])}
    scored = []
    for i, p in enumerate(all_precedents(db)):
        hits = sum(1 for k in p.get("keywords") or [] if _norm(k) in q)
        if not hits:
            continue
        overlap = 1 if ids & set(p.get("article_ids") or []) else 0
        order = {"대법원": 0, "하급심": 1, "참고": 2}.get(p.get("kind"), 3)
        scored.append((-(hits + overlap), order, i, p))
    return [p for *_, p in sorted(scored, key=lambda t: t[:3])][:limit]
