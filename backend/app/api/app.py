"""로컬 전용 FastAPI 앱 (PRD §5.2, §8).

- 모든 요청은 실행별 프로세스 토큰(X-DA-Token)과 loopback Host 헤더를 검증한다. CORS를 열지 않는다.
- 로그인 세션(X-DA-Session)은 프로세스 토큰과 별개다. main(또는 개발용 bridge)만 보관한다.
- 변경 요청은 Idempotency-Key(UUID)가 필요하다. 같은 키·같은 본문은 최초 응답을 재사용, 다른 본문은 409.
"""
from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from typing import Any, Callable
import hashlib
import hmac
import json
import threading
import time
import weakref

from .. import logs
from ..backup import recovery
from ..backup import service as backup_svc
from ..config import Settings, env_str, is_mock_mode
from ..documents import opencopies, versions
from ..dialogue import turn_guard
from ..domain.errors import ApiError
from ..domain.util import clean_text, dumps, is_uuid, loads, new_id, now_utc
from ..inference.base import InferenceAdapter, UnavailableAdapter
from ..retrieval import semantic
from ..services import deletion
from ..services.state import AppState, OpenVault
from ..updates import bundle
from ..version import APP_VERSION
from . import (
    routes_auth, routes_cases, routes_deletion, routes_dialogue, routes_documents, routes_events, routes_laws, routes_main,
    routes_recovery, routes_settings, routes_system, routes_updates,
)
from .context import ApiContext, load_ai_off, log
from .models import LOADING_REASON, _late_model, _prepare_models, select_adapter
from .reply import _case_of, _err

LOOPBACK = ("127.0.0.1", "localhost")
SLOW_REQUEST_SECONDS = 2.0  # 이보다 오래 걸린 요청은 로그에 남긴다(경로·상태·시간만, 사건 내용 없음)


def _install_guard(app, state, process_token: str, rediscover: bool, find_late_model) -> None:
    """모든 요청 앞의 보안 검사(호스트·프로세스 토큰·origin)와 오류 응답."""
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
        except Exception as exc:
            if state.note_damage(exc):
                logs.once("저장소 파일이 깨진 것을 발견", exc)
                return _err(recovery.damaged("저장소 일부가 깨져 읽지 못했어요. 백업에서 되살릴 수 있어요."), rid)
            # 경로만 남긴다(쿼리 문자열에는 검색어가 들어 있을 수 있음). 응답은 예전처럼 서버 오류로 둔다.
            log.exception("요청 처리 오류 %s %s (%.1f초)", request.method, request.url.path, time.monotonic() - started)
            raise
        took = time.monotonic() - started
        if took >= SLOW_REQUEST_SECONDS or resp.status_code >= 500:
            log.info("요청 %s %s → %d, %.1f초", request.method, request.url.path, resp.status_code, took)
        return resp

    @app.exception_handler(ApiError)
    async def api_error(request: Request, e: ApiError):
        state.note_damage(e)
        return _err(e, getattr(request.state, "rid", new_id()))


