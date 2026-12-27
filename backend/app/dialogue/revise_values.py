"""달라진 점 읽기의 값: 말 속 시각·횟수·금액·날짜를 견줄 수 있는 꼴로."""
from __future__ import annotations

import re
from dataclasses import dataclass

from . import when
from ..inference import extract_dates


# ---------- 값의 꼴 ----------
_NUM = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9, "열": 10}
_NUM_ALT = "|".join(sorted(_NUM, key=len, reverse=True))
_DAYPART = rf"(?:(?:{when.DAYPART})\s*)?"
TIME = re.compile(r"\d{1,2}\s*:\s*\d{2}|" + _DAYPART + r"(?<![\d가-힣])(?:\d{1,2}|열한|열두|" + _NUM_ALT + r")\s*시(?![간가-힣])"
                  r"(?:\s*\d{1,2}\s*분|\s*반(?![가-힣])|\s*반(?=이|에|경|쯤|으로|까지|부터|였|입|요))?|" + _DAYPART + r"(?<![\d가-힣])(?:\d{1,2}|열한|열두|" + _NUM_ALT + r")\s*시"
                  r"(?=경|쯤|에|가|이|로|였|라|부터|까지|\s*\d{1,2}\s*분)(?:\s*\d{1,2}\s*분)?")
COUNT = re.compile(r"(?<![\d가-힣.:])(\d{1,3}|" + _NUM_ALT + r")\s*(회|번|차례)(?!\s*째)(?![가-힣]*\s*(?:일|행위|건|조항|항목)(?:은|는|이|가|의|에|을|를)?(?:\s|$))")
# '한번'은 부사로도 쓴다('다시 한번 확인해 보니', '한 번 더'): 횟수로 읽지 않는다
_ONCE_ADV = re.compile(r"(?:다시|또|다시금)\s*한\s*번|한\s*번\s*(?:더|확인|살펴|알아|물어|조사|검토|들어|봐|보니|보았|봤)")
MONEY = re.compile(r"(?<![\d.])(?:\d[\d,]*\s*(?:억|만|천|백)?\s*)+원")
_HHMM = re.compile(r"(?<![\d.,:])([01]\d|2[0-3])([0-5]\d)(?!\d|[.,:]\d|\s*(?:만|천|원|년|명|개|건|회|번|미터|m|km|cc))")
_DAY_ONLY = re.compile(r"(?<![\d월.\s])\s*(?<![\d.])(\d{1,2})\s*일(?![\d가-힣]*\s*(?:전|후|뒤|간|동안|째|치))(?!\s*(?:전|후|뒤|동안))")


def _sq(x) -> str:
    return re.sub(r"\s+", "", str(x or ""))


def time_of(phrase: str) -> str | None:
    t = when.parse("2000년 1월 1일 " + phrase).time_text
    m = re.search(r"\d{2}:\d{2}", t or "")
    return m.group(0) if m else None


def count_of(m: re.Match) -> int:
    g = m.group(1)
    return int(g) if g.isdigit() else _NUM[g]


def won_of(text: str) -> int | None:
    total = 0
    for n, unit in re.findall(r"(\d[\d,]*)\s*(억|만|천|백)?", text):
        total += int(n.replace(",", "")) * {"억": 10 ** 8, "만": 10 ** 4, "천": 1000, "백": 100, "": 1}[unit]
    return total or None


_NOT_A_VALUE = re.compile(r"(?:는지|ㄴ지|인지)(?:는|도|가)?\s|특정(?:이)?\s*안|확인(?:이)?\s*안|안\s*(?:돼|됐|되)|모르|몰라|불분명|않(?:았|아|는|습)")
_PERIOD = re.compile(rf"(?:{when.DAYPART})")


def _pm(canon) -> str:
    c = str(canon)
    return f"{int(c[:2]) + 12:02d}{c[2:]}" if re.fullmatch(r"\d{2}:\d{2}", c) and int(c[:2]) < 12 else c


_SAME_WORD = re.compile(r"^(?:그대로|같|동일|똑같|맞|변동|변함|원래대로|기존대로|처음대로)")
_SINO_NUM = re.compile(r"(?<![가-힣])([일이삼사오육칠팔구]?(?:백|십)(?:[일이삼사오육칠팔구]?십)?[일이삼사오육칠팔구]?)(?=\s*만\s*원|\s*만원|\s*천\s*원|\s*원)")
_SINO = {"일": 1, "이": 2, "삼": 3, "사": 4, "오": 5, "육": 6, "칠": 7, "팔": 8, "구": 9}


def _sino(word: str) -> int | None:
    """한자어 수('오십'·'칠십'·'백이십')."""
    total, cur = 0, 1
    seen = False
    for ch in word:
        if ch in _SINO:
            cur = _SINO[ch]
        elif ch in ("백", "십"):
            total += cur * (100 if ch == "백" else 10)
            cur, seen = 0, True
            cur = 0
            continue
        else:
            return None
    return total + cur if seen else None


