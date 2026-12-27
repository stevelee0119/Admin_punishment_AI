"""로컬 API 경로: 설정·백업.

api/app.py의 create_app에서 나눈 조각(2026-12-15 구조 정리, 동작 변경 없음).
ctx는 create_app이 만든 공용 상태(설정·잠금 해제 상태·지금 AI·요청 도우미)다.
"""
from __future__ import annotations

from ..backup import service as backup_svc
from ..documents import service as doc_svc
from ..domain.errors import ApiError
from ..domain.errors import not_found
from ..domain.util import dumps
from ..domain.util import loads
from ..services import committee
from fastapi import Request
from pathlib import Path
import time
from .reply import _ok
from . import schemas
from .context import save_ai_off
from ..repositories import db as _db


def _register_settings(app, ctx) -> None:
    # ---------- 설정 ----------
    @app.get("/v1/settings")
    async def settings_get(request: Request):
        ov = ctx.session(request)
        rows = {r["key"]: loads(r["value_json"]) for r in ov.db.q("SELECT * FROM settings")}
        st, real = ctx.adapter.status(), ctx.model.status()
        backups =[{**dict(r), "file_name": backup_svc.file_name_for(r["created_at"], r["id"])}
                   for r in ov.db.q("SELECT id, created_at, kind, app_version, schema_version, verified_state FROM backup_history "
                                    "ORDER BY created_at DESC LIMIT 20")]
        return _ok({"profile": ctx.settings.profile, "operator": ctx.settings.is_operator, "auto_lock_minutes": ctx.settings.auto_lock_minutes, "values": rows,
                    # user_off: 사용자가 AI 사용을 끔 · installed: 꺼 두었어도 모델은 쓸 수 있는 상태인지(다시 켤 수 있음을 알림)
                    "ai": {"available": st.available, "kind": st.kind, "build_id": real.build_id if ctx.ai_off else st.build_id, "reason": st.reason,
                           "user_off": ctx.ai_off, "installed": real.available},
                    "cipher_version": ov.db.cipher_version(), "schema_version": ov.db.schema_version, "backups": backups,
                    "backup_health": backup_svc.health(ov.db)},
                   request.state.rid)

    @app.patch("/v1/settings")
    async def settings_patch(request: Request):
        ov = ctx.session(request)
        b = await ctx.body_of(request)
        schemas.check(b, schemas.SettingsPatch)  # 값 종류 검사(틀리면 400)
        # ai.enabled: AI 사용 여부(이 PC의 사용 설정 파일에 적음) · notice.ai_ack: 'AI 사용 안내'를 확인한 판(시작 화면이 한 번 받음)
        allowed = {"recipient.routes": list, "ai.enabled": bool, "notice.ai_ack": str, **{k: str for k in doc_svc.SETTINGS_KEYS}}
        if ctx.settings.is_development:
            allowed["dev.demo_block_step"] = (int, type(None))
        for k, v in (b.get("values") or {}).items():
            if k not in allowed or not isinstance(v, allowed[k]):
                raise ApiError(400, "SETTING_NOT_ALLOWED", f"변경할 수 없는 설정입니다: {k}")
            if k == "ai.enabled":
                save_ai_off(ctx.settings.data_dir, not v)
                ctx.ai_off = not v
                continue
            if k == "recipient.routes":
                v = committee.validate_route_settings(v)
            ov.db.x("INSERT INTO settings(key, value_json) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
                    (k, dumps(v)))
        return _ok({"updated": list((b.get("values") or {}).keys())}, request.state.rid)


def _register_backups(app, ctx) -> None:
    # ---------- 백업 ----------
    @app.post("/v1/backups")
    async def backup_create(request: Request):
        ov = ctx.session(request)
        b = await ctx.body_of(request)

        kind = "exit" if b.get("kind") == "exit" else "manual"  # exit: 프로그램 종료 때 '백업 후 종료'

        def run():
            res = backup_svc.backup_and_prune(ov.db, ctx.state.header, ov.keys, ctx.settings.blobs_dir, ctx.settings.backups_dir, kind)
            ov.backup_since = time.monotonic()
            return res, None
        return await ctx.idem_off(request, ov, "backups.create", b, run, status=201)

    @app.post("/v1/backups/auto")
    async def backup_auto(request: Request):
        """화면이 몇 분마다 부른다. 잠금 해제(또는 마지막 자동 백업) 뒤 30분이 지났고 바뀐 내용이 있으면 백업하고 직전 백업을 지운다.
        사용자가 한 일이 아니므로 자동 잠금 시간을 늘리지 않는다(touch=False)."""
        ov = ctx.state.require(request.headers.get("X-DA-Session"), touch=False)
        now = time.monotonic()
        res = await ctx.off(backup_svc.auto_backup_if_due, ov.db, ctx.state.header, ov.keys, ctx.settings.blobs_dir, ctx.settings.backups_dir, ov.backup_since, now)
        if res["ok"] and res.get("skipped") != "not_due":  # 실패했으면 30분을 기다리지 않고 다음 확인(5분) 때 다시 한다
            ov.backup_since = now  # 바뀐 내용이 없어도 다음 확인은 30분 뒤
        return _ok(res, request.state.rid)

    @app.get("/v1/backups/status")
    async def backup_status(request: Request):
        """종료 확인용: 마지막 백업 뒤 바뀐 내용이 있는지."""
        ov = ctx.state.require(request.headers.get("X-DA-Session"), touch=False)
        return _ok({"has_changes": backup_svc.has_changes(ov.db), **backup_svc.health(ov.db)}, request.state.rid)

    def _cap_path(cap_id, kind):
        cap = ctx.capabilities.get(cap_id or "")
        if not cap or cap["expires"] < time.time() or cap["kind"] != kind:
            raise ApiError(409, "CAPABILITY_EXPIRED", "파일이나 위치를 다시 선택해 주세요.")
        return Path(cap["path"])

    def _import_path(b: dict, suffix: str, default_dir: Path) -> Path:
        """main이 OS 대화상자로 고른 파일(import_file capability). 개발 프로필에서는 기본 폴더의 파일 이름도 허용."""
        schemas.check(b, schemas.CapabilityExport)  # 목록·객체가 오면 표에서 찾다가 500이었다(2026-12-27)
        if b.get("capability_id"):
            p = _cap_path(b["capability_id"], "import_file")
        else:
            name = str(b.get("file_name", ""))
            if "/" in name or "\\" in name or not name.endswith(suffix):
                raise ApiError(400, "BAD_FILE_NAME", "파일을 선택해 주세요.")
            p = default_dir / name
        if p.suffix != suffix or not p.exists():
            raise not_found("파일")
        if p.stat().st_size > 20 * 1024**3:
            raise ApiError(422, "FILE_TOO_LARGE", "파일이 너무 큽니다.")
        return p

    @app.post("/v1/backups/{backup_id}/export")
    async def backup_export(request: Request, backup_id: str):
        ov = ctx.session(request)
        b = schemas.check(await ctx.body_of(request), schemas.CapabilityExport)

        def run():
            if b.get("capability_id"):
                dest = _cap_path(b["capability_id"], "export_dir")
            elif ctx.settings.is_development:
                dest = ctx.settings.exports_dir
            else:
                raise ApiError(400, "CAPABILITY_REQUIRED", "저장 위치를 먼저 선택해 주세요.")
            return backup_svc.export_backup(ov.db, ctx.settings.backups_dir, backup_id, dest), None
        return await ctx.idem_off(request, ov, "backups.export", b, run)

    ctx._import_path = _import_path  # 자료 업데이트(routes_updates)·복원이 함께 쓴다


