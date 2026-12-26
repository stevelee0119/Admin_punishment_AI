"""근거 기반 'AI 설명'(사용자 결정 2026-12-01: A.X 4.0 Light, 설명에 '원문 확인 필요' 표시 + 아래에 원문·강조).

평가: docs/eval/2026-12-01-답변생성비교 — 핵심 내용 31/34, 뜻이 틀린 답 39개 중 4개. 그래서 설명은 단독으로 쓰지 않고
화면에서 항상 원문과 강조 문장을 함께 보여 준다. 지시문(SYSTEM)은 평가에 쓴 것과 같다(scripts/eval_answer.py).
- 모델: 주 AI 모델(A.X 4.0 Light, inference/llm)의 인스턴스를 그대로 쓴다(share). 따로 모델을 열지 않는다.
- 입력(2026-12-02): 문장 고르기(dialogue/qa)와 같은 지시문·같은 앞부분(번호 붙인 근거 문장 + 질문)을 쓴다.
  문장 고르기를 먼저 하면 llama.cpp가 같은 앞부분을 다시 계산하지 않아 설명이 근거를 다시 읽지 않는다.
  사건 사실은 넣지 않고, 질문 속 대상자 성명 등(redact)은 가린다.
- 검사(보여 주기 전):
  1) 근거 발췌에 없는 숫자+단위(일·개월·년·명 등, '11년' 안의 '1년'처럼 다른 수의 일부는 인정하지 않음)가 있거나,
     '이상·이하·이내·미만·초과'가 근거와 다르거나, 근거에 없는 '제N조(의M)'를 말하면 설명을 보이지 않는다(withheld).
  2) 없는 근거 번호 [n]은 지우고, 문장 번호 [1-2]는 근거 번호 [1]로 바꾼다.
  3) '찾지 못했습니다' 류면 not_found.
- 사건 내용·질문은 로그에 남기지 않는다.
"""
from __future__ import annotations

import os
import re

from ..dialogue import qa as _qa

NOTICE = "AI 설명 · 원문 확인 필요"
MAX_TOKENS = _qa.EXPLAIN_TOKENS
MAX_CHARS = 900
SYSTEM = _qa.SYSTEM  # 평가에 쓴 지시문(scripts/eval_answer.py와 같음)
# 교재(참고자료) 대목이 근거에 있을 때만 덧붙인다(2026-12-09 사용자 결정: 교재 글로도 설명을 만든다).
# 법령만 있는 질문은 지시문·입력이 평가한 그대로다.
REF_RULE = ("\n5. '참고자료(법령 아님)'로 표시된 근거는 법령이 아니라 업무 해설 자료입니다. 그 내용을 쓸 때는 '참고자료에 따르면'이라고 밝히고, "
            "법령 조문에 적힌 것처럼 말하지 않습니다. 참고자료에 없는 조문 번호를 붙이지 않습니다.")
REF_HEAD = "참고자료(법령 아님)"


def system_for(sources: list[dict]) -> str:
    return SYSTEM + REF_RULE if any(s.get("reference") for s in sources) else SYSTEM


def reference_nos(text: str, sources: list[dict]) -> list[int]:
    """설명이 인용한 근거 번호 중 교재(참고자료)인 것. 법령 근거가 하나도 없으면 교재 번호 모두 — 화면이 '법령 아님'을 밝힌다."""
    refs = [i for i, s in enumerate(sources, 1) if s.get("reference")]
    if len(refs) == len(sources):
        return refs
    cited = {int(n) for n in re.findall(r"\[(\d+)\]", text or "")}
    return [i for i in refs if i in cited]
ABSTAIN = re.compile(r"찾지 못|찾을 수 없|근거에(?:는)? (?:없|나와 있지 않|명시되어 있지 않|포함되어 있지 않)|확인되지 않|확인할 수 없|알 수 없")
# 숫자+단위(+범위 말). 앞이 숫자·소수점이면 다른 수의 일부이므로 따로 세지 않는다('11년' 안의 '1년').
NUM = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(퍼센트|%|개월|년|일|명|시간|분|배|회|계급|단계|주)(?:\s*(이상|이하|이내|미만|초과))?")
_NATIVE = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9, "열": 10}
NATIVE = re.compile(r"(?<![가-힣])(한|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s*(명|달|번|차례)(?!째)(?:\s*(이상|이하|이내|미만|초과))?")
ART = re.compile(r"제\s*(\d+)\s*조(?:\s*의\s*(\d+))?")


