"""근거 기반 질의응답의 생성 단계 — 원문 강조형(계획 5 Task 3, 사용자 결정 2026-11-30).

실측(당시 Kanana 2.1B)에서 AI가 법령을 쉬운 말로 바꿔 쓰면 15건 중 4건이 뜻이 바뀌거나 요건을 빠뜨렸다(원문 대조 규칙 검사로 못 잡음).
그래서 AI는 글을 쓰지 않고, 근거 문장 목록에서 질문에 답하는 문장의 번호만 고른다. 화면은 그 원문 문장을 강조한다.
- 모델 입력: 원래 지시문(SELECT_SYSTEM) + 질문 + 번호 붙인 근거 문장(15/15 검증 형식). AI 설명은 공용 지시문(SYSTEM)과 shared_user를 쓴다. 사건 사실은 넣지 않고, 질문 속 대상자 성명 등(redact)은 가린다.
- 검증: 고른 번호가 실제 목록에 있어야 한다(최대 3개). 없는 번호뿐이면 실패로 보고 원문만 보여 준다.
"""
from __future__ import annotations

import re

from . import trace as TR

NOTICE = "AI가 고른 문장 · 원문 그대로"
MAX_PICKS = 3
TOKEN_MARGIN = 96  # 채팅 틀(템플릿) 등 여유
SELECT_TOKENS = 64
EXPLAIN_TOKENS = 400  # inference/explainer.MAX_TOKENS와 같다(두 호출이 같은 근거를 쓰도록 둘 중 큰 값으로 길이를 맞춤)
# (2026-12-02) 문장 고르기와 AI 설명은 같은 지시문(SYSTEM)과 같은 앞부분(번호 붙인 근거 + 질문)을 쓰고, 문장 고르기 지시는 맨 뒤에 붙인다.
# llama.cpp는 바로 앞 요청과 같은 앞부분을 다시 계산하지 않으므로, 문장 고르기 뒤 AI 설명이 근거(약 800토큰)를 다시 읽지 않는다.
# 공용 지시문은 AI 설명 평가(docs/eval/2026-12-01-답변생성비교)에 쓴 것과 같다.
SYSTEM = (
    "당신은 군 징계업무 담당자를 돕는 법령 안내 도우미입니다. 아래 [근거]에 적힌 내용만으로 질문에 답합니다.\n"
    "규칙:\n"
    "1. 근거에 없는 내용(숫자, 기간, 기관, 절차)은 쓰지 않습니다. 일반 상식이나 기억으로 보충하지 않습니다.\n"
    "2. 답의 각 문장 끝에 그 문장의 근거 번호를 [1]처럼 붙입니다.\n"
    "3. 근거로 답할 수 없으면 '제시된 근거에서 답을 찾지 못했습니다.'라고 씁니다. 일부만 답할 수 있으면 답할 수 있는 부분만 쓰고, 나머지는 근거에 없다고 밝힙니다.\n"
    "4. 존댓말로 3~5문장 이내로 씁니다. 위법 여부나 처분 수준을 판단하지 않습니다."
)
# (2026-12-02 재평가) 공용 지시문으로 고르면 핵심 문장 적중이 15/15 → 13/15로 떨어져, 문장 고르기는 원래 지시문(15/15 검증)을 쓴다.
# 앞부분 재사용은 포기하지만 강조가 먼저 나가고 AI 설명은 따로 요청되므로 첫 결과까지 걸리는 시간은 그대로다(정확도 우선, 사용자 결정 2026-11-30).
SELECT_SYSTEM = (
    "너는 군 징계업무 담당자를 돕는 안내자다. [질문]에 직접 답하는 문장을 [근거 문장] 목록에서 최대 3개 고른다.\n"
    "규칙: 1) 문장을 고쳐 쓰지 말고 번호만 고른다. 2) 답에 필요한 조건·예외(다만, ~경우) 문장도 함께 고른다. "
    "3) 질문에 답하는 문장이 없으면 found를 false로 한다.\n"
    "JSON {\"found\": bool, \"picks\": [\"1-1\"]}로만 답한다."
)
SCHEMA = {"type": "object", "properties": {"found": {"type": "boolean"},
                                           "picks": {"type": "array", "maxItems": MAX_PICKS, "items": {"type": "string"}}},
          "required": ["found", "picks"]}
# 문장 나누기: '다.' 뒤에서 나누되, 바로 뒤가 목록 번호(1. 2.)면 목록을 앞 문장에 붙여 둔다(값이 여러 호에 나뉜 조문).
_SPLIT = re.compile(r"(?<=다\.)\s+(?!\d+\.\s)")


def sentences(sources: list[dict]) -> list[dict]:
    """근거 문장 목록: {label: '1-2', source: 1, text}."""
    out = []
    for i, s in enumerate(sources, start=1):
        j = 0
        for q in s.get("quotes") or []:
            for t in _SPLIT.split(q):
                t = t.strip()
                if t:
                    j += 1
                    out.append({"label": f"{i}-{j}", "source": i, "text": t})
    return out


def _mask(text: str, redact: list[str] | None) -> str:
    t = text or ""
    for w in redact or []:
        if w and len(w) >= 2:
            t = t.replace(w, "○○")
    return t.strip()[:300]


