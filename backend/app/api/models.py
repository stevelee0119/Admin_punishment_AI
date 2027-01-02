"""AI 모델 고르기·늦게 찾기·준비(뒤에서 확인하고 불러오기, 자주 쓰는 지시문 미리 처리)."""
from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

from ..config import Settings, env_str, find_model_manifest, is_mock_mode
from ..dialogue import interpret as _I, kinds as _K, morph as _morph, polish as _PO, structure as _ST, where as _W
from ..inference import explainer as _explainer, extract as _X
from ..inference.base import InferenceAdapter, UnavailableAdapter
from ..inference.llm import LlamaAdapter
from ..inference.mock import MockInferenceAdapter
from ..retrieval import rerank as _rerank, semantic as _semantic
from ..services import guide as _G
from .context import log
from ..inference import extract_fields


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
                         + [(_X.prompt_for(extract_fields.SPECS[i], texts.get(i, i)), _X.llm_schema(extract_fields.SPECS[i])) for i in ("s01_subject", "s01_acts")]
                         + [(_W.SYSTEM, {}), (_K.SYSTEM, {}), (_PO.SYSTEM, {})])


def model_missing_reason(settings: Settings) -> str:
    """모델을 찾지 못했을 때 화면(설정 › AI·PC 사양)에 보이는 이유: 찾은 곳과 할 일(내부 용어 'manifest'를 쓰지 않음)."""
    inner = Path(sys.executable).resolve().parent  # 백엔드 실행 파일 폴더(설치본은 resources\backend) 안쪽은 사용자가 손대는 곳이 아니다
    shown = [p.parent for p in settings.model_search if inner not in p.resolve().parents] or [p.parent for p in settings.model_search]
    places = ", ".join(dict.fromkeys(str(p) for p in shown))
    return (f"AI 모델을 찾지 못했습니다(찾는 곳: {places}). 모델 묶음을 설치하면(install_model.cmd) "
            "프로그램을 다시 켜지 않아도 이 화면을 다시 열 때 찾아 씁니다.")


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


def _prepare_models(ctx, settings: Settings) -> None:
    """검색·재정렬·형태소 분석·AI 설명 모델의 준비(확인값 보관 위치, 뒤에서 미리 올리기, 예열)."""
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
