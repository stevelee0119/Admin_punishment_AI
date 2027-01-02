"""로컬 API 경로: 사건.

api/app.py의 create_app에서 나눈 조각(2026-12-15 구조 정리, 동작 변경 없음).
ctx는 create_app이 만든 공용 상태(설정·잠금 해제 상태·지금 AI·요청 도우미)다.
"""
from __future__ import annotations

from ..dialogue import resume
from ..documents import agree, opencopies
from ..services import cases as case_svc
from fastapi import Request
from .reply import _ok
from . import schemas
from ..services import reminders


def _kept_basis(db, case_id: str, ch: dict) -> dict:
    """'내용 고치기'로 고친 칸이면 고칠 때의 자동 값을 함께 저장한다(documents/agree.py)."""
    if ch.get("path") != "/case/doc_overrides" or not isinstance(ch.get("value"), str):
        return ch
    kept = agree.with_basis(db, case_svc.get_case(db, case_id), ch["value"])
    return {**ch, "value": kept, "knowledge_state": "known" if kept else "unknown"}


def register(app, ctx) -> None:
    # ---------- 사건 ----------
    @app.get("/v1/cases")
    async def cases_list(request: Request):
        ov = ctx.session(request)
        qp = request.query_params
        step = qp.get("step")
        return _ok(case_svc.list_cases(ov.db, qp.get("q"), qp.get("lifecycle"), int(step) if step and step.isdigit() else None),
                   request.state.rid)

    @app.get("/v1/reminders")
    async def reminders_overview(request: Request):
        """기한·확인사항 표: 사건별 업무 일자를 처리 순서대로(기록한 값만, 2026-12-05)."""
        ov = ctx.session(request)
        return _ok(reminders.overview(ov.db), request.state.rid)

    @app.post("/v1/cases")
    async def cases_create(request: Request):
        ov = ctx.session(request)
        b = await ctx.body_of(request)

        def run():
            c = case_svc.create_case(ov.db)
            return c, c["revision"]
        return ctx.idem(request, ov, "cases.create", b, run, status=201)

    @app.get("/v1/cases/{case_id}")
    async def cases_get(request: Request, case_id: str):
        ov = ctx.session(request)
        c = case_svc.get_case(ov.db, case_id)
        for n, note in resume.step_notes(ov.db, c).items():  # 업데이트 뒤: 이어 줄 단계와, 지난 단계에 새로 생긴 질문
            s = next(x for x in c["steps"] if x["step"] == n)
            s["resume"] = note["resume"]
            s["open_items"] = s["open_items"] + ([note["asks"]] if note["asks"] else [])
        return _ok(c, request.state.rid, c["revision"])

    @app.get("/v1/cases/{case_id}/history")
    async def cases_history(request: Request, case_id: str):
        ov = ctx.session(request)
        case_svc.get_case(ov.db, case_id)
        return _ok(case_svc.history(ov.db, case_id, request.query_params.get("path") or None), request.state.rid)

    @app.patch("/v1/cases/{case_id}/facts")
    async def cases_patch(request: Request, case_id: str):
        ov = ctx.session(request)
        b = await ctx.body_of(request)
        schemas.check(b, schemas.FactsPatch)  # 값 종류 검사(틀리면 400)

        def run():
            changes = [_kept_basis(ov.db, case_id, ch) for ch in b.get("changes") or []]
            rev = case_svc.patch_facts(ov.db, case_id, b.get("expected_revision"), changes)
            return case_svc.get_case(ov.db, case_id), rev
        return ctx.idem(request, ov, "cases.patchFacts", b, run)

    @app.post("/v1/cases/{case_id}/entities")
    async def entity_add(request: Request, case_id: str):
        ov = ctx.session(request)
        b = await ctx.body_of(request)

        def run():
            eid, rev = case_svc.add_entity(ov.db, case_id, str(b.get("kind", "")), b.get("expected_revision"))
            return {"entity_id": eid, "case": case_svc.get_case(ov.db, case_id)}, rev
        return ctx.idem(request, ov, "entities.add", b, run, status=201)

    @app.post("/v1/cases/{case_id}/entities/{entity_id}/archive")
    async def entity_archive(request: Request, case_id: str, entity_id: str):
        ov = ctx.session(request)
        b = await ctx.body_of(request)

        def run():
            rev = case_svc.archive_entity(ov.db, case_id, entity_id, b.get("expected_revision"))
            return case_svc.get_case(ov.db, case_id), rev
        return ctx.idem(request, ov, "entities.archive", b, run)

    @app.post("/v1/cases/{case_id}/lifecycle")
    async def lifecycle(request: Request, case_id: str):
        ov = ctx.session(request)
        b = schemas.check(await ctx.body_of(request), schemas.Lifecycle)

        def run():
            rev = case_svc.set_lifecycle(ov.db, case_id, b)
            if b.get("action") == "close":  # 종결한 사건의 한글 사본(반영하지 않은 저장은 남김)
                opencopies.sweep(ov.db, ctx.settings.blobs_dir, ov.keys["blob"], ctx.settings.open_copies_dir, ctx.open_copies, case_id)
            return case_svc.get_case(ov.db, case_id), rev
        return ctx.idem(request, ov, "cases.lifecycle", b, run)

    @app.post("/v1/cases/{case_id}/allegation-snapshots")
    async def snapshot(request: Request, case_id: str):
        ov = ctx.session(request)
        b = await ctx.body_of(request)

        def run():
            res = case_svc.create_allegation_snapshot(ov.db, case_id, b.get("expected_revision"))
            return res, res["case_revision"]
        return ctx.idem(request, ov, "allegations.snapshot", b, run, status=201)
