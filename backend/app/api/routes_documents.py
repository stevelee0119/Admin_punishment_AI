"""로컬 API 경로: 문서.

api/app.py의 create_app에서 나눈 조각(2026-12-15 구조 정리, 동작 변경 없음).
ctx는 create_app이 만든 공용 상태(설정·잠금 해제 상태·지금 AI·요청 도우미)다.
"""
from __future__ import annotations

from ..documents import service as doc_svc
from ..domain.errors import ApiError
from ..domain.errors import not_found
from ..services import cases as case_svc
from ..services import consistency
from fastapi import Request
from pathlib import Path
import logging
import time
from .app import _ok
from . import schemas


log = logging.getLogger("da")


def _check_stored(was: dict, now: dict, items: list[dict]) -> None:
    """고친 값이 사건 정보에 실제로 저장됐는지 다시 읽어 확인한다. 하나라도 아니면 오류(부르는 쪽 트랜잭션이 모두 되돌린다)."""
    def val(case: dict, path: str):
        return (case_svc.get_value(case, path) or {}).get("value")
    if any(val(now, it["path"]) == val(was, it["path"]) != it["value"] for it in items):
        raise ApiError(500, "HANGUL_NOT_STORED", "사건 정보에 저장되지 않음")


def _tell_mismatch(db, case: dict, items: list[dict], step: int, rid) -> None:
    """한글에서 고친 글이 사건 정보와 어긋나면 바로 알린다: 계급과 징계건명 표, 문장의 일자·시각."""
    from ..dialogue import engine as dlg  # noqa: PLC0415
    paths = {it["path"] for it in items}
    if "/subject/rank" in paths:
        dlg.charge_note(db, case, step, rid)
    for m in consistency.act_mismatches(case):
        if f"/acts/{m['act_id']}/act_sentence" in paths:
            dlg._msg(db, case, step, "assistant", "notice", {"level": "warning", "text": m["text"] + " 맞는 쪽을 알려 주시면 고칠게요."}, rid)  # noqa: SLF001