def sino_digits(text: str) -> str:
    """한자어 수로 말한 금액을 숫자로('칠십만 원' → '70만 원'). 금액 단위가 바로 뒤에 올 때만."""
    return _SINO_NUM.sub(lambda m: str(_sino(m.group(1)) or m.group(1)), text or "")


_PART_OF = re.compile(r"(?:중에서?|중)\s*$")
_CONTRAST_MID = re.compile(r"아니(?:고|라|구)|말고|대신")


@dataclass
class Tok:
    kind: str          # time | count | amount | date
    canon: object
    start: int
    end: int
    raw: str
    weak: bool = False  # 혼자서는 그 종류라고 확신할 수 없는 꼴('4일', '3번'): 칸 이름을 말했거나 지금 값과 견주어 말했을 때만 쓴다


def _hour_text(hm: str) -> str:
    """'23:00' → 기록 문체 '23시'(혐의사실 문장에 쓸 때)."""
    return f"{int(hm[:2])}시" + (f" {int(hm[3:])}분" if hm[3:] != "00" else "")


def _time_tokens(text: str) -> list[Tok]:
    out: list[Tok] = []
    for m in TIME.finditer(text):
        c = time_of(m.group(0))
        if c:
            raw = m.group(0).strip()
            if re.fullmatch(r"\d{1,2}\s*:\s*\d{2}", raw):  # '23:00' → 기록 문체 '23시'(혐의사실 문장에 쓸 때)
                raw = _hour_text(c)
            out.append(Tok("time", c, m.start(), m.end(), raw))
    # 네 자리 시각('1440 아니고 1510'): 다른 수와 헷갈리므로 칸 이름을 말했거나 지금 값과 견줄 때만 쓴다
    for m in _HHMM.finditer(text):
        if not any(t.start <= m.start() < t.end for t in out):
            out.append(Tok("time", f"{m.group(1)}:{m.group(2)}", m.start(), m.end(), m.group(0), True))
    out.sort(key=lambda t: t.start)
    # 견주어 말한 두 시각('저녁 7시가 아니고 6시 반쯤'): 앞 시각의 때 낱말(오후·저녁·밤)이 뒤 시각에도 걸린다
    for a, b in zip(out, out[1:]):
        if (re.match(r"(?:오후|저녁|밤)", a.raw) and not _PERIOD.match(b.raw)
                and _CONTRAST_MID.search(text[a.end:b.start]) and isinstance(b.canon, str) and int(b.canon[:2]) < 12
                and int(str(a.canon)[:2]) >= 12):
            b.canon = f"{int(b.canon[:2]) + 12:02d}{b.canon[2:]}"
            b.raw = _hour_text(b.canon)
    return out


def _count_tokens(text: str) -> list[Tok]:
    adv = [(a.start(), a.end()) for a in _ONCE_ADV.finditer(text)]
    return [Tok("count", count_of(m), m.start(), m.end(), m.group(0), m.group(1).isdigit() and m.group(2) == "번")
            for m in COUNT.finditer(text) if not any(s <= m.start() < e for s, e in adv)]


def _amount_tokens(text: str) -> list[Tok]:
    # '받은 돈 중에 20만원은 …': 전체의 일부라 그 일의 금액이 아니다
    return [Tok("amount", c, m.start(), m.end(), m.group(0).strip())
            for m in MONEY.finditer(text) if (c := won_of(m.group(0))) and not _PART_OF.search(text[:m.start()])]


def _date_tokens(text: str, base_date: str | None) -> list[Tok]:
    out: list[Tok] = []
    year = int(base_date[:4]) if base_date else None
    hits = extract_dates.find_dates(text, known_only=False, default_year=year)
    for h in hits:
        if h.value:
            out.append(Tok("date", h.value, h.start, h.end, h.quote))
    if base_date:
        for m in _DAY_ONLY.finditer(text):
            if any(h.start <= m.start(1) < h.end for h in hits):
                continue
            d = int(m.group(1))
            if 1 <= d <= 31:
                out.append(Tok("date", f"{base_date[:8]}{d:02d}", m.start(1), m.end(), m.group(0).strip(), True))
    out.sort(key=lambda t: t.start)
    return out


def tokens(text: str, kind: str, base_date: str | None = None) -> list[Tok]:
    """글 속의 값(종류별). 날짜는 연도를 짐작하지 않는다: 연도 없는 날짜·'N일'은 그 일의 지금 날짜(base_date)의 연·월을 쓴다."""
    if kind == "date":
        return _date_tokens(text, base_date)
    return {"time": _time_tokens, "count": _count_tokens, "amount": _amount_tokens}[kind](text)


# ---------- 말의 꼴 ----------
_NB = re.compile(r"(?:이|가|은|는)?\s*(?:아니라|아니고|아니었고|아니구|말고(?![도는]))\s*,?\s*|\s*(?:→|->|⇒)\s*")  # 'A→B' 메모 꼴도 견줌  # '피해자 A 말고도 B도'는 더한 말
