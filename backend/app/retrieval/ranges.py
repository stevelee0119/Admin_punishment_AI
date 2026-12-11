"""별표 행의 수치 범위와 질문의 숫자 맞추기(2026-12-06 사용자 결정).

질문에 든 숫자(0.06%·150만원)가 별표 행의 범위('0.08퍼센트 미만', '100만원 이상')에 드는지 본다.
- 하는 일: 숫자가 드는 행을 발췌 앞에 세우고, 들지 않는 행은 발췌하지 않는다. 행 글은 원문 그대로다.
- 하지 않는 일: 처분 수위 판단. 횟수·고의처럼 숫자 범위로 적히지 않은 조건, 숫자가 무엇을 잰 것인지는 보지 않는다.
- 범위의 수·단위·비교 말은 모두 행 원문에서 읽는다(코드에 기준값·단위 목록을 두지 않는다).
"""
from __future__ import annotations

import re
from decimal import Decimal

Range = tuple[str, list[tuple[str, Decimal]]]  # (단위, [(비교, 값)]) — 한 범위 안의 조건은 모두 만족해야 한다

_OPS = {"이상": ">=", "초과": ">", "미만": "<", "이하": "<=", "이내": "<="}
_NOT = {">=": "<", ">": "<=", "<": ">=", "<=": ">"}
_LOWER, _UPPER = {">=", ">"}, {"<", "<="}
_NUM = r"\d+(?:,\d{3})*(?:\.\d+)?"
_PERCENT = ("%", "퍼센트", "프로")
_SCALE = {"억": Decimal(100_000_000), "만": Decimal(10_000), "천": Decimal(1_000), "": Decimal(1)}
# 행의 범위: 수 + 단위(+조사) + 비교 말(+부정). 단위는 퍼센트·금액이거나 수 바로 뒤 한글 한두 자(회·배…)
_CMP = re.compile(rf"({_NUM})\s*(%|퍼센트|프로|(?:억|만|천)?\s*원|[가-힣]{{1,2}}?)(?:을|를|이|가)?\s*({'|'.join(_OPS)})(\s*하지\s*(?:않|아니))?")
_CELL = re.compile(r"\s+/\s+|\s+—\s+|;\s+|\s+\|\s+")  # 표를 글자로 바꿀 때 넣은 칸 경계
# 날짜·시각은 수량이 아니다
_DATE = re.compile(r"\d{4}\s*년(?:\s*\d{1,2}\s*월)?(?:\s*\d{1,2}\s*일)?|\d{1,2}\s*월(?:\s*\d{1,2}\s*일)?|\d{2,4}\s*\.\s*\d{1,2}\s*\.(?:\s*\d{1,2}\s*\.?)?"
                   r"|\d{1,2}\s*:\s*\d{2}|\d{1,2}\s*시(?:\s*\d{1,2}\s*분)?")


def _num(s: str) -> Decimal:
    return Decimal(s.replace(",", ""))


def _unit(raw: str) -> tuple[str, Decimal]:
    """단위 표기 → (단위, 곱할 값). 퍼센트 표기(%·프로)와 금액 자리(만·천·억)만 한 가지로 맞춘다."""
    u = re.sub(r"\s+", "", raw)
    if u in _PERCENT:
        return "퍼센트", Decimal(1)
    if u.endswith("원") and u[:-1] in _SCALE:
        return "원", _SCALE[u[:-1]]
    return u, Decimal(1)


def ranges(row: str) -> list[Range]:
    """행 원문에 적힌 수치 범위들. 칸마다 따로 읽고, 같은 칸에서 '~ 이상 ~ 미만'으로 이어진 둘은 한 범위로 묶는다."""
    out: list[Range] = []
    for cell in _CELL.split(row or ""):
        prev: Range | None = None
        for m in _CMP.finditer(cell):
            unit, mul = _unit(m.group(2))
            op = _OPS[m.group(3)]
            if m.group(4):  # '초과하지 않는' → 이하
                op = _NOT[op]
            cond = (op, _num(m.group(1)) * mul)
            if prev and prev[0] == unit and len(prev[1]) == 1 and prev[1][0][0] in _LOWER and op in _UPPER:
                prev[1].append(cond)  # 아래 끝 + 위 끝
                prev = None
                continue
            prev = (unit, [cond])
            out.append(prev)
    return out


def quantities(text: str, units: set[str]) -> list[tuple[Decimal, str]]:
    """질문의 '수 + 단위' 중 행에 나온 단위만. 날짜·시각은 뺀다."""
    t = _DATE.sub(" ", text or "")
    found: list[tuple[int, Decimal, str]] = []
    for u in units:
        if u == "퍼센트":
            pat, mul = rf"({_NUM})\s*(?:%|퍼센트|프로)", None
        elif u == "원":
            pat, mul = rf"({_NUM})\s*(억|만|천)?\s*원", None
        else:
            pat, mul = rf"({_NUM})\s*{re.escape(u)}", Decimal(1)
        for m in re.finditer(pat, t):
            scale = mul if mul is not None else (_SCALE[m.group(2) or ""] if u == "원" else Decimal(1))
            found.append((m.start(), _num(m.group(1)) * scale, u))
    return [(v, u) for _pos, v, u in sorted(found)]


def _holds(v: Decimal, op: str, x: Decimal) -> bool:
    return v >= x if op == ">=" else v > x if op == ">" else v < x if op == "<" else v <= x


def fits(row: str, question: str) -> bool | None:
    """질문의 숫자가 이 행의 범위에 드는가. True 든다 / False 같은 단위의 범위가 있는데 들지 않는다 / None 견줄 것이 없다."""
    rs = ranges(row)
    if not rs:
        return None
    qs = quantities(question, {u for u, _ in rs})
    if not qs:
        return None
    return any(all(_holds(v, op, x) for op, x in conds) for v, qu in qs for ru, conds in rs if ru == qu)
