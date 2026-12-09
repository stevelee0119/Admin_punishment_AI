"""의미 검색(RAG 개선안 C, 2026-12-01).

모델: intfloat/multilingual-e5-base(MIT), GGUF Q8_0(약 303MB). Kanana와 같은 llama-cpp-python으로 CPU에서 돌린다(새 실행 엔진 없음).
- model-manifest.json의 sha256이 맞는 파일만 쓴다. 실행 중 내려받지 않는다.
- 조문 조각 벡터는 미리 만들어 둔 색인(packages/content/semantic-index/)을 쓴다. 색인에 없는 조각(자료 갱신 등)은
  질문 때 최대 MISSING_MAX개까지만 새로 계산하고, 나머지는 빼고 찾는다(낱말 검색은 그대로).
- 모델·색인·llama-cpp가 없으면 None을 돌려 낱말 검색만 쓴다(개발 Mock 포함).
- 질문 문장은 벡터 계산에만 쓰고 저장하지 않는다.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from pathlib import Path

from . import answer as A

QUERY_PREFIX = "query: "
PASSAGE_PREFIX = "passage: "
CHUNK_MAX = 400
MISSING_MAX = 40
def _default_index() -> Path:
    from ..resources import content_root  # noqa: PLC0415
    return content_root() / "semantic-index"


def chunks(rows) -> list[tuple[str, str]]:
    """조문 → 검색 조각 [(조문 id, 글자)]. 조문은 항 단위, 별표는 표의 행 단위. 앞에 문서명·위치·제목을 붙인다."""
    out = []
    for r in rows:
        text = r["text"] or ""
        paras = [x for x in text.split("\n") if x.strip()] if r["chapter"] == "별표" else A._paragraphs(text)
        head = f'{r["document_name"]} {r["article_locator"]} {r["title"] or ""}'.strip()
        # 별표(양정기준 표)는 행이 많아도 모두 넣는다(2026-12-02: 앞 40행만 넣어 뒤쪽 비위 유형을 의미 검색이 못 찾았음).
        for p in (paras or [""]) if r["chapter"] == "별표" else (paras or [""])[:40]:
            out.append((r["id"], f"{head}: {p[:CHUNK_MAX]}"))
    return out


def _cores() -> int:
    from ..inference.kanana import physical_cores  # noqa: PLC0415
    return physical_cores()


def text_key(t: str) -> str:
    return hashlib.sha256(t.encode("utf-8")).hexdigest()[:24]


class SemanticSearch:
    def __init__(self, manifest: Path | None, index_dir: Path | None = None, embed=None, n_batch: int = 128):
        """embed(글자 목록) → 벡터 목록. 주어지지 않으면 manifest의 GGUF를 llama-cpp로 연다(시험에서는 가짜 embed를 넣는다)."""
        self.manifest = json.loads(Path(manifest).read_text("utf-8")) if manifest else {}
        self.model_path = Path(manifest).parent / self.manifest["file"] if manifest else None
        self._embed = embed
        self.n_batch = n_batch
        self.qp = self.manifest.get("query_prefix", QUERY_PREFIX)
        self.pp = self.manifest.get("passage_prefix", PASSAGE_PREFIX)
        self.sem_min = float(self.manifest.get("sem_min", A.SEM_MIN))
        self.sem_only_min = float(self.manifest.get("sem_only_min", A.SEM_ONLY_MIN))
        self.pooling = {"mean": 1, "cls": 2}.get(self.manifest.get("pooling", "mean"), 1)
        self._llm = None
        self._lock = threading.Lock()
        self.vectors: dict[str, list[float]] = {}
        index_dir = index_dir or _default_index()
        meta = index_dir / "index.json"
        if meta.exists():
            m = json.loads(meta.read_text("utf-8"))
            same = all(m.get(k) == self.manifest.get(k) for k in ("model_id", "source_revision", "quantization"))
            if embed is not None or same:  # 같은 원본 리비전·양자화로 만든 색인만 쓴다(재변환해 파일 해시가 달라도 벡터는 같은 모델)
                import numpy as np  # noqa: PLC0415
                arr = np.load(index_dir / "vectors.npy").astype("float32")
                self.vectors = {k: arr[i] for i, k in enumerate(m["keys"])}

    def _vecs(self, texts: list[str]):
        import numpy as np  # noqa: PLC0415
        if self._embed is not None:
            v = np.array(self._embed(texts), dtype="float32")
        else:
            with self._lock:
                if self._llm is None:
                    import llama_cpp  # noqa: PLC0415
                    # 배치 128토큰: llama.cpp가 배치 크기 × 어휘 수만큼 출력 버퍼를 잡아(512면 약 490MB) 질문 길이에 맞게 줄인다.
                    # 더 긴 글은 앞 128토큰만 쓴다(truncate). 색인은 build_semantic_index.py가 미리 계산한다.
                    self._llm = llama_cpp.Llama(model_path=str(self.model_path), embedding=True, n_ctx=512, n_batch=self.n_batch, n_ubatch=self.n_batch,
                                                pooling_type=self.pooling, n_gpu_layers=0, verbose=False, n_threads=max(1, min(4, _cores())))
                v = np.array([self._llm.embed(t, truncate=True) for t in texts], dtype="float32")
        return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)

    def score_texts(self, question: str, texts: list[str]) -> list[float]:
        """질문과 글들의 유사도(글 순서대로). 색인에 없는 글은 MISSING_MAX개까지만 새로 계산하고 나머지는 -1.
        참고자료(교재) 검색용 — 조각이 수천 개여도 한 번의 행렬 곱으로 계산한다(2026-12-09)."""
        import numpy as np  # noqa: PLC0415
        keys = [text_key(t) for t in texts]
        missing = [(k, t) for k, t in dict(zip(keys, texts)).items() if k not in self.vectors][:MISSING_MAX]
        if missing:
            for (k, _t), v in zip(missing, self._vecs([self.pp + t for _k, t in missing])):
                self.vectors[k] = v
        q = self._vecs([self.qp + (question or "")[:300]])[0]
        have = [i for i, k in enumerate(keys) if k in self.vectors]
        out = [-1.0] * len(texts)
        if have:
            m = np.stack([self.vectors[keys[i]] for i in have]).astype("float32")
            m /= np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-9)
            for i, s in zip(have, (m @ q).tolist()):
                out[i] = float(s)
        return out

    def __call__(self, question: str, rows) -> dict[str, float]:
        import numpy as np  # noqa: PLC0415
        cs = chunks(rows)
        keys = [text_key(t) for _i, t in cs]
        missing = [(k, t) for k, (_i, t) in zip(keys, cs) if k not in self.vectors][:MISSING_MAX]
        if missing:
            for (k, _t), v in zip(missing, self._vecs([self.pp + t for _k, t in missing])):
                self.vectors[k] = v
        q = self._vecs([self.qp + (question or "")[:300]])[0]
        out: dict[str, float] = {}
        for (aid, _t), k in zip(cs, keys):
            v = self.vectors.get(k)
            if v is None:
                continue
            s = float(np.dot(v, q) / max(np.linalg.norm(v), 1e-9))
            if s > out.get(aid, -1.0):
                out[aid] = s
        return out


_INSTANCE: SemanticSearch | None = None
_CHECKED = False


VERIFY_CACHE: Path | None = None  # 모델 확인값 기록 파일(create_app이 데이터 폴더의 embed-verified.json으로 정한다)


def _verify(manifest: Path) -> bool:
    """확인값(sha256)은 한 번 맞은 뒤 파일 크기·수정 시각과 함께 적어 두고 다시 계산하지 않는다(A.X와 같은 방식, 시작마다 303MB를 읽지 않음)."""
    from ..inference.kanana import verify_file  # noqa: PLC0415
    m = json.loads(manifest.read_text("utf-8"))
    p = manifest.parent / m["file"]
    if not p.exists():
        return False
    return verify_file(p, m["sha256"], VERIFY_CACHE)


def get() -> SemanticSearch | None:
    """DA_EMBED_MANIFEST(데스크톱이 설정)의 모델을 검증해 한 번만 연다. 설정이 없거나·개발 Mock(DA_USE_MOCK)·모델 불일치·
    llama-cpp 없음이면 None(낱말 검색만)."""
    global _INSTANCE, _CHECKED
    if _CHECKED:
        return _INSTANCE
    _CHECKED = True
    path = os.environ.get("DA_EMBED_MANIFEST")
    if not path or os.environ.get("DA_USE_MOCK") == "1":
        return None
    manifest = Path(path)
    try:
        import llama_cpp  # noqa: F401, PLC0415
        if manifest.exists() and _verify(manifest):
            idx = os.environ.get("DA_SEMANTIC_INDEX")
            _INSTANCE = SemanticSearch(manifest, Path(idx) if idx else None)
    except Exception:  # noqa: BLE001 — 의미 검색이 없어도 낱말 검색으로 동작
        _INSTANCE = None
    return _INSTANCE
