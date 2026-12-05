"""일시 규칙(사용자 결정 2026-11-30): 언제는 연도·월·일·시간까지 묻고, 연도를 추정하지 않는다.

- 같은 답 안에서 앞 날짜의 연도·월은 뒤 날짜에 이어 쓴다('2026년 11월 3일, 7일, 10일').
- 시간을 모르면 '시간불상'으로 기록한다(기재례: 일자불상경·시간불상경).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..inference import extract as X

_TIME = re.compile(r"(오전|오후|새벽|아침|낮|저녁|밤)?\s*(\d{1,2})\s*시(?!간)\s*(?:(\d{1,2})\s*분|(반))?")
_CLOCK = re.compile(r"(?<![\d.])(\d{1,2}):(\d{2})(?!\d)")
_UNKNOWN_TIME = re.compile(r"시간\S*\s*(?:은|는)?\s*(?:모르|몰라|모름|불상|기억\s*안|기억이\s*안)")
_DAY_ONLY = re.compile(r"^\s*(?:,|와|과|및|그리고)?\s*(\d{1,2})\s*일")
ASK = {
    "date": "언제였나요? 연도·날짜·시간까지 알려 주세요. 예: 2026년 11월 3일 21시 30분경",
    "year": "몇 년도였나요?",
    "time": "몇 시쯤이었나요? 모르면 ‘시간 모름’이라고 해 주세요.",
}


@dataclass
class When:
    dates: list[str] = field(default_factory=list)
    time_text: str | None = None
    missing: list[str] = field(default_factory=list)
    quote: str = ""


def _hour(period: str | None, h: int) -> int:
    if period in ("오후", "저녁", "밤") and h < 12:
        return h + 12
    if period in ("오전", "새벽", "아침") and h == 12:
        return 0
    return h


# 말로 한 시각(2026-12-05 사용자 점검: '오후 두시'를 알아듣지 못함). 시는 고유어('두 시', '열한 시')와
# 한자어('십사 시', '이십삼 시'), 분은 한자어('삼십 분', '오 분')를 숫자로 바꾼 뒤 같은 규칙으로 읽는다.
_NATIVE_ONES = {"한": 1, "두": 2, "세": 3, "석": 3, "네": 4, "넉": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9}
_SINO = {"일": 1, "이": 2, "삼": 3, "사": 4, "오": 5, "육": 6, "칠": 7, "팔": 8, "구": 9}
_NATIVE_HOUR = re.compile(r"(?<![가-힣])(열|스물|스무)?\s*(한|두|세|석|네|넉|다섯|여섯|일곱|여덟|아홉)?(?=\s*시(?!간|작|기|점|설|험|키|켜|각|청|도))")
_SINO_NUM = r"(?:[이삼사오]?십[일이삼사오육칠팔구]?|[일이삼사오육칠팔구])"
_SINO_HOUR = re.compile(rf"(?<![가-힣])([이]?십[일이삼사오육칠팔구]?)(?=\s*시(?!간|작|기|점|설|험|키|켜|각|청|도))")
_SINO_MIN = re.compile(rf"(?<![가-힣])({_SINO_NUM})(?=\s*분)")
_NOON = re.compile(r"정오|낮\s*열두\s*시")
_MIDNIGHT = re.compile(r"자정|밤\s*열두\s*시")


def _sino(word: str) -> int:
    if "십" not in word:
        return _SINO[word]
    a, b = word.split("십")
    return (_SINO[a] if a else 1) * 10 + (_SINO[b] if b else 0)


def spoken_to_digits(text: str) -> str:
    """'오후 두시 반' → '오후 2시 반', '열네시 삼십분' → '14시 30분', '정오' → '12시', '자정' → '0시'."""
    t = _NOON.sub("12시", text)
    t = _MIDNIGHT.sub("0시", t)

    def native(m: re.Match) -> str:
        if not (m.group(1) or m.group(2)):
            return m.group(0)
        tens = {"열": 10, "스물": 20, "스무": 20}.get(m.group(1) or "", 0)
        return str(tens + _NATIVE_ONES.get(m.group(2) or "", 0))
    t = _NATIVE_HOUR.sub(native, t)
    t = _SINO_HOUR.sub(lambda m: str(_sino(m.group(1))), t)
    return _SINO_MIN.sub(lambda m: str(_sino(m.group(1))), t)


def _times(text: str) -> list[str]:
    text = spoken_to_digits(text)
    out: list[tuple[int, str]] = []
    period = None
    for m in _TIME.finditer(text):
        h = int(m.group(2))
        if h > 24:
            continue
        period = m.group(1) or period  # '새벽 2시 … 2시 30분'의 뒤 시각은 앞 시간대를 이어 받는다
        mi = 30 if m.group(4) else int(m.group(3) or 0)
        if mi > 59:
            continue
        out.append((m.start(), f"{_hour(period, h) % 24:02d}:{mi:02d}"))
    for m in _CLOCK.finditer(text):
        h, mi = int(m.group(1)), int(m.group(2))
        if h < 24 and mi < 60:
            out.append((m.start(), f"{h:02d}:{mi:02d}"))
    return [t for _, t in sorted(out)]


def parse(text: str, prev_year: int | None = None) -> When:
    """prev_year: 이미 기록된 같은 행위의 연도(4단계 정정 등). 주면 연도 없는 날짜에 그 연도를 쓴다."""
    w = When(quote=text)
    hits = X.find_dates(text, known_only=False, default_year=prev_year)
    yearless = any(h.value is None for h in hits)
    last_end, last = None, None
    for h in hits:
        if h.value is None:
            continue
        w.dates.append(h.value)
        last_end, last = h.end, h.value
        # 뒤따르는 '7일, 10일'은 같은 연·월
        rest = text[h.end:]
        while True:
            m = _DAY_ONLY.match(rest)
            if not m:
                break
            d = int(m.group(1))
            if 1 <= d <= 31:
                w.dates.append(f"{last[:8]}{d:02d}")
            rest = rest[m.end():]
    if _UNKNOWN_TIME.search(text):
        w.time_text = "시간불상"
    else:
        ts = _times(text)
        if ts:
            # 시각이 여러 개여도 '부터·까지·~·사이'로 말한 때만 범위로 적는다. '오후 3시쯤 … 발급해주고, 오후 6시쯤 … 받은'은
            # 각 행동의 시각이므로 첫 시각만 쓴다(말하지 않은 '15:00~18:00' 범위를 만들지 않음, 2026-12-05 사용자 점검).
            w.time_text = ts[0] if len(ts) == 1 or not _RANGE_WORD.search(text) else f"{ts[0]}~{ts[-1]}"
    if not w.dates:
        w.missing.append("year" if yearless else "date")
    elif not w.time_text:
        w.missing.append("time")
    return w


_RANGE_WORD = re.compile(r"(?<!로)부터|까지|[~∼〜]|사이|(?:시|분|\d)\s*반?\s*(?:쯤|경)?\s*에서\s*(?:\d|[가-힣]{1,3}\s*시)|갔다(?:가|오)|돌아(?:왔|와|옴|온)")


def ask(missing: list[str]) -> str:
    return ASK[missing[0]] if missing else ""