def shared_user(question: str, sources: list[dict], redact: list[str] | None = None, prev: str | None = None) -> str:
    """두 호출(문장 고르기·AI 설명)이 함께 쓰는 앞부분: 번호 붙인 근거 문장 + (이어 묻기면 앞 질문) + 질문.
    질문은 사용자가 한 말 그대로(검색용으로 합친 말이 아님). 사건 사실은 넣지 않고 대상자 성명 등(redact)은 가린다."""
    lines = ["[근거]"]
    cur = 0
    for st in sentences(sources):
        if st["source"] != cur:
            if cur:
                lines.append("")
            cur = st["source"]
            s = sources[cur - 1]
            lines.append(f"[{cur}] {s['document_name']} {s['article_locator']}({s.get('title') or ''})")
        lines.append(f"[{st['label']}] {st['text']}")
    if prev:
        lines += ["", "[앞 질문]", _mask(prev, redact)]
    lines += ["", "[질문]", _mask(question, redact)]
    return "\n".join(lines)


def build_prompt(question: str, sources: list[dict], redact: list[str] | None = None, prev: str | None = None) -> tuple[str, str]:
    """문장 고르기 입력(원래 형식, 15/15 검증): [질문] → [근거 문장]. 이어 묻기면 앞 질문을 함께 적는다."""
    lines = []
    if prev:
        lines.append(f"[앞 질문]\n{_mask(prev, redact)}")
    lines += [f"[질문]\n{_mask(question, redact)}", "[근거 문장]"]
    cur = 0
    for st in sentences(sources):
        if st["source"] != cur:
            cur = st["source"]
            s = sources[cur - 1]
            lines.append(f"({s['document_name']} {s['article_locator']} {s.get('title') or ''})")
        lines.append(f"[{st['label']}] {st['text']}")
    return SELECT_SYSTEM, "\n".join(lines)


def fit_sources(question: str, sources: list[dict], counter, max_tokens: int, redact: list[str] | None = None,
                prev: str | None = None) -> list[dict]:
    """모델 입력 한도(n_ctx) 안에 들도록 뒤쪽 발췌부터 뺀다(앞쪽 문장 번호는 그대로 유지)."""
    srcs = [dict(s, quotes=list(s.get("quotes") or [])) for s in sources]
    def size():
        system, user = build_prompt(question, srcs, redact, prev)
        shared = counter.count(SYSTEM) + counter.count(shared_user(question, srcs, redact, prev))  # AI 설명 입력
        return max(counter.count(system) + counter.count(user), shared)
    while srcs and size() + max_tokens + TOKEN_MARGIN > counter.n_ctx:
        if len(srcs[-1]["quotes"]) > 1:
            srcs[-1]["quotes"].pop()
        elif len(srcs) > 1:
            srcs.pop()
        else:
            q = srcs[0]["quotes"][0]
            if len(q) <= 50:
                break
            srcs[0]["quotes"][0] = q[: len(q) * 3 // 4]
    return srcs


def fit(adapter, question: str, sources: list[dict], redact: list[str] | None = None, prev: str | None = None) -> list[dict]:
    """문장 고르기와 AI 설명이 같은 근거(같은 앞부분)를 쓰도록 둘 중 긴 출력 한도에 맞춰 한 번 자른다."""
    counter = getattr(adapter, "token_counter", None)
    if callable(counter) and counter() is not None:
        return fit_sources(question, sources, counter(), max(SELECT_TOKENS, EXPLAIN_TOKENS), redact, prev)
    return sources


def select(adapter, question: str, sources: list[dict], redact: list[str] | None = None, prev: str | None = None) -> dict:
    """반환: {state: ok|not_found|failed, picks: [{label, source, text}], reason?}
    question은 사용자가 한 말 그대로, prev는 이어 묻기로 합쳐 찾았을 때만 앞 질문."""
    if not sources:
        return {"state": "not_found", "picks": []}
    sources = fit(adapter, question, sources, redact, prev)
    table = {s["label"]: s for s in sentences(sources)}
    system, user = build_prompt(question, sources, redact, prev)
    try:
        out = adapter.complete_json(system, user, SCHEMA, max_tokens=SELECT_TOKENS)
    except Exception:  # noqa: BLE001 — 잘림·형식 오류·모델 없음: 강조 없이 원문만(사건 내용은 로그에 남기지 않음)
        TR.dropped("qa", "호출 실패")
        return {"state": "failed", "picks": [], "reason": "AI 응답을 받지 못함"}
    if not isinstance(out, dict) or not out.get("found"):
        return {"state": "not_found", "picks": []}
    picks, seen = [], set()
    for p in out.get("picks") or []:
        key = str(p).strip().strip("[]")
        if key in table and key not in seen:
            seen.add(key)
            picks.append(table[key])
        if len(picks) >= MAX_PICKS:
            break
    if not picks:
        TR.dropped("qa", "목록 밖")
        return {"state": "failed", "picks": [], "reason": "없는 문장 번호"}
    return {"state": "ok", "picks": sorted(picks, key=lambda x: (x["source"], int(x["label"].split("-")[1])))}
