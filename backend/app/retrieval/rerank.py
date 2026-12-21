"""근거 조문 재정렬(2026-12-20 사용자 결정, 실측 docs/eval/2026-12-20-재정렬-실측/ · 2026-12-21-재정렬-효율화/).

낱말·의미 혼합 검색이 고른 상위 후보 조문을, 질문과 조문을 함께 읽는 모델(Cross-Encoder, BAAI/bge-reranker-v2-m3, Apache-2.0)로
다시 줄 세운다.
 1) 원래 1위 조문을 먼저 매긴다. 점수가 SURE 이상이면(모델이 '질문에 맞는 조문'이라고 뚜렷이 본 것) 순서를 그대로 둔다.
 2) 아니면 상위 TOP_N개를 모두 매겨 점수순으로 앞에 세운다.
12-21 효율화: 거르기 모델(mmarco-MiniLM)을 뺐다 — 정확도는 같은 수준이고(개발 147문항 첫 결과 정답 121 → 120·상위 3개 135 → 138,
판정 62문항 47 → 47·55 → 54) 시간도 비슷하며(약 2초), 파일 133MB와 메모리 약 440MB가 준다. 쓰지 않으면 모델을 내려 메모리를 돌려준다.
- GGUF, 주 AI 모델과 같은 llama-cpp-python으로 CPU에서 돌린다(새 실행 엔진 없음).
- 순서만 바꾼다: 조문 글·발췌·별표 범위 읽기·제1항 함께 보기는 그대로다. 후보에 없던 조문을 더하지 않는다.
- model-manifest.json의 sha256이 맞고 이 프로그램 버전에 고정한 파일(packages/content/models.json의 rerank)만 쓴다.
- 모델이 없거나(개발 Mock 포함) 점수 계산이 실패하면 원래 순서 그대로다(재정렬이 있을 때가 없을 때보다 나빠지지 않게).
- 질문·조문 글은 점수 계산에만 쓰고 저장하지 않는다.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

TOP_N = 5          # 다시 매기는 후보 조문 수(4는 판정 세트 상위 3개 적중이 기준 미달, 6은 느리고 낫지 않음 — 실측)
SURE = 3.0         # 원래 1위의 점수가 이 값 이상이면 나머지를 매기지 않는다(개발 세트: 결과 같음·시간 약 10% 단축, 2 이하는 정확도가 깎임)
DOC_CHARS = 1000   # 후보 글: '문서 이름 조문 제목' + 본문 앞부분(줄여도 시간 이득이 작고 정확도가 깎임, 실측)
QUESTION_CHARS = 300
SEP = "</s></s>"   # 질문과 글 사이 구분 기호(특수 기호로 읽혀야 원본 모델과 점수가 같다)
IDLE_SECONDS = 300.0       # 이 시간 동안 규정 질문이 없으면 모델을 내린다(약 0.65GB 반환, 다시 올리는 데 약 1초)
KEEP_LOADED_RAM_GB = 24.0  # 메모리가 이보다 넉넉한 PC는 내리지 않고, 시작할 때 미리 올린다


def doc_text(r, chars: int) -> str:
    head = f'{r["document_name"]} {r["article_locator"]} {r["title"] or ""}'.strip()
    return (head + "\n" + (r["text"] or ""))[:chars].replace("</s>", "")


class _Scorer:
    """GGUF 재정렬 모델 하나. 처음 쓸 때 열고, idle(초) 동안 쓰지 않으면 내린다(idle이 None이면 내리지 않음)."""

    def __init__(self, path: Path, n_ctx: int, idle: float | None = None):
        self.path, self.n_ctx, self.idle = path, n_ctx, idle
        self._llm = None
        self._lock = threading.Lock()
        self._used = 0.0
        self._timer: threading.Timer | None = None

    def _open(self) -> None:
        if self._llm is None:
            import llama_cpp  # noqa: PLC0415

            from ..inference import llm as _engine  # noqa: PLC0415
            _engine._load_cpu_backends()  # 설치본 엔진은 CPU 변형을 먼저 불러와야 한다(의미 검색과 같은 이유)
            m = llama_cpp.Llama(model_path=str(self.path), embedding=True, pooling_type=llama_cpp.LLAMA_POOLING_TYPE_RANK,
                                n_ctx=self.n_ctx, n_batch=self.n_ctx, n_ubatch=self.n_ctx, n_gpu_layers=0, verbose=False)
            tok = m.tokenize
            m.tokenize = lambda text, add_bos=True, special=False: tok(text, add_bos, True)  # 구분 기호를 특수 기호로
            self._llm = m

    def open(self) -> None:
        """모델을 미리 올린다(메모리가 넉넉한 PC에서 시작할 때)."""
        with self._lock:
            self._open()
            self._touch()

    def loaded(self) -> bool:
        return self._llm is not None

    def __call__(self, question: str, docs: list[str]) -> list[float]:
        with self._lock:  # 매기는 동안에는 내리지 않는다(내리는 쪽도 같은 잠금을 잡는다)
            self._open()
            try:
                # 한 쌍씩 매긴다(여러 쌍을 묶으면 더 느리다, 실측). 점수는 결과의 첫 값이다.
                return [float(self._llm.embed(question + SEP + d, truncate=True)[0]) for d in docs]
            finally:
                self._touch()

    def _touch(self) -> None:
        self._used = time.monotonic()
        if self.idle is not None and self._timer is None:
            self._arm(self.idle)

    def _arm(self, delay: float) -> None:
        t = self._timer = threading.Timer(max(delay, 0.01), self._release_if_idle)
        t.daemon = True
        t.start()

    def _release_if_idle(self) -> None:
        with self._lock:
            self._timer = None
            if self._llm is None or self.idle is None:
                return
            left = self.idle - (time.monotonic() - self._used)
            if left > 0:  # 그사이 쓰였다 — 남은 시간만큼 다시 기다린다
                self._arm(left)
                return
            m, self._llm = self._llm, None
            close = getattr(m, "close", None)
            if close:
                try:
                    close()
                except Exception:  # noqa: BLE001
                    pass


def _valid(sc, n: int) -> bool:
    return len(sc) == n and all(v == v for v in sc)  # 길이가 다르거나 NaN이면 쓰지 않는다


class Reranker:
    def __init__(self, manifest: Path | None, precise=None, idle: float | None = None):
        """precise(질문, 글 목록) → 점수 목록. 주어지지 않으면 manifest의 GGUF를 llama-cpp로 연다(시험에서는 가짜 함수를 넣는다)."""
        m = self.manifest = json.loads(Path(manifest).read_text("utf-8")) if manifest else {}
        self.top_n = int(m.get("top_n", TOP_N))
        self.sure = float(m.get("sure", SURE))
        self.doc_chars = int(m.get("doc_chars", DOC_CHARS))
        self._precise = precise or (_Scorer(Path(manifest).parent / m["file"], int(m.get("n_ctx", 1024)), idle) if manifest else None)

    def __call__(self, question: str, scored: list) -> list:
        """scored: [(점수, 조문 행)] 순위 → 다시 줄 세운 순위. 후보(같은 조문은 하나) 밖의 조문은 원래 순서로 뒤에 둔다."""
        key = lambda r: (r["doc_id"], r["article_locator"])  # noqa: E731
        cand, seen = [], set()
        for _s, r in scored:
            if key(r) not in seen:
                seen.add(key(r))
                cand.append(r)
            if len(cand) >= self.top_n:
                break
        if len(cand) < 2 or self._precise is None:
            return scored
        q = (question or "")[:QUESTION_CHARS].replace("</s>", "")
        first = self._precise(q, [doc_text(cand[0], self.doc_chars)])
        if not _valid(first, 1):
            return scored
        if first[0] >= self.sure:  # 원래 1위가 뚜렷이 맞다 — 그대로
            return scored
        rest = self._precise(q, [doc_text(r, self.doc_chars) for r in cand[1:]])
        if not _valid(rest, len(cand) - 1):
            return scored
        ps = first + rest
        rows = [cand[i] for i in sorted(range(len(cand)), key=lambda i: (-ps[i], i))]
        rows += [r for _s, r in scored if key(r) not in seen]
        return [(len(rows) - i, r) for i, r in enumerate(rows)]

    def open(self) -> None:
        if isinstance(self._precise, _Scorer):
            self._precise.open()


_INSTANCE: Reranker | None = None
_CHECKED = False
_GET_LOCK = threading.Lock()
VERIFY_CACHE: Path | None = None  # 모델 확인값 기록 파일 이름 앞부분(create_app이 데이터 폴더의 rerank-verified로 정한다)


def _verify(manifest: Path) -> bool:
    from ..inference.llm import pinned, verify_file  # noqa: PLC0415
    m = json.loads(manifest.read_text("utf-8"))
    p = manifest.parent / m.get("file", "-")
    if not pinned(m, "rerank") or not p.exists():
        return False
    return verify_file(p, m["sha256"], VERIFY_CACHE.with_name(VERIFY_CACHE.name + ".json") if VERIFY_CACHE else None)


def _roomy() -> bool:
    """메모리가 넉넉한 PC인가(모델을 올려 둔다). 알 수 없으면 아니라고 본다."""
    try:
        from ..services.system import _ram_gb  # noqa: PLC0415
        return (_ram_gb() or 0) >= KEEP_LOADED_RAM_GB
    except Exception:  # noqa: BLE001
        return False


def get() -> Reranker | None:
    """DA_RERANK_MANIFEST(데스크톱이 설정)의 모델을 검증해 한 번만 준비한다. 설정이 없거나·개발 Mock(DA_USE_MOCK)·모델 불일치·
    llama-cpp 없음이면 None(재정렬 없이 예전 순서)."""
    global _INSTANCE, _CHECKED
    with _GET_LOCK:
        if _CHECKED:
            return _INSTANCE
        _CHECKED = True
        path = os.environ.get("DA_RERANK_MANIFEST")
        if not path or os.environ.get("DA_USE_MOCK") == "1":
            return None
        manifest = Path(path)
        try:
            import llama_cpp  # noqa: F401, PLC0415
            if manifest.exists() and _verify(manifest):
                _INSTANCE = Reranker(manifest, idle=None if _roomy() else IDLE_SECONDS)
        except Exception:  # noqa: BLE001 — 재정렬이 없어도 검색은 동작한다
            _INSTANCE = None
        return _INSTANCE


def prepare() -> None:
    """시작한 뒤 뒤에서 한 번: 모델 파일 확인(첫 규정 질문이 확인값 계산을 기다리지 않게)을 마치고,
    메모리가 넉넉한 PC에서는 모델도 미리 올린다. 실패해도 조용히 넘어간다(첫 질문 때 다시 시도)."""
    try:
        rr = get()
        if rr is not None and _roomy():
            rr.open()
    except Exception:  # noqa: BLE001
        pass
