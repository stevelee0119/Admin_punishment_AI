"""일시 규칙(사용자 결정 2026-11-30): 언제는 연도·월·일·시간까지 묻고, 연도를 추정하지 않는다.

- 같은 답 안에서 앞 날짜의 연도·월은 뒤 날짜에 이어 쓴다('2026년 11월 3일, 7일, 10일').
- 시간을 모르면 '시간불상'으로 기록한다(기재례: 일자불상경·시간불상경).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..inference import extract as X

_TIME = re.compile(r"(오전|오후|새벽|아침|낮|저녁|밤)?\s*(\d{1,2})\s*시\s*(?:(\d{1,2})\s*분|(반))?")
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


def _times(text: str) -> list[str]:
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
    if prev_year and not re.search(r"\d{2,4}\s*[년.]", text):
        text = re.sub(r"(?<![\d.])(\d{1,2})\s*월", lambda m: f"{prev_year}년 {m.group(1)}월", text, count=1)
    hits = X.find_dates(text, known_only=False)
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
            w.time_text = ts[0] if len(ts) == 1 else f"{ts[0]}~{ts[-1]}"
    if not w.dates:
        w.missing.append("year" if yearless else "date")
    elif not w.time_text:
        w.missing.append("time")
    return w


def ask(missing: list[str]) -> str:
    return ASK[missing[0]] if missing else ""