def build_user(question: str, sources: list[dict], redact: list[str] | None = None, prev: str | None = None) -> str:
    """(2026-12-02 재검토) 평가(docs/eval/2026-12-01-답변생성비교)에 쓴 형식 그대로: 조문별 발췌 묶음 + 질문.
    문장마다 번호를 붙인 공용 형식으로 바꾸자 직접 검토에서 뜻 오류가 4건 → 7~8건으로 늘어 되돌렸다. 이어 묻기면 앞 질문만 덧붙인다."""
    def mask(t: str) -> str:
        for w in redact or []:
            if w and len(w) >= 2:
                t = t.replace(w, "○○")
        return t.strip()[:300]
    def head(s: dict) -> str:
        if s.get("reference"):  # 교재: 법령과 섞이지 않게 표시한다(목차 경로가 곧 자리, 제목 괄호 없음)
            return f"{REF_HEAD} {s['document_name']} {s['article_locator']}"
        return f"{s['document_name']} {s['article_locator']}({s.get('title') or ''})"
    parts = [f"[{i}] {head(s)}\n" + "\n".join(s.get("quotes") or []) for i, s in enumerate(sources, 1)]
    tail = (f"\n\n[앞 질문]\n{mask(prev)}" if prev else "") + f"\n\n[질문]\n{mask(question or '')}"
    return "[근거]\n" + "\n\n".join(parts) + tail


def _num_keys(text: str) -> list[tuple[str, tuple[str, str, str]]]:
    """글 속 숫자 표현 → [(보이는 글, (수, 단위, 범위 말))]. 고유어 수(세 명·두 달)도 숫자로 바꿔 센다."""
    out = []
    for m in NUM.finditer(text):
        v = m.group(1).rstrip("0").rstrip(".") if "." in m.group(1) else str(int(m.group(1)))
        out.append((m.group(0).strip(), (v, "퍼센트" if m.group(2) == "%" else m.group(2), m.group(3) or "")))
    for m in NATIVE.finditer(text):
        unit = {"달": "개월", "번": "회", "차례": "회"}.get(m.group(2), m.group(2))
        out.append((m.group(0).strip(), (str(_NATIVE[m.group(1)]), unit, m.group(3) or "")))
    return out


def _art_keys(text: str) -> list[tuple[str, tuple[str, str]]]:
    return [(m.group(0), (m.group(1), m.group(2) or "")) for m in ART.finditer(text)]


def outside_numbers(text: str, sources: list[dict]) -> list[str]:
    """설명에 나온 숫자·조문 번호 중 근거 발췌에 없는 것."""
    src = " ".join([*(q for s in sources for q in s.get("quotes") or []),
                    *(f"{s.get('article_locator') or ''} {s.get('title') or ''}" for s in sources)])
    have = set()
    for _t, (v, u, qual) in _num_keys(src):
        have.add((v, u, qual))
        have.add((v, u, ""))
    arts = {k for _t, k in _art_keys(src)}
    body = re.sub(r"\[\d+(?:-\d+)?\]", "", text)
    out = [t for t, k in _num_keys(body) if k not in have]
    out += [t for t, k in _art_keys(body) if k not in arts]
    return out


# (2026-12-02 직접 검토 뒤) 숫자 검사로 못 잡는 뜻 오류 중 두 가지를 결정적으로 막는다.
# 1) 법적 판단 표현('따를 필요 없다', '위법입니다' 등): 프로그램은 위법·적법을 판단하지 않는다(CLAUDE.md).
# 2) 금지·불가 표현('할 수 없습니다', '불가능합니다' 등): 그 문장이 인용한 근거(번호가 없으면 전체 근거)에 부정 표현이 하나도 없으면 근거 밖 주장이다.
# 측정: 39문항 세 번 실행에서 보류 실패 #15·법적 판단 #31을 매번 잡고, 맞는 답은 하나도 막지 않았다(docs/eval/2026-12-01-RAG점검.md §7.4).
JUDGE = re.compile(r"따를 필요(?:가|는)? 없|따르지 않아도|거부할 수 있습니다|위법입니다|적법합니다|불법입니다|정당합니다")
NEG_CLAIM = re.compile(r"할 수 없|불가능|불가(?:합니다|하다)?|안 됩니다|하면 안 |해서는 안|못합니다|받을 수 없|되지 않습니다")
NEG_SRC = re.compile(r"할 수 없|하지 못|못한다|아니한다|아니 된다|아니된다|금지|불가|없다|않는다")


