"""AI·규칙이 고른 후보 값의 원문 근거 검증(PRD §9.2). 이 검증은 우회하지 않는다."""
from __future__ import annotations

import re

from ..domain import fields as F, ranks as _ranks
from ..domain.errors import ApiError
from ..inference.base import Candidate
from ..inference import extract_dates


_DUMMY = "00000000-0000-4000-8000-000000000000"


def _dates_in(quote: str, text: str | None = None, start: int = 0) -> list[str]:
    """인용문 안의 날짜(YYYY-MM-DD). 연도를 생략한 날짜는 원문 전체에서 추출기와 같은 방식으로 연도를 정한다.
    일만 있는 정정(예: '12일')은 '--12'로 돌려준다."""
    if text is not None:
        out = [h.value for h in extract_dates.find_dates(text) if start <= h.start and h.end <= start + len(quote)]
    else:
        out = [h.value for h in extract_dates.find_dates(quote)]
    if not out:
        out = [f"--{int(m.group(1)):02d}" for m in re.finditer(r"(?<![\d월.])(\d{1,2})\s*일", quote)]
    return out


NEW_OBJECT = re.compile(r"^/(acts|parties|materials|awards|members|votes)/\+(\d*)/")


def _concrete(path: str) -> str:
    """'/parties/+2/alias' 같은 새 객체 경로를 검증용 임시 UUID 경로로 바꾼다."""
    return NEW_OBJECT.sub(lambda m: f"/{m.group(1)}/{_DUMMY}/", path)


def _valid_candidate(text: str, c: Candidate) -> bool:
    """AI 후보 검증(어댑터와 무관하게 서버에서 결정적으로 적용, PRD §9.2).
    1) 인용문이 원문의 해당 위치와 정확히 일치  2) 필드 형식 검증
    3) 값이 인용문에 근거: 글자 필드는 값이 인용문 안에 그대로 있어야 하고, 날짜는 인용문의 날짜와 같아야 한다."""
    if not (0 <= c.source_start < c.source_end <= len(text)) or text[c.source_start:c.source_end] != c.source_quote:
        return False
    try:
        ref = F.parse_path(_concrete(c.path))
        F.validate_value(ref, c.value, "known")
    except ApiError:
        return False
    key = ref.spec.key
    quote = c.source_quote
    if ref.spec.type == "date":
        ds = _dates_in(quote, text, c.source_start)
        return any(d == c.value or (d.startswith("--") and c.value.endswith(d[1:])) for d in ds)
    if key == "date_mode":
        n = len([d for d in _dates_in(quote, text, c.source_start) if not d.startswith("--")])
        return (c.value == "exact" and n >= 1) or (c.value == "range" and n >= 2) or c.value in ("free_text", "unknown")
    if ref.spec.type == "datetime":
        return any(extract_dates.iso_dt(m) == c.value for m in extract_dates._DT.finditer(quote))  # noqa: SLF001
    if ref.spec.type == "int":
        return re.search(r"(?<!\d)" + re.escape(c.value) + r"(?!\d)", quote) is not None
    if ref.spec.type == "enum":
        return True  # 선택지는 서버가 원문 구절의 키워드로 정한 값이다(extract.normalize)
    if key in ("rank", "rank_at_act"):
        # 계급은 원문 구절의 계급을 저장 형태로 바꾼 값('상병' → '상등병', '(임) 중령' → '(임)중령')이면 근거가 있다
        if _ranks.find(quote) == c.value:
            return True
    return c.value.strip() in quote
