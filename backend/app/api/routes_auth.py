"""로컬 API 경로: 상태·인증.

api/app.py의 create_app에서 나눈 조각(2026-12-15 구조 정리, 동작 변경 없음).
ctx는 create_app이 만든 공용 상태(설정·잠금 해제 상태·지금 AI·요청 도우미)다.
"""
from __future__ import annotations

from fastapi import Request
from ..dialogue import turn_guard
from .reply import _ok
from .schemas import QuestionsSet, Unlock, check


def register(app, ctx) -> None:
    # ---------- 상태·인증 ----------
    @app.get("/health")
    async def health(request: Request):
        return _ok({"status": "ok"}, request.state.rid)

    @app.get("/v1/auth/status")
    async def auth_status(request: Request):
        st = ctx.adapter.status()
        return _ok({**ctx.state.status(), "ai": {"available": st.available, "kind": st.kind, "build_id": st.build_id, "reason": st.reason}},
                   request.state.rid)

    @app.post("/v1/auth/setup")
    async def auth_setup(request: Request):
        b = await ctx.body_of(request)
        # 복구키는 만들지 않는다. 본인 확인 질문 3개와 답(답은 저장하지 않음, 2026-12-05 사용자 결정).
        sid = await ctx.off(lambda: opened(ctx.state.setup(b.get("password", ""), b.get("questions"))))
        return _ok({"session": sid}, request.state.rid, status=201)

    def opened(sid: str) -> str:
        ctx.after_unlock(sid)
        return sid

    @app.post("/v1/auth/unlock")
    async def auth_unlock(request: Request):
        b = check(await ctx.body_of(request), Unlock)
        sid = await ctx.off(lambda: opened(ctx.state.unlock(b.get("password", ""))))
        return _ok({"session": sid}, request.state.rid)

    @app.post("/v1/auth/lock")
    async def auth_lock(request: Request):
        def work():
            turn_guard.settle()  # 처리 중인 대화를 멈추거나 끝낸 뒤 닫는다(끝내지 못하면 다음에 잠금을 풀 때 되돌린다)
            ctx.before_lock()
            ctx.state.lock()
        await ctx.off(work)
        return _ok({"locked": True}, request.state.rid)

    @app.post("/v1/auth/recover")
    async def auth_recover(request: Request):
        b = await ctx.body_of(request)
        sid = await ctx.off(lambda: opened(ctx.state.recover(b.get("recovery_key", ""), b.get("new_password", ""))))  # 예전 저장소(복구키)용
        return _ok({"session": sid, "need_questions": ctx.state.header.recovery_method() != "questions"}, request.state.rid)

    @app.get("/v1/auth/recover/questions")
    async def auth_recover_questions(request: Request):
        return _ok({"questions": ctx.state.recovery_questions()}, request.state.rid)

    @app.post("/v1/auth/recover/verify")
    async def auth_recover_verify(request: Request):
        b = await ctx.body_of(request)
        return _ok({"reset_token": await ctx.off(ctx.state.verify_answers, b.get("answers"))}, request.state.rid)

    @app.post("/v1/auth/recover/reset")
    async def auth_recover_reset(request: Request):
        b = await ctx.body_of(request)
        sid = await ctx.off(lambda: opened(ctx.state.reset_password(b.get("reset_token", ""), b.get("new_password", ""))))
        return _ok({"session": sid}, request.state.rid)

    @app.get("/v1/auth/questions")
    async def auth_questions(request: Request):
        ctx.session(request)
        return _ok({"questions": ctx.state.header.questions(), "recovery_method": ctx.state.header.recovery_method()}, request.state.rid)

    @app.post("/v1/auth/questions")
    async def auth_questions_set(request: Request):
        ctx.session(request)
        b = check(await ctx.body_of(request), QuestionsSet)
        await ctx.off(ctx.state.set_questions, b.get("current_password", ""), b.get("questions"))
        return _ok({"changed": True, "notice": "이전 백업은 백업 당시 비밀번호나 당시 본인 확인 답으로 복원합니다."}, request.state.rid)

    @app.post("/v1/auth/change-password")
    async def auth_change(request: Request):
        ctx.session(request)
        b = await ctx.body_of(request)
        await ctx.off(ctx.state.change_password, b.get("current_password", ""), b.get("new_password", ""))
        return _ok({"changed": True, "notice": "이전 백업은 백업 당시 비밀번호나 당시 본인 확인 답으로 복원합니다."}, request.state.rid)