def unsupported_claims(text: str, sources: list[dict]) -> list[str]:
    """법적 판단 문장, 근거에 부정 표현이 없는데 '할 수 없다'류로 단정한 문장."""
    out = []
    for s in re.split(r"(?<=[.다요])\s+", text):
        if not s.strip():
            continue
        if JUDGE.search(s):
            out.append(s.strip()[:80])
        elif NEG_CLAIM.search(s):
            nums = [int(n) for n in re.findall(r"\[(\d+)", s)] or list(range(1, len(sources) + 1))
            src = " ".join(q for n in nums if 1 <= n <= len(sources) for q in sources[n - 1].get("quotes") or [])
            if not NEG_SRC.search(src):
                out.append(s.strip()[:80])
    return out


def _normalize_citations(text: str, sources: list[dict]) -> str:
    t = re.sub(r"\[(\d+)-\d+\]", r"[\1]", text)  # 문장 번호 [1-2] → 근거 번호 [1]
    t = re.sub(r"\[(\d+)\]", lambda m: m.group(0) if 1 <= int(m.group(1)) <= len(sources) else "", t)  # 없는 근거 번호는 지움
    return re.sub(r"(\[\d+\])(?:\s*\1)+", r"\1", t)  # 같은 번호가 이어지면 하나만


def _issues(text: str, sources: list[dict]) -> tuple[list[str], list[str]]:
    """근거 밖 숫자·조문, 법적 판단·무근거 단정, 검토된 해석의 알려진 오독 표현을 검사한다."""
    outside = outside_numbers(text, sources)
    claims = unsupported_claims(text, sources)
    for src in sources:  # 검토된 해석 메모에 적힌 '알려진 오독 표현'(사용자 확인, 2026-12-02)
        for pat in src.get("misreadings") or []:
            m = re.search(pat, text)
            if m:
                claims.append(f"검토된 해석과 다름({src.get('article_locator', '')}): {m.group(0)}")
    return outside, claims


def check(text: str, sources: list[dict]) -> dict:
    """보여 주기 전 검사. 반환 {state: ok|not_found|withheld, text, outside_numbers}."""
    raw = (text or "").strip()
    outside, claims = _issues(raw, sources)
    t = _normalize_citations(raw, sources)
    if len(t) > MAX_CHARS:
        t = t[:MAX_CHARS].rsplit(" ", 1)[0] + "…"
    if not t:
        return {"state": "failed", "text": "", "outside_numbers": []}
    # 보류한 설명도 글은 남겨 둔다: 화면은 기본으로 숨기고, 사용자가 '검증이 필요한 설명 보기'를 누르면 걸린 부분을 표시해 보여 주고
    # 맞음/틀림 의견을 받는다(사용자 검증, 2026-12-02 사용자 요청).
    if outside:
        return {"state": "withheld", "text": t, "outside_numbers": outside, "unsupported": []}
    if claims:
        return {"state": "withheld", "text": t, "outside_numbers": [], "unsupported": claims}
    if ABSTAIN.search(t) and not re.search(r"\[\d+\]", t):
        return {"state": "not_found", "text": t, "outside_numbers": []}
    return {"state": "ok", "text": t, "outside_numbers": []}


_SENT_END = re.compile(r"(?:다|요)?\.(?:\s*\[\d+(?:-\d+)?\])*\.?\s+|(?<=[다요])\s*(?:\[\d+(?:-\d+)?\])+\.?\s+")


class _SentenceVerifier:
    """토큰 스트림을 완결 문장 단위로 묶어 검증을 통과한 문장만 즉시 콜백으로 넘긴다.
    한 문장이라도 검증에 걸리면 이후 스트리밍을 멈춘다(최종 판정은 기존 check()가 결정)."""

    def __init__(self, sources: list[dict], on_sentence):
        self.sources = sources
        self.on_sentence = on_sentence
        self._buf = ""
        self._halted = False

    def feed(self, piece: str) -> None:
        if self._halted or not piece:
            return
        self._buf += piece
        while True:
            m = _SENT_END.search(self._buf)
            if not m:
                break
            cand = self._buf[:m.end()].strip()
            self._buf = self._buf[m.end():]
            self._emit_if_safe(cand)
            if self._halted:
                break

    def _emit_if_safe(self, cand: str) -> None:
        if not cand:
            return
        outside, claims = _issues(cand, self.sources)
        if outside or claims:
            self._halted = True
            return
        norm = _normalize_citations(cand, self.sources)
        if norm and not (ABSTAIN.search(norm) and not re.search(r"\[\d+\]", norm)):
            self.on_sentence(norm)


