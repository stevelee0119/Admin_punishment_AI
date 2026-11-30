"""근거 기반 질의응답의 생성 단계 — 원문 강조형(계획 5 Task 3, 사용자 결정 2026-11-30).

실측에서 Kanana가 법령을 쉬운 말로 바꿔 쓰면 15건 중 4건이 뜻이 바뀌거나 요건을 빠뜨렸다(원문 대조 규칙 검사로 못 잡음).
그래서 Kanana는 글을 쓰지 않고, 근거 문장 목록에서 질문에 답하는 문장의 번호만 고른다. 화면은 그 원문 문장을 강조한다.
- Kanana 입력: 지시문 + 번호 붙인 근거 문장 + 질문. 사건 사실은 넣지 않고, 질문 속 대상자 성명 등(redact)은 가린다.
- 검증: 고른 번호가 실제 목록에 있어야 한다(최대 3개). 없는 번호뿐이면 실패로 보고 원문만 보여 준다.
"""
from __future__ import annotations

import re

NOTICE = "AI가 고른 문장 · 원문 그대로 · 법무 검토 전"
MAX_PICKS = 3
TOKEN_MARGIN = 96  # 채팅 틀(템플릿) 등 여유
SYSTEM = (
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


def build_prompt(question: str, sources: list[dict], redact: list[str] | None = None) -> tuple[str, str]:
    q = question or ""
    for w in redact or []:
        if w and len(w) >= 2:
            q = q.replace(w, "○○")
    lines = [f"[질문]\n{q.strip()[:300]}", "[근거 문장]"]
    cur = 0
    for st in sentences(sources):
        if st["source"] != cur:
            cur = st["source"]
            s = sources[cur - 1]
            lines.append(f"({s['document_name']} {s['article_locator']} {s.get('title') or ''})")
        lines.append(f"[{st['label']}] {st['text']}")
    return SYSTEM, "\n".join(lines)


def fit_sources(question: str, sources: list[dict], counter, max_tokens: int, redact: list[str] | None = None) -> list[dict]:
    """모델 입력 한도(n_ctx) 안에 들도록 뒤쪽 발췌부터 뺀다(앞쪽 문장 번호는 그대로 유지)."""
    srcs = [dict(s, quotes=list(s.get("quotes") or [])) for s in sources]
    def size():
        system, user = build_prompt(question, srcs, redact)
        return counter.count(system) + counter.count(user)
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


def select(adapter, question: str, sources: list[dict], redact: list[str] | None = None) -> dict:
    """반환: {state: ok|not_found|failed, picks: [{label, source, text}], reason?}"""
    if not sources:
        return {"state": "not_found", "picks": []}
    counter = getattr(adapter, "token_counter", None)
    if callable(counter) and counter() is not None:
        sources = fit_sources(question, sources, counter(), 64, redact)
    table = {s["label"]: s for s in sentences(sources)}
    system, user = build_prompt(question, sources, redact)
    try:
        out = adapter.complete_json(system, user, SCHEMA, max_tokens=64)
    except Exception:  # noqa: BLE001 — 잘림·형식 오류·모델 없음: 강조 없이 원문만(사건 내용은 로그에 남기지 않음)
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
        return {"state": "failed", "picks": [], "reason": "없는 문장 번호"}
    return {"state": "ok", "picks": sorted(picks, key=lambda x: (x["source"], int(x["label"].split("-")[1])))}
