"""일시 규칙(사용자 결정 2026-11-30): 언제는 연도·월·일·시간까지 묻고, 연도를 추정하지 않는다.

- 같은 답 안에서 앞 날짜의 연도·월은 뒤 날짜에 이어 쓴다('2026년 11월 3일, 7일, 10일').
- 시간을 모르면 '시간불상'으로 기록한다(기재례: 일자불상경·시간불상경).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..domain.hangul import jong
from ..inference import extract_dates
import contextvars

# 구조 해석(dialogue/structure)이 한 행위로 정한 조각을 읽는 동안 켠다
# AI가 한 행위로 묶은 조각을 읽는 동안: 그 조각의 날짜별 역할('행위'·'내용'·'이어짐', dialogue/structure). 없으면 None(규칙으로 판별)
ROLES: "contextvars.ContextVar[list[str] | None]" = contextvars.ContextVar("date_roles", default=None)

DAYPART = "오전|오후|새벽|아침|낮|저녁|밤"  # 때 이름(시각 앞에 붙는 말)
_TIME = re.compile(rf"({DAYPART})?\s*(\d{{1,2}})\s*시(?!간)\s*(?:(\d{{1,2}})\s*분|(반))?")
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
    if period in ("오전", "새벽", "아침", "밤") and h == 12:  # '밤 12시'는 자정(0시), '오후 12시'는 정오
        return 0
    return h


# 안긴 인용·생각 마디(2026-12-07 사용자 점검: '김덕기에게 앞으로 한달간 밤 12시까지 근무해야 한다고 부적절한 발언을 하고'의
# '밤 12시'를 행위 시각으로 읽고 문장에서 지움). '…다고·라고·냐고·자고·래고' 뒤에 다른 말이 이어지면 그 마디 속 시각은 말한
# 내용이지 행위가 일어난 때가 아니다. 인용 마디는 앞의 받는 사람('…에게·한테·께·더러'), 쉼표, 행위 시각('3시경·3시에') 뒤에서 시작한다.
# 말 전체를 전해 들은 꼴('…돌아왔다고 했어요')은 받는 사람이 없고 뒤에 말하다 동사만 있으므로 인용 마디로 보지 않는다.
_QUOTE_END = re.compile(r"[가-힣](?:다|라|냐|자|래)고(?=\s)")
_QUOTE_FROM = re.compile(r"(?:에게|한테|께|더러)\s|,\s*|(?:시|분|반)\s*(?:경|쯤|께)?\s*(?:에는|에|경|쯤)\s")
_RECIPIENT = re.compile(r"(?:에게|한테|께|더러)\s")
_SPEECH_ONLY = re.compile(r"^\s*(?:(?:말|얘기|이야기)\s*(?:을|를)?\s*)?(?:하|했|그랬|그러|그래|말하|말했|들었|합니다|함|해)[가-힣]*\s*[.!?~]*\s*$")


_MARKED = re.compile(r"'[^']+'|\"[^\"]+\"|‘[^’]+’|“[^”]+”")


def quoted_spans(text: str) -> list[tuple[int, int]]:
    """행위 문장 속 안긴 인용 마디의 위치들(시작, 끝). 따옴표로 묶은 말은 끝맺음과 상관없이 인용이다
    ("'오후 6시 전에 복귀하라'라고" — 명령형 '…라'에 따옴표가 붙어 '…라고' 꼴로 잡히지 않던 결함, 2026-12-12 블라인드 판정)."""
    marked = [m.span() for m in _MARKED.finditer(text)]
    out: list[tuple[int, int]] = []
    for m in _QUOTE_END.finditer(text):
        start = max((b.end() for b in _QUOTE_FROM.finditer(text, 0, m.start())), default=0)
        tail = text[m.end():].split(",", 1)[0]
        if _SPEECH_ONLY.match(tail) and not _RECIPIENT.search(text, 0, m.start()):
            continue
        out.append((max(start, out[-1][1] if out else 0), m.end()))
    return sorted(out + [x for x in marked if not any(a <= x[0] < b for a, b in out)])


def _quoted(pos: int, spans: list[tuple[int, int]]) -> bool:
    return any(a <= pos < b for a, b in spans)


# 말로 한 시각(2026-12-05 사용자 점검: '오후 두시'를 알아듣지 못함). 시는 고유어('두 시', '열한 시')와
# 한자어('십사 시', '이십삼 시'), 분은 한자어('삼십 분', '오 분')를 숫자로 바꾼 뒤 같은 규칙으로 읽는다.
_NATIVE_ONES = {"한": 1, "두": 2, "세": 3, "석": 3, "네": 4, "넉": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9}
_SINO = {"일": 1, "이": 2, "삼": 3, "사": 4, "오": 5, "육": 6, "칠": 7, "팔": 8, "구": 9}
_NOT_CLOCK = "(?!간|작|기|점|설|험|키|켜|각|청|도)"  # '시'가 시각이 아닌 말(시간·시작·시기 …)
_NATIVE_HOUR = re.compile(r"(?<![가-힣])(열|스물|스무)?\s*(한|두|세|석|네|넉|다섯|여섯|일곱|여덟|아홉)?(?=\s*시" + _NOT_CLOCK + ")")
_SINO_NUM = r"(?:[이삼사오]?십[일이삼사오육칠팔구]?|[일이삼사오육칠팔구])"
_SINO_HOUR = re.compile(r"(?<![가-힣])([이]?십[일이삼사오육칠팔구]?)(?=\s*시" + _NOT_CLOCK + ")")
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
    quoted = quoted_spans(text)
    out: list[tuple[int, str]] = []
    period = None
    for m in _TIME.finditer(text):
        if _quoted(m.start(), quoted):
            continue
        h = int(m.group(2))
        if h > 24:
            continue
        period = m.group(1) or period  # '새벽 2시 … 2시 30분'의 뒤 시각은 앞 시간대를 이어 받는다
        mi = 30 if m.group(4) else int(m.group(3) or 0)
        if mi > 59:
            continue
        out.append((m.start(), f"{_hour(period, h) % 24:02d}:{mi:02d}"))
    for m in _CLOCK.finditer(text):
        if _quoted(m.start(), quoted):
            continue
        h, mi = int(m.group(1)), int(m.group(2))
        if h < 24 and mi < 60:
            out.append((m.start(), f"{h:02d}:{mi:02d}"))
    return [t for _, t in sorted(out)]





_FILLER_WORD = re.compile(r"^(?:과|와|및|그리고|또는|이나|에는|에도|에|에서|부터|까지|사이|사이에)$")
_FILLER_TAIL = re.compile(r"(?:과|와|이나|에는|에도|에서|에|부터|까지)$")


def has_content(between: str) -> bool:
    """두 날짜 사이에 실제 내용(이음말·조사 말고 한글 4자 이상)이 있는가. '12월 1일과 12월 3일에'는 날짜 나열.
    조사는 낱말 끝에서만 뗀다 — 낱말 속 글자('인사과', '교육과정')를 조사로 지워 내용을 놓치던 결함(2026-12-12 블라인드 판정).
    서술어를 기다리는 마디('인사과에', '후임에게')로 끝나면 낱말이 짧아도 내용이다(날짜 나열은 이런 꼴이 아님)."""
    words = [w for w in re.split(r"[\s,.]+", between) if w and not _FILLER_WORD.match(w)]
    core = "".join(_FILLER_TAIL.sub("", w) for w in words)
    n = len(re.findall(r"[가-힣]", core))
    return n >= 4 or (n >= 2 and unfinished(between))


# 서술어를 기다리는 말(받는 사람·목적어·곳·수단·'…의')로 끝난 마디: 아직 끝나지 않은 문장이다
_OPEN_WORD = re.compile(r"(?:에게|한테|께|더러|[을를]|에서|에게서|한테서|로부터|[가-힣]의|[가-힣](?<!므)로)$")
# 주어·주제('상급자가', '후임이', '본인은'): 이음 어미와 꼴이 같은 끝('했다가', '하고는', '가서는')은 뺀다
_SUBJECT_WORD = re.compile(r"[가-힣](?:(?<!다)가|이|은|(?<![고서])는)$")
_PLACE_WORD = re.compile(r"[가-힣]에$")


def _broken(words: list[str]) -> bool:
    """날짜 앞의 말 안에서 이미 한 마디가 끝났는가(쉼표·마침표, 또는 지난 일을 말한 서술어 — 받침 ㅆ 글자가 든 낱말:
    '요구했고, 위원회는 (날짜)', '때렸는데 후임이 (날짜)'). 그러면 뒤 날짜는 새 마디의 일시라 예전처럼 따로 읽는다."""
    return any(re.search(r"[,.;]$", w) or any(jong(c) == 20 for c in w) for w in words)


def unfinished(before: str) -> bool:
    """날짜 앞의 말이 아직 끝나지 않은 마디인가 — 마지막 낱말이 조사로 끝나 뒤의 서술어를 기다리는 꼴
    ('김검사에게 12. 2. …태워달라고 부탁', '명령을 12. 2.까지 이행하지 않음'). 이런 날짜는 같은 문장 안의 일시다
    (2026-12-07 사용자 점검: 하나의 비위사실에 일시가 둘 이상 들어갈 수 있다).
    '…에'는 앞말이 꾸미는 꼴·'-기'면 마디를 잇는 말('때린 뒤에', '마셨기 때문에')이라 끝난 마디로 본다.
    주어·주제(이/가/은/는)도 같다. 다만 이음 어미와 꼴이 같은 끝('했다가·하고는·가서는')은 끝난 마디로 본다."""
    words = before.strip(" ,").split()
    if not words or _broken(words[:-1]):
        return False
    last = words[-1]
    if _OPEN_WORD.search(last) or _SUBJECT_WORD.search(last):
        return True
    if _PLACE_WORD.search(last):
        prev = words[-2] if len(words) > 1 else ""
        linked = bool(prev) and "가" <= prev[-1] <= "힣" and (prev[-1] == "기" or jong(prev[-1]) in (4, 8))
        return not linked
    return False


# 날짜가 서술어인 꼴('진술서는 11. 10.이고', '…는 26/11/12 임다', 문장 끝의 날짜): 문장 속 일시가 아니라 그 말의 답이다
_DATE_PREDICATE = re.compile(r"\s*(?:자|일자|작성|부)?\s*(?:이[고며에야었]|입니다|임|였|예요|이다|야\b|[,.;]|$)")


def inner_date(text: str, prev_end: int, start: int, end: int, prev_quote: str | None = None) -> bool:
    """앞 날짜(prev_end) 뒤, 이 날짜(start~end)가 같은 문장 안의 일시(행위 내용)인가:
    사이에 내용이 있고, 그 말이 끝나지 않은 마디이며, 이 날짜 뒤에 서술이 이어진다.
    prev_quote(앞 날짜 글)를 주면 '되짚는 날짜'도 본다(refers_back)."""
    between = text[prev_end:start]
    if not has_content(between) or _DATE_PREDICATE.match(text[end:]):
        return False
    return unfinished(between) or (prev_quote is not None and refers_back(prev_quote, between, text[start:end]))


def _day_no(quote: str) -> int | None:
    m = re.search(r"(\d{1,2})\s*(?:\.|월)\s*(\d{1,2})\s*(?:\.|일)?\s*$", quote.strip())
    return int(m.group(1)) * 31 + int(m.group(2)) if m else None


def clause_closed(before: str) -> bool:
    """날짜 앞의 말이 마디의 끝인가: 쉼표·마침표로 끝나거나, 마지막 낱말이 지난 일 서술('…했다', '…했어요')이거나
    지난 일 서술을 잇는 끝('…했고', '…지르고', '…하며')이다."""
    b = before.rstrip()
    if not b or b[-1] in ",.;":
        return True
    w = b.split()[-1]
    if re.search(r"[가-힣](?:고|며|고서|면서)$", w) and len(w) >= 2:
        return True
    for i, ch in enumerate(w):
        if jong(ch) == 20:  # 받침 ㅆ 뒤에 맺는 끝
            # 지난 일 서술의 맺는 끝과 잇는 끝('…적었는데', '…했지만', '…했으니') — 받침 ㅆ 뒤의 이음 끝도 끝난 마디다
            # ('12월 4일로 잘못 적었는데 12월 3일로 고쳐 주세요'의 12월 3일을 앞 문장 속 날짜로 읽던 것, 2026-12-15 회귀 시험)
            return bool(re.fullmatch(r"(?:어요?|다|습니다|음|대요?|네요?|죠|지요|는데요?|지만|으니까?|으므로|으나|던데)?", w[i + 1:]))
    return False


def refers_back(prev_quote: str, between: str, quote: str) -> bool:
    """이 날짜가 앞 행위를 되짚는 문장 속 날짜인가(2026-12-14 사용자 점검: '…12. 5. 이계약 소령에게 지난 12. 3. 소리질렀던 일을
    없었던 일로 해달라고 요구'). 새 행위의 날이면 앞 마디가 끝난 자리에 오고, 행위는 보통 일어난 순서로 말한다 —
    앞 마디가 끝나지 않은 자리에서(clause_closed 아님) 앞 날짜보다 앞선 날(반년 안)을 말하면 그 날은 지금 마디 속에서 가리키는 날이다."""
    a, b = _day_no(prev_quote), _day_no(quote)
    return a is not None and b is not None and 0 < a - b < 186 and not clause_closed(between)


def head_end(text: str) -> int:
    """행위 일시를 읽을 앞머리의 끝. 문장 속 일시(inner_date)부터는 행위 내용이라
    행위 일시로 읽지 않고 문장에서도 빼지 않는다. 그런 날짜가 없으면 문장 끝.
    AI가 날짜 역할을 정한 조각(ROLES)은 그 역할을 따른다: '내용'은 문장 속 일시, '이어짐'은 사이에 내용이 있으면
    문장 속 일시(적발·복귀한 날), 내용 없이 이어지면('…부터 …까지', '11. 3., 11. 7.') 예전처럼 기간·나열로 읽는다."""
    hits = extract_dates.find_dates(text, known_only=False)
    roles = ROLES.get()
    if roles is not None and len(hits) <= len(roles):
        for i in range(1, len(hits)):
            if roles[i] == "내용" or has_content(text[hits[i - 1].end:hits[i].start]):
                return hits[i].start
        return len(text)
    for prev, h in zip(hits, hits[1:]):
        if inner_date(text, prev.end, h.start, h.end, prev.quote):
            return h.start
    return len(text)


_BARE_YEAR = re.compile(r"^\s*(?:(\d{4})|(\d{2}))\s*(?:년\s*도?)?\s*(?:이었|였)?(?:이요|이에요|예요|입니다|습니다|어요|요)?\s*[.!]?\s*$")


def bare_year(text: str) -> int | None:
    """연도를 묻는 질문에 연도만 답한 말('26', '2026', '26년이요', '2025년도')의 연도. 두 자리는 2000년대로 읽는다
    (연도 질문의 답이라는 자리에서만 쓴다 — 다른 말 속 두 자리 수를 연도로 짐작하지 않음, 2026-12-11 사용자 점검)."""
    m = _BARE_YEAR.match(text or "")
    if not m:
        return None
    return int(m.group(1)) if m.group(1) else 2000 + int(m.group(2))


def parse(text: str, prev_year: int | None = None) -> When:
    """prev_year: 이미 기록된 같은 행위의 연도(4단계 정정 등). 주면 연도 없는 날짜에 그 연도를 쓴다."""
    w = When(quote=text)
    text = text[: head_end(text)]   # 문장 속 일시(끝나지 않은 마디 뒤의 날짜·시각)는 행위 일시가 아니다
    hits = extract_dates.find_dates(text, known_only=False, default_year=prev_year)
    yearless = any(h.value is None for h in hits)
    last = None
    for h in hits:
        if h.value is None:
            continue
        w.dates.append(h.value)
        last = h.value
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


# ---- 숫자만 한 답(2026-12-13 사용자 점검: '몇 시쯤이었나요?'에 '14'라고 하면 14시로 읽지 못함) ----
# 무엇을 물었는지(물은 문장)로 숫자의 뜻을 정하고, 읽은 뜻을 글로 바꿔 기존 규칙으로 읽는다. 모든 단계의 연·월·일·시각 질문 공통.
_PERIOD = rf"(?:({DAYPART})\s*)?"
_TAIL = r"\s*(?:경|쯤|께|정도)?\s*(?:이요|요|입니다|이에요|예요|이야|야)?\s*[.!~]?\s*$"
_NUM_TIME = re.compile(r"^\s*" + _PERIOD + r"(\d{1,2})(?:\s*[:.\s]\s*(\d{2}))?" + _TAIL)
_NUM_HHMM = re.compile(r"^\s*" + _PERIOD + r"(\d{1,2})(\d{2})" + _TAIL)  # '1430', '930'
_NUM_RANGE = re.compile(r"^\s*(\d{1,2})(?:\s*:?\s*(\d{2}))?\s*(?:[~∼〜\-]|부터|에서|\s)\s*(\d{1,2})(?:\s*:?\s*(\d{2}))?\s*(?:까지)?" + _TAIL)
_NUM_MD = re.compile(r"^\s*(\d{1,2})\s*[./\-\s]\s*(\d{1,2})\s*\.?" + _TAIL)
_NUM_YMD = re.compile(r"^\s*(\d{4}|\d{2})\s*[./\-\s]\s*(\d{1,2})\s*[./\-\s]\s*(\d{1,2})\s*\.?"
                       r"(?:\s+" + _PERIOD + r"(\d{1,2})(?:\s*[:.\s]\s*(\d{2}))?)?" + _TAIL)
_NUM_YMD8 = re.compile(r"^\s*(\d{4})(\d{2})(\d{2})" + _TAIL)  # '20261103'
# 날짜(글자로 읽히는 꼴) 뒤에 시각을 숫자만 붙인 답: '2026. 11. 3. 14', '11월 3일 14 30'
_DATE_THEN_HOUR = re.compile(r"^(.*?\S)\s+" + _PERIOD + r"(\d{1,2})(?:\s*[:\s]\s*(\d{2}))?" + _TAIL)


def asked_kind(question: str | None) -> str | None:
    """물은 문장으로 본 답의 종류: year | date(월·일) | time | datetime(연·월·일·시) | ymd(연·월·일) | None."""
    q = question or ""
    if "몇 시부터" in q:
        return "range"  # 시작·끝 시각
    if "몇 년" in q:
        return "year"
    if "몇 월" in q or "며칠" in q:
        return "date"
    if "몇 시" in q:
        return "time"
    if re.search(r"연도·날짜·시간|연도·월·일·시", q):
        return "datetime"
    if re.search(r"연도·날짜|연도·월·일", q):
        return "ymd"
    return None


def _hm(period: str | None, h: str, m: str | None) -> str | None:
    hh, mm = int(h), int(m or 0)
    if hh > 24 or mm > 59:
        return None
    return f"{period + ' ' if period else ''}{hh}시" + (f" {mm}분" if mm else "")


def _ymd(y: str, mo: str, d: str) -> str | None:
    yy = int(y) if len(y) == 4 else 2000 + int(y)
    if not (1 <= int(mo) <= 12 and 1 <= int(d) <= 31):
        return None
    return f"{yy}년 {int(mo)}월 {int(d)}일"


def _bare_time(t: str) -> str | None:
    m = _NUM_TIME.match(t) or _NUM_HHMM.match(t)
    return _hm(m.group(1), m.group(2), m.group(3)) if m else None


def _bare_range(t: str) -> str | None:
    """'14~15', '14 15:30', '1400-1530' → '14시부터 15시 30분까지'"""
    m = _NUM_RANGE.match(t)
    if not m:
        return None
    a, b = _hm(None, m.group(1), m.group(2)), _hm(None, m.group(3), m.group(4))
    return f"{a}부터 {b}까지" if a and b else None


def _bare_year_word(t: str) -> str | None:
    """'26'·'2026' → '2026년'(연도 질문 자리에서만, bare_year와 같은 읽기)"""
    y = bare_year(t) if not re.search(r"년", t) else None
    return f"{y}년" if y else None


def _bare_md(t: str) -> str | None:
    m = _NUM_MD.match(t)
    if m and 1 <= int(m.group(1)) <= 12 and 1 <= int(m.group(2)) <= 31:
        return f"{int(m.group(1))}월 {int(m.group(2))}일"
    return None


def _bare_ymd(t: str) -> tuple[bool, str | None]:
    """연도·월·일(뒤에 시각까지) 숫자. 반환: (이 꼴인가, 바꾼 글)."""
    m = _NUM_YMD8.match(t)
    if m:
        return True, _ymd(m.group(1), m.group(2), m.group(3))
    m = _NUM_YMD.match(t)
    if m and not re.search(r"[가-힣]", re.sub(DAYPART + r"|경|쯤|께|정도|이요|요|입니다|이에요|예요|이야|야", "", t)):
        d = _ymd(m.group(1), m.group(2), m.group(3))
        if d and m.group(5):
            hm = _hm(m.group(4), m.group(5), m.group(6))
            return True, f"{d} {hm}" if hm else None
        return True, d
    return False, None


def _hour_after_date(t: str) -> str | None:
    """단위를 붙인 날짜 뒤의 숫자('2026년 11월 3일 14')는 시각."""
    if re.search(r"시(?!간)|분|:\d{2}", t):
        return None
    m = _DATE_THEN_HOUR.match(t)
    if not m:
        return None
    dates = extract_dates.find_dates(m.group(1), known_only=False)
    if not dates or dates[-1].end < len(m.group(1).rstrip(" ,.")) - 1:
        return None
    hm = _hm(m.group(2), m.group(3), m.group(4))
    return f"{m.group(1)} {hm}" if hm else None


_BARE_READ = {"time": _bare_time, "range": _bare_range, "year": _bare_year_word, "date": _bare_md}


def expand_bare(text: str, kind: str | None) -> str | None:
    """숫자만 한 답을 물은 뜻대로 글로 바꾼다. 바꾸지 않으면 None.
    '14'(몇 시) → '14시', '1430' → '14시 30분', '2026'·'26'(몇 년도) → '2026년', '11 3'(몇 월 며칠) → '11월 3일',
    '2026 11 3 14'(연도·날짜·시간) → '2026년 11월 3일 14시', '2026. 11. 3. 14' → '2026. 11. 3. 14시'."""
    t = (text or "").strip()
    if not kind or not t:
        return None
    if kind != "datetime" and re.search(r"시(?!간)|분|년|월|일" + ("" if kind == "range" else r"|:\d{2}"), t):
        return None  # 이미 단위를 붙여 말한 답은 기존 규칙대로 읽는다
    if kind in _BARE_READ:
        return _BARE_READ[kind](t)
    if kind in ("ymd", "datetime"):
        hit, out = _bare_ymd(t)
        if hit:
            return out
        return _hour_after_date(t) if kind == "datetime" else None
    return None


def ask(missing: list[str]) -> str:
    return ASK[missing[0]] if missing else ""