class Explainer:
    def __init__(self, complete, cancellable: bool = False, streamable: bool = False):
        """complete(system, user) → 글. 주 모델 인스턴스(share) 또는 시험·개발용 가짜 함수.
        cancellable: complete가 세 번째 인수로 멈춤 신호(threading.Event)를 받는다.
        streamable: complete가 네 번째 인수로 토큰 콜백(on_token)을 받는다."""
        self._complete = complete
        self._cancellable = cancellable
        self._streamable = streamable

    def _run(self, system: str, user: str, cancel=None, on_token=None) -> str:
        if self._streamable and on_token is not None:
            return self._complete(system, user, cancel, on_token)
        if self._cancellable:
            return self._complete(system, user, cancel)
        if cancel is not None and cancel.is_set():
            from .llm import Cancelled  # noqa: PLC0415
            raise Cancelled
        return self._complete(system, user)

    def explain(self, question: str, sources: list[dict], redact: list[str] | None = None, prev: str | None = None,
                cancel=None, on_sentence=None) -> dict:
        """question: 사용자가 한 말 그대로. prev: 이어 묻기로 합쳐 찾았을 때만 앞 질문.
        sources는 문장 고르기와 같은 것(qa.fit으로 자른 것). cancel: 사용자가 '멈추기'를 누르면 켜지는 신호.
        on_sentence: 주어지면 검증을 통과한 완결 문장마다 즉시 콜백한다(최종 판정은 기존 check()와 동일)."""
        from .llm import Cancelled  # noqa: PLC0415
        if not sources:
            return {"state": "not_found", "text": "", "outside_numbers": []}
        verifier = _SentenceVerifier(sources, on_sentence) if on_sentence is not None else None
        try:
            raw = self._run(system_for(sources), build_user(question, sources, redact, prev), cancel,
                            verifier.feed if verifier is not None else None)
        except Cancelled:
            return {"state": "cancelled", "text": "", "outside_numbers": []}
        except Exception:  # noqa: BLE001 — 모델 오류: 설명 없이 원문만(내용은 로그에 남기지 않음)
            return {"state": "failed", "text": "", "outside_numbers": []}
        out = check(raw, sources)
        if any(s.get("reference") for s in sources):  # 교재가 든 답: 어느 근거가 법령이 아닌지 코드가 밝힌다
            out["reference_nos"] = reference_nos(out.get("text") or "", sources)
            if all(s.get("reference") for s in sources):
                out["reference_only"] = True
        return out


_INSTANCE: Explainer | None = None
_CHECKED = False


def share(adapter) -> None:
    """(2026-12-01 사용자 결정: A.X 하나로 통합) 주 AI 모델이 A.X 4.0 Light면 그 인스턴스로 설명을 쓴다(모델을 두 번 올리지 않음).
    설명은 기다리는 다른 요청(대화 정보 추출 등)이 있으면 먼저 쓰게 하고 시작한다."""
    global _INSTANCE, _CHECKED
    from .llm import AX4_ID  # noqa: PLC0415
    if getattr(adapter, "model_id", None) == AX4_ID and hasattr(adapter, "complete_text"):
        _INSTANCE = Explainer(lambda s, u, c=None, ot=None: adapter.complete_text(
            s, u, MAX_TOKENS, yield_to_waiting=True,
            **({"cancel": c} if c is not None else {}),
            **({"on_token": ot} if ot is not None else {})),
                              cancellable=True, streamable=True)
        _CHECKED = True


def get() -> Explainer | None:
    """주 모델을 나눠 쓰는 설명(share)을 돌려준다. 주 모델이 없으면 None(설명 없이 원문·강조만).
    개발 Mock(DA_USE_MOCK=1)에서 DA_MOCK_EXPLAIN=1이면 화면 점검용 가짜 설명."""
    global _INSTANCE, _CHECKED
    if _CHECKED:
        return _INSTANCE
    _CHECKED = True
    if os.environ.get("DA_USE_MOCK") == "1" and os.environ.get("DA_MOCK_EXPLAIN") == "1":
        def mock(_s, u):  # 근거 [1]의 첫 문장을 그대로 씀
            first = next((x.split("] ", 1)[1] for x in u.split("\n") if x.startswith("[1-1] ")), "")
            return "(개발용 가짜 설명) " + re.split(r"(?<=다\.)\s", first)[0] + " [1]"
        _INSTANCE = Explainer(mock)
    return _INSTANCE