def _register_restores(app, ctx) -> None:
    # ---------- 복원 ----------
    @app.post("/v1/restores/inspect")
    async def restore_inspect(request: Request):
        ov_ = ctx.session(request)
        b = await ctx.body_of(request)
        if b.get("backup_id"):  # 이 PC 백업 목록에서 고른 백업(파일 선택 창 없이)
            row = ov_.db.q1("SELECT id, created_at FROM backup_history WHERE id = ?", (str(b["backup_id"]),))
            if row is None:
                raise not_found("백업")
            p = ctx.settings.backups_dir / backup_svc.file_name_for(row["created_at"], row["id"])
            if not p.exists():
                raise ApiError(404, "BACKUP_FILE_MISSING", "백업 파일이 없습니다.")
        else:  # 내보낸 백업 등 다른 곳의 .dabk 파일(데스크톱: 파일 선택 창)
            p = ctx._import_path(b, ".dabk", ctx.settings.backups_dir)
        staging = ctx.settings.data_dir / backup_svc.STAGING
        for t in [t for t, v in ctx.restore_tokens.items() if v["expires"] < time.time()]:
            ctx.restore_tokens.pop(t, None)
        backup_svc.clear_staging(ctx.settings.data_dir, set(ctx.restore_tokens))  # 검사만 하고 쓰지 않은 준비 폴더
        answers = b.get("answers") if isinstance(b.get("answers"), list) else None
        res = await ctx.off(lambda: backup_svc.stage_restore(p, staging, password=b.get("password"), recovery_key=b.get("recovery_key"), answers=answers))
        ctx.restore_tokens[res["inspect_token"]] = res
        out = {k: res[k] for k in ("backup_id", "created_at", "app_version", "schema_version", "case_count", "integrity_ok", "blob_count", "inspect_token")}
        if res["schema_version"] > state_schema():
            raise ApiError(422, "BACKUP_SCHEMA_NEWER", "이 앱보다 새 버전에서 만든 백업이라 복원할 수 없습니다.")
        return _ok({**out, "commit_available": True,
                    "notices": ["복원하면 현재 자료를 이 백업으로 바꿉니다. 바꾸기 전에 현재 자료를 자동으로 안전 백업합니다.",
                                "복원 후에는 백업 당시 비밀번호로 잠금 해제해야 합니다(잊었다면 백업 당시 본인 확인 질문으로 초기화).",
                                "백업 이후 삭제한 사건이 다시 나타날 수 있습니다."]}, request.state.rid)

    def state_schema() -> int:
        return len(list(_db.MIGRATIONS_DIR.glob("*.sql")))

    @app.post("/v1/restores/commit")
    async def restore_commit(request: Request):
        ov = ctx.session(request)
        b = await ctx.body_of(request)
        if b.get("replace_ack") is not True:
            raise ApiError(422, "ACK_REQUIRED", "‘현재 자료 대체’를 확인해 주세요.")
        tok = ctx.restore_tokens.pop(str(b.get("inspect_token", "")), None)
        if not tok or tok["expires"] < time.time():
            raise ApiError(409, "RESTORE_TOKEN_EXPIRED", "백업 검사를 다시 해 주세요.")
        def work():
            safety_ = backup_svc.backup_and_prune(ov.db, ctx.state.header, ov.keys, ctx.settings.blobs_dir, ctx.settings.backups_dir, "pre_restore")
            ctx.state.lock()  # 복원 중 일반 변경 금지: DB를 닫고 세션을 끝낸다
            return safety_, backup_svc.commit_restore(ctx.settings.data_dir, tok)
        safety, res = await ctx.off(work)
        return _ok({**res, "safety_backup": safety["file_name"], "locked": True}, request.state.rid)


def register(app, ctx) -> None:
    _register_settings(app, ctx)
    _register_backups(app, ctx)
    _register_restores(app, ctx)
