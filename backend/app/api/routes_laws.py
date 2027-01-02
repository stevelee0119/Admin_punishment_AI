"""로컬 API 경로: 법령·서식.

api/app.py의 create_app에서 나눈 조각(2026-12-15 구조 정리, 동작 변경 없음).
ctx는 create_app이 만든 공용 상태(설정·잠금 해제 상태·지금 AI·요청 도우미)다.
"""
from __future__ import annotations

from ..retrieval import knowledge, relies
from fastapi import Request
from starlette.concurrency import run_in_threadpool
import json
from .reply import _ok
from ..retrieval import terms


def register(app, ctx) -> None:
    # ---------- 법령·서식 ----------
    @app.get("/v1/knowledge/law-status")
    async def law_status(request: Request):
        """법령 자료만 먼저 바뀌어 이 프로그램의 기준·안내가 확인하지 못한 조문(없으면 빈 목록)."""
        ov = ctx.session(request)
        gone = await ctx.off(relies.changed, ov.db)
        return _ok({"changed": [{"id": i, "name": n} for i, us in gone.items() for n in relies.names(ov.db, [i + u for u in us])]}, request.state.rid)

    @app.get("/v1/knowledge/documents")
    async def kn_docs(request: Request):
        ov = ctx.session(request)
        return _ok(knowledge.list_documents(ov.db), request.state.rid)

    @app.get("/v1/knowledge/search")
    async def kn_search(request: Request):
        ov = ctx.session(request)
        qp = request.query_params
        # scope=browse: 법령·서식 화면 검색(참고 자료인 편람·통계·도로교통법은 빼고 찾음, 2026-12-02 사용자 의견)
        exclude = knowledge.SEARCH_HIDDEN if qp.get("scope") == "browse" else ()
        return _ok(await ctx.off(lambda: knowledge.search(ov.db, qp.get("q", ""), qp.get("doc_id") or None, qp.get("effective_date") or None,
                                                      exclude=exclude)), request.state.rid)

    @app.get("/v1/knowledge/terms")
    async def kn_terms(request: Request):
        ctx.session(request)
        return _ok(terms.hints(request.query_params.get("q", "")[:100]), request.state.rid)

    @app.get("/v1/knowledge/documents/{doc_id}/articles")
    async def kn_toc(request: Request, doc_id: str):
        ov = ctx.session(request)
        return _ok(knowledge.list_articles(ov.db, doc_id, request.query_params.get("full") == "1"), request.state.rid)

    @app.get("/v1/knowledge/forms/{form_id:path}/layout")
    async def kn_form_layout(request: Request, form_id: str):
        ctx.session(request)
        return _ok(await run_in_threadpool(knowledge.form_layout, form_id), request.state.rid)

    @app.get("/v1/knowledge/forms/{form_id:path}/pdf")
    async def kn_form_pdf(request: Request, form_id: str):
        ctx.session(request)
        return _ok(await run_in_threadpool(knowledge.form_pdf, form_id), request.state.rid)

    @app.get("/v1/knowledge/articles/{article_id:path}")
    async def kn_article(request: Request, article_id: str):
        ov = ctx.session(request)
        return _ok(knowledge.get_article(ov.db, article_id), request.state.rid)

    @app.get("/v1/knowledge/forms")
    async def kn_forms(request: Request):
        ov = ctx.session(request)
        mapping = json.loads(knowledge.FORM_CANDIDATES.read_text("utf-8")) if knowledge.FORM_CANDIDATES.exists() else {"candidates": []}
        return _ok({"attachments": knowledge.list_attachments(ov.db), "mapping": mapping}, request.state.rid)
