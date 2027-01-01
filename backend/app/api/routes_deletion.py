"""로컬 API 경로: 사건 삭제(종결과 분리, §12.6).

api/app.py의 create_app에서 나눈 조각(2026-12-15 구조 정리, 동작 변경 없음).
ctx는 create_app이 만든 공용 상태(설정·잠금 해제 상태·지금 AI·요청 도우미)다.
"""
from __future__ import annotations

from ..services import deletion
from fastapi import Request
from .reply import _ok
from . import schemas


def register(app, ctx) -> None:
    # ---------- 사건 삭제(종결과 분리, §12.6) ----------
    @app.post("/v1/cases/{case_id}/deletion-preview")
    async def deletion_preview(request: Request, case_id: str):
        ov = ctx.session(request)
        return _ok(deletion.preview(ov.db, case_id), request.state.rid)

    @app.post("/v1/cases/{case_id}/delete")
    async def case_delete(request: Request, case_id: str):
        ov = ctx.session(request)
        b = await ctx.body_of(request)

        def run():
            return deletion.delete(ov.db, ctx.settings.data_dir, ctx.settings.blobs_dir, case_id, b), None
        return ctx.idem(request, ov, "cases.delete", b, run)

    @app.post("/v1/case-deletions/preview")
    async def deletion_preview_many(request: Request):
        ov = ctx.session(request)
        b = await ctx.body_of(request)
        schemas.check(b, schemas.DeletionPreview)  # 값 종류 검사(틀리면 400)
        return _ok(deletion.preview_many(ov.db, b.get("case_ids")), request.state.rid)

    @app.post("/v1/case-deletions")
    async def case_delete_many(request: Request):
        ov = ctx.session(request)
        b = await ctx.body_of(request)

        def run():
            return deletion.delete_many(ov.db, ctx.settings.data_dir, ctx.settings.blobs_dir, b), None
        return ctx.idem(request, ov, "cases.deleteMany", b, run)