def _request_helpers(ctx, state, settings: Settings) -> None:
    """경로 모듈이 함께 쓰는 요청 도우미(본문 읽기·세션·같은 요청 한 번만 처리·작업 스레드)를 ctx에 단다."""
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
        # 붙여 넣은 글의 보이지 않는 제어 문자는 문서 파일을 열 수 없게 만든다(2026-12-17). 비밀번호·답이 든 요청은 바꾸지 않는다.
        return d if request.url.path.startswith(("/v1/auth/", "/v1/restores/")) else clean_text(d)

    # 처리 중인 변경 요청 {키: 잠금}(쓰는 요청이 없으면 저절로 사라짐)(2026-12-17 점검 9번): 응답을 저장하기 전에 같은 요청이 또 오면 두 번 처리됐다.
    # 메모리에만 두므로 처리 중에 프로그램이 꺼져도 걸린 채 남지 않는다. 이벤트 루프에서 바로 처리하는 경로는 겹칠 수 없어 기다리지 않는다.
    in_flight: weakref.WeakValueDictionary = weakref.WeakValueDictionary()
    in_flight_guard = threading.Lock()

    def _in_flight(key: str):
        with in_flight_guard:
            return in_flight.setdefault(key, threading.Lock())

    def session(request: Request) -> OpenVault:
        return state.require(request.headers.get("X-DA-Session"))

    def idem(request: Request, ov: OpenVault, op: str, body: dict, fn: Callable[[], tuple[Any, int | None]], status: int = 200,
             keep: Callable[[Any], bool] | None = None):
        """keep: 성공한 응답을 저장할지(False면 저장하지 않음). 아무것도 바꾸지 않은 주기 확인(한글 저장 반영)이 3초마다 행을 쌓지 않게(2026-12-15 외부 감사)."""
        key = request.headers.get("Idempotency-Key")
        if not key or not is_uuid(key):
            raise ApiError(400, "IDEMPOTENCY_KEY_REQUIRED", "Idempotency-Key(UUID)가 필요합니다.")
        h = hashlib.sha256((op + "|" + request.url.path + "|" + dumps(body)).encode()).hexdigest()
        with _in_flight(key):  # 같은 키의 앞 요청이 아직 처리 중이면 끝나기를 기다렸다가 그 응답을 돌려준다
            return _idem_once(request, ov, op, fn, status, keep, key, h)

    def _idem_once(request: Request, ov: OpenVault, op: str, fn, status: int, keep, key: str, h: str):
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
        ov.db.x("INSERT INTO idempotency_keys(key, operation, payload_hash, status_code, response_json, created_at, case_id) "
                "VALUES (?, ?, ?, ?, ?, ?, (SELECT id FROM cases WHERE id = ?))",
                (key, op, h, code, dumps(resp), now_utc(), _case_of(request, ov.db, op, resp.get("data"))))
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

    ctx.body_of = body_of
    ctx.dev_ctx = dev_ctx
    ctx.idem = idem
    ctx.idem_off = idem_off
    ctx.off = off
    ctx.session = session


def _lock_hooks(ctx, state, settings: Settings, open_copies: dict) -> None:
    """잠금 해제 뒤·잠그기 전에 하는 일(자료 설치·색인 보충·남은 파일 정리)을 ctx에 단다."""
    def _sync_index(db) -> dict | None:
        if not env_str("DA_EMBED_MANIFEST") or is_mock_mode():
            return None  # 의미 검색을 쓰지 않는 구성
        try:
            return semantic.sync(db)
        except Exception:  # noqa: BLE001 — 색인 보충 실패가 잠금 해제·업데이트를 막지 않게
            return None

    def after_unlock(ov_session: str) -> None:
        ov = state.require(ov_session)
        # 자료 묶음(법령·참고자료·판례·해석): 프로그램에 든 것과 서버에서 받아 둔 것 중 번호가 높은 것. 이미 적용했으면 건너뛴다.
        # 어떤 까닭으로든 바꾸지 못하면 앞 자료를 그대로 쓴다. 사건 자료를 여는 것을 막지 않는다.
        try:
            bundle.apply_best(ov.db, settings.data_dir / "update" / "content", lambda: state.safety_backup(ov), settings.is_development)
        except Exception as exc:  # noqa: BLE001
            logs.once("자료 묶음 적용을 건너뜀", exc)
        _sync_index(ov.db)  # 색인에 없는 조각(자료 업데이트 뒤 등)이 있으면 뒤에서 보충한다. 없으면 모델을 열지 않는다.
        for job in (
            lambda: turn_guard.recover(ov.db),  # 도중에 꺼진 대화
            lambda: deletion.cleanup_blobs(ov.db, settings.data_dir, settings.blobs_dir),  # 중단된 삭제 정리
            lambda: versions.renew_drafts(ov.db),  # 업데이트 뒤 예전 판으로 만든 초안
            lambda: opencopies.finish_delete(ov.db, settings.data_dir, settings.open_copies_dir),  # 삭제할 때 한글에서 열려 있던 사본
            lambda: opencopies.sweep(ov.db, settings.blobs_dir, ov.keys["blob"], settings.open_copies_dir, open_copies),
            lambda: backup_svc.prune_old_vaults(settings.data_dir),  # 복원 때 남긴 이전 자료는 30일 뒤 지운다
        ):
            try:
                job()
            except Exception:  # noqa: BLE001 — 정리 실패가 잠금 해제를 막지 않는다(다음 잠금 해제 때 다시)
                log.exception("잠금 해제 때 정리 실패")
        # 자동 백업은 잠금 해제 때 하지 않고, 잠금되지 않은 채 30분 넘게 쓰면 한 번씩 한다(/v1/backups/auto, 2026-12-04 사용자 결정).


    def before_lock() -> None:
        """삭제한 사건의 사본이 한글에서 열려 있어 남았으면 잠글 때(종료 포함) 한 번 더 지운다. 실패해도 잠금은 한다."""
        db = state.current_db()
        if db is None:
            return
        try:
            opencopies.finish_delete(db, settings.data_dir, settings.open_copies_dir)
        except Exception:  # noqa: BLE001
            log.info("잠그기 전 한글 사본 정리 실패")

    ctx._sync_index = _sync_index
    ctx.after_unlock = after_unlock
    ctx.before_lock = before_lock