def register(app, ctx) -> None:
    open_copies = ctx.open_copies  # 한글로 연 사본(api/app.py, 정리는 documents/opencopies.py)

    # ---------- 문서 ----------
    @app.post("/v1/cases/{case_id}/documents")
    async def doc_create(request: Request, case_id: str):
        ov = ctx.session(request)
        b = await ctx.body_of(request)
        schemas.check(b, schemas.DocumentCreate)  # 값 종류 검사(틀리면 400)

        def run():
            c = case_svc.get_case(ov.db, case_id)
            v = doc_svc.generate(ov.db, ctx.settings.blobs_dir, ov.keys["blob"], c, b.get("type_id", ""), b.get("expected_revision"),
                                 ctx.settings.is_development)
            return v, c["revision"]
        return ctx.idem(request, ov, "documents.create", b, run, status=201)

    @app.get("/v1/cases/{case_id}/documents/{type_id}/layout")
    async def doc_layout(request: Request, case_id: str, type_id: str):
        ov = ctx.session(request)
        c = await ctx.off(case_svc.get_case, ov.db, case_id)
        # 서식 채움·그리기는 수백 ms가 걸려 이벤트 루프에서 하면 그동안 다른 요청이 멈춘다(2026-12-15 외부 감사)
        lay = await ctx.off(doc_svc.layout_for, ov.db, c, type_id, ctx.settings.is_development, ctx.settings.blobs_dir, ov.keys["blob"])
        return _ok(lay, request.state.rid, c["revision"])

    @app.get("/v1/document-versions/{version_id}/preview")
    async def doc_preview(request: Request, version_id: str):
        ov = ctx.session(request)
        return _ok(doc_svc.preview(ov.db, version_id), request.state.rid)

    @app.post("/v1/document-versions/{version_id}/complete")
    async def doc_complete(request: Request, version_id: str):
        ov = ctx.session(request)
        b = await ctx.body_of(request)

        def run():
            v = ov.db.q1("SELECT d.case_id, d.type_id FROM document_versions dv JOIN documents d ON d.id = dv.document_id WHERE dv.id = ?", (version_id,))
            if v is None:
                raise not_found("문서 버전")
            c = case_svc.get_case(ov.db, v["case_id"])
            # 2026-12-03 사용자 점검: 4단계 조사결과보고(별지 제1호)·붙임 「징계혐의사실」을 작성 완료하면 그 내용으로 혐의사실을 확정한다
            # (대화에서 확정하지 않았어도 '의결요구 절차로' 다음 단계로 진행할 수 있게). 의결요구를 고른 경우에만.
            snap = c.get("allegation_snapshot")
            from ..domain import route  # noqa: PLC0415
            confirm = bool(v["type_id"] in ("D09", "D09A") and route.requested(c)
                           and not (snap and snap["is_current"]) and c["acts"])
            out = doc_svc.complete(ov.db, version_id, c, b, confirms_allegation=confirm)
            rev = c["revision"]
            if confirm:
                s = case_svc.create_allegation_snapshot(ov.db, c["id"], rev)
                rev = s["case_revision"]
                out = {**out, "allegation_snapshot_version": s["version"]}
            return out, rev
        return ctx.idem(request, ov, "documents.complete", b, run)

    @app.post("/v1/document-versions/{version_id}/export")
    async def doc_export(request: Request, version_id: str):
        ov = ctx.session(request)
        b = await ctx.body_of(request)

        def run():
            v = ov.db.q1("SELECT d.case_id FROM document_versions dv JOIN documents d ON d.id = dv.document_id WHERE dv.id = ?", (version_id,))
            if v is None:
                raise not_found("문서 버전")
            cap_id = b.get("capability_id")
            name = None
            if cap_id:
                cap = ctx.capabilities.get(cap_id)
                if not cap or cap["expires"] < time.time() or cap["kind"] not in ("export_dir", "export_file"):
                    raise ApiError(409, "CAPABILITY_EXPIRED", "저장 위치를 다시 선택해 주세요.")
                dest = Path(cap["path"])
                if cap["kind"] == "export_file":  # 저장 대화상자에서 고른 파일 이름 그대로(덮어쓰기 확인은 OS 대화상자)
                    dest, name = dest.parent, dest.name
            elif ctx.settings.is_development:
                cap_id, dest = "dev-exports", ctx.settings.exports_dir
            else:
                raise ApiError(400, "CAPABILITY_REQUIRED", "저장 위치를 먼저 선택해 주세요.")
            c = case_svc.get_case(ov.db, v["case_id"])
            return doc_svc.export(ov.db, ctx.settings.blobs_dir, ov.keys["blob"], version_id, c, dest, cap_id, name), None
        return ctx.idem(request, ov, "documents.export", b, run)

    @app.post("/v1/document-versions/{version_id}/open-copy")
    async def doc_open_copy(request: Request, version_id: str):
        """'한글로 열기': 현재 초안을 데이터 폴더의 열기용 폴더(settings.open_copies_dir)에 새 이름으로 내보낸다.
        여는 일(OS 기본 연결 프로그램)은 main이 한다. 이전에 연 파일이 한글에서 열려 있어도 덮어쓰지 않고 (2)·(3)을 붙인다."""
        ov = ctx.session(request)
        b = await ctx.body_of(request)

        def run():
            v = ov.db.q1("SELECT d.case_id FROM document_versions dv JOIN documents d ON d.id = dv.document_id WHERE dv.id = ?", (version_id,))
            if v is None:
                raise not_found("문서 버전")
            c = case_svc.get_case(ov.db, v["case_id"])
            r = doc_svc.export(ov.db, ctx.settings.blobs_dir, ov.keys["blob"], version_id, c, ctx.settings.open_copies_dir, "open-copy")
            p = Path(r["path"])
            # 한글에서 저장하면 되가져온다(2026-12-12 사용자 요청): 연 사본을 기억해 두고 화면이 저장 여부를 묻는다(hangul-sync)
            open_copies[str(p)] = {"case_id": c["id"], "version_id": version_id, "mtime": p.stat().st_mtime_ns}
            return {**r, "notice": "한글에서 고친 뒤 저장(Ctrl+S)하면 우측 초안과 이후 단계 문서에 반영돼요. "
                                   "이 사본은 이 PC의 프로그램 데이터 폴더에 암호화 없이 저장됩니다."}, None
        return ctx.idem(request, ov, "documents.openCopy", b, run)

    SYNC_TRIES = 5  # 같은 저장을 이만큼 반영하지 못하면 되풀이하지 않고 한 번 알린다(화면이 3초마다 물으므로 약 15초)

    def _apply_copy(ov, case_id: str, rec: dict, step: int | None, data: bytes, rid) -> dict | None:
        """한글에서 저장한 파일 하나를 반영한다. 알림·사건 정보·새 판은 한 트랜잭션이라 중간에 실패하면 아무것도 남지 않는다
        (예전에는 '반영했어요'를 먼저 쓰고 실패하면 다시 시도하지도 않았다, 2026-12-17 점검). 바뀐 것이 없으면 None."""
        from ..dialogue import apply as A, engine as dlg  # noqa: PLC0415
        c = case_svc.get_case(ov.db, case_id)
        got = doc_svc.import_hangul(ov.db, ctx.settings.blobs_dir, ov.keys["blob"], c, rec["version_id"], data)
        if not got["changed"]:
            return None
        step = step or c.get("current_step") or 1
        version_id = rec["version_id"]
        with ov.db.tx():
            case_svc.assert_revision(ov.db, case_id, c["revision"])  # 읽는 사이 사건이 바뀌었으면 다음에 다시 읽는다
            if got["items"]:
                text = (f"한글에서 저장한 「{got['title']}」의 고친 내용을 반영했어요: {', '.join(dict.fromkeys(got['labels']))}. "
                        "잘못 반영되었으면 ‘취소해 주세요’라고 말씀해 주세요.")
                note = dlg._msg(ov.db, c, step, "assistant", "applied", {"text": text, "changes": []}, rid)  # noqa: SLF001
                was = c
                A.apply_values(ov.db, c, got["items"], note["id"], source="hangul")
                c = case_svc.get_case(ov.db, case_id)
                # 저장된 사건 정보를 다시 읽어 실제로 바뀐 것을 확인한 뒤에만 '반영했어요'가 남는다. 아니면 모두 되돌리고 '반영하지 못했어요'(2027-01-01)
                _check_stored(was, c, got["items"])
                if any(it["path"].startswith("/acts/") for it in got["items"]) and c.get("allegation_snapshot"):
                    case_svc.create_allegation_snapshot(ov.db, case_id, c["revision"])  # 이후 단계 문서가 고친 혐의사실을 쓰게
                    c = case_svc.get_case(ov.db, case_id)
                _tell_mismatch(ov.db, c, got["items"], step, rid)
            if got["free"] or got["items"]:
                version_id = doc_svc.store_hangul_version(ov.db, ctx.settings.blobs_dir, ov.keys["blob"], case_id, got["type_id"], data)["id"]
            if got["free"]:
                dlg._msg(ov.db, c, step, "assistant", "notice", {"text": (  # noqa: SLF001
                    f"한글에서 저장한 「{got['title']}」의 서식 칸 밖 수정(문구·줄·글자 모양)은 저장한 파일 그대로 이 문서로 써요. "
                    "사건 정보가 바뀌면 새 초안이 만들어지니, 그때 문서 위의 ‘한글 수정본 계속 쓰기’를 눌러 주세요.")}, rid)
        rec["version_id"] = version_id  # 다음 저장은 이 판과 견준다
        return {"type_id": got["type_id"], "title": got["title"], "labels": got["labels"], "free": bool(got["free"])}

    def _sync_failed(ov, case_id: str, rec: dict, step: int | None, reason: str | None, rid) -> dict:
        """반영하지 못한 저장을 대화에 한 번 알린다(다시 저장하면 다시 시도한다)."""
        from ..dialogue import engine as dlg  # noqa: PLC0415
        title = doc_svc.title_of_version(ov.db, rec["version_id"])
        text = (f"한글에서 저장한 「{title}」의 고친 내용을 반영하지 못했어요{'(' + reason.rstrip('.') + ')' if reason else ''}. "
                "사건 정보와 초안은 바뀌지 않았고, 저장한 한글 파일은 그대로 있어요. 한글에서 다시 저장하면 다시 반영해 볼게요.")
        try:
            c = case_svc.get_case(ov.db, case_id)
            dlg._msg(ov.db, c, step or c.get("current_step") or 1, "assistant", "notice", {"text": text}, rid)  # noqa: SLF001
        except Exception as exc:  # noqa: BLE001 — 알림을 못 써도 응답으로는 알린다
            log.info("한글 반영 실패 알림을 쓰지 못함: %s", type(exc).__name__)
        return {"title": title, "message": text}

    @app.post("/v1/cases/{case_id}/hangul-sync")
    async def hangul_sync(request: Request, case_id: str):
        """한글로 연 사본이 저장되었으면 읽어 반영한다(화면이 몇 초마다 부름). 바뀐 칸은 사건 정보·혐의사실·이 문서 칸에 넣고
        (반영 알림·'취소해 주세요'로 되돌림), 저장한 파일은 이 문서의 새 판으로 둔다. 바뀐 것이 없으면 아무것도 하지 않는다."""
        from starlette.concurrency import run_in_threadpool  # noqa: PLC0415
        ov = ctx.session(request)
        b = await ctx.body_of(request)
        schemas.check(b, schemas.StepBody)  # 값 종류 검사(틀리면 400)
        step = int(b["step"]) if b.get("step") else None

        def run():
            from ..documents import hwpx as _H  # noqa: PLC0415
            case_svc.get_case(ov.db, case_id)  # 없는 사건이면 404
            done, failed, watching = [], [], 0
            for path, rec in list(open_copies.items()):
                if rec["case_id"] != case_id:
                    continue
                f = Path(path)
                try:
                    m = f.stat().st_mtime_ns
                except OSError:
                    open_copies.pop(path, None)
                    continue
                watching += 1
                if m == rec["mtime"]:
                    continue
                if rec.get("trying") != m:
                    rec["trying"], rec["tries"] = m, 0
                reason, final = None, False
                try:
                    data = f.read_bytes()
                    _H.read_package(data)  # 한글이 아직 쓰는 중이면 다음에 다시 읽는다
                    got = _apply_copy(ov, case_id, rec, step, data, request.state.rid)
                    rec["mtime"] = m  # 반영이 끝난 뒤에만 읽은 것으로 적는다
                    if got:
                        done.append(got)
                    continue
                except ApiError as exc:
                    if exc.status != 409:
                        reason, final = exc.message, exc.status < 500  # 값이 너무 김·종결된 사건 등: 다시 해도 같다
                except Exception as exc:  # noqa: BLE001 — 한 문서의 실패가 다른 문서의 반영을 막지 않게
                    log.info("한글 저장 반영 실패 %d회째: %s", rec["tries"] + 1, type(exc).__name__)
                rec["tries"] += 1
                if final or rec["tries"] >= SYNC_TRIES:
                    rec["mtime"] = m
                    failed.append(_sync_failed(ov, case_id, rec, step, reason, request.state.rid))
            return {"applied": done, "failed": failed, "watching": watching}, case_svc.get_case(ov.db, case_id)["revision"]
        return await run_in_threadpool(ctx.idem, request, ov, "documents.hangulSync", b, run, 200,
                                       lambda d: bool(d.get("applied") or d.get("failed")))

    @app.post("/v1/document-versions/{version_id}/hangul-adopt")
    async def hangul_adopt(request: Request, version_id: str):
        """사건 정보가 바뀐 뒤에도 한글에서 저장한 파일을 이 문서로 계속 쓴다(지금 사건 판으로 새 판)."""
        ov = ctx.session(request)
        b = await ctx.body_of(request)

        def run():
            v = ov.db.q1("SELECT d.case_id FROM document_versions dv JOIN documents d ON d.id = dv.document_id WHERE dv.id = ?", (version_id,))
            if v is None:
                raise not_found("문서 버전")
            c = case_svc.get_case(ov.db, v["case_id"])
            return doc_svc.adopt_hangul(ov.db, ctx.settings.blobs_dir, ov.keys["blob"], c, version_id), c["revision"]
        return ctx.idem(request, ov, "documents.hangulAdopt", b, run)

    @app.post("/v1/cases/{case_id}/documents/export-all")
    async def doc_export_all(request: Request, case_id: str):
        """사건 문서 전체를 zip 하나로(2026-12-12 사용자 요청: 종결 = 삭제 전에 내려받기)."""
        ov = ctx.session(request)
        b = await ctx.body_of(request)
        schemas.check(b, schemas.CapabilityExport)  # 값 종류 검사(틀리면 400)

        def run():
            c = case_svc.get_case(ov.db, case_id)
            cap_id = b.get("capability_id")
            if cap_id:
                cap = ctx.capabilities.get(cap_id)
                if not cap or cap["expires"] < time.time() or cap["kind"] != "export_file":
                    raise ApiError(409, "CAPABILITY_EXPIRED", "저장 위치를 다시 선택해 주세요.")
                dest = Path(cap["path"])
            elif ctx.settings.is_development:
                d = ctx.settings.exports_dir
                name, i = doc_svc.zip_base_name(c) + ".zip", 2
                while (d / name).exists():
                    name = f"{doc_svc.zip_base_name(c)}({i}).zip"
                    i += 1
                dest = d / name
            else:
                raise ApiError(400, "CAPABILITY_REQUIRED", "저장 위치를 먼저 선택해 주세요.")
            return doc_svc.export_all(ov.db, ctx.settings.blobs_dir, ov.keys["blob"], c, dest, ctx.settings.is_development), None
        return await ctx.idem_off(request, ov, "documents.exportAll", b, run)

    @app.get("/v1/internal/cases/{case_id}/export-all-name")
    async def doc_export_all_name(request: Request, case_id: str):
        """main 전용: 일괄 내려받기 저장 대화상자의 기본 이름과 사건 폴더."""
        ov = ctx.session(request)
        c = case_svc.get_case(ov.db, case_id)
        return _ok({"file_name": doc_svc.zip_base_name(c) + ".zip", "case_folder": doc_svc.case_folder_name(c)}, request.state.rid)

    @app.get("/v1/internal/document-versions/{version_id}/export-name")
    async def doc_export_name(request: Request, version_id: str):
        """main 전용: 저장 대화상자의 기본 파일 이름('YYMMDD 문서명(계급 성명).hwpx')."""
        ov = ctx.session(request)
        v = ov.db.q1("SELECT d.case_id, d.type_id FROM document_versions dv JOIN documents d ON d.id = dv.document_id WHERE dv.id = ?", (version_id,))
        if v is None:
            raise not_found("문서 버전")
        c = case_svc.get_case(ov.db, v["case_id"])
        # case_folder: 기본 저장 폴더 C:\ProgramData\DisciplineAssistant\[사건명]의 사건명(2026-12-03 사용자 요청, 파일 이름에 못 쓰는 글자 제외)
        return _ok({"file_name": doc_svc.export_base_name(c, v["type_id"]) + ".hwpx",
                    "case_folder": doc_svc.case_folder_name(c)}, request.state.rid)
