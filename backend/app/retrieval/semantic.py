"""의미 검색(RAG 개선안 C, 2026-12-01).

모델: intfloat/multilingual-e5-base(MIT), GGUF Q8_0(약 303MB). 주 AI 모델과 같은 llama-cpp-python으로 CPU에서 돌린다(새 실행 엔진 없음).
- model-manifest.json의 sha256이 맞는 파일만 쓴다. 실행 중 내려받지 않는다.
- 조문 조각 벡터는 미리 만들어 둔 색인(packages/content/semantic-index/)을 쓴다. 색인에 없는 조각(자료 갱신 등)은
  질문 때 최대 MISSING_MAX개까지만 새로 계산하고, 나머지는 빼고 찾는다(낱말 검색은 그대로).
- 색인 보충(2026-12-09): 자료 업데이트로 조문·교재가 바뀌면 색인에 없는 조각을 이 PC의 e5로 뒤에서 계산해
  데이터 폴더(EXTRA_INDEX)에 저장한다(`sync`). 업데이트 파일에 색인을 실어 보내지 않아도 된다. 지워진 조각의 벡터는 버린다.
- 모델·색인·llama-cpp가 없으면 None을 돌려 낱말 검색만 쓴다(개발 Mock 포함).
- 질문 문장은 벡터 계산에만 쓰고 저장하지 않는다.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from pathlib import Path

from .. import logs
from ..config import env_str, is_mock_mode
from . import answer as A
from .passages import _paragraphs
from . import idle as _idle
from .. import resources as _res
from . import guide as G
from ..inference import llm as _engine

QUERY_PREFIX = "query: "
PASSAGE_PREFIX = "passage: "
CHUNK_MAX = 400
MISSING_MAX = 40
def _default_index() -> Path:
    return _res.content_root() / "semantic-index"


def chunks(rows) -> list[tuple[str, str]]:
    """조문 → 검색 조각 [(조문 id, 글자)]. 조문은 항 단위, 별표는 표의 행 단위. 앞에 문서명·위치·제목을 붙인다."""
    out = []
    for r in rows:
        text = r["text"] or ""
        paras = [x for x in text.split("\n") if x.strip()] if r["chapter"] == "별표" else _paragraphs(text)
        head = f'{r["document_name"]} {r["article_locator"]} {r["title"] or ""}'.strip()
        # 별표(양정기준 표)는 행이 많아도 모두 넣는다(2026-12-02: 앞 40행만 넣어 뒤쪽 비위 유형을 의미 검색이 못 찾았음).
        for p in (paras or [""]) if r["chapter"] == "별표" else (paras or [""])[:40]:
            out.append((r["id"], f"{head}: {p[:CHUNK_MAX]}"))
    return out


def _cores() -> int:
    return _engine.physical_cores()


def index_texts(db) -> dict[str, str]:
    """색인할 글 전부 {열쇠: 글} — 근거 조문 조각(시행예정·실효 판 포함)과 교재 문단 단위. 색인 만들기 스크립트와 보충이 같이 쓴다."""
    rows = [r for r in db.q("SELECT * FROM source_articles WHERE doc_id IN (%s)" % ",".join("?" * len(A.LEGAL_DOCS)), tuple(A.LEGAL_DOCS))
            if (r["chapter"] or "") not in A.EXCLUDED_CHAPTERS]
    out: dict[str, str] = {}
    for _aid, t in chunks(rows):
        out.setdefault(text_key(t), t)
    for r, _a, _b, t in G.all_units(G.rows(db)):
        ct = G.chunk_text(r, t)
        out.setdefault(text_key(ct), ct)
    return out


def text_key(t: str) -> str:
    return hashlib.sha256(t.encode("utf-8")).hexdigest()[:24]


class SemanticSearch:
    def __init__(self, manifest: Path | None, index_dir: Path | None = None, embed=None, n_batch: int = 128, extra_dir: Path | None = None,
                 idle: float | None = None):
        """embed(글자 목록) → 벡터 목록. 주어지지 않으면 manifest의 GGUF를 llama-cpp로 연다(시험에서는 가짜 embed를 넣는다).
        idle(초) 동안 벡터 계산이 없으면 모델을 내리고 다음 계산 때 다시 연다(None이면 내리지 않음, 색인 벡터는 그대로 둔다)."""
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
        self._idle = _idle.IdleRelease(self._lock, idle, self._release)
        self.vectors: dict[str, list[float]] = {}
        index_dir = index_dir or _default_index()
        meta = index_dir / "index.json"
        if meta.exists():
            m = json.loads(meta.read_text("utf-8"))
            same = all(m.get(k) == self.manifest.get(k) for k in ("model_id", "source_revision", "quantization"))
            if embed is not None or same:  # 같은 원본 리비전·양자화로 만든 색인만 쓴다(재변환해 파일 해시가 달라도 벡터는 같은 모델)
                import numpy as np  # noqa: PLC0415 — 무거운 모듈·OS별 모듈은 쓸 때 부른다
                arr = np.load(index_dir / "vectors.npy").astype("float32")
                self.vectors = {k: arr[i] for i, k in enumerate(m["keys"])}
        self.base_keys = set(self.vectors)  # 설치본에 든 색인
        self.extra_dir = extra_dir
        self._load_extra()

    def _ident(self) -> dict:
        return {k: self.manifest.get(k) for k in ("model_id", "source_revision", "quantization")}

    def _load_extra(self) -> None:
        """이 PC에서 보충한 벡터(데이터 폴더). 다른 모델로 만든 것이거나 깨졌으면 쓰지 않는다(다시 계산)."""
        d = self.extra_dir
        if not d or not (d / "index.json").exists():
            return
        try:
            import numpy as np  # noqa: PLC0415 — 무거운 모듈·OS별 모듈은 쓸 때 부른다
            m = json.loads((d / "index.json").read_text("utf-8"))
            arr = np.load(d / "vectors.npy").astype("float32")
            if m.get("model") == self._ident() and len(m["keys"]) == len(arr):
                for i, k in enumerate(m["keys"]):
                    self.vectors.setdefault(k, arr[i])
        except Exception:  # noqa: BLE001
            return

    def _save_extra(self, keep: set[str]) -> None:
        import numpy as np  # noqa: PLC0415 — 무거운 모듈·OS별 모듈은 쓸 때 부른다
        d = self.extra_dir
        if not d:
            return
        keys = sorted(k for k in keep if k in self.vectors and k not in self.base_keys)
        d.mkdir(parents=True, exist_ok=True)
        if not keys:
            for n in ("index.json", "vectors.npy"):
                (d / n).unlink(missing_ok=True)
            return
        tmp = d / "vectors.tmp.npy"
        np.save(tmp, np.stack([self.vectors[k] for k in keys]).astype("float16"))
        os.replace(tmp, d / "vectors.npy")
        t2 = d / "index.tmp.json"
        t2.write_text(json.dumps({"model": self._ident(), "keys": keys}), "utf-8")
        os.replace(t2, d / "index.json")

    def missing(self, texts: dict[str, str]) -> list[str]:
        return [k for k in texts if k not in self.vectors]

    def fill(self, texts: dict[str, str], batch: int = 8, progress=None) -> int:
        """색인에 없는 글의 벡터를 계산해 보충 색인에 저장한다. 질문이 끼어들 수 있게 조금씩 계산한다. 돌려주는 값: 새로 계산한 수."""
        todo = self.missing(texts)
        done = 0
        for i in range(0, len(todo), batch):
            part = todo[i:i + batch]
            for k, v in zip(part, self._vecs([self.pp + texts[k] for k in part])):
                self.vectors[k] = v
            done += len(part)
            if progress:
                progress(len(todo) - done)
            if done % (batch * 25) == 0:  # 중간 저장(도중에 꺼도 이어서)
                self._save_extra(set(texts))
        have = set(json.loads((self.extra_dir / "index.json").read_text("utf-8"))["keys"]) if self.extra_dir and (self.extra_dir / "index.json").exists() else set()
        want = {k for k in texts if k in self.vectors and k not in self.base_keys}
        if done or have != want:  # 새로 계산했거나, 지워진 조각의 벡터가 남아 있으면 다시 쓴다
            self._save_extra(set(texts))
        return done

    def _vecs(self, texts: list[str]):
        import numpy as np  # noqa: PLC0415 — 무거운 모듈·OS별 모듈은 쓸 때 부른다
        if self._embed is not None:
            v = np.array(self._embed(texts), dtype="float32")
        else:
            with self._lock:
                if self._llm is None:
                    import llama_cpp  # noqa: PLC0415 — 무거운 모듈·OS별 모듈은 쓸 때 부른다

                    # 설치본 엔진은 CPU 변형을 동적으로 불러온다(GGML_BACKEND_DL). A.X보다 먼저 열면 엔진이 없어 실패하므로
                    # A.X와 같은 불러오기를 먼저 한다(정적 빌드에서는 아무것도 하지 않음, 2026-12-13 Windows 실측).
                    _engine._load_cpu_backends()
                    # 배치 128토큰: llama.cpp가 배치 크기 × 어휘 수만큼 출력 버퍼를 잡아(512면 약 490MB) 질문 길이에 맞게 줄인다.
                    # 더 긴 글은 앞 128토큰만 쓴다(truncate). 색인은 build_semantic_index.py가 미리 계산한다.
                    self._llm = llama_cpp.Llama(model_path=str(self.model_path), embedding=True, n_ctx=512, n_batch=self.n_batch, n_ubatch=self.n_batch,
                                                pooling_type=self.pooling, n_gpu_layers=0, verbose=False, n_threads=max(1, min(4, _cores())))
                try:
                    v = np.array([self._llm.embed(t, truncate=True) for t in texts], dtype="float32")
                finally:
                    self._idle.touch()
        return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)

    def loaded(self) -> bool:
        return self._llm is not None

    def _release(self) -> None:
        m, self._llm = self._llm, None
        if m is not None:
            _idle.close_model(m)

    def score_texts(self, question: str, texts: list[str]) -> list[float]:
        """질문과 글들의 유사도(글 순서대로). 색인에 없는 글은 MISSING_MAX개까지만 새로 계산하고 나머지는 -1.
        참고자료(교재) 검색용 — 조각이 수천 개여도 한 번의 행렬 곱으로 계산한다(2026-12-09)."""
        import numpy as np  # noqa: PLC0415 — 무거운 모듈·OS별 모듈은 쓸 때 부른다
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
        import numpy as np  # noqa: PLC0415 — 무거운 모듈·OS별 모듈은 쓸 때 부른다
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


EXTRA_INDEX: Path | None = None   # 색인 보충을 저장할 폴더(create_app이 데이터 폴더의 semantic-extra로 정한다)
_SYNC = {"running": False, "pending": 0, "again": None, "last": None}
_SYNC_LOCK = threading.Lock()


def sync_state() -> dict:
    """색인 보충 상태: running(계산 중), pending(남은 조각 수), last(마지막 결과: 계산한 수 또는 오류)."""
    return {"running": _SYNC["running"], "pending": _SYNC["pending"], "last": _SYNC["last"]}


def sync(db, background: bool = True, instance: "SemanticSearch | None" = None) -> dict:
    """자료(조문·교재)가 바뀐 뒤 부른다: 색인에 없는 조각을 뒤 스레드에서 계산해 저장한다. 의미 검색 모델이 없으면 아무것도 하지 않는다.
    글 모으기(DB 읽기)는 부른 쪽 스레드에서 하고, 벡터 계산만 뒤에서 한다. 계산 중에 다시 부르면 끝난 뒤 한 번 더 돈다."""
    texts = index_texts(db)

    def work(t):
        while t is not None:
            try:
                s = instance or get()
                if s is None:
                    _SYNC["last"] = "no_model"
                else:
                    _SYNC["pending"] = len(s.missing(t))
                    _SYNC["last"] = s.fill(t, progress=lambda left: _SYNC.__setitem__("pending", left))
            except Exception as exc:  # noqa: BLE001 — 보충이 실패해도 검색은 있는 색인·낱말로 동작한다
                _SYNC["last"] = f"error: {type(exc).__name__}"
            with _SYNC_LOCK:
                t, _SYNC["again"] = _SYNC["again"], None
                if t is None:
                    _SYNC["running"], _SYNC["pending"] = False, 0

    with _SYNC_LOCK:
        if _SYNC["running"]:
            _SYNC["again"] = texts
            return sync_state()
        _SYNC["running"] = True
    if background:
        threading.Thread(target=work, args=(texts,), daemon=True, name="semantic-sync").start()
    else:
        work(texts)
    return sync_state()


VERIFY_CACHE: Path | None = None  # 모델 확인값 기록 파일(create_app이 데이터 폴더의 embed-verified.json으로 정한다)


def _verify(manifest: Path) -> bool:
    """확인값(sha256)은 한 번 맞은 뒤 파일 크기·수정 시각과 함께 적어 두고 다시 계산하지 않는다(A.X와 같은 방식, 시작마다 303MB를 읽지 않음)."""
    m = json.loads(manifest.read_text("utf-8"))
    p = manifest.parent / m["file"]
    if not _engine.pinned(m, "embed") or not p.exists():
        return False
    return _engine.verify_file(p, m["sha256"], VERIFY_CACHE)


def get() -> SemanticSearch | None:
    """DA_EMBED_MANIFEST(데스크톱이 설정)의 모델을 검증해 한 번만 연다. 설정이 없거나·개발 Mock(DA_USE_MOCK)·모델 불일치·
    llama-cpp 없음이면 None(낱말 검색만)."""
    global _INSTANCE, _CHECKED
    if _CHECKED:
        return _INSTANCE
    _CHECKED = True
    path = env_str("DA_EMBED_MANIFEST")
    if not path or is_mock_mode():
        return None
    manifest = Path(path)
    try:
        import llama_cpp  # noqa: F401, PLC0415 — 무거운 모듈·OS별 모듈은 쓸 때 부른다
        if manifest.exists() and _verify(manifest):
            idx = env_str("DA_SEMANTIC_INDEX")
            _INSTANCE = SemanticSearch(manifest, Path(idx) if idx else None, extra_dir=EXTRA_INDEX,
                                           idle=None if _idle.roomy() else _idle.IDLE_SECONDS)
    except Exception as exc:  # noqa: BLE001 — 의미 검색이 없어도 낱말 검색으로 동작
        logs.once("의미 검색 모델 열기 실패(낱말 검색만)", exc)
        _INSTANCE = None
    return _INSTANCE