def create_app(settings: Settings, process_token: str, *, kdf_overrides: dict | None = None,
               adapter: InferenceAdapter | None = None, background_model: bool = False) -> FastAPI:
    """background_model: 지정한 모델의 확인값 계산(처음 한 번, 4.4GB)과 로딩을 뒤 스레드에서 한다(설치본 실행, main.py).
    앞에서 하면 끝날 때까지 준비 신호(DA_READY)를 못 보내 데스크톱이 시작 실패로 처리할 수 있다(2026-12-12 감사 T2).
    불러오는 동안 AI는 '준비 중'이고 대화는 규칙으로 처리한다(AI가 없을 때와 같음)."""
    app = FastAPI(title="DisciplineAssistant local API", version=APP_VERSION, docs_url=None, redoc_url=None, openapi_url="/v1/openapi.json")
    state = AppState(settings, kdf_overrides)
    # 시작할 때 모델이 없었으면(설치 마지막 화면이 프로그램을 먼저 켜고 모델은 그 뒤에 설치되는 경우 등, 2026-12-07 사용자 보고)
    # 요청이 올 때 찾을 곳을 다시 보고, 찾으면 뒤에서 확인값을 검사한 뒤 바로 쓴다(프로그램을 다시 켜지 않아도 됨).
    rediscover = adapter is None and settings.model_manifest is None and bool(settings.model_search) and not settings.is_development
    background = background_model and adapter is None and settings.model_manifest is not None and not settings.is_development
    if background:
        adapter = UnavailableAdapter(LOADING_REASON)
    adapter = adapter or select_adapter(settings)
    ctx = ApiContext(adapter=adapter, app=app, settings=settings, state=state)  # 경로 모듈과 나누는 공용 상태(지금 AI는 ctx.adapter)
    ctx.ai_off = load_ai_off(settings.data_dir)
    find_late_model, load_in_background = _late_model(ctx, settings, rediscover)
    _prepare_models(ctx, settings)
    if background:
        load_in_background(settings.model_manifest)
    capabilities: dict[str, dict] = {}  # main이 OS 대화상자로 고른 경로에 발급한 만료형 ID
    restore_tokens: dict[str, dict] = {}
    app.state.da = state
    backup_svc.rollback_restore(settings.data_dir)  # 중단된 복원이 있으면 이전 vault로 되돌린다(§12.4)
    backup_svc.clear_staging(settings.data_dir)  # 검사만 하고 끝낸 복원 준비 폴더(토큰은 메모리에만 있어 다시 켜면 쓸 수 없음)
    open_copies: dict[str, dict] = {}  # 한글로 연 사본 경로 → {사건, 판, 마지막으로 읽은 수정 시각}
    _install_guard(app, state, process_token, rediscover, find_late_model)
    _request_helpers(ctx, state, settings)
    _lock_hooks(ctx, state, settings, open_copies)
    # 경로는 구역별 모듈에 둔다(2026-12-15 구조 정리). 등록 순서는 예전 정의 순서와 같다.
    ctx.capabilities = capabilities
    ctx.open_copies = open_copies
    ctx.restore_tokens = restore_tokens
    for mod in (routes_auth, routes_recovery, routes_cases, routes_events, routes_dialogue, routes_documents, routes_main, routes_laws,
                routes_settings, routes_updates, routes_deletion, routes_system):
        mod.register(app, ctx)

    return app
