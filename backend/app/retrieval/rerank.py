"""근거 조문 재정렬(2026-12-20 사용자 결정, 실측 docs/eval/2026-12-20-재정렬-실측/).

낱말·의미 혼합 검색이 고른 상위 후보 조문을, 질문과 조문을 함께 읽는 모델(Cross-Encoder)로 다시 줄 세운다. 두 단계다:
 1) 거르기: 작은 모델(cross-encoder/mmarco-mMiniLMv2-L12-H384-v1, Apache-2.0)이 후보 10개를 빠르게 매긴다.
 2) 정밀: 큰 모델(BAAI/bge-reranker-v2-m3, Apache-2.0)이 그 상위 3개와 원래 1위만 다시 매겨 맨 앞에 세운다.
큰 모델만 후보 6개에 쓸 때와 정확도가 같고 시간은 절반 아래다(실측: 질문당 중앙값 4.7초 → 약 2초, 이 PC).
- 두 모델 모두 GGUF, 주 AI 모델과 같은 llama-cpp-python으로 CPU에서 돌린다(새 실행 엔진 없음).
- 순서만 바꾼다: 조문 글·발췌·별표 범위 읽기·제1항 함께 보기는 그대로다. 후보에 없던 조문을 더하지 않는다.
- model-manifest.json의 sha256이 맞고 이 프로그램 버전에 고정한 파일(packages/content/models.json의 rerank·rerank_screen)만 쓴다.
- 모델이 없거나(개발 Mock 포함) 점수 계산이 실패하면 원래 순서 그대로다(재정렬이 있을 때가 없을 때보다 나빠지지 않게).
- 질문·조문 글은 점수 계산에만 쓰고 저장하지 않는다.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

SCREEN_N = 10      # 거르기 단계가 보는 후보 조문 수
KEEP = 3           # 정밀 단계가 다시 매기는 수(거르기 상위 KEEP개 + 원래 1위)
DOC_CHARS = 1000   # 정밀 단계 후보 글: '문서 이름 조문 제목' + 본문 앞부분(줄여도 시간 이득이 작고 정확도가 깎임, 실측)
SCREEN_CHARS = 500  # 거르기 단계 후보 글(작은 모델은 한 번에 512토큰까지만 읽는다)
QUESTION_CHARS = 300
SEP = "</s></s>"   # 질문과 글 사이 구분 기호(특수 기호로 읽혀야 원본 모델과 점수가 같다)


def doc_text(r, chars: int) -> str:
    head = f'{r["document_name"]} {r["article_locator"]} {r["title"] or ""}'.strip()
    return (head + "\n" + (r["text"] or ""))[:chars].replace("</s>", "")


class _Scorer:
    """GGUF 재정렬 모델 하나. 처음 쓸 때 연다."""

    def __init__(self, path: Path, n_ctx: int):
        self.path, self.n_ctx = path, n_ctx
        self._llm = None
        self._lock = threading.Lock()

    def __call__(self, question: str, docs: list[str]) -> list[float]:
        with self._lock:
            if self._llm is None:
                import llama_cpp  # noqa: PLC0415

                from ..inference import llm as _engine  # noqa: PLC0415
                _engine._load_cpu_backends()  # 설치본 엔진은 CPU 변형을 먼저 불러와야 한다(의미 검색과 같은 이유)
                m = llama_cpp.Llama(model_path=str(self.path), embedding=True, pooling_type=llama_cpp.LLAMA_POOLING_TYPE_RANK,
                                    n_ctx=self.n_ctx, n_batch=self.n_ctx, n_ubatch=self.n_ctx, n_gpu_layers=0, verbose=False)
                tok = m.tokenize
                m.tokenize = lambda text, add_bos=True, special=False: tok(text, add_bos, True)  # 구분 기호를 특수 기호로
                self._llm = m
            # 한 쌍씩 매긴다(여러 쌍을 묶으면 더 느리다, 실측). 점수는 결과의 첫 값이다.
            return [float(self._llm.embed(question + SEP + d, truncate=True)[0]) for d in docs]


def _valid(sc, n: int) -> bool:
    return len(sc) == n and all(v == v for v in sc)  # 길이가 다르거나 NaN이면 쓰지 않는다


class Reranker:
    def __init__(self, manifest: Path | None, screen=None, precise=None):
        """screen·precise(질문, 글 목록) → 점수 목록. 주어지지 않으면 manifest의 GGUF를 llama-cpp로 연다(시험에서는 가짜 함수를 넣는다).
        manifest에 screen이 없으면 정밀 모델만으로 상위 screen_n개를 매긴다."""
        m = self.manifest = json.loads(Path(manifest).read_text("utf-8")) if manifest else {}
        s = m.get("screen") or {}
        self.screen_n = int(s.get("top_n", SCREEN_N))
        self.screen_chars = int(s.get("doc_chars", SCREEN_CHARS))
        self.keep = int(m.get("keep", KEEP))
        self.doc_chars = int(m.get("doc_chars", DOC_CHARS))
        base = Path(manifest).parent if manifest else None
        self._screen = screen or (_Scorer(base / s["file"], int(s.get("n_ctx", 512))) if base and s else None)
        self._precise = precise or (_Scorer(base / m["file"], int(m.get("n_ctx", 1024))) if base else None)

    def __call__(self, question: str, scored: list) -> list:
        """scored: [(점수, 조문 행)] 순위 → 다시 줄 세운 순위. 후보(같은 조문은 하나) 밖의 조문은 원래 순서로 뒤에 둔다."""
        key = lambda r: (r["doc_id"], r["article_locator"])  # noqa: E731
        cand, seen = [], set()
        for _s, r in scored:
            if key(r) not in seen:
                seen.add(key(r))
                cand.append(r)
            if len(cand) >= self.screen_n:
                break
        if len(cand) < 2 or self._precise is None:
            return scored
        q = (question or "")[:QUESTION_CHARS].replace("</s>", "")
        order = list(range(len(cand)))  # 거르기 순서(거르기 모델이 없으면 원래 순서)
        if self._screen is not None:
            sc = self._screen(q, [doc_text(r, self.screen_chars) for r in cand])
            if not _valid(sc, len(cand)):
                return scored
            order.sort(key=lambda i: (-sc[i], i))
        pick = order[:self.keep] + ([0] if 0 not in order[:self.keep] else [])  # 원래 1위는 늘 정밀 단계가 본다
        ps = self._precise(q, [doc_text(cand[i], self.doc_chars) for i in pick])
        if not _valid(ps, len(pick)):
            return scored
        front = [i for _v, i in sorted(zip(ps, pick), key=lambda x: (-x[0], order.index(x[1])))]
        rows = [cand[i] for i in front + [i for i in order if i not in pick]]
        rows += [r for _s, r in scored if key(r) not in seen]
        return [(len(rows) - i, r) for i, r in enumerate(rows)]


_INSTANCE: Reranker | None = None
_CHECKED = False
VERIFY_CACHE: Path | None = None  # 모델 확인값 기록 폴더의 파일 이름 앞부분(create_app이 데이터 폴더의 rerank-verified로 정한다)


def _verify(manifest: Path) -> bool:
    from ..inference.llm import pinned, verify_file  # noqa: PLC0415
    m = json.loads(manifest.read_text("utf-8"))
    for part, role, tag in ((m, "rerank", ""), (m.get("screen") or {}, "rerank_screen", "-screen")):
        p = manifest.parent / part.get("file", "-")
        if not pinned(part, role) or not p.exists():
            return False
        cache = VERIFY_CACHE.with_name(VERIFY_CACHE.name + tag + ".json") if VERIFY_CACHE else None
        if not verify_file(p, part["sha256"], cache):
            return False
    return True


def get() -> Reranker | None:
    """DA_RERANK_MANIFEST(데스크톱이 설정)의 모델을 검증해 한 번만 준비한다. 설정이 없거나·개발 Mock(DA_USE_MOCK)·모델 불일치·
    llama-cpp 없음이면 None(재정렬 없이 예전 순서)."""
    global _INSTANCE, _CHECKED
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
            _INSTANCE = Reranker(manifest)
    except Exception:  # noqa: BLE001 — 재정렬이 없어도 검색은 동작한다
        _INSTANCE = None
    return _INSTANCE
