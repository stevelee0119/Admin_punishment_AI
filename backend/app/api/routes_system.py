"""로컬 API 경로: PC 점검(권장 사양 안내).

api/app.py의 create_app에서 나눈 조각(2026-12-15 구조 정리, 동작 변경 없음).
ctx는 create_app이 만든 공용 상태(설정·잠금 해제 상태·지금 AI·요청 도우미)다.
"""
from __future__ import annotations

from ..services import system
from fastapi import Request
from starlette.concurrency import run_in_threadpool
from .app import _ok


def register(app, ctx) -> None:
    # ---------- PC 점검(권장 사양 안내) ----------
    @app.get("/v1/system/check")
    async def system_check(request: Request):
        st = ctx.adapter.status()
        d = system.check(ctx.settings.data_dir, {"available": st.available, "kind": st.kind, "build_id": st.build_id, "reason": st.reason})
        from ..inference import explainer  # noqa: PLC0415
        from ..retrieval import semantic  # noqa: PLC0415
        ex, sem = await run_in_threadpool(explainer.get), await run_in_threadpool(semantic.get)  # 첫 호출은 모델 파일 확인값 계산(수 초)
        d["models"] = [
            {"key": "explain", "label": "AI 설명(A.X 4.0 Light)", "available": ex is not None,
             "note": None if ex is not None else "모델 묶음이 없거나 확인값이 맞지 않아요. 규정 질문에 원문과 강조만 보여요."},
            {"key": "semantic", "label": "의미 검색(e5)", "available": sem is not None,
             "note": ("낱말 검색만 써요." if sem is None else
                      f"바뀐 자료의 검색 색인을 보충하고 있어요(남은 조각 {ctx._semantic.sync_state()['pending']}개). 끝날 때까지 새 내용은 낱말로만 찾아요."
                      if ctx._semantic.sync_state()["running"] and ctx._semantic.sync_state()["pending"] else None)},
        ]
        return _ok(d, request.state.rid)
