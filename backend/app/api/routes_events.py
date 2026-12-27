"""로컬 API 경로: 사건 이벤트·표결·수신처 (C).

api/app.py의 create_app에서 나눈 조각(2026-12-15 구조 정리, 동작 변경 없음).
ctx는 create_app이 만든 공용 상태(설정·잠금 해제 상태·지금 AI·요청 도우미)다.
"""
from __future__ import annotations

from ..documents import service as doc_svc
from ..domain.errors import ApiError
from ..domain.errors import not_found
from ..domain.steps import IMPLEMENTED_STEPS
from ..domain.steps import STEPS
from ..domain.steps import STEP_MILESTONE
from ..retrieval import knowledge
from ..retrieval import precedents
from ..rules import engine
from ..services import advice
from ..services import cases as case_svc
from ..services import guide
from ..services import procedure
from ..workflow import transitions
from fastapi import Request
from pathlib import Path
import time
from .reply import _ok
from . import schemas
from ..documents import exports


def register(app, ctx) -> None:
    # ---------- 사건 이벤트·표결·수신처 (C) ----------
    @app.get("/v1/cases/{case_id}/events")
    async def events_list(request: Request, case_id: str):
        ov = ctx.session(request)
        return _ok(case_svc.list_events(ov.db, case_id), request.state.rid)

    @app.post("/v1/cases/{case_id}/events")
    async def events_add(request: Request, case_id: str):
        ov = ctx.session(request)
        b = await ctx.body_of(request)

        def run():
            res = case_svc.add_event(ov.db, case_id, b)
            return res, res["case_revision"]
        return ctx.idem(request, ov, "cases.event", b, run, status=201)

    @app.post("/v1/cases/{case_id}/steps/{step}/acknowledge")
    async def step_ack(request: Request, case_id: str, step: int):
        ov = ctx.session(request)
        b = await ctx.body_of(request)

        def run():
            rev = case_svc.acknowledge_review(ov.db, case_id, step, b.get("expected_revision"))
            return {"acknowledged": True}, rev
        return ctx.idem(request, ov, "steps.acknowledge", b, run)

    @app.post("/v1/cases/{case_id}/public-forms/{form_id}/export")
    async def public_form_export(request: Request, case_id: str, form_id: str):
        ov = ctx.session(request)
        b = await ctx.body_of(request)
        schemas.check(b, schemas.CapabilityExport)  # 값 종류 검사(틀리면 400)
        c = case_svc.get_case(ov.db, case_id)
        cap_id = b.get("capability_id")
        if cap_id:
            cap = ctx.capabilities.get(cap_id)
            if not cap or cap["expires"] < time.time():
                raise ApiError(409, "CAPABILITY_EXPIRED", "저장 위치를 다시 선택해 주세요.")
            dest = Path(cap["path"])
        elif ctx.settings.is_development:
            dest = ctx.settings.exports_dir
        else:
            raise ApiError(400, "CAPABILITY_REQUIRED", "저장 위치를 먼저 선택해 주세요.")
        return _ok(exports.export_public_form(ov.db, form_id, dest, c["internal_number"]), request.state.rid)

    @app.get("/v1/cases/{case_id}/steps/{step}")
    async def step_get(request: Request, case_id: str, step: int):
        ov = ctx.session(request)
        if step not in STEPS:
            raise not_found("단계")
        c = case_svc.get_case(ov.db, case_id)
        meta = STEPS[step]
        drafts = case_svc.get_drafts(ov.db, case_id, step)
        return _ok({
            "step": step, "code": meta["code"], "title": meta["title"], "questions": meta["questions"],
            "implemented": step in IMPLEMENTED_STEPS, "milestone": STEP_MILESTONE.get(step),
            "documents": doc_svc.list_for_case(ov.db, c, step, ctx.settings.is_development),
            "drafts": drafts,
            # 챗봇 대화 순서(StepIntro·GuidedQuestion). 건너뛴 보조 질문은 임시 입력(guide)에 둔다.
            "guide": guide.build(c, step, ((drafts.get("guide") or {}).get("content") or {}).get("skipped", []),
                                 ((drafts.get("guide") or {}).get("content") or {}).get("confirmed", [])),
            "briefing": {**(b := procedure.briefing(c, step)),
                         "tasks": [{**t, "sources": knowledge.get_articles(ov.db, t["source_ids"])} for t in b["tasks"]]},
            "can_enter": step <= c["current_step"],  # 미래 단계는 미리보기만
            # 절차별 유의사항(근거 조문 발췌 포함, 법무 검토 전 원문)
            "advice": [{**a, "sources": knowledge.get_articles(ov.db, a["source_ids"])} for a in advice.for_step(c, step)],
            # 참고 판례(사용자 제공 정리, 판결 원문 아님·이 사건 판단에 쓰지 않음)
            "precedents": {"label": precedents.LABEL, "notice": precedents.notice(), "items": precedents.for_step(step)},
        }, request.state.rid, c["revision"])

    @app.post("/v1/cases/{case_id}/evaluate")
    async def evaluate(request: Request, case_id: str):
        ov = ctx.session(request)
        b = await ctx.body_of(request)
        schemas.check(b, schemas.StepBody)  # 값 종류 검사(틀리면 400)
        purpose = b.get("purpose", "general")
        if purpose not in ("general", "transition", "document"):
            raise ApiError(400, "BAD_PURPOSE", "purpose가 올바르지 않습니다.")
        c = case_svc.get_case(ov.db, case_id)
        ev = engine.evaluate(ov.db, c, int(b.get("step", c["current_step"])), purpose,
                             development=ctx.settings.is_development, ctx=ctx.dev_ctx(ov))
        for r in ev["results"]:
            r["sources"] = knowledge.get_articles(ov.db, r["source_ids"])
        return _ok(ev, request.state.rid, c["revision"])

    @app.post("/v1/cases/{case_id}/transitions")
    async def transition(request: Request, case_id: str):
        ov = ctx.session(request)
        b = await ctx.body_of(request)

        def run():
            res = transitions.transition(ov.db, case_id, b, development=ctx.settings.is_development, ctx=ctx.dev_ctx(ov))
            return res, res["case_revision"]
        return ctx.idem(request, ov, "cases.transition", b, run)
