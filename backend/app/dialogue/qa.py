"""근거 기반 질의응답의 생성·검증 단계(계획 5 Task 3, RAG).

- Kanana 입력: 지시문 + 근거 원문 발췌 + 질문만. 사건 사실은 넣지 않고, 질문 속 대상자 성명 등(redact)은 가린다.
- 검증(PRD §660 인용 검사): 숫자·조문 번호는 근거에 있어야 하고, 근거 번호는 실제로 준 번호여야 하며, 300자 이하,
  이 사건에 대한 판단 표현은 허용하지 않는다. 하나라도 어기면 정리를 버린다(화면에는 근거 원문만 남음).
"""
from __future__ import annotations

import re

NOTICE = "AI 정리 · 원문과 대조함 · 법무 검토 전"
MAX_LEN = 300
SYSTEM = (
    "너는 군 징계업무 담당자를 돕는 안내자다. 아래 [근거]만 사용해 [질문]에 쉬운 말로 2~3문장으로 답한다.\n"
    "규칙: 1) 근거에 없는 숫자·기간·조문 번호·처분 종류를 쓰지 않는다. "
    "2) 특정 사건이 시효를 넘겼는지, 어떤 징계가 맞는지 같은 판단은 하지 않는다. "
    "3) 각 문장 끝에 사용한 근거 번호를 [1]처럼 붙인다. "
    "4) 근거에 답이 없으면 found를 false로 한다. "
    "5) 근거에 조건('~하는 경우', '다만')이 있으면 조건을 함께 쓰고, 경우에 따라 값(기간·인원 등)이 다르면 하나만 고르지 말고 모두 쓴다. "
    "6) '~해요' 말투로 짧게 쓴다.\n"
    "JSON {\"found\": bool, \"answer\": str, \"used\": [int]}로만 답한다."
)
SCHEMA = {"type": "object", "properties": {"found": {"type": "boolean"}, "answer": {"type": "string"},
                                           "used": {"type": "array", "items": {"type": "integer"}}},
          "required": ["found", "answer", "used"]}
_JUDGE = re.compile(r"이\s*사건|이번\s*사건|시효가\s*(?:지났|남았|만료)|징계해야\s*(?:해요|합니다|한다)|처분이\s*(?:적정|타당)|위법(?:해요|합니다|하다)")
_REF = re.compile(r"\[(\d+)\]")
_VALUE = re.compile(r"(\d+)\s*(년|개월|일|명|시간|회)")
_COND_SRC = re.compile(r"경우에는|경우에|다만|한하여|에 해당하는")
_COND_ANS = re.compile(r"경우|때|다만|사유|따라|에 해당|조건")


def build_prompt(question: str, sources: list[dict], redact: list[str] | None = None) -> tuple[str, str]:
    q = question or ""
    for w in redact or []:
        if w and len(w) >= 2:
            q = q.replace(w, "○○")
    parts = [f"[질문]\n{q.strip()[:300]}", "[근거]"]
    for i, s in enumerate(sources, start=1):
        parts.append(f"[{i}] {s['document_name']} {s['article_locator']}({s.get('title') or ''})\n" + "\n".join(s["quotes"]))
    return SYSTEM, "\n\n".join(parts)


def guard(answer: str, used: list[int], sources: list[dict]) -> str | None:
    t = (answer or "").strip()
    if not t:
        return "빈 답"
    if len(t) > MAX_LEN:
        return "너무 김"
    n = len(sources)
    refs = [int(x) for x in _REF.findall(t)] + [int(x) for x in (used or [])]
    if not refs or any(not 1 <= r <= n for r in refs):
        return "근거 번호가 맞지 않음"
    hay = " ".join(" ".join(s["quotes"]) + f" {s['article_locator']} {s.get('title') or ''}" for s in sources)
    hay_nums = set(re.findall(r"\d+", hay))
    for num in re.findall(r"\d+", _REF.sub(" ", t)):
        if num not in hay_nums:
            return f"근거에 없는 숫자({num})"
    if _JUDGE.search(t):
        return "사건 판단 표현"
    # 여러 경우의 값 중 일부만 말하면 오해를 부른다(예: 시효 10년·5년·3년 중 '10년'만)
    used_src = [sources[r - 1] for r in sorted(set(refs)) if 1 <= r <= n]
    src_text = " ".join(" ".join(s["quotes"]) for s in used_src)
    for unit in {u for _v, u in _VALUE.findall(t)}:
        in_src = {v for v, u in _VALUE.findall(src_text) if u == unit}
        in_ans = {v for v, u in _VALUE.findall(t) if u == unit}
        if len(in_src) >= 2 and not in_src <= in_ans and not _COND_ANS.search(t):
            return "여러 경우 중 일부 값만 말함"
        if len(in_src) >= 2 and len(in_ans) == 1 and in_ans < in_src:
            return "여러 경우 중 일부 값만 말함"
    # 근거에 조건이 있는데 조건 없이 단정하면 안 된다
    if _COND_SRC.search(src_text) and not _COND_ANS.search(t):
        return "근거의 조건을 뺌"
    return None


def summarize(adapter, question: str, sources: list[dict], redact: list[str] | None = None) -> dict:
    if not sources:
        return {"state": "not_found"}
    system, user = build_prompt(question, sources, redact)
    try:
        out = adapter.complete_json(system, user, SCHEMA, max_tokens=320)
    except Exception:  # noqa: BLE001 — 잘림·형식 오류·모델 없음: 정리 없이 근거만(사건 내용은 로그에 남기지 않음)
        return {"state": "failed", "reason": "AI 응답을 받지 못함"}
    if not isinstance(out, dict) or not out.get("found"):
        return {"state": "not_found"}
    text = str(out.get("answer") or "").strip()
    used = [int(x) for x in out.get("used") or [] if isinstance(x, int) or str(x).isdigit()]
    why = guard(text, used, sources)
    if why:
        return {"state": "failed", "reason": why}
    return {"state": "ok", "text": text, "used": sorted(set(used) | {int(x) for x in _REF.findall(text)})}
