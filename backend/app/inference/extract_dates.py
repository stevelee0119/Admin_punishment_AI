"""날짜·일시 읽기."""
from __future__ import annotations

import datetime as _d
import re
from dataclasses import dataclass


# 날짜 표기: '2026년 11월 3일', '2026. 11. 3.', '2026.11.3', '2026-11-03', '2026/11/3', '26. 11. 3.', '26년 11월 3일'
# 세 번째 숫자 뒤에 '시'·':'가 오면 날짜가 아니라 '월. 일. 시각'이다('12. 2. 08시 30분' ≠ 2012-02-08).
_DATE_FULL = re.compile(r"(?<!\d)(\d{4}|\d{2})\s*[년.\-/]\s*(\d{1,2})\s*[월.\-/]\s*(\d{1,2})(?!\d)(?!\s*(?:시|:\d))\s*(?:일|\.(?!\d))?")
# 연도를 생략한 날짜: '11월 3일'
_DATE_MD = re.compile(r"(?<![\d.년])(\d{1,2})\s*월\s*(\d{1,2})\s*일")
# 연도를 생략한 점 표기: '12. 2.', '11.3.'(사용자 실사용 의견 2026-12-02). 숫자 둘이 모두 점으로 끝나고
# 뒤에 또 '숫자.'가 오지 않을 때만(연·월·일 표기의 일부가 아님). 월 1~12·일 1~31만 받는다('0.08.' 같은 수치는 아님).
_DATE_MD_DOT = re.compile(r"(?<![\d.])(\d{1,2})\s*\.\s*(\d{1,2})\s*\.(?!\d)(?!\s*\d{1,2}\s*\.(?!\s*\d))")
# 날짜+시각: '2026년 12월 10일 14시', '2026-12-10 14:00', '12월 10일 오후 2시 30분'(연도 없으면 버림)
_DT = re.compile(r"(\d{4})\s*[년.\-/]\s*(\d{1,2})\s*[월.\-/]\s*(\d{1,2})\s*(?:일|\.)?\s*(?:\(.\)\s*)?(오전|오후)?\s*(\d{1,2})\s*(?:시|:)\s*(?:(\d{1,2})\s*분?|(반))?")


def _year(y: str) -> int:
    return int(y) + 2000 if len(y) == 2 else int(y)


def iso(m: re.Match) -> str:
    return f"{_year(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"


@dataclass(frozen=True)
class DateHit:
    start: int
    end: int
    quote: str
    value: str | None  # YYYY-MM-DD. 연도를 알 수 없으면 None
    inferred_year: bool  # 연도를 적지 않음(값 없음, 대화에서 연도를 묻는다)


def _valid_ymd(y: int, mo: int, d: int) -> bool:
    try:
        _d.date(y, mo, d)
        return True
    except ValueError:
        return False


# 월·일 바로 뒤에 붙여 말한 연도('11월 25일 2026년'). '2026년도'·'2020년대'처럼 날짜의 연도가 아닌 말은 읽지 않는다.
_YEAR_AFTER = re.compile(r"\s*,?\s*(20\d{2})\s*년(?!\s*(?:도|대|간|째|차|생))")


def find_dates(text: str, *, known_only: bool = True, default_year: int | None = None) -> list[DateHit]:
    """문장 속 날짜를 앞에서부터 찾는다. 연도를 생략하면 같은 문장 앞 날짜의 연도를 쓰고, 없으면 값을 만들지 않는다
    (known_only=False일 때만 value=None으로 돌려준다 — 대화에서 연도를 묻기 위함).
    default_year: 사용자가 따로 말한 연도(대화에서 되물어 들은 값). 추정한 연도가 아니다."""
    hits: list[DateHit] = []
    for m in _DATE_FULL.finditer(text):
        y, mo, d = _year(m.group(1)), int(m.group(2)), int(m.group(3))
        if _valid_ymd(y, mo, d):
            hits.append(DateHit(m.start(), m.end(), m.group(0), f"{y:04d}-{mo:02d}-{d:02d}", False))
    md = sorted([*_DATE_MD.finditer(text), *_DATE_MD_DOT.finditer(text)], key=lambda m: m.start())
    for m in md:
        if any(h.start <= m.start() < h.end for h in hits):
            continue
        mo, d = int(m.group(1)), int(m.group(2))
        if not (1 <= mo <= 12 and 1 <= d <= 31):
            continue
        prev = [h for h in hits if h.end <= m.start() and h.value and not h.inferred_year]
        ya = _YEAR_AFTER.match(text, m.end())
        if ya and not any(h.start < ya.end() and ya.start(1) < h.end for h in hits):
            # 연도를 월·일 바로 뒤에 말한 꼴('11월 25일 2026년에'): 짐작이 아니라 적힌 연도를 읽는다(다음 날짜의 연도면 쓰지 않는다)
            y = int(ya.group(1))
            if _valid_ymd(y, mo, d):
                hits.append(DateHit(m.start(), ya.end(), text[m.start():ya.end()], f"{y:04d}-{mo:02d}-{d:02d}", False))
        elif prev:  # 같은 답 안 앞 날짜의 연도를 이어 쓴다
            y = int(max(prev, key=lambda h: h.end).value[:4])
            if _valid_ymd(y, mo, d):
                hits.append(DateHit(m.start(), m.end(), m.group(0), f"{y:04d}-{mo:02d}-{d:02d}", False))
        elif default_year:  # 대화에서 연도를 따로 들은 경우(예: '몇 년도였나요?' → '2026년')
            if _valid_ymd(default_year, mo, d):
                hits.append(DateHit(m.start(), m.end(), m.group(0), f"{default_year:04d}-{mo:02d}-{d:02d}", False))
        else:  # 연도를 추정하지 않는다(사용자 결정 2026-11-30). 값 없이 표시만 하고 대화에서 연도를 묻는다.
            hits.append(DateHit(m.start(), m.end(), m.group(0), None, True))
    if known_only:
        hits = [h for h in hits if h.value]
    return sorted(hits, key=lambda h: h.start)


def iso_dt(m: re.Match) -> str | None:
    h = int(m.group(5))
    if m.group(4) == "오후" and h < 12:
        h += 12
    mi = 30 if m.group(7) else int(m.group(6) or 0)
    if h > 23 or mi > 59:
        return None
    return f"{iso(m)} {h:02d}:{mi:02d}"


# 날짜를 특정하지 못한 표현: '2026년 11월 초', '11월 중순경', '26. 11.경' → 일자 모드 '자유 서술'(원문 보존, 계산하지 않음)
_VAGUE_DATE = re.compile(r"(?:(?<!\d)(?:\d{4}|\d{2})\s*[년.]\s*)?(?<!\d)\d{1,2}\s*(?:월|\.)\s*(?:초순|중순|하순|초|말|중|경|무렵|쯤|일자\s*불상)+(?:경|무렵|쯤)?")
_RANGE_JOIN = re.compile(r"^\s*(?:부터|에서|~|∼|-)\s*$")


def act_range(text: str) -> tuple[DateHit, DateHit, int] | None:
    """'2026. 11. 1.부터 11. 20.까지', '11월 1일 ~ 11월 20일' 같은 기간. (시작, 종료, 기간 표현 끝 위치)"""
    ds = find_dates(text)
    for a, b in zip(ds, ds[1:]):
        if _RANGE_JOIN.match(text[a.end:b.start]):
            end = b.end
            tail = re.match(r"\s*(?:까지|사이에|사이|경)*", text[end:])
            return a, b, end + (tail.end() if tail else 0)
    return None
