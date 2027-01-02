"""로컬 API 경로: 저장소가 깨졌거나 처음 쓰는 PC에서 로그인 전에 쓰는 복구(2027-01-02).

저장소가 멀쩡하면 모두 막힌다(ctx.recovering이 세션을 요구한다). 백업을 여는 데는 언제나 백업 당시 비밀번호나 답이 필요하다.
"""
from __future__ import annotations

from fastapi import Request

from ..backup import recovery
from ..domain.errors import ApiError
from .reply import _ok
from .schemas import Unlock, check


def register(app, ctx) -> None:
    def outside(request: Request) -> None:
        """저장소가 멀쩡하면 로그인 전에는 쓸 수 없다."""
        if not ctx.state.can_recover():
            ctx.session(request)

    ctx.recovering = outside

    @app.get("/v1/recovery")
    async def recovery_view(request: Request):
        outside(request)
        rows = await ctx.off(recovery.backups, ctx.settings.backups_dir)
        return _ok({"vault": ctx.state.vault(), "backups": rows}, request.state.rid)

    @app.post("/v1/recovery/reopen")
    async def recovery_reopen(request: Request):
        outside(request)
        b = check(await ctx.body_of(request), Unlock)

        def work():
            sid = ctx.state.reopen(b.get("password", ""))
            ctx.after_unlock(sid)
            return sid
        return _ok({"session": await ctx.off(work)}, request.state.rid)

    @app.post("/v1/recovery/start-over")
    async def recovery_start_over(request: Request):
        outside(request)
        if (await ctx.body_of(request)).get("ack") is not True:
            raise ApiError(422, "ACK_REQUIRED", "새로 시작한다는 확인이 필요해요.")
        return _ok({"folder": await ctx.off(ctx.state.start_over)}, request.state.rid)
