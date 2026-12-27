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
import threading
import time
import weakref
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from ..config import env_str, is_mock_mode
from ..backup import service as backup_svc
from ..config import Settings
from ..documents import opencopies
from ..domain.errors import ApiError
from ..domain.util import clean_text, dumps, is_uuid, loads, new_id, now_utc
from ..inference.base import InferenceAdapter, UnavailableAdapter
from ..inference.llm import LlamaAdapter
from ..inference.mock import MockInferenceAdapter
from ..retrieval import knowledge
from ..services import deletion
from ..services.state import AppState, OpenVault
from ..dialogue import interpret as _I, kinds as _K, polish as _PO, structure as _ST, where as _W
from ..inference import extract as _X
from ..services import guide as _G
import sys
from ..config import find_model_manifest
from ..inference import explainer as _explainer
from ..retrieval import semantic as _semantic
from ..retrieval import rerank as _rerank
from ..dialogue import morph as _morph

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
    구조 해석 14.4초 → 3.0초; 예전에는 추출 지시문만 미리 처리해 대부분의 턴이 쓰는 해석기는 첫 호출 때 지시문을 처음 읽었다).
    맨 뒤에 비위 유형 판정·문장 정리 지시문(2026-12-21 실측: 첫 호출 6.1초 → 1.1초, 10.5초 → 1.1초, 예열 26초 → 43초,
    보관소 101MB → 152MB로 기존 항목은 밀려나지 않음; '달라진 점' 지시문까지 넣으면 예열이 30초 넘게 늘어 넣지 않았다). 행위 장소 고르기(2026-12-27 실측: 첫 호출 8.7초 → 2.2초, 예열 +6.7초)."""
    texts = {it.id: it.text for it in _G.GUIDE[1]["items"]}
    adapter.start_warmup([(_I.SYSTEM, {}), (_ST.SYSTEM, {})]
                         + [(_X.prompt_for(_X.SPECS[i], texts.get(i, i)), _X.llm_schema(_X.SPECS[i])) for i in ("s01_subject", "s01_acts")]
                         + [(_W.SYSTEM, {}), (_K.SYSTEM, {}), (_PO.SYSTEM, {})])


def model_missing_reason(settings: Settings) -> str:
    """모델을 찾지 못했을 때 화면(설정 › AI·PC 사양)에 보이는 이유: 찾은 곳과 할 일(내부 용어 'manifest'를 쓰지 않음)."""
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


def _case_of(request: Request, db, op: str, data: Any) -> str | None:
    """응답 기록을 어느 사건에 이을지(사건을 지우면 함께 지움). 사건과 관계없는 요청은 None."""
    cid, vid = request.path_params.get("case_id"), request.path_params.get("version_id")
    if cid is None and vid:
        row = db.q1("SELECT d.case_id FROM document_versions dv JOIN documents d ON d.id = dv.document_id WHERE dv.id = ?", (vid,))
        cid = row["case_id"] if row else None
    if cid is None and op == "cases.create" and isinstance(data, dict):
        cid = data.get("id")
    return cid


class ApiContext:
    """create_app이 경로 모듈(routes_*)과 나누는 공용 상태. 지금 AI(adapter)는 모델을 늦게 찾으면 바뀐다."""

    def __init__(self, *, adapter, **kw):
        self.model = adapter  # 실제로 불러온 AI(사용자가 꺼 두어도 그대로 둔다 — 다시 켜면 바로 씀)
        self.ai_off = False
        self.__dict__.update(kw)

    @property
    def adapter(self):
        """대화·규정 질문이 쓰는 AI. 사용자가 설정에서 AI 사용을 껐으면 '사용 불가'로 답해 모든 경로가 규칙만으로 처리한다
        (2026-12-25, 공공 AI 서비스 UI/UX 가이드라인 UJ 1-4-a: 이용자가 AI 이용 여부를 선택)."""
        return _USER_OFF if self.ai_off else self.model

    @adapter.setter
    def adapter(self, value) -> None:
        self.model = value


USER_OFF_REASON = "설정에서 AI 사용을 꺼 두었습니다. 대화는 규칙으로만 읽고, 문장 정리·추천·AI 설명은 만들지 않습니다."
_USER_OFF = UnavailableAdapter(USER_OFF_REASON)
PREFS_FILE = "preferences.json"  # 사건 내용이 아닌 사용 설정(잠금 해제 전에도 읽는다)


def load_ai_off(data_dir: Path) -> bool:
    try:
        return json.loads((data_dir / PREFS_FILE).read_text("utf-8")).get("ai_off") is True
    except (OSError, ValueError, AttributeError):
        return False


def save_ai_off(data_dir: Path, off: bool) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / PREFS_FILE).write_text(json.dumps({"ai_off": bool(off)}), "utf-8")


def _late_model(ctx, settings: Settings, rediscover: bool):
    """늦게 찾은 모델 불러오기: (요청마다 찾을 곳을 다시 보는 함수, 뒤 스레드에서 불러오는 함수)."""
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
        if not rediscover or late["loading"] or ctx.model.status().available:
            return
        found = find_model_manifest(settings.model_search)
        if found is None:
            return
        stamp = _stamp(found)
        if stamp == late["tried"]:
            return
        late["loading"], late["tried"] = True, stamp
        ctx.adapter = UnavailableAdapter("AI 모델을 찾아 확인하는 중입니다(처음 한 번, 몇 분 걸릴 수 있음). 잠시 뒤 이 화면을 다시 열어 주세요.")
        load_in_background(found)

    def load_in_background(found: Path) -> None:
        late["loading"] = True

        def load() -> None:
            started = time.monotonic()
            try:
                k = LlamaAdapter(found, verify_cache=settings.data_dir / "model-verified.json")
                st = k.status()
                if st.available:
                    _explainer.share(k)
                    ctx.adapter = k
                    _start_warmup(k)
                else:
                    ctx.adapter = UnavailableAdapter(st.reason or "AI 모델을 불러오지 못했습니다.")
            except Exception as exc:  # noqa: BLE001 — 뒤에서 도는 확인이 앱을 멈추게 하지 않는다
                log.exception("모델 불러오기 실패")
                ctx.adapter = UnavailableAdapter(f"AI 모델을 불러오지 못했습니다: {type(exc).__name__}")
            finally:
                late["loading"] = False
                log.info("모델 불러오기 끝: %s, %.1f초", "사용 가능" if ctx.model.status().available else "사용 불가",
                         time.monotonic() - started)

        threading.Thread(target=load, name="model-late-load", daemon=True).start()

    return find_late_model, load_in_background


def _prepare_models(ctx, settings: Settings):
    """검색·재정렬·형태소 분석·AI 설명 모델의 준비(확인값 보관 위치, 뒤에서 미리 올리기, 예열). 의미 검색 모듈을 돌려준다."""
    # 모델 확인값은 한 번만 계산해 데이터 폴더에 적어 둔다(시작마다 다시 읽지 않음, 2026-12-02 e5·별도 설명 모델에도 적용)
    _semantic.VERIFY_CACHE = settings.data_dir / "embed-verified.json"
    _semantic.EXTRA_INDEX = settings.data_dir / "semantic-extra"  # 자료 업데이트 뒤 이 PC에서 보충한 색인
    _rerank.VERIFY_CACHE = settings.data_dir / "rerank-verified"
    if env_str("DA_RERANK_MANIFEST") and not is_mock_mode():
        # 모델 파일 확인을 뒤에서 미리 마친다(메모리가 넉넉한 PC는 모델도 미리 올림) — 첫 규정 질문이 기다리지 않게
        threading.Thread(target=_rerank.prepare, name="rerank-prepare", daemon=True).start()
    if settings.profile == "production":
        threading.Thread(target=_morph.prepare, name="morph-prepare", daemon=True).start()  # 형태소 분석기 미리 올리기(약 1.6초)
    _explainer.share(ctx.model)  # 주 모델이 A.X면 AI 설명도 같은 모델로(통합 구성)
    if isinstance(ctx.model, LlamaAdapter) and not ctx.ai_off:
        _start_warmup(ctx.model)
    return _semantic


def _install_guard(app, process_token: str, rediscover: bool, find_late_model) -> None:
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


def _lock_hooks(ctx, state, settings: Settings, _semantic, open_copies: dict) -> None:
    """잠금 해제 뒤·잠그기 전에 하는 일(자료 설치·색인 보충·남은 파일 정리)을 ctx에 단다."""
    def _sync_index(db) -> dict | None:
        if not env_str("DA_EMBED_MANIFEST") or is_mock_mode():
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
        for job in (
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
    app = FastAPI(title="DisciplineAssistant local API", version="0.1.0", docs_url=None, redoc_url=None, openapi_url="/v1/openapi.json")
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
    _semantic = _prepare_models(ctx, settings)
    if background:
        load_in_background(settings.model_manifest)
    capabilities: dict[str, dict] = {}  # main이 OS 대화상자로 고른 경로에 발급한 만료형 ID
    restore_tokens: dict[str, dict] = {}
    app.state.da = state
    backup_svc.rollback_restore(settings.data_dir)  # 중단된 복원이 있으면 이전 vault로 되돌린다(§12.4)
    backup_svc.clear_staging(settings.data_dir)  # 검사만 하고 끝낸 복원 준비 폴더(토큰은 메모리에만 있어 다시 켜면 쓸 수 없음)
    open_copies: dict[str, dict] = {}  # 한글로 연 사본 경로 → {사건, 판, 마지막으로 읽은 수정 시각}
    _install_guard(app, process_token, rediscover, find_late_model)
    _request_helpers(ctx, state, settings)
    _lock_hooks(ctx, state, settings, _semantic, open_copies)
    # 경로는 구역별 모듈에 둔다(2026-12-15 구조 정리). 등록 순서는 예전 정의 순서와 같다.
    ctx._semantic = _semantic
    ctx.capabilities = capabilities
    ctx.open_copies = open_copies
    ctx.restore_tokens = restore_tokens
    from . import (  # noqa: PLC0415 — 경로 모듈이 이 모듈(_ok 등)을 읽으므로 여기서 불러 순환을 피한다
        routes_auth, routes_cases, routes_events, routes_dialogue, routes_documents, routes_main, routes_laws,
        routes_settings, routes_updates, routes_deletion, routes_system,
    )
    for mod in (routes_auth, routes_cases, routes_events, routes_dialogue, routes_documents, routes_main, routes_laws,
                routes_settings, routes_updates, routes_deletion, routes_system):
        mod.register(app, ctx)

    return app
