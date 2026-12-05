"""군인 계급 목록 하나(2026-12-05 코드 점검: 계급 목록이 여러 곳에 따로 있어 간부 사건의 계급·성명을 놓침).
추출·대화·문체·건명 표 고르기·사건명이 모두 이 목록을 쓴다.

계급은 군인사법 제3조(계급) 원문을 따른다(자료 패키지 LAW_MPA:제3조, 시험이 원문과 대조).
  ① 장성: 원수·대장·중장·소장·준장 / 영관: 대령·중령·소령 / 위관: 대위·중위·소위
  ② 준사관: 준위  ③ 부사관: 원사·상사·중사·하사  ④ 병: 병장·상등병·일등병·이등병
병은 실무 줄임말(상병·일병·이병)도 받되, 저장은 정식 명칭(상등병·일등병·이등병)으로 한다(`canonical`).

계급 표기(2026-12-05 사용자 요청): 진급예정자 '중령(진)', 임시계급 '(임)중령', 임기제 진급자 '<임>대령'도 계급으로 읽는다.
값은 말한 표기 그대로(띄어쓰기만 지움) 저장하고, 병·간부 구분은 표기를 뗀 계급(base)으로 한다.
"""
from __future__ import annotations

import re

ENLISTED = ("병장", "상등병", "일등병", "이등병", "상병", "일병", "이병")
NCO = ("원사", "상사", "중사", "하사")
WARRANT = ("준위",)
OFFICER = ("원수", "대장", "중장", "소장", "준장", "대령", "중령", "소령", "대위", "중위", "소위")
ALL = ENLISTED + NCO + WARRANT + OFFICER
# 군인사법 제3조 원문의 정식 명칭(시험용)
STATUTE = ("원수", "대장", "중장", "소장", "준장", "대령", "중령", "소령", "대위", "중위", "소위", "준위",
           "원사", "상사", "중사", "하사", "병장", "상등병", "일등병", "이등병")

_BASE = "|".join(sorted(ALL, key=len, reverse=True))
# 앞 표기: (임)·<임>·〈임〉·《임》 / 뒤 표기: (진). 전각 괄호는 입력 정규화(NFKC)에서 반각으로 바뀐다.
PREFIX = r"[(<〈《]\s*임\s*[)>〉》]\s*"
SUFFIX = r"\s*\(\s*진\s*\)"
# 정규식 선택지(묶지 않음). 앞에 한글이 붙은 경우('중대장'의 '대장', '연구소장'의 '소장')는 계급이 아니다.
BARE = rf"(?:{PREFIX})?(?:{_BASE})(?:{SUFFIX})?"
ALT = rf"(?<![가-힣]){BARE}"
# BARE: 앞 한글 검사 없음. 이름 바로 뒤에 붙는 꼴('홍길동중령')을 따로 다루는 곳에서만 쓴다.
_RE = re.compile(ALT)
_MARK = re.compile(rf"^(?:{PREFIX})|(?:{SUFFIX})$")


def clean(raw: str) -> str:
    """말한 표기 그대로, 띄어쓰기만 지운다('(임) 중령' → '(임)중령')."""
    return re.sub(r"\s+", "", raw or "")


# 병 계급 줄임말 → 군인사법 제3조제4항 정식 명칭(2026-12-05 사용자 요청: 통상 두 글자로 줄여 부르므로 저장은 정식 명칭으로)
SHORT_TO_FULL = {"상병": "상등병", "일병": "일등병", "이병": "이등병"}


def canonical(raw: str | None) -> str:
    """저장할 계급 값: 띄어쓰기를 지우고 병 줄임말은 정식 명칭으로('상병' → '상등병', '(임)상병' → '(임)상등병')."""
    r = clean(raw or "")
    b = base(r)
    if b in SHORT_TO_FULL:
        i = r.rfind(b)
        r = r[:i] + SHORT_TO_FULL[b] + r[i + len(b):]
    return r


def base(rank: str | None) -> str | None:
    """표기를 뗀 계급('중령(진)' → '중령'). 계급이 아니면 None."""
    r = clean(rank or "")
    b = _MARK.sub("", _MARK.sub("", r))
    return b if b in ALL else None


def is_rank(token: str | None) -> bool:
    return bool(token) and _RE.fullmatch(clean(token)) is not None


def search(text: str, tail: str = "") -> re.Match | None:
    """문장에서 계급 표기를 찾는다. tail: 계급 뒤에 와야 할 말(앞보기 정규식)."""
    return re.search(f"({ALT})" + (f"(?={tail})" if tail else ""), text)


def find(text: str, tail: str = "") -> str | None:
    """찾은 계급을 저장할 값(canonical)으로 돌려준다."""
    m = search(text, tail)
    return canonical(m.group(1)) if m else None


def is_enlisted(rank: str | None) -> bool:
    r = (rank or "").strip()
    if r in ("병", "병사"):
        return True
    return base(r) in ENLISTED
