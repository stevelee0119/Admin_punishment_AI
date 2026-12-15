"""로컬 전용 FastAPI 앱 (PRD §5.2, §8).

- 모든 요청은 실행별 프로세스 토큰(X-DA-Token)과 loopback Host 헤더를 검증한다. CORS를 열지 않는다.
- 로그인 세션(X-DA-Session)은 프로세스 토큰과 별개다. main(또는 개발용 bridge)만 보관한다.
- 변경 요청은 Idempotency-Key(UUID)가 필요하다. 같은 키·같은 본문은 최초 응답을 재사용, 다른 본문은 409.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from ..backup import service as backup_svc
from ..config import Settings
from ..documents import service as doc_svc
from ..domain.errors import ApiError, not_found
from ..domain.steps import IMPLEMENTED_STEPS, STEP_MILESTONE, STEPS
from ..domain.util import dumps, is_uuid, loads, new_id, now_utc
from ..inference.base import InferenceAdapter, UnavailableAdapter
from ..inference.llm import LlamaAdapter
from ..inference.mock import MockInferenceAdapter
from ..retrieval import knowledge, precedents
from ..rules import engine
from ..services import cases as case_svc
from ..services import conversation as conv
from ..services import advice, committee, deletion, guide, procedure, system
from ..updates import service as update_svc
from ..services.state import AppState, OpenVault
from ..workflow import transitions

LOOPBACK = ("127.0.0.1", "localhost")
log = logging.getLogger("da")
SLOW_REQUEST_SECONDS = 2.0  # 이보다 오래 걸린 요청은 로그에 남긴다(경로·상태·시간만, 사건 내용 없음)


def select_adapter(settings: Settings) -> InferenceAdapter:
    """지정 AI 모델(A.X 4.0 Light)만 운영에 사용. 개발 프로필에서 모델이 없으면 Mock을 명확히 구분해 사용한다."""
    llm = LlamaAdapter(settings.model_manifest, verify_cache=settings.data_dir / "model-verified.json")
    if llm.status().available:
        return llm
    if settings.is_development:
        return MockInferenceAdapter()
    if settings.model_manifest is None and settings.model_search:
        return UnavailableAdapter(model_missing_reason(settings))
    return UnavailableAdapter(llm.status().reason or "AI 모델이 없습니다.")


LOADING_REASON = "AI 모델을 불러오는 중입니다(처음 실행 때는 확인에 몇 분 걸릴 수 있음). 그동안 대화는 AI 없이 진행됩니다."


def _start_warmup(adapter) -> None:
    """첫 질문 지연을 줄이기 위해 자주 쓰는 지시문을 시작 직후 미리 처리(백그라운드, 사용자 요청이 오면 멈춤).
    말 해석기·행위 구조 해석 지시문을 먼저 둔다(2026-12-15 외부 감사 뒤 실측, 실제 A.X·이 PC: 첫 호출 해석기 16.5초 → 5.2초,
    구조 해석 14.4초 → 3.0초; 예전에는 추출 지시문만 미리 처리해 대부분의 턴이 쓰는 해석기는 첫 호출 때 지시문을 처음 읽었다)."""
    from ..dialogue import interpret as _I, structure as _ST  # noqa: PLC0415
    from ..inference import extract as _X  # noqa: PLC0415
    from ..services import guide as _G  # noqa: PLC0415
    texts = {it.id: it.text for it in _G.GUIDE[1]["items"]}
    adapter.start_warmup([(_I.SYSTEM, {}), (_ST.SYSTEM, {})]
                         + [(_X.prompt_for(_X.SPECS[i], texts.get(i, i)), _X.llm_schema(_X.SPECS[i])) for i in ("s01_subject", "s01_acts")])


def model_missing_reason(settings: Settings) -> str:
    """모델을 찾지 못했을 때 화면(설정 › AI·PC 사양)에 보이는 이유: 찾은 곳과 할 일(내부 용어 'manifest'를 쓰지 않음)."""
    import sys  # noqa: PLC0415
    inner = Path(sys.executable).resolve().parent  # 백엔드 실행 파일 폴더(설치본은 resources\backend) 안쪽은 사용자가 손대는 곳이 아니다
    shown = [p.parent for p in settings.model_search if inner not in p.resolve().parents] or [p.parent for p in settings.model_search]
    places = ", ".join(dict.fromkeys(str(p) for p in shown))
    return (f"AI 모델을 찾지 못했습니다(찾는 곳: {places}). 모델 묶음을 설치하면(install_model.cmd) "
            "프로그램을 다시 켜지 않아도 이 화면을 다시 열 때 찾아 씁니다.")


def _ok(data: Any, request_id: str, revision: int | None = None, status: int = 200) -> JSONResponse:
    meta = {"request_id": request_id}
    if revision is not None:
        meta["case_revision"] = revision
    return JSONResponse({"data": data, "meta": meta}, status_code=status)


def _err(e: ApiError, request_id: str) -> JSONResponse:
    body = {"error": {"code": e.code, "message": e.message, "field_errors": e.field_errors, "retryable": e.retryable,
                      **({"details": e.details} if e.details else {})}, "meta": {"request_id": request_id}}
    return JSONResponse(body, status_code=e.status)


def create_app(settings: Settings, process_token: str, *, kdf_overrides: dict | None = None,
               adapter: InferenceAdapter | None = None, background_model: bool = False) -> FastAPI:
    """background_model: 지정한 모델의 확인값 계산(처음 한 번, 4.4GB)과 로딩을 뒤 스레드에서 한다(설치본 실행, main.py).
    앞에서 하면 끝날 때까지 준비 신호(DA_READY)를 못 보내 데스크톱이 시작 실패로 처리할 수 있다(2026-12-12 감사 T2).
    불러오는 동안 AI는 '준비 중'이고 대화는 규칙으로 처리한다(AI가 없을 때와 같음)."""
    app = FastAPI(title="DisciplineAssistant local API", version="0.1.0", docs_url=None, redoc_url=None, openapi_url="/v1/openapi.json")
    state = AppState(settings, kdf_overrides)
    # 시작할 때 모델이 없었으면(설치 마지막 화면이 프로그램을 먼저 켜고 모델은 그 뒤에 설치되는 경우 등, 2026-12-07 사용자 보고)
    # 요청이 올 때 찾을 곳을 다시 보고, 찾으면 뒤에서 확인값을 검사한 뒤 바로 쓴다(프로그램을 다시 켜지 않아도 됨).
    rediscover = adapter is None and settings.model_manifest is None and bool(settings.model_search) and not settings.is_development
    background = background_model and adapter is None and settings.model_manifest is not None and not settings.is_development
    if background:
        adapter = UnavailableAdapter(LOADING_REASON)
    adapter = adapter or select_adapter(settings)
    late = {"loading": False, "tried": None}

    def _stamp(manifest: Path):
        try:
            m = json.loads(manifest.read_text("utf-8"))
            g = manifest.parent / str(m.get("file", ""))
            return (str(manifest), manifest.stat().st_mtime_ns, g.stat().st_size, g.stat().st_mtime_ns)
        except (OSError, ValueError, AttributeError):
            return (str(manifest), None)

    def find_late_model() -> None:
        """찾을 곳에 모델이 생겼으면 한 번 불러 본다. 확인값이 맞지 않으면 파일이 바뀌기 전까지 다시 계산하지 않는다(4.4GB)."""
        nonlocal adapter
        if not rediscover or late["loading"] or adapter.status().available:
            return
        from ..config import find_model_manifest  # noqa: PLC0415
        found = find_model_manifest(settings.model_search)
        if found is None:
            return
        stamp = _stamp(found)
        if stamp == late["tried"]:
            return
        late["loading"], late["tried"] = True, stamp
        adapter = UnavailableAdapter("AI 모델을 찾아 확인하는 중입니다(처음 한 번, 몇 분 걸릴 수 있음). 잠시 뒤 이 화면을 다시 열어 주세요.")
        load_in_background(found)

    def load_in_background(found: Path) -> None:
        late["loading"] = True

        def load() -> None:
            nonlocal adapter
            started = time.monotonic()
            try:
                k = LlamaAdapter(found, verify_cache=settings.data_dir / "model-verified.json")
                st = k.status()
                if st.available:
                    _explainer.share(k)
                    adapter = k
                    _start_warmup(k)
                else:
                    adapter = UnavailableAdapter(st.reason or "AI 모델을 불러오지 못했습니다.")
            except Exception as exc:  # noqa: BLE001 — 뒤에서 도는 확인이 앱을 멈추게 하지 않는다
                log.exception("모델 불러오기 실패")
                adapter = UnavailableAdapter(f"AI 모델을 불러오지 못했습니다: {type(exc).__name__}")
            finally:
                late["loading"] = False
                log.info("모델 불러오기 끝: %s, %.1f초", "사용 가능" if adapter.status().available else "사용 불가",
                         time.monotonic() - started)

        threading.Thread(target=load, name="model-late-load", daemon=True).start()
    from ..inference import explainer as _explainer  # noqa: PLC0415
    from ..retrieval import semantic as _semantic  # noqa: PLC0415
    # 모델 확인값은 한 번만 계산해 데이터 폴더에 적어 둔다(시작마다 다시 읽지 않음, 2026-12-02 e5·별도 설명 모델에도 적용)
    _semantic.VERIFY_CACHE = settings.data_dir / "embed-verified.json"
    _semantic.EXTRA_INDEX = settings.data_dir / "semantic-extra"  # 자료 업데이트 뒤 이 PC에서 보충한 색인
    _explainer.share(adapter)  # 주 모델이 A.X면 AI 설명도 같은 모델로(통합 구성)
    if isinstance(adapter, LlamaAdapter):
        _start_warmup(adapter)
    if background:
        load_in_background(settings.model_manifest)
    capabilities: dict[str, dict] = {}  # main이 OS 대화상자로 고른 경로에 발급한 만료형 ID
    restore_tokens: dict[str, dict] = {}
    app.state.da = state
    backup_svc.rollback_restore(settings.data_dir)  # 중단된 복원이 있으면 이전 vault로 되돌린다(§12.4)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        rid = request.headers.get("X-Request-Id") or new_id()
        request.state.rid = rid
        host = (request.headers.get("host") or "").rsplit(":", 1)[0]
        if host not in LOOPBACK:
            return _err(ApiError(400, "BAD_HOST", "허용되지 않은 호스트입니다."), rid)
        tok = request.headers.get("X-DA-Token") or ""
        if not hmac.compare_digest(tok.encode(), process_token.encode()):
            return _err(ApiError(401, "BAD_PROCESS_TOKEN", "허용되지 않은 요청입니다."), rid)
        if request.headers.get("origin"):
            return _err(ApiError(403, "ORIGIN_NOT_ALLOWED", "허용되지 않은 요청입니다."), rid)
        if rediscover:
            find_late_model()  # 파일 몇 개의 존재만 본다(찾으면 확인은 뒤에서)
        started = time.monotonic()
        try:
            resp = await call_next(request)
        except ApiError as e:
            resp = _err(e, rid)
        except Exception:
            # 경로만 남긴다(쿼리 문자열에는 검색어가 들어 있을 수 있음). 응답은 예전처럼 서버 오류로 둔다.
            log.exception("요청 처리 오류 %s %s (%.1f초)", request.method, request.url.path, time.monotonic() - started)
            raise
        took = time.monotonic() - started
        if took >= SLOW_REQUEST_SECONDS or resp.status_code >= 500:
            log.info("요청 %s %s → %d, %.1f초", request.method, request.url.path, resp.status_code, took)
        return resp

    @app.exception_handler(ApiError)
    async def api_error(request: Request, e: ApiError):
        return _err(e, getattr(request.state, "rid", new_id()))

    async def body_of(request: Request) -> dict:
        raw = await request.body()
        if not raw:
            return {}
        try:
            d = json.loads(raw)
        except ValueError as exc:
            raise ApiError(400, "BAD_JSON", "요청 형식이 올바르지 않습니다.") from exc
        if not isinstance(d, dict):
            raise ApiError(400, "BAD_JSON", "요청 형식이 올바르지 않습니다.")
        return d

    def session(request: Request) -> OpenVault:
        return state.require(request.headers.get("X-DA-Session"))

    def idem(request: Request, ov: OpenVault, op: str, body: dict, fn: Callable[[], tuple[Any, int | None]], status: int = 200,
             keep: Callable[[Any], bool] | None = None):
        """keep: 성공한 응답을 저장할지(False면 저장하지 않음). 아무것도 바꾸지 않은 주기 확인(한글 저장 반영)이 3초마다 행을 쌓지 않게(2026-12-15 외부 감사)."""
        key = request.headers.get("Idempotency-Key")
        if not key or not is_uuid(key):
            raise ApiError(400, "IDEMPOTENCY_KEY_REQUIRED", "Idempotency-Key(UUID)가 필요합니다.")
        h = hashlib.sha256((op + "|" + request.url.path + "|" + dumps(body)).encode()).hexdigest()
        row = ov.db.q1("SELECT * FROM idempotency_keys WHERE key = ?", (key,))
        if row:
            if row["payload_hash"] != h:
                raise ApiError(409, "IDEMPOTENCY_KEY_REUSED", "같은 요청 키에 다른 내용이 전달되었습니다.")
            return JSONResponse(loads(row["response_json"]), status_code=row["status_code"])
        try:
            data, rev = fn()
            resp = {"data": data, "meta": {"request_id": request.state.rid, **({"case_revision": rev} if rev is not None else {})}}
            code = status
            if keep is not None and not keep(data):
                return JSONResponse(resp, status_code=code)
        except ApiError as e:
            if e.status in (409, 401) or e.status >= 500:
                raise  # 재시도 가능한 충돌·잠금은 저장하지 않는다.
            resp = {"error": {"code": e.code, "message": e.message, "field_errors": e.field_errors, "retryable": e.retryable,
                              **({"details": e.details} if e.details else {})}, "meta": {"request_id": request.state.rid}}
            code = e.status
        ov.db.x("INSERT INTO idempotency_keys(key, operation, payload_hash, status_code, response_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (key, op, h, code, dumps(resp), now_utc()))
        return JSONResponse(resp, status_code=code)

    # 오래 걸리는 일(AI 호출·암호 키 계산·백업·복원·자료 설치)은 이벤트 루프 밖 작업 스레드에서 한다(2026-12-12 감사 T1).
    # 루프에서 하면 그동안 다른 요청(화면 갱신·상태 확인)이 모두 멈춘다. DB 쓰기는 트랜잭션 잠금(RLock)으로 하나씩 처리된다.
    async def off(fn: Callable[..., Any], *args: Any) -> Any:
        return await run_in_threadpool(fn, *args)

    async def idem_off(request: Request, ov: OpenVault, op: str, body: dict, fn: Callable[[], tuple[Any, int | None]], status: int = 200):
        return await run_in_threadpool(idem, request, ov, op, body, fn, status)

    def dev_ctx(ov: OpenVault) -> dict:
        if not settings.is_development:
            return {}
        r = ov.db.q1("SELECT value_json FROM settings WHERE key = 'dev.demo_block_step'")
        return {"dev_demo_block_step": loads(r["value_json"])} if r else {}

    def _sync_index(db) -> dict | None:
        if not os.environ.get("DA_EMBED_MANIFEST") or os.environ.get("DA_USE_MOCK") == "1":
            return None  # 의미 검색을 쓰지 않는 구성
        try:
            return _semantic.sync(db)
        except Exception:  # noqa: BLE001 — 색인 보충 실패가 잠금 해제·업데이트를 막지 않게
            return None

    def after_unlock(ov_session: str) -> None:
        ov = state.require(ov_session)
        # 설치본에 포함된 초기 자료 패키지(공개 법령·훈령 원문, 법무 검토 전)를 설치한다(§13.1). 같은 내용이면 건너뛴다.
        for d in knowledge.DEV_PACKAGE_DIRS:
            if d.exists():
                knowledge.install_package(ov.db, d)
        _sync_index(ov.db)  # 색인에 없는 조각(자료 업데이트 뒤 등)이 있으면 뒤에서 보충한다. 없으면 모델을 열지 않는다.
        deletion.cleanup_blobs(ov.db, settings.data_dir, settings.blobs_dir)  # 중단된 삭제 정리
        # 자동 백업은 잠금 해제 때 하지 않고, 잠금되지 않은 채 30분 넘게 쓰면 한 번씩 한다(/v1/backups/auto, 2026-12-04 사용자 결정).

    # ---------- 상태·인증 ----------
    @app.get("/health")
    async def health(request: Request):
        return _ok({"status": "ok"}, request.state.rid)

    @app.get("/v1/auth/status")
    async def auth_status(request: Request):
        st = adapter.status()
        return _ok({**state.status(), "ai": {"available": st.available, "kind": st.kind, "build_id": st.build_id, "reason": st.reason}},
                   request.state.rid)

    @app.post("/v1/auth/setup")
    async def auth_setup(request: Request):
        b = await body_of(request)
        # 복구키는 만들지 않는다. 본인 확인 질문 3개와 답(답은 저장하지 않음, 2026-12-05 사용자 결정).
        sid = await off(lambda: opened(state.setup(b.get("password", ""), b.get("questions"))))
        return _ok({"session": sid}, request.state.rid, status=201)

    def opened(sid: str) -> str:
        after_unlock(sid)
        return sid

    @app.post("/v1/auth/unlock")
    async def auth_unlock(request: Request):
        b = await body_of(request)
        sid = await off(lambda: opened(state.unlock(b.get("password", ""))))
        return _ok({"session": sid}, request.state.rid)

    @app.post("/v1/auth/lock")
    async def auth_lock(request: Request):
        state.lock()
        return _ok({"locked": True}, request.state.rid)

    @app.post("/v1/auth/recover")
    async def auth_recover(request: Request):
        b = await body_of(request)
        sid = await off(lambda: opened(state.recover(b.get("recovery_key", ""), b.get("new_password", ""))))  # 예전 저장소(복구키)용
        return _ok({"session": sid, "need_questions": state.header.recovery_method() != "questions"}, request.state.rid)

    @app.get("/v1/auth/recover/questions")
    async def auth_recover_questions(request: Request):
        return _ok({"questions": state.recovery_questions()}, request.state.rid)

    @app.post("/v1/auth/recover/verify")
    async def auth_recover_verify(request: Request):
        b = await body_of(request)
        return _ok({"reset_token": await off(state.verify_answers, b.get("answers"))}, request.state.rid)

    @app.post("/v1/auth/recover/reset")
    async def auth_recover_reset(request: Request):
        b = await body_of(request)
        sid = await off(lambda: opened(state.reset_password(b.get("reset_token", ""), b.get("new_password", ""))))
        return _ok({"session": sid}, request.state.rid)

    @app.get("/v1/auth/questions")
    async def auth_questions(request: Request):
        session(request)
        return _ok({"questions": state.header.questions(), "recovery_method": state.header.recovery_method()}, request.state.rid)

    @app.post("/v1/auth/questions")
    async def auth_questions_set(request: Request):
        session(request)
        b = await body_of(request)
        await off(state.set_questions, b.get("current_password", ""), b.get("questions"))
        return _ok({"changed": True, "notice": "이전 백업은 백업 당시 비밀번호나 당시 본인 확인 답으로 복원합니다."}, request.state.rid)

    @app.post("/v1/auth/change-password")
    async def auth_change(request: Request):
        session(request)
        b = await body_of(request)
        await off(state.change_password, b.get("current_password", ""), b.get("new_password", ""))
        return _ok({"changed": True, "notice": "이전 백업은 백업 당시 비밀번호나 당시 본인 확인 답으로 복원합니다."}, request.state.rid)

    # ---------- 사건 ----------
    @app.get("/v1/cases")
    async def cases_list(request: Request):
        ov = session(request)
        qp = request.query_params
        step = qp.get("step")
        return _ok(case_svc.list_cases(ov.db, qp.get("q"), qp.get("lifecycle"), int(step) if step and step.isdigit() else None),
                   request.state.rid)

    @app.get("/v1/reminders")
    async def reminders_overview(request: Request):
        """기한·확인사항 표: 사건별 업무 일자를 처리 순서대로(기록한 값만, 2026-12-05)."""
        from ..services import reminders  # noqa: PLC0415
        ov = session(request)
        return _ok(reminders.overview(ov.db), request.state.rid)

    @app.post("/v1/cases")
    async def cases_create(request: Request):
        ov = session(request)
        b = await body_of(request)

        def run():
            c = case_svc.create_case(ov.db)
            return c, c["revision"]
        return idem(request, ov, "cases.create", b, run, status=201)

    @app.get("/v1/cases/{case_id}")
    async def cases_get(request: Request, case_id: str):
        ov = session(request)
        c = case_svc.get_case(ov.db, case_id)
        return _ok(c, request.state.rid, c["revision"])

    @app.get("/v1/cases/{case_id}/history")
    async def cases_history(request: Request, case_id: str):
        ov = session(request)
        case_svc.get_case(ov.db, case_id)
        return _ok(case_svc.history(ov.db, case_id, request.query_params.get("path") or None), request.state.rid)

    @app.patch("/v1/cases/{case_id}/facts")
    async def cases_patch(request: Request, case_id: str):
        ov = session(request)
        b = await body_of(request)

        def run():
            rev = case_svc.patch_facts(ov.db, case_id, b.get("expected_revision"), b.get("changes") or [])
            return case_svc.get_case(ov.db, case_id), rev
        return idem(request, ov, "cases.patchFacts", b, run)

    @app.post("/v1/cases/{case_id}/entities")
    async def entity_add(request: Request, case_id: str):
        ov = session(request)
        b = await body_of(request)

        def run():
            eid, rev = case_svc.add_entity(ov.db, case_id, str(b.get("kind", "")), b.get("expected_revision"))
            return {"entity_id": eid, "case": case_svc.get_case(ov.db, case_id)}, rev
        return idem(request, ov, "entities.add", b, run, status=201)

    @app.post("/v1/cases/{case_id}/entities/{entity_id}/archive")
    async def entity_archive(request: Request, case_id: str, entity_id: str):
        ov = session(request)
        b = await body_of(request)

        def run():
            rev = case_svc.archive_entity(ov.db, case_id, entity_id, b.get("expected_revision"))
            return case_svc.get_case(ov.db, case_id), rev
        return idem(request, ov, "entities.archive", b, run)

    @app.post("/v1/cases/{case_id}/lifecycle")
    async def lifecycle(request: Request, case_id: str):
        ov = session(request)
        b = await body_of(request)

        def run():
            rev = case_svc.set_lifecycle(ov.db, case_id, b)
            return case_svc.get_case(ov.db, case_id), rev
        return idem(request, ov, "cases.lifecycle", b, run)

    @app.post("/v1/cases/{case_id}/allegation-snapshots")
    async def snapshot(request: Request, case_id: str):
        ov = session(request)
        b = await body_of(request)

        def run():
            res = case_svc.create_allegation_snapshot(ov.db, case_id, b.get("expected_revision"))
            return res, res["case_revision"]
        return idem(request, ov, "allegations.snapshot", b, run, status=201)

    # ---------- 사건 이벤트·표결·수신처 (C) ----------
    @app.get("/v1/cases/{case_id}/events")
    async def events_list(request: Request, case_id: str):
        ov = session(request)
        return _ok(case_svc.list_events(ov.db, case_id), request.state.rid)

    @app.post("/v1/cases/{case_id}/events")
    async def events_add(request: Request, case_id: str):
        ov = session(request)
        b = await body_of(request)

        def run():
            res = case_svc.add_event(ov.db, case_id, b)
            return res, res["case_revision"]
        return idem(request, ov, "cases.event", b, run, status=201)

    @app.post("/v1/cases/{case_id}/steps/{step}/acknowledge")
    async def step_ack(request: Request, case_id: str, step: int):
        ov = session(request)
        b = await body_of(request)

        def run():
            rev = case_svc.acknowledge_review(ov.db, case_id, step, b.get("expected_revision"))
            return {"acknowledged": True}, rev
        return idem(request, ov, "steps.acknowledge", b, run)

    @app.post("/v1/cases/{case_id}/public-forms/{form_id}/export")
    async def public_form_export(request: Request, case_id: str, form_id: str):
        ov = session(request)
        b = await body_of(request)
        c = case_svc.get_case(ov.db, case_id)
        cap_id = b.get("capability_id")
        if cap_id:
            cap = capabilities.get(cap_id)
            if not cap or cap["expires"] < time.time():
                raise ApiError(409, "CAPABILITY_EXPIRED", "저장 위치를 다시 선택해 주세요.")
            dest = Path(cap["path"])
        elif settings.is_development:
            dest = settings.exports_dir
        else:
            raise ApiError(400, "CAPABILITY_REQUIRED", "저장 위치를 먼저 선택해 주세요.")
        return _ok(doc_svc.export_public_form(ov.db, form_id, dest, c["internal_number"]), request.state.rid)

    @app.get("/v1/cases/{case_id}/steps/{step}")
    async def step_get(request: Request, case_id: str, step: int):
        ov = session(request)
        if step not in STEPS:
            raise not_found("단계")
        c = case_svc.get_case(ov.db, case_id)
        meta = STEPS[step]
        drafts = case_svc.get_drafts(ov.db, case_id, step)
        return _ok({
            "step": step, "code": meta["code"], "title": meta["title"], "questions": meta["questions"],
            "implemented": step in IMPLEMENTED_STEPS, "milestone": STEP_MILESTONE.get(step),
            "documents": doc_svc.list_for_case(ov.db, c, step, settings.is_development),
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
        ov = session(request)
        b = await body_of(request)
        purpose = b.get("purpose", "general")
        if purpose not in ("general", "transition", "document"):
            raise ApiError(400, "BAD_PURPOSE", "purpose가 올바르지 않습니다.")
        c = case_svc.get_case(ov.db, case_id)
        ev = engine.evaluate(ov.db, c, int(b.get("step", c["current_step"])), purpose,
                             development=settings.is_development, ctx=dev_ctx(ov))
        for r in ev["results"]:
            r["sources"] = knowledge.get_articles(ov.db, r["source_ids"])
        return _ok(ev, request.state.rid, c["revision"])

    @app.post("/v1/cases/{case_id}/transitions")
    async def transition(request: Request, case_id: str):
        ov = session(request)
        b = await body_of(request)

        def run():
            res = transitions.transition(ov.db, case_id, b, development=settings.is_development, ctx=dev_ctx(ov))
            return res, res["case_revision"]
        return idem(request, ov, "cases.transition", b, run)

    # ---------- 대화·후보 ----------
    @app.get("/v1/cases/{case_id}/messages")
    async def messages_get(request: Request, case_id: str):
        ov = session(request)
        case_svc.get_case(ov.db, case_id)
        step = request.query_params.get("step")
        return _ok(conv.list_messages(ov.db, case_id, int(step) if step else None), request.state.rid)

    @app.post("/v1/cases/{case_id}/messages")
    async def messages_post(request: Request, case_id: str):
        ov = session(request)
        b = await body_of(request)

        def run():
            c = case_svc.get_case(ov.db, case_id)
            msgs = conv.post_message(ov.db, c, int(b.get("step", c["current_step"])), b.get("text", ""), b.get("mode", "auto"),
                                     adapter, request.state.rid, guide_item=b.get("guide_item"))
            return msgs, c["revision"]
        return idem(request, ov, "messages.post", b, run, status=201)

    def _extractor(case: dict, text: str, slot: str | None):
        st = adapter.status()
        ex, *_ = conv._run_extraction(text, case, slot, adapter, st)  # noqa: SLF001 — 규칙 + AI 구절 선택
        return ex.candidates

    def _router():
        """말 의도 판별(dialogue/intent). 실제 AI 모델을 쓸 수 있을 때만(개발 Mock은 규칙 + 되묻기)."""
        st = adapter.status()
        if not (st.available and st.kind == "llm" and hasattr(adapter, "complete_json")):
            return None
        from ..dialogue import intent  # noqa: PLC0415

        return lambda text, question, step, fields: intent.route_with(adapter.complete_json, text, question, fields)

    def _placer():
        """5~10단계 자리 고르기(dialogue/place): 실제 AI 모델이 있을 때만. 검증은 place.verify(코드)."""
        st = adapter.status()
        if not (st.available and st.kind == "llm" and hasattr(adapter, "complete_json")):
            return None
        from ..dialogue import place  # noqa: PLC0415

        return lambda text, question, keys: place.ask_with(adapter.complete_json, text, question, keys)

    def _structurer():
        """행위 답의 구조 해석(dialogue/structure): 실제 AI 모델이 있을 때만. 검사는 structure.apply(코드)."""
        st = adapter.status()
        if not settings.structure or not (st.available and st.kind == "llm" and hasattr(adapter, "complete_json")):
            return None
        from ..dialogue import structure  # noqa: PLC0415

        return lambda text, review=None: structure.ask_with(adapter.complete_json, text, review)

    def _kinder():
        """비위 유형 판정 보조(dialogue/kinds): 실제 AI 모델이 있을 때만. 받는 유형·근거 검사는 kinds.pick(코드)."""
        st = adapter.status()
        if not settings.kinds or not (st.available and st.kind == "llm" and hasattr(adapter, "complete_json")):
            return None
        from ..dialogue import kinds  # noqa: PLC0415

        return lambda text: kinds.ask_with(adapter.complete_json, text)

    def _changer():
        """4단계 달라진 점 AI 해석(dialogue/change): 실제 AI 모델이 있을 때만. 검증은 change.check(코드)."""
        st = adapter.status()
        if not settings.change or not (st.available and st.kind == "llm" and hasattr(adapter, "complete_json")):
            return None
        from ..dialogue import change  # noqa: PLC0415

        return lambda acts, said: change.ask_with(adapter.complete_json, acts, said)

    aheads: dict[int, Any] = {}

    def _recommender():
        """의무 조항·건명 AI 추천(dialogue/recommend): 실제 AI 모델이 있을 때만. 목록 밖 답은 코드가 버린다.
        미리 계산(dialogue/ahead, 2026-12-14)을 거쳐 부른다: 같은 입력의 추천을 뒤에서 미리 돌렸으면 그 결과를 바로 쓴다."""
        st = adapter.status()
        if not settings.recommend or not (st.available and st.kind == "llm" and hasattr(adapter, "complete_json")):
            return None
        from ..dialogue import ahead  # noqa: PLC0415
        if id(adapter) not in aheads:
            aheads.clear()
            aheads[id(adapter)] = ahead.Ahead(adapter)
        return aheads[id(adapter)]

    def _plan_ahead(db, case_id: str, step: int, msgs) -> None:
        """1단계를 마칠 때와 2단계 동안: 앞으로 물을 추천을 뒤에서 미리 돌린다(사용자가 읽고 답하는 시간을 씀)."""
        # 1단계는 문장 정리가 끝난 뒤(단계 정리 메시지)에만: 정리 요청보다 먼저 모델을 잡지 않게
        done1 = step == 1 and any(m.get("type") == "step_done" for m in msgs or [])
        if step != 2 and not done1:
            return
        rec = _recommender()
        if rec is None:
            return
        from ..dialogue import engine as dlg  # noqa: PLC0415
        try:
            dlg.plan_ahead(db, case_svc.get_case(db, case_id), rec)
        except Exception:  # noqa: BLE001 — 미리 계산은 보조 기능
            pass

    def _polisher():
        """혐의사실 문장 다듬기(dialogue/polish): 실제 AI 모델이 있을 때만. 검사는 polish.check(코드)."""
        st = adapter.status()
        if not settings.polish or not (st.available and st.kind == "llm" and hasattr(adapter, "complete_json")):
            return None
        from ..dialogue import polish  # noqa: PLC0415

        return lambda sentence: polish.ask_with(adapter.complete_json, sentence)

    def _reader(step: int = 0):
        """말 해석기(dialogue/interpret, P3): 한 번의 호출로 말을 조각으로 나눠 표시만 한다. 검증·판정은 엔진(코드).
        실제 AI 모델이 있을 때만, 설정 interpret가 'off'가 아닐 때만.
        칸 계약(settings.slot_contract)을 켜면 2~4단계는 마디 해석기(dialogue/clause): 코드가 마디로 나누고 AI는 칸 번호만 고른다."""
        st = adapter.status()
        if settings.interpret == "off" or not (st.available and st.kind == "llm" and hasattr(adapter, "complete_json")):
            return None
        from ..dialogue import clause, interpret  # noqa: PLC0415

        if settings.slot_contract == "targets" and 2 <= step <= 4:
            fn = lambda text, targets, turns: interpret.read_with(adapter.complete_json, text, targets, turns)  # noqa: E731
            fn.contract = True  # 말 해석기 그대로, 칸 목록만 넓힘
            return fn
        if settings.slot_contract == "clause" and 2 <= step <= 4:
            fn = lambda text, targets, turns: clause.read_with(adapter.complete_json, text, targets, turns)  # noqa: E731
            fn.contract = True  # 엔진: 칸 목록을 넓히고(갈림길 너머·앞 질문) 그 조각을 조건·이름표·규칙으로 확인한다
            return fn
        return lambda text, targets, turns: interpret.read_with(adapter.complete_json, text, targets, turns)

    def _dialogue_step(b: dict, c: dict) -> int:
        s = b.get("step", c["current_step"])
        if isinstance(s, bool) or not isinstance(s, int) or not 1 <= s <= 10:
            raise ApiError(422, "INVALID_STEP", "대화는 1~10단계에서 쓸 수 있어요.")
        return s

    @app.post("/v1/cases/{case_id}/dialogue/start")
    async def dialogue_start(request: Request, case_id: str):
        """대화 엔진(재설계): 단계 시작 안내와 첫 질문(단계마다 한 번)."""
        ov = session(request)
        b = await body_of(request)

        def run():
            from ..dialogue import engine as dlg  # noqa: PLC0415
            c = case_svc.get_case(ov.db, case_id)
            step = _dialogue_step(b, c)
            msgs = dlg.start_step(ov.db, c, step, request.state.rid, recommender=_recommender(), recommend_later=True)
            _plan_ahead(ov.db, case_id, step, msgs)
            return msgs, c["revision"]
        return await idem_off(request, ov, "dialogue.start", b, run, status=201)

    @app.post("/v1/cases/{case_id}/dialogue/messages")
    async def dialogue_message(request: Request, case_id: str):
        """대화 엔진(재설계): 사용자 문장을 바로 반영하고 다음 질문을 돌려준다."""
        ov = session(request)
        b = await body_of(request)

        def run():
            from ..dialogue import engine as dlg  # noqa: PLC0415
            c = case_svc.get_case(ov.db, case_id)
            step = _dialogue_step(b, c)
            case_svc.assert_revision(ov.db, case_id, b.get("expected_revision"))  # 바로 반영하므로 낡은 화면에서 보낸 답은 거절
            msgs = dlg.handle(ov.db, c, step, b.get("text", ""),
                              lambda text, case, slot: _extractor(case, text, slot), request.state.rid,
                              can_summarize=adapter.status().available and hasattr(adapter, "complete_json"),
                              router=_router(), placer=_placer(), reader=_reader(step),
                              read_all=settings.interpret == "always", read_wide=settings.interpret == "wide",
                              structurer=_structurer(), polisher=_polisher(), recommender=_recommender(), polish_later=True,
                              kinder=_kinder(), changer=_changer())
            _plan_ahead(ov.db, case_id, step, msgs)
            return msgs, case_svc.get_case(ov.db, case_id)["revision"]
        # 추출에 AI를 쓰면 다른 요청(문장 강조)이 모델을 쓰는 동안 기다릴 수 있다. 이벤트 루프를 막지 않게 작업 스레드에서 처리한다.
        return await run_in_threadpool(idem, request, ov, "dialogue.message", b, run, 201)

    @app.post("/v1/cases/{case_id}/messages/{message_id}/polish")
    async def message_polish(request: Request, case_id: str, message_id: str):
        """1단계 마무리의 혐의사실 문장 정리(2026-12-11 사용자 요청): 화면이 '정리하고 있어요' 알림을 보인 뒤 이 요청을 보낸다.
        AI가 정리한 글(검사 통과분)을 반영하고 단계 정리 메시지를 붙인다. 같은 알림에 겹친 요청은 앞 요청 결과를 쓴다."""
        ov = session(request)
        b = await body_of(request)

        def run():
            from ..dialogue import engine as dlg  # noqa: PLC0415
            r = ov.db.q1("SELECT * FROM chat_messages WHERE id = ? AND case_id = ?", (message_id, case_id))
            if not r:
                raise not_found("메시지")
            c = case_svc.get_case(ov.db, case_id)
            msgs = dlg.polish_now(ov.db, c, r["step"], message_id, request.state.rid, _polisher())
            _plan_ahead(ov.db, case_id, r["step"], msgs)
            return msgs, case_svc.get_case(ov.db, case_id)["revision"]
        async with _hl_lock("polish", case_id, message_id):
            return await run_in_threadpool(idem, request, ov, "messages.polish", b, run, 201)

    @app.post("/v1/cases/{case_id}/messages/{message_id}/recommend")
    async def message_recommend(request: Request, case_id: str, message_id: str):
        """2단계 추천 질문(2026-12-14 사용자 요청): 추천에 3초 이상 걸릴 것 같으면 엔진이 '추천하고 있어요' 알림을 먼저 보내고,
        화면이 기다림 화면을 보이며 이 요청으로 추천 질문을 받는다. 같은 알림에 겹친 요청은 앞 결과를 쓴다."""
        ov = session(request)
        b = await body_of(request)

        def run():
            from ..dialogue import engine as dlg  # noqa: PLC0415
            r = ov.db.q1("SELECT * FROM chat_messages WHERE id = ? AND case_id = ?", (message_id, case_id))
            if not r:
                raise not_found("메시지")
            c = case_svc.get_case(ov.db, case_id)
            msgs = dlg.recommend_now(ov.db, c, r["step"], message_id, request.state.rid, _recommender())
            return msgs, case_svc.get_case(ov.db, case_id)["revision"]
        async with _hl_lock("recommend", case_id, message_id):
            return await run_in_threadpool(idem, request, ov, "messages.recommend", b, run, 201)

    @app.post("/v1/cases/{case_id}/messages/{message_id}/group")
    async def message_group(request: Request, case_id: str, message_id: str):
        """2단계 마지막 정리(2026-12-14 사용자 요청): 같은 징계건명의 사실을 한 항으로 묶고 단계 정리 메시지를 붙인다."""
        ov = session(request)
        b = await body_of(request)

        def run():
            from ..dialogue import engine as dlg  # noqa: PLC0415
            r = ov.db.q1("SELECT * FROM chat_messages WHERE id = ? AND case_id = ?", (message_id, case_id))
            if not r:
                raise not_found("메시지")
            c = case_svc.get_case(ov.db, case_id)
            msgs = dlg.group_now(ov.db, c, r["step"], message_id, request.state.rid)
            return msgs, case_svc.get_case(ov.db, case_id)["revision"]
        async with _hl_lock("group", case_id, message_id):
            return await run_in_threadpool(idem, request, ov, "messages.group", b, run, 201)

    @app.post("/v1/cases/{case_id}/messages/{message_id}/undo")
    async def message_undo(request: Request, case_id: str, message_id: str):
        ov = session(request)
        b = await body_of(request)

        def run():
            from ..dialogue import apply as dlg_apply  # noqa: PLC0415
            rev = dlg_apply.undo(ov.db, case_id, message_id, b.get("expected_revision"))
            c = case_svc.get_case(ov.db, case_id)
            if b.get("step") is not None:  # 대화 화면에서 되돌리면 비게 된 칸을 다시 묻는다
                from ..dialogue import engine as dlg  # noqa: PLC0415
                dlg.reask(ov.db, c, _dialogue_step(b, c), request.state.rid, recommender=_recommender())
            return c, rev
        return await idem_off(request, ov, "messages.undo", b, run)

    hl_locks: dict[tuple[str, str, str], Any] = {}  # (작업, 사건, 메시지) → asyncio.Lock: 같은 답변에 모델을 두 번 돌리지 않는다

    def _hl_lock(kind: str, case_id: str, message_id: str):
        import asyncio  # noqa: PLC0415
        if len(hl_locks) > 256:  # 쓰지 않는 잠금은 정리
            for k in [k for k, v in hl_locks.items() if not v.locked()]:
                hl_locks.pop(k, None)
        return hl_locks.setdefault((kind, case_id, message_id), asyncio.Lock())

    def _cited_target(ov, case_id: str, message_id: str):
        r = ov.db.q1("SELECT * FROM chat_messages WHERE id = ? AND case_id = ?", (message_id, case_id))
        if not r:
            raise not_found("메시지")
        p = loads(r["payload_json"])
        if r["type"] != "answer" or p.get("kind") or p.get("status") != "cited":
            raise ApiError(422, "NOT_CITED_ANSWER", "근거를 찾은 답변에만 문장 강조를 할 수 있어요.")
        return r, p

    def _highlight_of(ov, case_id: str, message_id: str, step: int):
        for m in ov.db.q("SELECT * FROM chat_messages WHERE case_id = ? AND step = ? AND type = 'answer' ORDER BY rowid", (case_id, step)):
            p = loads(m["payload_json"])
            if p.get("kind") == "answer_highlight" and p.get("for") == message_id:
                return {"id": m["id"], "case_id": case_id, "step": step, "role": m["role"], "type": "answer_highlight", "payload": p,
                        "request_id": m["request_id"], "created_at": m["created_at"]}
        return None

    def _qa_inputs(ov, case_id: str, p: dict):
        """모델에 넘길 질문: 사용자가 한 말 그대로. 이어 묻기로 합쳐 찾았으면 앞 질문을 따로 넘긴다(합친 검색어는 넘기지 않음)."""
        from ..dialogue import plan as dplan  # noqa: PLC0415
        c = case_svc.get_case(ov.db, case_id)
        redact = [dplan.val(c["subject"], "name"), *[dplan.val(x["fields"], "alias") for x in c["parties"]]]
        prev = p.get("follow_up_of") if p.get("search_question") else None
        return p.get("question", ""), prev, p.get("sources") or [], [x for x in redact if x]

    @app.post("/v1/cases/{case_id}/messages/{message_id}/highlight")
    async def message_highlight(request: Request, case_id: str, message_id: str):
        """근거 인용 답변에서 질문에 답하는 원문 문장 고르기(계획 5, RAG 생성 단계 — 원문 강조형). 같은 답변에는 하나만 만든다.
        모델 호출은 오래 걸리므로 별도 스레드에서 하고, DB 기록은 여기서 한다. 같은 답변에 대한 요청이 겹치면 앞 요청이 끝나길 기다려
        그 결과를 돌려준다(모델을 두 번 돌리지 않음). AI 설명은 강조를 먼저 보이도록 별도 요청(/explain)으로 만든다(2026-12-02)."""
        from ..dialogue import engine as dlg  # noqa: PLC0415
        from ..dialogue import qa  # noqa: PLC0415
        from ..inference import explainer  # noqa: PLC0415
        ov = session(request)
        b = await body_of(request)
        async with _hl_lock("highlight", case_id, message_id):
            r, p = _cited_target(ov, case_id, message_id)
            res = None
            if _highlight_of(ov, case_id, message_id, r["step"]) is None:
                q_text, prev, srcs, red = _qa_inputs(ov, case_id, p)
                if p.get("reference_only"):  # 교재만 찾은 답: 문장 강조 없이 AI 설명만 만든다(2026-12-09)
                    res = {"state": "skipped", "picks": []}
                elif adapter.status().available and hasattr(adapter, "complete_json"):
                    res = await run_in_threadpool(qa.select, adapter, q_text, srcs, red, prev)
                else:
                    res = {"state": "failed", "picks": [], "reason": "AI를 쓸 수 없음"}
                if await run_in_threadpool(explainer.get) is not None:  # AI 설명은 /explain에서 만든다(화면은 '설명 정리 중…')
                    res = {**res, "explanation": {"state": "pending", "notice": explainer.NOTICE}}

            def run():
                r2, _p = _cited_target(ov, case_id, message_id)
                ex = _highlight_of(ov, case_id, message_id, r2["step"])
                if ex:
                    return ex, None
                c = case_svc.get_case(ov.db, case_id)
                return dlg._msg(ov.db, c, r2["step"], "assistant", "answer_highlight", {"for": message_id, **(res or {"state": "failed", "picks": []}), "notice": qa.NOTICE},
                                request.state.rid), None  # noqa: SLF001
            return idem(request, ov, "messages.highlight", b, run)

    @app.post("/v1/cases/{case_id}/messages/{message_id}/explain")
    async def message_explain(request: Request, case_id: str, message_id: str):
        """AI 설명(A.X 4.0 Light, 사용자 결정 2026-12-01): 문장 강조가 나온 뒤 따로 만든다(2026-12-02, 강조를 먼저 보이게).
        문장 고르기와 같은 근거 목록을 쓴다(지시문은 다름, 2026-12-02 재평가). 결과는 강조 메시지에 덧붙인다.
        화면은 '원문 확인 필요' 표시와 함께 원문·강조 위에 보인다. 같은 답변에는 한 번만 만든다."""
        from ..dialogue import qa  # noqa: PLC0415
        from ..inference import explainer  # noqa: PLC0415
        ov = session(request)
        b = await body_of(request)
        async with _hl_lock("explain", case_id, message_id):
            r, p = _cited_target(ov, case_id, message_id)
            hl = _highlight_of(ov, case_id, message_id, r["step"])
            if hl is None:
                raise ApiError(409, "HIGHLIGHT_FIRST", "문장 강조가 끝난 뒤 AI 설명을 만들 수 있어요.", retryable=True)
            e = None
            if (hl["payload"].get("explanation") or {}).get("state") == "pending":
                ex = await run_in_threadpool(explainer.get)
                if ex is None:
                    e = {"state": "failed", "text": "", "outside_numbers": []}
                else:
                    q_text, prev, srcs, red = _qa_inputs(ov, case_id, p)
                    srcs = qa.fit(adapter, q_text, srcs, red, prev)  # 문장 고르기와 같은 근거
                    e = await run_in_threadpool(ex.explain, q_text, srcs, red, prev)

            def run():
                r2, _p = _cited_target(ov, case_id, message_id)
                cur = _highlight_of(ov, case_id, message_id, r2["step"])
                if e is not None and (cur["payload"].get("explanation") or {}).get("state") == "pending":
                    pl = {**cur["payload"], "explanation": {**e, "notice": explainer.NOTICE}}
                    ov.db.x("UPDATE chat_messages SET payload_json = ? WHERE id = ?", (dumps(pl), cur["id"]))
                    cur = {**cur, "payload": pl}
                return cur, None
            return idem(request, ov, "messages.explain", b, run)

    @app.post("/v1/cases/{case_id}/messages/{message_id}/feedback")
    async def message_feedback(request: Request, case_id: str, message_id: str):
        """AI 설명 사용자 검증(2026-12-02 사용자 요청): 맞음/틀림과 바른 해석을 기록한다.
        save_note이면 바른 해석을 '검토된 해석' 메모로 저장해, 같은 조문이 찾아질 때 근거로 함께 보이고 AI 설명에도 쓰인다."""
        from ..retrieval import notes  # noqa: PLC0415
        ov = session(request)
        b = await body_of(request)
        verdict = b.get("verdict")
        if verdict not in ("right", "wrong"):
            raise ApiError(400, "BAD_VERDICT", "판정은 맞음 또는 틀림이어야 해요.")
        note = (b.get("note") or "").strip()
        if b.get("save_note") and len(note) < 10:
            raise ApiError(400, "NOTE_TOO_SHORT", "해석 메모로 저장하려면 바른 해석을 10자 이상 적어 주세요.")

        def run():
            r, p = _cited_target(ov, case_id, message_id)
            hl = _highlight_of(ov, case_id, message_id, r["step"])
            ex = (hl or {}).get("payload", {}).get("explanation") or {}
            arts = [s["id"] for s in p.get("sources") or [] if s.get("doc_id") != notes.DOC_ID]
            fb = notes.add_feedback(ov.db, case_id, message_id, p.get("question", ""), ex.get("text") or "", verdict, note, arts)
            saved = None
            if b.get("save_note") and note:
                title = (b.get("note_title") or p.get("question") or "사용자 확인 해석").strip()
                saved = notes.add(ov.db, arts, title, note, f"사용자 확인 {now_utc()[:10]}(대화 중 AI 설명 검증)")
            if hl is not None:
                pl = {**hl["payload"], "explanation": {**ex, "feedback": {**fb, "note_id": saved["id"] if saved else None}}}
                ov.db.x("UPDATE chat_messages SET payload_json = ? WHERE id = ?", (dumps(pl), hl["id"]))
            return {"feedback": fb, "note": saved}, None
        return idem(request, ov, "messages.feedback", b, run)

    def _require_operator() -> None:
        if not settings.is_operator:
            raise ApiError(403, "OPERATOR_ONLY", "개발자·운영자만 쓸 수 있는 기능입니다.")

    @app.get("/v1/ai-review")
    async def ai_review(request: Request):
        """AI 설명 검증 기록과 해석 메모(설정 화면). 평가 세트·학습 자료로 쓸 수 있게 모은다."""
        from ..retrieval import notes  # noqa: PLC0415
        ov = session(request)
        _require_operator()
        return _ok({"feedback": notes.list_feedback(ov.db), "notes": notes.all_notes(ov.db, include_inactive=True)}, request.state.rid)

    @app.post("/v1/ai-review/notes/{note_id}/active")
    async def ai_note_active(request: Request, note_id: str):
        from ..retrieval import notes  # noqa: PLC0415
        ov = session(request)
        _require_operator()
        b = await body_of(request)

        def run():
            if not ov.db.q1("SELECT id FROM interpretation_notes WHERE id = ?", (note_id,)):
                raise not_found("해석 메모")
            notes.set_active(ov.db, note_id, bool(b.get("active")))
            return {"id": note_id, "active": bool(b.get("active"))}, None
        return idem(request, ov, "aiReview.noteActive", b, run)

    # ---------- 문서 ----------
    @app.post("/v1/cases/{case_id}/documents")
    async def doc_create(request: Request, case_id: str):
        ov = session(request)
        b = await body_of(request)

        def run():
            c = case_svc.get_case(ov.db, case_id)
            v = doc_svc.generate(ov.db, settings.blobs_dir, ov.keys["blob"], c, b.get("type_id", ""), b.get("expected_revision"),
                                 settings.is_development)
            return v, c["revision"]
        return idem(request, ov, "documents.create", b, run, status=201)

    @app.get("/v1/cases/{case_id}/documents/{type_id}/layout")
    async def doc_layout(request: Request, case_id: str, type_id: str):
        ov = session(request)
        c = await off(case_svc.get_case, ov.db, case_id)
        # 서식 채움·그리기는 수백 ms가 걸려 이벤트 루프에서 하면 그동안 다른 요청이 멈춘다(2026-12-15 외부 감사)
        lay = await off(doc_svc.layout_for, ov.db, c, type_id, settings.is_development, settings.blobs_dir, ov.keys["blob"])
        return _ok(lay, request.state.rid, c["revision"])

    @app.get("/v1/document-versions/{version_id}/preview")
    async def doc_preview(request: Request, version_id: str):
        ov = session(request)
        return _ok(doc_svc.preview(ov.db, version_id), request.state.rid)

    @app.post("/v1/document-versions/{version_id}/complete")
    async def doc_complete(request: Request, version_id: str):
        ov = session(request)
        b = await body_of(request)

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
        return idem(request, ov, "documents.complete", b, run)

    @app.post("/v1/document-versions/{version_id}/export")
    async def doc_export(request: Request, version_id: str):
        ov = session(request)
        b = await body_of(request)

        def run():
            v = ov.db.q1("SELECT d.case_id FROM document_versions dv JOIN documents d ON d.id = dv.document_id WHERE dv.id = ?", (version_id,))
            if v is None:
                raise not_found("문서 버전")
            cap_id = b.get("capability_id")
            name = None
            if cap_id:
                cap = capabilities.get(cap_id)
                if not cap or cap["expires"] < time.time() or cap["kind"] not in ("export_dir", "export_file"):
                    raise ApiError(409, "CAPABILITY_EXPIRED", "저장 위치를 다시 선택해 주세요.")
                dest = Path(cap["path"])
                if cap["kind"] == "export_file":  # 저장 대화상자에서 고른 파일 이름 그대로(덮어쓰기 확인은 OS 대화상자)
                    dest, name = dest.parent, dest.name
            elif settings.is_development:
                cap_id, dest = "dev-exports", settings.exports_dir
            else:
                raise ApiError(400, "CAPABILITY_REQUIRED", "저장 위치를 먼저 선택해 주세요.")
            c = case_svc.get_case(ov.db, v["case_id"])
            return doc_svc.export(ov.db, settings.blobs_dir, ov.keys["blob"], version_id, c, dest, cap_id, name), None
        return idem(request, ov, "documents.export", b, run)

    @app.post("/v1/document-versions/{version_id}/open-copy")
    async def doc_open_copy(request: Request, version_id: str):
        """'한글로 열기': 현재 초안을 데이터 폴더의 열기용 폴더(settings.open_copies_dir)에 새 이름으로 내보낸다.
        여는 일(OS 기본 연결 프로그램)은 main이 한다. 이전에 연 파일이 한글에서 열려 있어도 덮어쓰지 않고 (2)·(3)을 붙인다."""
        ov = session(request)
        b = await body_of(request)

        def run():
            v = ov.db.q1("SELECT d.case_id FROM document_versions dv JOIN documents d ON d.id = dv.document_id WHERE dv.id = ?", (version_id,))
            if v is None:
                raise not_found("문서 버전")
            c = case_svc.get_case(ov.db, v["case_id"])
            r = doc_svc.export(ov.db, settings.blobs_dir, ov.keys["blob"], version_id, c, settings.open_copies_dir, "open-copy")
            p = Path(r["path"])
            # 한글에서 저장하면 되가져온다(2026-12-12 사용자 요청): 연 사본을 기억해 두고 화면이 저장 여부를 묻는다(hangul-sync)
            open_copies[str(p)] = {"case_id": c["id"], "version_id": version_id, "mtime": p.stat().st_mtime_ns}
            return {**r, "notice": "한글에서 고친 뒤 저장(Ctrl+S)하면 우측 초안과 이후 단계 문서에 반영돼요. "
                                   "이 사본은 이 PC의 프로그램 데이터 폴더에 암호화 없이 저장됩니다."}, None
        return idem(request, ov, "documents.openCopy", b, run)

    open_copies: dict[str, dict] = {}  # 한글로 연 사본 경로 → {사건, 판, 마지막으로 읽은 수정 시각}

    @app.post("/v1/cases/{case_id}/hangul-sync")
    async def hangul_sync(request: Request, case_id: str):
        """한글로 연 사본이 저장되었으면 읽어 반영한다(화면이 몇 초마다 부름). 바뀐 칸은 사건 정보·혐의사실·이 문서 칸에 넣고
        (반영 알림·'취소해 주세요'로 되돌림), 저장한 파일은 이 문서의 새 판으로 둔다. 바뀐 것이 없으면 아무것도 하지 않는다."""
        from starlette.concurrency import run_in_threadpool  # noqa: PLC0415
        ov = session(request)
        b = await body_of(request)

        def run():
            from ..documents import hwpx as _H  # noqa: PLC0415
            from ..dialogue import apply as A, engine as dlg  # noqa: PLC0415
            done, watching = [], 0
            for path, rec in list(open_copies.items()):
                if rec["case_id"] != case_id:
                    continue
                f = Path(path)
                if not f.exists():
                    open_copies.pop(path, None)
                    continue
                watching += 1
                m = f.stat().st_mtime_ns
                if m == rec["mtime"]:
                    continue
                try:
                    data = f.read_bytes()
                    _H.read_package(data)  # 한글이 아직 쓰는 중이면 다음에 다시 읽는다
                except Exception:  # noqa: BLE001
                    continue
                rec["mtime"] = m
                c = case_svc.get_case(ov.db, case_id)
                got = doc_svc.import_hangul(ov.db, settings.blobs_dir, ov.keys["blob"], c, rec["version_id"], data)
                if not got["changed"]:
                    continue
                step = int(b.get("step") or c.get("current_step") or 1)
                if got["items"]:
                    text = (f"한글에서 저장한 「{got['title']}」의 고친 내용을 반영했어요: {', '.join(dict.fromkeys(got['labels']))}. "
                            "잘못 반영되었으면 ‘취소해 주세요’라고 말씀해 주세요.")
                    note = dlg._msg(ov.db, c, step, "assistant", "applied", {"text": text, "changes": []}, request.state.rid)  # noqa: SLF001
                    A.apply_values(ov.db, c, got["items"], note["id"])
                    c = case_svc.get_case(ov.db, case_id)
                    if any(it["path"].startswith("/acts/") for it in got["items"]) and c.get("allegation_snapshot"):
                        case_svc.create_allegation_snapshot(ov.db, case_id, c["revision"])  # 이후 단계 문서가 고친 혐의사실을 쓰게
                        c = case_svc.get_case(ov.db, case_id)
                if got["free"] or got["items"]:
                    v = doc_svc.store_hangul_version(ov.db, settings.blobs_dir, ov.keys["blob"], case_id, got["type_id"], data)
                    rec["version_id"] = v["id"]  # 다음 저장은 이 판과 견준다
                if got["free"]:
                    dlg._msg(ov.db, c, step, "assistant", "notice", {"text": (  # noqa: SLF001
                        f"한글에서 저장한 「{got['title']}」의 서식 칸 밖 수정(문구·줄·글자 모양)은 저장한 파일 그대로 이 문서로 써요. "
                        "사건 정보가 바뀌면 새 초안이 만들어지니, 그때 문서 위의 ‘한글 수정본 계속 쓰기’를 눌러 주세요.")}, request.state.rid)
                done.append({"type_id": got["type_id"], "title": got["title"], "labels": got["labels"], "free": bool(got["free"])})
            return {"applied": done, "watching": watching}, case_svc.get_case(ov.db, case_id)["revision"]
        return await run_in_threadpool(idem, request, ov, "documents.hangulSync", b, run, 200, lambda d: bool(d.get("applied")))

    @app.post("/v1/document-versions/{version_id}/hangul-adopt")
    async def hangul_adopt(request: Request, version_id: str):
        """사건 정보가 바뀐 뒤에도 한글에서 저장한 파일을 이 문서로 계속 쓴다(지금 사건 판으로 새 판)."""
        ov = session(request)
        b = await body_of(request)

        def run():
            v = ov.db.q1("SELECT d.case_id FROM document_versions dv JOIN documents d ON d.id = dv.document_id WHERE dv.id = ?", (version_id,))
            if v is None:
                raise not_found("문서 버전")
            c = case_svc.get_case(ov.db, v["case_id"])
            return doc_svc.adopt_hangul(ov.db, settings.blobs_dir, ov.keys["blob"], c, version_id), c["revision"]
        return idem(request, ov, "documents.hangulAdopt", b, run)

    @app.post("/v1/cases/{case_id}/documents/export-all")
    async def doc_export_all(request: Request, case_id: str):
        """사건 문서 전체를 zip 하나로(2026-12-12 사용자 요청: 종결 = 삭제 전에 내려받기)."""
        ov = session(request)
        b = await body_of(request)

        def run():
            c = case_svc.get_case(ov.db, case_id)
            cap_id = b.get("capability_id")
            if cap_id:
                cap = capabilities.get(cap_id)
                if not cap or cap["expires"] < time.time() or cap["kind"] != "export_file":
                    raise ApiError(409, "CAPABILITY_EXPIRED", "저장 위치를 다시 선택해 주세요.")
                dest = Path(cap["path"])
            elif settings.is_development:
                d = settings.exports_dir
                name, i = doc_svc.zip_base_name(c) + ".zip", 2
                while (d / name).exists():
                    name = f"{doc_svc.zip_base_name(c)}({i}).zip"
                    i += 1
                dest = d / name
            else:
                raise ApiError(400, "CAPABILITY_REQUIRED", "저장 위치를 먼저 선택해 주세요.")
            return doc_svc.export_all(ov.db, settings.blobs_dir, ov.keys["blob"], c, dest, settings.is_development), None
        return await idem_off(request, ov, "documents.exportAll", b, run)

    @app.get("/v1/internal/cases/{case_id}/export-all-name")
    async def doc_export_all_name(request: Request, case_id: str):
        """main 전용: 일괄 내려받기 저장 대화상자의 기본 이름과 사건 폴더."""
        ov = session(request)
        c = case_svc.get_case(ov.db, case_id)
        return _ok({"file_name": doc_svc.zip_base_name(c) + ".zip", "case_folder": doc_svc.case_folder_name(c)}, request.state.rid)

    @app.get("/v1/internal/document-versions/{version_id}/export-name")
    async def doc_export_name(request: Request, version_id: str):
        """main 전용: 저장 대화상자의 기본 파일 이름('YYMMDD 문서명(계급 성명).hwpx')."""
        ov = session(request)
        v = ov.db.q1("SELECT d.case_id, d.type_id FROM document_versions dv JOIN documents d ON d.id = dv.document_id WHERE dv.id = ?", (version_id,))
        if v is None:
            raise not_found("문서 버전")
        c = case_svc.get_case(ov.db, v["case_id"])
        # case_folder: 기본 저장 폴더 C:\ProgramData\DisciplineAssistant\[사건명]의 사건명(2026-12-03 사용자 요청, 파일 이름에 못 쓰는 글자 제외)
        return _ok({"file_name": doc_svc.export_base_name(c, v["type_id"]) + ".hwpx",
                    "case_folder": doc_svc.case_folder_name(c)}, request.state.rid)

    # ---------- main 전용(renderer 허용 목록에 없음) ----------
    @app.post("/v1/internal/capabilities")
    async def cap_issue(request: Request):
        session(request)
        b = await body_of(request)
        p = Path(str(b.get("path", "")))
        kind = b.get("kind")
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
        capabilities[cid] = {"kind": kind, "path": str(p), "expires": time.time() + 600}
        return _ok({"capability_id": cid, "expires_in": 600}, request.state.rid)

    # ---------- 법령·서식 ----------
    @app.get("/v1/knowledge/documents")
    async def kn_docs(request: Request):
        ov = session(request)
        return _ok(knowledge.list_documents(ov.db), request.state.rid)

    @app.get("/v1/knowledge/search")
    async def kn_search(request: Request):
        ov = session(request)
        qp = request.query_params
        # scope=browse: 법령·서식 화면 검색(참고 자료인 편람·통계·도로교통법은 빼고 찾음, 2026-12-02 사용자 의견)
        exclude = knowledge.SEARCH_HIDDEN if qp.get("scope") == "browse" else ()
        return _ok(await off(lambda: knowledge.search(ov.db, qp.get("q", ""), qp.get("doc_id") or None, qp.get("effective_date") or None,
                                                      exclude=exclude)), request.state.rid)

    @app.get("/v1/knowledge/terms")
    async def kn_terms(request: Request):
        session(request)
        from ..retrieval import terms  # noqa: PLC0415
        return _ok(terms.hints(request.query_params.get("q", "")[:100]), request.state.rid)

    @app.get("/v1/knowledge/documents/{doc_id}/articles")
    async def kn_toc(request: Request, doc_id: str):
        ov = session(request)
        return _ok(knowledge.list_articles(ov.db, doc_id, request.query_params.get("full") == "1"), request.state.rid)

    @app.get("/v1/knowledge/forms/{form_id:path}/layout")
    async def kn_form_layout(request: Request, form_id: str):
        session(request)
        return _ok(await run_in_threadpool(knowledge.form_layout, form_id), request.state.rid)

    @app.get("/v1/knowledge/forms/{form_id:path}/pdf")
    async def kn_form_pdf(request: Request, form_id: str):
        session(request)
        return _ok(await run_in_threadpool(knowledge.form_pdf, form_id), request.state.rid)

    @app.get("/v1/knowledge/articles/{article_id:path}")
    async def kn_article(request: Request, article_id: str):
        ov = session(request)
        return _ok(knowledge.get_article(ov.db, article_id), request.state.rid)

    @app.get("/v1/knowledge/forms")
    async def kn_forms(request: Request):
        ov = session(request)
        mapping = json.loads(knowledge.FORM_CANDIDATES.read_text("utf-8")) if knowledge.FORM_CANDIDATES.exists() else {"candidates": []}
        return _ok({"attachments": knowledge.list_attachments(ov.db), "mapping": mapping}, request.state.rid)

    # ---------- 설정·백업 ----------
    @app.get("/v1/settings")
    async def settings_get(request: Request):
        ov = session(request)
        rows = {r["key"]: loads(r["value_json"]) for r in ov.db.q("SELECT * FROM settings")}
        st = adapter.status()
        backups = [{**dict(r), "file_name": backup_svc.file_name_for(r["created_at"], r["id"])}
                   for r in ov.db.q("SELECT id, created_at, kind, app_version, schema_version, verified_state FROM backup_history "
                                    "ORDER BY created_at DESC LIMIT 20")]
        return _ok({"profile": settings.profile, "operator": settings.is_operator, "auto_lock_minutes": settings.auto_lock_minutes, "values": rows,
                    "ai": {"available": st.available, "kind": st.kind, "build_id": st.build_id, "reason": st.reason},
                    "cipher_version": ov.db.cipher_version(), "schema_version": ov.db.schema_version, "backups": backups},
                   request.state.rid)

    @app.patch("/v1/settings")
    async def settings_patch(request: Request):
        ov = session(request)
        b = await body_of(request)
        allowed = {"recipient.routes": list, **{k: str for k in doc_svc.SETTINGS_KEYS}}
        if settings.is_development:
            allowed["dev.demo_block_step"] = (int, type(None))
        for k, v in (b.get("values") or {}).items():
            if k not in allowed or not isinstance(v, allowed[k]):
                raise ApiError(400, "SETTING_NOT_ALLOWED", f"변경할 수 없는 설정입니다: {k}")
            if k == "recipient.routes":
                v = committee.validate_route_settings(v)
            ov.db.x("INSERT INTO settings(key, value_json) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
                    (k, dumps(v)))
        return _ok({"updated": list((b.get("values") or {}).keys())}, request.state.rid)

    @app.post("/v1/backups")
    async def backup_create(request: Request):
        ov = session(request)
        b = await body_of(request)

        kind = "exit" if b.get("kind") == "exit" else "manual"  # exit: 프로그램 종료 때 '백업 후 종료'

        def run():
            res = backup_svc.backup_and_prune(ov.db, state.header, ov.keys, settings.blobs_dir, settings.backups_dir, kind)
            ov.backup_since = time.monotonic()
            return res, None
        return await idem_off(request, ov, "backups.create", b, run, status=201)

    @app.post("/v1/backups/auto")
    async def backup_auto(request: Request):
        """화면이 몇 분마다 부른다. 잠금 해제(또는 마지막 자동 백업) 뒤 30분이 지났고 바뀐 내용이 있으면 백업하고 직전 백업을 지운다.
        사용자가 한 일이 아니므로 자동 잠금 시간을 늘리지 않는다(touch=False)."""
        ov = state.require(request.headers.get("X-DA-Session"), touch=False)
        now = time.monotonic()
        res = await off(backup_svc.auto_backup_if_due, ov.db, state.header, ov.keys, settings.blobs_dir, settings.backups_dir, ov.backup_since, now)
        if res.get("skipped") != "not_due":
            ov.backup_since = now  # 바뀐 내용이 없어도 다음 확인은 30분 뒤
        return _ok(res, request.state.rid)

    @app.get("/v1/backups/status")
    async def backup_status(request: Request):
        """종료 확인용: 마지막 백업 뒤 바뀐 내용이 있는지."""
        ov = state.require(request.headers.get("X-DA-Session"), touch=False)
        return _ok({"has_changes": backup_svc.has_changes(ov.db)}, request.state.rid)

    def _cap_path(cap_id, kind):
        cap = capabilities.get(cap_id or "")
        if not cap or cap["expires"] < time.time() or cap["kind"] != kind:
            raise ApiError(409, "CAPABILITY_EXPIRED", "파일이나 위치를 다시 선택해 주세요.")
        return Path(cap["path"])

    def _import_path(b: dict, suffix: str, default_dir: Path) -> Path:
        """main이 OS 대화상자로 고른 파일(import_file capability). 개발 프로필에서는 기본 폴더의 파일 이름도 허용."""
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
        ov = session(request)
        b = await body_of(request)

        def run():
            if b.get("capability_id"):
                dest = _cap_path(b["capability_id"], "export_dir")
            elif settings.is_development:
                dest = settings.exports_dir
            else:
                raise ApiError(400, "CAPABILITY_REQUIRED", "저장 위치를 먼저 선택해 주세요.")
            return backup_svc.export_backup(ov.db, settings.backups_dir, backup_id, dest), None
        return await idem_off(request, ov, "backups.export", b, run)

    @app.post("/v1/restores/inspect")
    async def restore_inspect(request: Request):
        ov_ = session(request)
        b = await body_of(request)
        if b.get("backup_id"):  # 이 PC 백업 목록에서 고른 백업(파일 선택 창 없이)
            row = ov_.db.q1("SELECT id, created_at FROM backup_history WHERE id = ?", (str(b["backup_id"]),))
            if row is None:
                raise not_found("백업")
            p = settings.backups_dir / backup_svc.file_name_for(row["created_at"], row["id"])
            if not p.exists():
                raise ApiError(404, "BACKUP_FILE_MISSING", "백업 파일이 없습니다.")
        else:  # 내보낸 백업 등 다른 곳의 .dabk 파일(데스크톱: 파일 선택 창)
            p = _import_path(b, ".dabk", settings.backups_dir)
        staging = settings.data_dir / "restore-staging"
        answers = b.get("answers") if isinstance(b.get("answers"), list) else None
        res = await off(lambda: backup_svc.stage_restore(p, staging, password=b.get("password"), recovery_key=b.get("recovery_key"), answers=answers))
        restore_tokens[res["inspect_token"]] = res
        out = {k: res[k] for k in ("backup_id", "created_at", "app_version", "schema_version", "case_count", "integrity_ok", "blob_count", "inspect_token")}
        if res["schema_version"] > state_schema():
            raise ApiError(422, "BACKUP_SCHEMA_NEWER", "이 앱보다 새 버전에서 만든 백업이라 복원할 수 없습니다.")
        return _ok({**out, "commit_available": True,
                    "notices": ["복원하면 현재 자료를 이 백업으로 바꿉니다. 바꾸기 전에 현재 자료를 자동으로 안전 백업합니다.",
                                "복원 후에는 백업 당시 비밀번호로 잠금 해제해야 합니다(잊었다면 백업 당시 본인 확인 질문으로 초기화).",
                                "백업 이후 삭제한 사건이 다시 나타날 수 있습니다."]}, request.state.rid)

    def state_schema() -> int:
        from ..repositories.db import MIGRATIONS_DIR  # noqa: PLC0415
        return len(list(MIGRATIONS_DIR.glob("*.sql")))

    @app.post("/v1/restores/commit")
    async def restore_commit(request: Request):
        ov = session(request)
        b = await body_of(request)
        if b.get("replace_ack") is not True:
            raise ApiError(422, "ACK_REQUIRED", "‘현재 자료 대체’를 확인해 주세요.")
        tok = restore_tokens.pop(str(b.get("inspect_token", "")), None)
        if not tok or tok["expires"] < time.time():
            raise ApiError(409, "RESTORE_TOKEN_EXPIRED", "백업 검사를 다시 해 주세요.")
        def work():
            safety_ = backup_svc.backup_and_prune(ov.db, state.header, ov.keys, settings.blobs_dir, settings.backups_dir, "pre_restore")
            state.lock()  # 복원 중 일반 변경 금지: DB를 닫고 세션을 끝낸다
            return safety_, backup_svc.commit_restore(settings.data_dir, tok)
        safety, res = await off(work)
        return _ok({**res, "safety_backup": safety["file_name"], "locked": True}, request.state.rid)

    # ---------- 업데이트(서명된 오프라인 자료 패키지) ----------
    @app.post("/v1/updates/inspect")
    async def update_inspect(request: Request):
        ov = session(request)
        b = await body_of(request)
        p = _import_path(b, ".daup", settings.data_dir / "updates")
        return _ok(await off(update_svc.inspect, ov.db, p, settings.is_development), request.state.rid)

    @app.post("/v1/updates/commit")
    async def update_commit(request: Request):
        ov = session(request)
        b = await body_of(request)

        def run():
            res = update_svc.commit(ov.db, str(b.get("inspect_token", "")),
                                    lambda: backup_svc.backup_and_prune(ov.db, state.header, ov.keys, settings.blobs_dir, settings.backups_dir, "pre_update"))
            st = _sync_index(ov.db)  # 바뀐 조문·교재의 검색 색인을 뒤에서 보충한다
            return {**res, "index_sync": bool(st)}, None
        return await idem_off(request, ov, "updates.commit", b, run)

    # ---------- 사건 삭제(종결과 분리, §12.6) ----------
    @app.post("/v1/cases/{case_id}/deletion-preview")
    async def deletion_preview(request: Request, case_id: str):
        ov = session(request)
        return _ok(deletion.preview(ov.db, case_id), request.state.rid)

    @app.post("/v1/cases/{case_id}/delete")
    async def case_delete(request: Request, case_id: str):
        ov = session(request)
        b = await body_of(request)

        def run():
            return deletion.delete(ov.db, settings.data_dir, settings.blobs_dir, case_id, b), None
        return idem(request, ov, "cases.delete", b, run)

    @app.post("/v1/case-deletions/preview")
    async def deletion_preview_many(request: Request):
        ov = session(request)
        b = await body_of(request)
        return _ok(deletion.preview_many(ov.db, b.get("case_ids")), request.state.rid)

    @app.post("/v1/case-deletions")
    async def case_delete_many(request: Request):
        ov = session(request)
        b = await body_of(request)

        def run():
            return deletion.delete_many(ov.db, settings.data_dir, settings.blobs_dir, b), None
        return idem(request, ov, "cases.deleteMany", b, run)

    # ---------- PC 점검(권장 사양 안내) ----------
    @app.get("/v1/system/check")
    async def system_check(request: Request):
        st = adapter.status()
        d = system.check(settings.data_dir, {"available": st.available, "kind": st.kind, "build_id": st.build_id, "reason": st.reason})
        from ..inference import explainer  # noqa: PLC0415
        from ..retrieval import semantic  # noqa: PLC0415
        ex, sem = await run_in_threadpool(explainer.get), await run_in_threadpool(semantic.get)  # 첫 호출은 모델 파일 확인값 계산(수 초)
        d["models"] = [
            {"key": "explain", "label": "AI 설명(A.X 4.0 Light)", "available": ex is not None,
             "note": None if ex is not None else "모델 묶음이 없거나 확인값이 맞지 않아요. 규정 질문에 원문과 강조만 보여요."},
            {"key": "semantic", "label": "의미 검색(e5)", "available": sem is not None,
             "note": ("낱말 검색만 써요." if sem is None else
                      f"바뀐 자료의 검색 색인을 보충하고 있어요(남은 조각 {_semantic.sync_state()['pending']}개). 끝날 때까지 새 내용은 낱말로만 찾아요."
                      if _semantic.sync_state()["running"] and _semantic.sync_state()["pending"] else None)},
        ]
        return _ok(d, request.state.rid)

    return app
