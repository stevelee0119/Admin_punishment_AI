"""로컬 API 경로: main 전용(renderer 허용 목록에 없음).

api/app.py의 create_app에서 나눈 조각(2026-12-15 구조 정리, 동작 변경 없음).
ctx는 create_app이 만든 공용 상태(설정·잠금 해제 상태·지금 AI·요청 도우미)다.
"""
from __future__ import annotations

from ..domain.errors import ApiError
from fastapi import Request
from pathlib import Path
import secrets
import time
from .reply import _ok


def register(app, ctx) -> None:
    # ---------- main 전용(renderer 허용 목록에 없음) ----------
    @app.post("/v1/internal/capabilities")
    async def cap_issue(request: Request):
        b = await ctx.body_of(request)
        p = Path(str(b.get("path", "")))
        kind = b.get("kind")
        (ctx.recovering if kind == "import_file" else ctx.session)(request)  # 백업 파일 고르기는 복구 화면(로그인 전)에서도 쓴다
        if kind == "export_dir":
            if not p.is_absolute() or not p.is_dir():
                raise ApiError(400, "BAD_CAPABILITY", "저장 위치가 올바르지 않습니다.")
        elif kind == "export_file":  # 저장 대화상자에서 고른 .hwpx 파일 경로(폴더는 있어야 함)
            if not p.is_absolute() or not p.parent.is_dir() or p.suffix.lower() != ".hwpx" or p.is_dir():
                raise ApiError(400, "BAD_CAPABILITY", "저장 위치가 올바르지 않습니다.")
        elif kind == "import_file":
            if not p.is_absolute() or not p.is_file() or p.suffix not in (".dabk", ".daup"):
                raise ApiError(400, "BAD_CAPABILITY", "선택한 파일이 올바르지 않습니다.")
        else:
            raise ApiError(400, "BAD_CAPABILITY", "지원하지 않는 요청입니다.")
        cid = secrets.token_urlsafe(16)
        ctx.capabilities[cid] = {"kind": kind, "path": str(p), "expires": time.time() + 600}
        return _ok({"capability_id": cid, "expires_in": 600}, request.state.rid)
