"""로컬 API 경로: 업데이트(서명된 오프라인 자료 패키지).

api/app.py의 create_app에서 나눈 조각(2026-12-15 구조 정리, 동작 변경 없음).
ctx는 create_app이 만든 공용 상태(설정·잠금 해제 상태·지금 AI·요청 도우미)다.
"""
from __future__ import annotations

from ..backup import service as backup_svc
from ..updates import service as update_svc
from fastapi import Request
from .reply import _ok


def register(app, ctx) -> None:
    # ---------- 업데이트(서명된 오프라인 자료 패키지) ----------
    @app.post("/v1/updates/inspect")
    async def update_inspect(request: Request):
        ov = ctx.session(request)
        b = await ctx.body_of(request)
        p = ctx._import_path(b, ".daup", ctx.settings.data_dir / "updates")
        return _ok(await ctx.off(update_svc.inspect, ov.db, p, ctx.settings.is_development), request.state.rid)

    @app.post("/v1/updates/commit")
    async def update_commit(request: Request):
        ov = ctx.session(request)
        b = await ctx.body_of(request)

        def run():
            res = update_svc.commit(ov.db, str(b.get("inspect_token", "")),
                                    lambda: backup_svc.backup_and_prune(ov.db, ctx.state.header, ov.keys, ctx.settings.blobs_dir, ctx.settings.backups_dir, "pre_update"))
            st = ctx._sync_index(ov.db)  # 바뀐 조문·교재의 검색 색인을 뒤에서 보충한다
            return {**res, "index_sync": bool(st)}, None
        return await ctx.idem_off(request, ov, "updates.commit", b, run)
