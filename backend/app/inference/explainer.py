"""근거 기반 'AI 설명'(사용자 결정 2026-12-01: A.X 4.0 Light, 설명에 '원문 확인 필요' 표시 + 아래에 원문·강조).

평가: docs/eval/2026-12-01-답변생성비교 — 핵심 내용 31/34, 뜻이 틀린 답 39개 중 4개. 그래서 설명은 단독으로 쓰지 않고
화면에서 항상 원문과 강조 문장을 함께 보여 준다. 지시문(SYSTEM)은 평가에 쓴 것과 같다(scripts/eval_answer.py).
- 모델: models/ax4/model-manifest.json(DA_EXPLAIN_MANIFEST)의 sha256이 맞는 파일만 연다. 실행 중 내려받지 않는다.
- 입력: 지시문 + 번호 붙인 근거 발췌 + 질문. 사건 사실은 넣지 않고, 질문 속 대상자 성명 등(redact)은 가린다.
- 검사(보여 주기 전):
  1) 근거 발췌에 없는 숫자+단위(일·개월·년·명 등)가 있으면 설명을 보이지 않는다(withheld).
  2) 없는 근거 번호 [n]은 지운다.
  3) '찾지 못했습니다' 류면 not_found.
- 사건 내용·질문은 로그에 남기지 않는다.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from pathlib import Path

NOTICE = "AI 설명 · 원문 확인 필요 · 법무 검토 전"
MAX_TOKENS = 400
MAX_CHARS = 900
SYSTEM = (
    "당신은 군 징계업무 담당자를 돕는 법령 안내 도우미입니다. 아래 [근거]에 적힌 내용만으로 질문에 답합니다.\n"
    "규칙:\n"
    "1. 근거에 없는 내용(숫자, 기간, 기관, 절차)은 쓰지 않습니다. 일반 상식이나 기억으로 보충하지 않습니다.\n"
    "2. 답의 각 문장 끝에 그 문장의 근거 번호를 [1]처럼 붙입니다.\n"
    "3. 근거로 답할 수 없으면 '제시된 근거에서 답을 찾지 못했습니다.'라고 씁니다. 일부만 답할 수 있으면 답할 수 있는 부분만 쓰고, 나머지는 근거에 없다고 밝힙니다.\n"
    "4. 존댓말로 3~5문장 이내로 씁니다. 위법 여부나 처분 수준을 판단하지 않습니다."
)
ABSTAIN = re.compile(r"찾지 못|찾을 수 없|근거에(?:는)? (?:없|나와 있지 않|명시되어 있지 않|포함되어 있지 않)|확인되지 않|확인할 수 없|알 수 없")
NUM = re.compile(r"(\d+(?:\.\d+)?)\s*(퍼센트|%|개월|년|일|명|시간|분|배|회|계급|단계)")


def build_user(question: str, sources: list[dict], redact: list[str] | None = None) -> str:
    q = question or ""
    for w in redact or []:
        if w and len(w) >= 2:
            q = q.replace(w, "○○")
    parts = [f"[{i}] {s['document_name']} {s['article_locator']}({s.get('title') or ''})\n" + "\n".join(s.get("quotes") or [])
             for i, s in enumerate(sources, 1)]
    return "[근거]\n" + "\n\n".join(parts) + f"\n\n[질문]\n{q.strip()[:300]}"


def check(text: str, sources: list[dict]) -> dict:
    """보여 주기 전 검사. 반환 {state: ok|not_found|withheld, text, outside_numbers}."""
    t = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    full = re.sub(r"\s+", "", " ".join(q for s in sources for q in s.get("quotes") or []))
    nums = [m.group(0) for m in NUM.finditer(re.sub(r"\[\d+\]", "", t))]
    outside = [x for x in nums if re.sub(r"\s+", "", x) not in full and re.sub(r"\s+", "", x).replace("%", "퍼센트") not in full]
    t = re.sub(r"\[(\d+)\]", lambda m: m.group(0) if 1 <= int(m.group(1)) <= len(sources) else "", t)  # 없는 근거 번호는 지움
    if len(t) > MAX_CHARS:
        t = t[:MAX_CHARS].rsplit(" ", 1)[0] + "…"
    if not t:
        return {"state": "failed", "text": "", "outside_numbers": []}
    if outside:
        return {"state": "withheld", "text": "", "outside_numbers": outside}
    if ABSTAIN.search(t) and not re.search(r"\[\d+\]", t):
        return {"state": "not_found", "text": t, "outside_numbers": []}
    return {"state": "ok", "text": t, "outside_numbers": []}


class Explainer:
    def __init__(self, manifest: Path, complete=None):
        """complete(system, user) → 글. 주어지지 않으면 manifest의 GGUF를 llama-cpp로 연다(시험에서는 가짜 complete를 넣는다)."""
        self.manifest = json.loads(Path(manifest).read_text("utf-8")) if manifest else {}
        self.model_path = Path(manifest).parent / self.manifest["file"] if manifest else None
        self._complete = complete
        self._llm = None
        self._lock = threading.Lock()

    def _run(self, system: str, user: str) -> str:
        if self._complete is not None:
            return self._complete(system, user)
        with self._lock:
            if self._llm is None:
                from llama_cpp import Llama  # noqa: PLC0415
                self._llm = Llama(model_path=str(self.model_path), n_ctx=int(self.manifest.get("n_ctx", 4096)), n_gpu_layers=0,
                                  n_threads=max(1, min(8, os.cpu_count() or 1)), verbose=False)
            out = self._llm.create_chat_completion(messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                                                   temperature=0, max_tokens=MAX_TOKENS)
            return out["choices"][0]["message"]["content"] or ""

    def explain(self, question: str, sources: list[dict], redact: list[str] | None = None) -> dict:
        if not sources:
            return {"state": "not_found", "text": "", "outside_numbers": []}
        try:
            raw = self._run(SYSTEM, build_user(question, sources, redact))
        except Exception:  # noqa: BLE001 — 모델 오류: 설명 없이 원문만(내용은 로그에 남기지 않음)
            return {"state": "failed", "text": "", "outside_numbers": []}
        return check(raw, sources)


_INSTANCE: Explainer | None = None
_CHECKED = False


def _verify(manifest: Path) -> bool:
    m = json.loads(manifest.read_text("utf-8"))
    p = manifest.parent / m["file"]
    if not p.exists():
        return False
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest() == m["sha256"]


def share(adapter) -> None:
    """(2026-12-01 사용자 결정: A.X 하나로 통합) 주 AI 모델이 A.X 4.0 Light면 그 인스턴스로 설명을 쓴다(모델을 두 번 올리지 않음)."""
    global _INSTANCE, _CHECKED
    if getattr(adapter, "model_id", None) == "skt/A.X-4.0-Light" and hasattr(adapter, "complete_text"):
        _INSTANCE = Explainer(None, complete=lambda s, u: adapter.complete_text(s, u, MAX_TOKENS))
        _CHECKED = True


def get() -> Explainer | None:
    """DA_EXPLAIN_MANIFEST(데스크톱이 설정)의 모델을 검증해 한 번만 준비한다(모델은 첫 설명 때 연다).
    설정 없음·개발 Mock(DA_USE_MOCK)·해시 불일치·llama-cpp 없음이면 None(설명 없이 원문·강조만)."""
    global _INSTANCE, _CHECKED
    if _CHECKED:
        return _INSTANCE
    _CHECKED = True
    path = os.environ.get("DA_EXPLAIN_MANIFEST")
    if os.environ.get("DA_USE_MOCK") == "1":
        if os.environ.get("DA_MOCK_EXPLAIN") == "1":  # 개발 화면 점검용 가짜 설명(근거 [1]의 첫 문장을 그대로 씀)
            def mock(_s, u):
                first = u.split("\n")[2] if len(u.split("\n")) > 2 else ""
                return "(개발용 가짜 설명) " + re.split(r"(?<=다\.)\s", first)[0] + " [1]"
            _INSTANCE = Explainer(None, complete=mock)
            return _INSTANCE
        return None
    if not path:
        return None
    try:
        import llama_cpp  # noqa: F401, PLC0415
        if _verify(Path(path)):
            _INSTANCE = Explainer(Path(path))
    except Exception:  # noqa: BLE001
        _INSTANCE = None
    return _INSTANCE
