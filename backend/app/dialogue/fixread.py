"""이미 답한 항목을 고쳐 말했는데 규칙(dialogue/amend)이 읽지 못한 말을 AI가 읽는다(2027-01-01).

AI는 '목록에 있는 항목 이름'과 새 값만 고른다. 반영 여부는 코드(amend)가 정한다: 새 값에서 지금 값과 달라진 부분이 모두 담당자 말에 있는지,
그 항목을 가리킨 낱말이 말에 있는지, 비슷한 항목이 더 있는지, 값의 꼴이 맞는지. 걸리면 저장하지 않고 묻는다.
"""
from __future__ import annotations

from . import trace as TR

SYSTEM = """너는 군 징계업무 담당자의 입력을 돕는다. 담당자가 앞에서 이미 답한 내용을 고쳐 말했을 때, 어느 항목을 무엇으로 고치는지 찾는다.
"이미 답한 항목" 목록(이름과 현재 값), "지금 질문", "담당자 말"을 본다.

할 일:
- 담당자 말 가운데 이미 답한 항목을 고치는 부분을 찾아 "고칠것"에 {"항목": "목록의 이름 그대로", "새값": "..."}로 넣는다. 둘 이상이면 모두 넣는다.
- 새값은 담당자 말에 적힌 구절을 글자 그대로 옮긴다. 줄이거나 바꾸지 않고, 목록에 보인 현재 값의 꼴로 다시 쓰지도 않는다. '…로 바꿔 주세요', '…가 맞습니다' 같은 말과 조사는 빼고 값만 옮긴다.
- 틀렸다고 말한 옛 값은 새값이 아니다.
- 고쳐 달라는 말이 없어도, 목록에 있는 항목을 현재 값과 다르게 말했으면 고치는 것이다.
- 지금 질문에 답한 부분은 고칠것에 넣지 않는다.
- 목록에 없는 것을 고치는 말이거나, 새 값을 말하지 않았거나, 어느 항목인지 확실하지 않으면 고칠것을 비운다. 짐작하지 않는다.

보기(다른 사건):
이미 답한 항목:
- 소속 (현재 값: 1중대)
- 계급 (현재 값: 일병)
- 수사기관 통보일 (현재 값: 2025-03-02)
지금 질문: 이 일에 쓸 의무 조항을 골라 주세요.
담당자 말: 2번으로 할게요. 계급을 일병으로 잘못 적었네요. 상병이 맞습니다.
답: {"고칠것": [{"항목": "계급", "새값": "상병"}]}
담당자 말: 통보한 날은 3월 4일이었습니다. 의무 조항은 3번.
답: {"고칠것": [{"항목": "수사기관 통보일", "새값": "3월 4일"}]}
담당자 말: 1번이요. 앞에 적은 것 중에 잘못된 것이 있는 것 같습니다.
답: {"고칠것": []}

설명 없이 JSON 하나만 출력한다: {"고칠것": [...]}"""

SHOW_MAX = 30  # 목록에 보일 현재 값 길이


def user_text(targets: list[tuple[str, str]], question: str, said: str) -> str:
    """targets: (항목 이름, 현재 값)."""
    lines = [f"- {n} (현재 값: {v if len(v) <= SHOW_MAX else v[:SHOW_MAX].rstrip() + '…'})" for n, v in targets]
    return "이미 답한 항목:\n" + "\n".join(lines) + f"\n지금 질문: {' '.join((question or '없음').split())[:160]}\n담당자 말: {said}\n답:"


def _rows(raw) -> list[tuple[str, str]]:
    rows = raw.get("고칠것") if isinstance(raw, dict) else None
    return [(" ".join(r["항목"].split()), str(r.get("새값") or "").strip().strip("‘’'\"“”"))
            for r in (rows if isinstance(rows, list) else []) if isinstance(r, dict) and isinstance(r.get("항목"), str)]


def check(raw, names: list[str], find=None) -> list[tuple[int, str]]:
    """AI 답 → (항목 순번, 새 값). 목록의 이름을 그대로 적지 않았으면 find(말로 부른 이름 → 순번)로 찾고, 못 찾으면 버린다.
    새 값이 말과 지금 값에서 나온 것인지는 amend.from_said가 본다."""
    at = {" ".join(n.split()): i for i, n in enumerate(names)}
    out: dict[int, str] = {}
    for name, quote in _rows(raw):
        n = at.get(name, find(name) if find else None)
        if quote and n is not None:
            out.setdefault(n, quote)
    return list(out.items())


def ask_with(complete_json, targets: list[tuple[str, str]], question: str, said: str, find=None) -> list[tuple[int, str]] | None:
    """AI에게 묻는다. 호출이 실패하면 None(AI가 없는 것처럼 처리)."""
    try:
        return check(complete_json(SYSTEM, user_text(targets, question, said), {"required": ["고칠것"]}, 200), [n for n, _v in targets], find)
    except Exception:  # noqa: BLE001 — 모델 오류·대기 상한 초과는 규칙 결과로
        TR.dropped("fixread", "호출 실패")
        return None


def reader(adapter):
    """실제 AI 모델이 있을 때만 읽는 함수. 없으면 None(규칙 결과만 — 정할 수 없으면 묻는다)."""
    st = adapter.status()
    if not (st.available and st.kind == "llm" and hasattr(adapter, "complete_json")):
        return None
    return lambda targets, question, said, find=None: ask_with(adapter.complete_json, targets, question, said, find)
