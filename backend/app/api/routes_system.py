"""로컬 API 경로: PC 점검(권장 사양 안내).

api/app.py의 create_app에서 나눈 조각(2026-12-15 구조 정리, 동작 변경 없음).
ctx는 create_app이 만든 공용 상태(설정·잠금 해제 상태·지금 AI·요청 도우미)다.
"""
from __future__ import annotations

import logging
import sys
import time
from pathlib import Path

from ..domain.errors import ApiError
from ..services import diagnostics
from ..services import system
from ..updates.service import APP_VERSION
from fastapi import Request
from starlette.concurrency import run_in_threadpool
from .app import _ok
from . import schemas

log = logging.getLogger("da")
MAX_CLIENT_ERRORS = 100  # 한 번 켠 동안 적는 화면 오류 수


def register(app, ctx) -> None:
    # ---------- PC 점검(권장 사양 안내) ----------
    @app.get("/v1/system/check")
    async def system_check(request: Request):
        st = ctx.adapter.status()
        d = system.check(ctx.settings.data_dir, {"available": st.available, "kind": st.kind, "build_id": st.build_id, "reason": st.reason})
        from ..inference import explainer  # noqa: PLC0415
        from ..retrieval import rerank, semantic  # noqa: PLC0415
        ex, sem = await run_in_threadpool(explainer.get), await run_in_threadpool(semantic.get)  # 첫 호출은 모델 파일 확인값 계산(수 초)
        rr = await run_in_threadpool(rerank.get)
        from ..dialogue import morph  # noqa: PLC0415
        mo = await run_in_threadpool(morph.available)  # 처음이면 분석기를 올린다(약 1.6초)
        d["models"] = [
            {"key": "explain", "label": "AI 설명(A.X 4.0 Light)", "available": ex is not None and not ctx.ai_off,
             "note": "설정에서 AI 사용을 꺼 두었어요. 규정 질문에 원문만 보여요." if ctx.ai_off
                     else None if ex is not None else "모델 묶음이 없거나 확인값이 맞지 않아요. 규정 질문에 원문과 강조만 보여요."},
            {"key": "semantic", "label": "의미 검색(e5)", "available": sem is not None,
             "note": ("낱말 검색만 써요." if sem is None else
                      f"바뀐 자료의 검색 색인을 보충하고 있어요(남은 조각 {ctx._semantic.sync_state()['pending']}개). 끝날 때까지 새 내용은 낱말로만 찾아요."
                      if ctx._semantic.sync_state()["running"] and ctx._semantic.sync_state()["pending"] else None)},
            {"key": "rerank", "label": "근거 재정렬", "available": rr is not None,
             "note": None if rr is not None else "찾은 조문을 다시 줄 세우지 않고 검색 순서대로 보여요."},
            {"key": "morph", "label": "형태소 분석(Kiwi)", "available": mo,
             "note": None if mo else "분석기를 불러오지 못했어요. 말을 마디로 나눠 읽지 못해 AI에게 더 자주 묻고 답이 느려질 수 있어요."},
        ]
        return _ok(d, request.state.rid)

    # ---------- 화면 오류 기록·진단 정보(2026-12-17 점검) ----------
    reported = {"n": 0}

    @app.post("/v1/system/client-error")
    async def client_error(request: Request):
        """화면에서 난 오류의 종류와 코드 위치를 로그에 남긴다(잠긴 화면에서도 남길 수 있게 로그인은 보지 않음)."""
        b = await ctx.body_of(request)
        schemas.check(b, schemas.ClientError)
        reported["n"] += 1
        if reported["n"] <= MAX_CLIENT_ERRORS:  # 되풀이되는 오류가 로그를 채우지 않게
            log.info("화면 오류 [%s] %s 화면=%s 위치=%s", b["source"], b["name"], b["screen"] or "-", " < ".join(b["where"]) or "-")
        return _ok({"logged": reported["n"] <= MAX_CLIENT_ERRORS}, request.state.rid)

    @app.get("/v1/system/diagnostics")
    async def diagnostics_preview(request: Request):
        ov = ctx.session(request)
        st = ctx.adapter.status()
        ai = {"available": st.available, "kind": st.kind, "build_id": st.build_id, "reason": st.reason}

        def run():
            return diagnostics.preview(ctx.settings.data_dir, system.check(ctx.settings.data_dir, ai),
                                       {"백엔드 판": APP_VERSION, "실행 구성": ctx.settings.profile, "Python": sys.version.split()[0],
                                        "저장소 판": ov.db.schema_version, "SQLCipher": ov.db.cipher_version()})
        return _ok(await ctx.off(run), request.state.rid)

    @app.get("/v1/internal/system/diagnostics-name")
    async def diagnostics_name(request: Request):
        """main 전용: 저장 대화상자의 기본 파일 이름."""
        ctx.session(request)
        return _ok({"file_name": diagnostics.file_name(), "case_folder": None}, request.state.rid)

    @app.post("/v1/system/diagnostics")
    async def diagnostics_save(request: Request):
        ctx.session(request)
        b = await ctx.body_of(request)
        schemas.check(b, schemas.CapabilityExport)
        if b.get("capability_id"):
            cap = ctx.capabilities.get(b["capability_id"])
            if not cap or cap["expires"] < time.time() or cap["kind"] != "export_file":
                raise ApiError(409, "CAPABILITY_EXPIRED", "저장 위치를 다시 선택해 주세요.")
            dest = Path(cap["path"])
        elif ctx.settings.is_development:
            dest = ctx.settings.exports_dir / diagnostics.file_name()
        else:
            raise ApiError(400, "CAPABILITY_REQUIRED", "저장 위치를 먼저 선택해 주세요.")
        return _ok(await ctx.off(diagnostics.save, b.get("diagnostic_id"), dest), request.state.rid)
