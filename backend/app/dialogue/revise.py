"""조사 뒤 달라진 내용을 징계혐의사실에 반영한다(2026-12-06 사용자 요청).

4단계 '조사해 보니 처음 말씀과 달라진 점이 있나요?'의 답을 읽어, 그 일의 징계혐의사실(행위 칸과 만들어진 문장)에서
달라진 부분을 찾아 고칠 항목을 만든다. 문장 목록이 아니라 꼴로 읽는다.

- 값의 종류는 모양으로 안다: 날짜·시각·횟수·금액. 장소·부위·수단·상대방·동기 등은 칸 이름(프로그램의 칸 이름표)을 말했거나
  지금 적힌 값을 말했을 때('A가 아니라 B'의 A) 안다.
- 옛 값은 말하지 않아도 된다: 말한 값 가운데 지금 적힌 값과 같은 것은 옛 값, 다른 것이 새 값이다.
  옛 값을 말하지 않았으면 혐의사실 문장에 보이는 같은 종류의 값이 하나뿐일 때 그것을 바꾼다.
- 어느 일인지: 번호('두 번째 일') → 옛 값이 적힌 일 → 말 속 낱말이 가장 많이 든 일 → 일이 하나뿐이면 그 일.
  가릴 수 없으면 바꾸지 않고 묻는다(짐작하지 않음).
- 사용자가 말한 값만 넣는다. 읽지 못하면 아무것도 바꾸지 않는다(엔진이 어디가 달라졌는지 되묻는다).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..domain import fields as F
from ..domain import ranks as _ranks
from ..inference import extract as X
from ..services import allegation as A_
from . import early as EY
from . import shape as SH
from . import edit as ED
from . import frames as FR
from . import when

# ---------- 값의 꼴 ----------
_NUM = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9, "열": 10}
_NUM_ALT = "|".join(sorted(_NUM, key=len, reverse=True))
TIME = re.compile(r"\d{1,2}\s*:\s*\d{2}|(?:(?:오전|오후|새벽|아침|낮|저녁|밤)\s*)?(?<![\d가-힣])(?:\d{1,2}|열한|열두|" + _NUM_ALT + r")\s*시(?![간가-힣])"
                  r"(?:\s*\d{1,2}\s*분|\s*반(?![가-힣])|\s*반(?=이|에|경|쯤|으로|까지|부터|였|입|요))?|(?:(?:오전|오후|새벽|아침|낮|저녁|밤)\s*)?(?<![\d가-힣])(?:\d{1,2}|열한|열두|" + _NUM_ALT + r")\s*시"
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
_PERIOD = re.compile(r"(?:오전|오후|새벽|아침|낮|저녁|밤)")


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
        if (re.match(r"(?:오후|저녁|밤)", a.raw) and not re.match(r"(?:오전|오후|새벽|아침|낮|저녁|밤)", b.raw)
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
    hits = X.find_dates(text, known_only=False, default_year=year)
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


# ---------- 칸 ----------
SENT_KEYS = ("specific", "content", "title", "act_sentence")          # 행위를 적은 글(값이 글 속에 들어 있다)
# 글로 된 값 칸: 옛 값을 말하면 그 글자를 찾아 바꾼다. 의무 조항·건명·메모는 바꾸지 않는다
_NO_SWAP = {"duty_basis", "charge_category", "charge_name", "allegation_text", "narrative", "issue_notes", "date_mode", "date_text",
            "date_exact", "date_start", "date_end", "time_text", "leave_from", "leave_to", "count_text"}
_SYN = {"시각": "time_text", "일자": "when", "위치": "location", "액수": "amount", "금액": "amount",
        "동기": "circumstance", "까닭": "circumstance", "도구": "means", "수단": "means"}
# 다른 말의 주어로도 흔한 이름('피해자는 처벌을 원하지 않습니다'): 지금 값과 견주어 말했을 때('피해자가 A가 아니라 B')만 칸 이름으로 본다
_WEAK_CUES = {"피해자", "기간", "물건", "결과", "피해", "직무", "근무", "문서", "내용", "행동"}


def _cues() -> dict[str, str]:
    """칸 이름 낱말 → 칸. 프로그램의 칸 이름표(domain.fields)와 말로 고치기의 이름(edit.ALIAS)에서 만든다."""
    out: dict[str, str] = {}
    for spec in F.FIELDS.values():
        if spec.scope != "act" or spec.step != 1 or spec.type != "text" or spec.key in _NO_SWAP - {"time_text", "count_text"}:
            continue
        if spec.key in ("title", "content", "act_sentence", "specific"):
            continue
        for part in re.split(r"[·/]", spec.label):
            part = part.strip()
            if len(part) >= 2:
                out.setdefault(part, spec.key)
                last = part.split()[-1]
                if len(last) >= 2 and last != part:
                    out.setdefault(last, spec.key)
    for word, (scope, key) in ED.ALIAS.items():
        if scope == "act" and key not in ("specific", "act_sentence"):
            out[word] = key
    out.update(_SYN)
    out["시간"] = "time_text"
    return out


CUES = _cues()


def _other_dt() -> re.Pattern:
    """행위가 아닌 칸의 날짜·번호 이름표 낱말('신청일', '작성일', '개최일시', '통보일자', '사건번호'): 이런 낱말이 있는 문장의
    날짜·시각은 그 칸의 값이지 행위의 값이 아니다. 낱말은 프로그램의 칸 이름표에서 꼴(…일·일자·일시·번호·기관)로 고른다."""
    act = {w for spec in F.FIELDS.values() if spec.scope == "act" for w in re.split(r"[\s·/(),]+", spec.label) if w}
    words = {w for spec in F.FIELDS.values() if spec.scope != "act"
             for w in re.split(r"[\s·/(),]+", spec.label)
             if len(w) >= 3 and w not in act and re.search(r"(?:일|일자|일시|번호|기관)$", w)}
    return re.compile("|".join(sorted(map(re.escape, words), key=len, reverse=True)))


OTHER_DT = _other_dt()


def _edge_words() -> dict[str, str]:
    """이탈 시작·종료 시각 칸을 가르는 낱말: 두 칸의 이름표에서 한쪽에만 있는 낱말('시작'·'종료')과 같은 뜻의 말."""
    a, b = (set(F.FIELDS[f"act/{k}"].label.split()) for k in ("leave_from", "leave_to"))
    out = {w: "leave_from" for w in a - b}
    out.update({w: "leave_to" for w in b - a})
    out.update({"복귀": "leave_to", "끝": "leave_to", "돌아": "leave_to"})
    return out


EDGE = _edge_words()
_EDGE_RX = re.compile("|".join(sorted(map(re.escape, EDGE), key=len, reverse=True)))


def _edge_after(sent: str, tok: "Tok") -> str | None:
    """시각 바로 뒤의 가리키는 서술('15시 20분에 복귀했습니다', '15시쯤 부대로 복귀'). 사이 낱말이 주어·목적어이거나
    ('조사를 시작했는데') 가리키는 낱말이 꾸미는 말이면('끝난 조사') 이 일의 시각이 아니다."""
    m = re.match(r"\s*(?:경|쯤)?\s*(?:에|부터|까지)?\s*(?:([가-힣]+)\s+)?(" + _EDGE_RX.pattern + r")([가-힣]*)(\s+\S)?", sent[tok.end:])
    if not m:
        return None
    if m.group(1) and _strip_josa(m.group(1))[1] in ("이", "가", "을", "를", "은", "는"):
        return None
    if m.group(4) and re.search(r"[한된난온던는은할될올날]$", m.group(2) + m.group(3)):
        return None
    return EDGE[m.group(2)]


def _edge(sent: str, tok: "Tok", lo: int = 0) -> str | None:
    """이 시각이 이탈 시작인지 종료인지: 바로 뒤의 '부터·까지'·가리키는 낱말, 없으면 앞(같은 마디)의 가리키는 낱말."""
    m = re.match(r"\s*(?:경|쯤)?\s*(부터|까지)", sent[tok.end:])
    if m:
        return "leave_from" if m.group(1) == "부터" else "leave_to"
    after = _edge_after(sent, tok)
    if after:
        return after
    hits = list(_EDGE_RX.finditer(sent[lo: tok.start]))
    return EDGE[hits[-1].group(0)] if hits else None
_CUE_RX = re.compile(r"(?<![가-힣])(" + "|".join(sorted(map(re.escape, CUES), key=len, reverse=True)) + r")\s*(?:은|는|이|가|만|도|을|를)?(?=\s|$)")
_KIND_OF_KEY = {"time_text": "time", "leave_from": "time", "leave_to": "time", "count_text": "count", "amount": "amount", "when": "when"}

# ---------- 말의 꼴 ----------
_NB = re.compile(r"(?:이|가|은|는)?\s*(?:아니라|아니고|아니었고|아니구|말고(?![도는]))\s*,?\s*|\s*(?:→|->|⇒)\s*")  # 'A→B' 메모 꼴도 견줌  # '피해자 A 말고도 B도'는 더한 말
_WAS_BUT = re.compile(r"(?:이)?(?:라고|라|다고)\s*(?:잘못\s*|처음에\s*|틀리게\s*)?(?:했|적었|말씀\s*드렸|말했|보고했|알았|알고\s*있었|들었|되어\s*있|돼\s*있|기재)\S*?(?:는데|지만|으나|으니|더니)\s*,?\s*"
                      r"|(?:인\s*줄|인\s*걸로|으로|로)\s*(?:잘못\s*|처음에\s*|틀리게\s*)?(?:알았|알고\s*있었|적었|보고했|되어\s*있|돼\s*있)\S*?(?:는데|지만|으나)\s*,?\s*")
_FROM_TO = re.compile(r"에서\s+(?=.*(?:으로|로)\s*(?:바뀌|바꿔|바꾸|변경|정정|수정|달라|고쳐|고치|늘|줄))")
_LEAD = re.compile(r"^(?:(?:아|어|음|참|네|예|근데|그런데|그리고|다만|사실은|사실|실제로는|실제는|알고\s*보니|확인해\s*보니|확인\s*결과|조사해\s*보니|조사\s*결과|"
                   r"다시\s*(?:확인|조사)해\s*보니)[\s,]+)+")
# 새 값 뒤의 서술어('…였습니다', '…(으)로 확인됐습니다', '…가 맞습니다', '…이라고 합니다')
_CHANGE_VERB = r"(?:바뀌|변경|정정|수정|고쳐|바꿔|달라|확인|드러|밝혀|판명|나타|파악|늘|줄)"
_COPULA = (r"(?:이었|였)(?:다고|다는|던)\s*\S+(?:\s+\S+){0,1}"
           r"|(?:이었|였)(?:습니다|슴다|슴니다|습죠|음다|음니다|어요|어|음|다|대요|대|답니다|" + SH.RECALL + r"요|더라|네요|군요|구요|고요|네|죠|지요)"
           r"|(?:이)?(?:랍니다|래요|래|라네요|라" + SH.RECALL + r"요)"
           r"|이에요|예요|이야|입니다|임다|입죠|임")
# 부탁하는 끝맺음은 동사를 가리지 않는다('…로 표기해 주세요', '…로 적어 주십시오'): '(으)로' 뒤 한두 낱말 + 주세요·부탁·바랍니다
_REQ_VERB = r"(?:으로|로)\s+\S+(?:\s+\S+)?\s*(?:주세요|줘요?|주십시오|주시기\s*바\S+|주시면\s*\S+|부탁\S*|바랍니다|바라요)"
_SAID = (r"(?:(?:으로|로)\s*" + _CHANGE_VERB + r"\S*(?:\s+\S+){0,2}"
         r"|" + _REQ_VERB +
         r"|(?:이|가)\s*(?:맞|옳|정확|사실)\S*(?:\s+\S+){0,1}"
         r"|(?:이)?(?:라고|라)\s*(?:하|합|해|했|한|진술|말|들었|확인)\S*(?:\s+\S+){0,1}"
         r"|" + _COPULA + r")")
_TAIL = re.compile(r"\s*(?:" + _SAID + r"|이요|요|야|(?:이었|였)(?:고|으며|으나)|이고|이며)[\s.!~…]*$")
_SAID_END = re.compile(r"\s*" + _SAID + r"[\s.!~…]*$")          # 값을 말한 꼴(‘…는 ○○였습니다’) — 끝의 '요'만으로는 아니다
# 값 바로 뒤에 온 서술('22시경이었다고 합니다', '3회로 바뀌었어요'): 그 값이 이 문장이 말하는 내용이다
_PRED = re.compile(r"\s*(?:경|쯤|정도|가량|씩|이나)?\s*(?:부터|까지)?\s*(?:(?:으로|로)\s*" + _CHANGE_VERB + r"|(?:이|가)\s*(?:맞|옳|정확)|(?:이)?(?:라고|라)\s*(?:하|합|해|했|한|진술|말|들었|확인)"
                   r"|이었|였|(?:이)?(?:랍니다|래요|래(?![가-힣])|라네요)|이에요|예요|이야|입니다|임(?![가-힣]))")
_JOSA_PAIRS = (("을", "를"), ("이", "가"), ("은", "는"), ("으로", "로"), ("과", "와"), ("이랑", "랑"), ("아", "야"))
_JOSA_ONE = ("에서", "에게", "한테", "께", "에", "의", "도", "만", "까지", "부터")
_JOSA_ALL = sorted({j for p in _JOSA_PAIRS for j in p} | set(_JOSA_ONE), key=len, reverse=True)
_CAUSE_END = re.compile(r"(?:아서|어서|해서|여서|라서|워서|니까|때문에?|때문이|다는\s*이유로?|라는\s*이유로?|려고|기\s*위해서?|기\s*위하여)(?:가|는|도|요)?$")


def _closed(word: str) -> bool:
    ch = word[-1:] if word else ""
    if "가" <= ch <= "힣":
        return (ord(ch) - 0xAC00) % 28 != 0
    return ch in "0136780" or ch.upper() in "LMNR"  # 숫자·영문은 소리로(영·일·삼·육·칠·팔 / 엘·엠·엔·알)


def _rieul(word: str) -> bool:
    ch = word[-1:] if word else ""
    return ("가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 == 8) or ch in "178"


def josa_for(word: str, josa: str) -> str:
    """앞말이 바뀌면 조사 꼴도 맞춘다('손바닥으로' → '주먹으로', '뺨을' → '배를')."""
    for a, b in _JOSA_PAIRS:
        if josa in (a, b):
            if (a, b) == ("으로", "로"):
                return "으로" if _closed(word) and not _rieul(word) else "로"
            return a if _closed(word) else b
    return josa


def swap(text: str, old: str, new: str) -> str:
    """글 속의 old를 new로 바꾼다. 뒤따르는 조사는 new에 맞춰 고른다. 한 글자 값은 낱말로 쓰인 자리만 바꾼다."""
    if not old or old == new:
        return text
    head = r"(?<![가-힣A-Za-z0-9])" if len(old) < 2 else ""
    rx = re.compile(head + re.escape(old) + r"(?P<j>" + "|".join(_JOSA_ALL) + r")?(?=[\s,.!?)]|$)" + ("" if len(old) < 2 else "|" + re.escape(old)))
    return rx.sub(lambda m: new + (josa_for(new, m.group("j")) if m.groupdict().get("j") else ""), text)


def _strip_josa(word: str) -> tuple[str, str | None]:
    for j in _JOSA_ALL:
        if word.endswith(j) and len(word) > len(j):
            base = word[: -len(j)]
            pair = next((p for p in _JOSA_PAIRS if j in p), None)
            if pair and j != josa_for(base, j):      # 받침과 맞지 않는 조사 꼴이면 조사가 아니다('엉덩이'의 '이'는 '엉덩'+'이'일 수 있어도 '코가' ≠ '코이')
                continue
            return base, j
    return word, None


def new_value(post: str, after_old: str | None = None, clause: bool = False) -> str:
    """'A가 아니라 B…'의 B: 서술어를 떼고 값만. after_old: 지금 글에서 옛 값 뒤에 붙어 있던 조사(같은 자리 조사까지가 새 값).
    clause: 마디째 받는 값(동기) — 조사에서 자르지 않는다."""
    t = (SH.sentences(post.strip()) or [post.strip()])[0].strip(" .!~,…")
    for _ in range(2):
        t2 = _TAIL.sub("", t).strip(" .!~,…")
        if t2 == t or not t2:
            break
        t = t2
    words = t.split()
    if clause:
        return t
    if after_old:
        cls = next((p for p in _JOSA_PAIRS if after_old in p), (after_old,))
        for i, w in enumerate(words):
            base, j = _strip_josa(w)
            if j in cls:
                return " ".join(words[:i] + [base])
    if len(words) >= 2:                       # 서술어가 이어지면('가슴을 때린 것') 조사로 끝난 첫 낱말까지
        for i, w in enumerate(words[:-1]):
            base, j = _strip_josa(w)
            if j in ("을", "를", "으로", "에서", "에게", "한테"):
                return " ".join(words[:i] + [base])
    return t


# ---------- 행위 보기 ----------
def _vals(act: dict) -> dict[str, str]:
    return {k: c["value"] for k, c in act["fields"].items()
            if isinstance(c, dict) and c.get("knowledge_state") == "known" and isinstance(c.get("value"), str) and c["value"]}


def _as_act(act: dict, work: dict[str, str]) -> dict:
    f = {k: v for k, v in act["fields"].items() if k not in work}
    f.update({k: {"value": v, "knowledge_state": "known"} for k, v in work.items()})
    return {**act, "fields": f}


def sentence_of(case: dict, act: dict, work: dict[str, str] | None = None) -> str:
    """그 일의 징계혐의사실 문장(의무 조항·결론 줄은 빼고)."""
    lines = A_.compose_act(case, _as_act(act, work) if work is not None else act).split("\n")
    return next((x for x in lines if x.startswith(("징계혐의자는", "그럼에도"))), "")


def _base_date(work: dict[str, str]) -> str | None:
    return work.get("date_exact") or work.get("date_start")


def spots(work: dict[str, str], kind: str) -> list[tuple[str, object, Tok | None]]:
    """그 종류의 값이 적힌 자리: (칸, 값, 글 속 위치 또는 None)."""
    out: list[tuple[str, object, Tok | None]] = []
    if kind == "date":
        mode = work.get("date_mode")
        keys = ("date_exact",) if mode == "exact" else ("date_start", "date_end") if mode == "range" else ()
        return [(k, work[k], None) for k in keys if work.get(k)]
    if kind == "time":
        for k in ("time_text", "leave_from", "leave_to"):
            for m in re.finditer(r"\d{2}:\d{2}", work.get(k, "")):
                out.append((k, m.group(0), Tok("time", m.group(0), m.start(), m.end(), m.group(0))))
    elif kind == "count":
        m = re.search(r"(\d+)\s*회", work.get("count_text", ""))
        if m:
            out.append(("count_text", int(m.group(1)), None))
    elif kind == "amount":
        for t in tokens(work.get("amount", ""), "amount"):
            out.append(("amount", t.canon, t))
    for k in SENT_KEYS:
        for t in tokens(work.get(k, ""), kind):
            out.append((k, t.canon, t))
    return out


def _fmt(kind: str, key: str, old_raw: str | None, new: Tok) -> str:
    """새 값을 그 자리의 적는 방식에 맞춘다."""
    if kind == "time":
        if key in ("time_text", "leave_from", "leave_to"):
            return new.canon
        c = str(new.canon)  # 글 칸은 기록 문체로('밤 열 시 반' → '22시 30분', '오후 6시 40분' → '18시 40분')
        return f"{int(c[:2])}시" + (f" {int(c[3:])}분" if c[3:] != "00" else "") if re.fullmatch(r"\d{2}:\d{2}", c) else re.sub(r"\s+", " ", new.raw)
    if kind == "count":
        if key == "count_text":
            return "1회" if new.canon == 1 else f"총 {new.canon}회"
        unit = re.search(r"회|번|차례", old_raw or "")
        return f"{new.canon}{unit.group(0) if unit else '회'}"
    if kind == "amount":
        return re.sub(r"\s+", " ", new.raw) if key == "amount" and " " in (old_raw or "") else _sq(new.raw)
    return str(new.canon)


def _put(work: dict[str, str], key: str, tok: Tok | None, value: str) -> None:
    if tok is None:
        work[key] = value
    else:
        cur = work[key]
        work[key] = cur[: tok.start] + value + cur[tok.end:]


def _retime(work: dict[str, str], key: str, new: Tok) -> None:
    """이탈 시작·종료 시각 칸을 고친다. 시작 시각은 일시 칸과 행위 글에도 적혀 있으므로 같은 값이 적힌 자리를 함께 고친다."""
    cur = work.get(key)
    if key == "leave_from" and cur:
        for k, c, tok in sorted(spots(work, "time"), key=lambda s: (s[0], -(s[2].start if s[2] else 0))):
            if c == cur and k not in ("leave_from", "leave_to"):
                _put(work, k, tok, _fmt("time", k, tok.raw if tok else work.get(k), new))
    work[key] = new.canon


@dataclass
class Read:
    items: list[dict] = field(default_factory=list)   # 고칠 항목(path·value)
    said: bool = False        # 달라진 값·고쳐 말하는 꼴을 읽었는가
    ask: str | None = None    # 'act': 어느 일인지 가릴 수 없음 / 'spot': 그 일의 어느 값인지 가릴 수 없음
    kind: str | None = None   # ask일 때 무엇을 물을지(값 종류)
    same: bool = False        # 말한 새 값이 지금 혐의사실의 값과 같다(고칠 것 없음)


_GENERIC = {"아니라", "아니고", "말고", "확인", "조사", "실제", "사실", "달라", "바뀌", "진술", "결과", "처음", "원래", "다시"}


def _content_words(text: str) -> list[str]:
    ws = [_strip_josa(w)[0] for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", text)]
    return [w for w in ws if len(w) >= 2 and w not in CUES and w[:2] not in _GENERIC]


def _pick_act(acts: list[dict], works: dict, n: int | None, sent: str, holders: list[str] | None) -> dict | None:
    """어느 일인가: 번호 → 하나뿐인 일 → 옛 값이 적힌 일(하나일 때) → 말 속 낱말이 가장 많이 든 일(하나일 때)."""
    if n is not None:
        return next((a for a in acts if a["position"] == n), None)
    if len(acts) == 1:
        return acts[0]
    if holders and len(set(holders)) == 1:
        return next(a for a in acts if a["id"] == holders[0])
    pool = [a for a in acts if not holders or a["id"] in holders]
    words = set(_content_words(sent))

    def score(a):
        w = works[a["id"]]
        body = " ".join(w.get(k, "") for k in ("content", "specific", "location", "target", "means"))
        return sum(1 for x in words if x in body)
    best = max((score(a) for a in pool), default=0)
    top = [a for a in pool if best and score(a) == best]
    return top[0] if len(top) == 1 else None


_STYLE = {w[:2] for w in A_.STYLE_TEXT.split() if len(w) >= 2}


def _raw_words(work: dict[str, str], sentence: str = "") -> tuple[set[str], set[str]]:
    """(행위 글의 낱말 앞 두 글자, 상대방을 가리키는 낱말 앞 두 글자). 장소·동기 낱말은 행위 낱말로 치지 않는다.
    sentence: 혐의사실 문장 — 문장 틀이 더한 행위 낱말('이탈하여')도 넣는다(문체 낱말·다른 칸의 낱말 제외)."""
    two = lambda t: {w[:2] for w in re.findall(r"[가-힣]{2,}", t)}  # noqa: E731
    who = two(work.get("target", ""))
    other = two(" ".join(v for k, v in work.items() if k in ("location", "circumstance")))
    body = two(" ".join(work.get(k, "") for k in ("specific", "content")))
    frame = two(sentence) - _STYLE - two(" ".join(work.values()))
    return (body | frame) - who - other, who


def _cue_for(kind: str, tok: Tok, cues: list[tuple[int, int, str]]) -> str | None:
    """이 값 앞에서 그 종류의 칸 이름을 말했는가('시각은 …', '횟수만 …'). 말했으면 그 칸."""
    hit = None
    for _s, e, key in cues:
        k = _KIND_OF_KEY.get(key)
        if e <= tok.start and (k == kind or (k == "when" and kind in ("date", "time"))):
            hit = key
    return hit


# 알려 준 근거를 가리키는 낱말('조사 결과는', '진술은', '사실은'): 그 뒤 값은 행위의 값이다. '조사·면담'처럼 날짜·횟수가 따로 있는 일은 아니다
_EVIDENTIAL = {"결과", "사실", "실제", "진술", "확인", "처음", "원래"}


def _foreign_topic(sent: str, tok: Tok, work: dict[str, str], line: str) -> bool:
    """값 바로 앞의 주제어가 이 일의 것이 아닌가('피해자 조사는 12월 2일', '면담은 3회', '합의금은 100만원', '참고인 조사한 날은 …'):
    주제어의 중심어(값 바로 앞 낱말)가 칸 이름도, 그 일의 글(행위 칸·혐의사실 문장)의 낱말도 아니면 그 값은 주제어의 값이다
    (2026-12-07 감사: 조사·면담·합의의 날짜·횟수·금액을 행위 값으로 바꾸던 결함). 낱말 목록이 아니라 그 일의 글과 견준다."""
    m = re.search(r"(\S+)\s*$", sent[: tok.start])
    if not m:
        return False
    base, j = _strip_josa(m.group(1))
    if j not in ("은", "는", "이", "가") or not re.fullmatch(r"[가-힣]+", base):
        return False
    if base in CUES or base[:2] in _EVIDENTIAL or any(base == w or base.endswith(w) for w in CUES):
        return False
    own = " ".join([line] + [v for v in work.values() if isinstance(v, str)])
    words = {_strip_josa(w)[0] for w in re.findall(r"[가-힣]+", own)}
    if len(base) == 1:
        return base not in words
    return not any(w[:2] == base[:2] for w in words if len(w) >= 2)


@dataclass(slots=True)
class _Claim:
    """한 문장에서 말한 한 종류의 값(시각·날짜·횟수·금액)과 견줄 지금 값."""
    kind: str
    sent: str
    work: dict
    marker: "int | None"        # 견주어 말한 꼴('A가 아니라 B')에서 옛 값과 새 값이 갈리는 자리
    cues: list                  # 문장 속 칸 이름
    said: list                  # 말한 값
    spots: list                 # 지금 값이 적힌 자리(칸, 값, 글 속 위치)
    have: set                   # 지금 값
    line: str                   # 지금 혐의사실 문장
    seen: set                   # 그 문장에 보이는 값
    before: list                # 견주어 말한 앞쪽(옛 값)
    after: list                 # 뒤쪽(새 값)

    @property
    def shown(self) -> set:
        return {c for c in self.have if c in self.seen} or self.have  # 혐의사실 문장에 보이는 값이 지금 값이다(보이지 않는 칸의 값보다 먼저)


def _claim_of(kind: str, sent: str, work: dict[str, str], marker: int | None, case: dict, act: dict, cues: list) -> _Claim | None:
    said = tokens(sent, kind, _base_date(work))
    if not said:
        return None
    sp = spots(work, kind)
    have = {c for _k, c, _t in sp}
    line = sentence_of(case, act, work)
    return _Claim(kind, sent, work, marker, cues, said, sp, have, line,
                  seen={t.canon for t in tokens(line, kind)} if kind != "date" else have,
                  before=[t for t in said if marker is not None and t.end <= marker],
                  after=[t for t in said if marker is not None and t.start >= marker])


def _as_afternoon(before: list, after: list, have: set) -> None:
    """12시간 꼴로 말한 옛 시각('복귀를 2시 40분에 한 게 아니라')이 기록의 오후 시각(14:40)과 맞으면 새 시각도 오후다."""
    hit = [b for b in before if b.canon not in have and _pm(b.canon) in have and not _PERIOD.match(b.raw)]
    if hit:
        for b in hit:
            b.canon = _pm(b.canon)
        for a in after:
            if not _PERIOD.match(a.raw) and _pm(a.canon) != a.canon:
                a.canon = _pm(a.canon)
                a.raw = f"{int(a.canon[:2])}시" + (f" {int(a.canon[3:])}분" if a.canon[3:] != "00" else "")


def _about_the_act(c: _Claim, t: Tok, body: set, who: set) -> bool:
    """횟수·금액·시각 바로 뒤의 낱말이 행위 글에 있는가('3회 때렸다고')."""
    if c.kind not in ("count", "amount", "time"):
        return False
    ws = re.findall(r"[가-힣]{2,}", re.sub(r"^\s*(?:정도|가량|씩|이나|을|를|의|에|쯤|경에|경|부터|까지)\s*(?:부터|까지)?", " ", c.sent[t.end:]))[:2]
    ws = [w for w in ws if w[:2] not in who][:1]
    return bool(ws) and ws[0][:2] in body


def _fix_stale_fields(c: _Claim) -> bool:
    """문장에는 이미 새 값이 있는데 값 칸('횟수 1회')만 옛 값이면 그 칸을 고친다(문장과 칸이 어긋난 기록)."""
    new = c.after[0]
    stale = [s for s in c.spots if s[0] not in SENT_KEYS and s[1] == c.before[-1].canon and s[1] != new.canon]
    for k, _c, t in sorted(stale, key=lambda s: -(s[2].start if s[2] else 0)):
        _put(c.work, k, t if c.kind == "amount" else None, _fmt(c.kind, k, c.work.get(k), new))
    return bool(stale)


def _new_values(c: _Claim, ok_time: set[int] | None) -> list[tuple[Tok, str, str | None]]:
    """말한 값 가운데 이 일의 새 값으로 볼 근거가 있는 것: (값, 근거 갈래, 칸 이름)."""
    kind, sent, work, marker, before, after = c.kind, c.sent, c.work, c.marker, c.before, c.after
    body, who = _raw_words(work, c.line)
    shown = c.shown
    news: list[tuple[Tok, str, str | None]] = []
    for t in c.said:
        if t.canon in shown or (marker is not None and t.end <= marker):
            continue                                # 견주어 말한 앞쪽은 옛 값이다
        cue = _cue_for(kind, t, c.cues)
        if marker is not None and after and t is after[0] and before:
            if t.weak and not (cue or any(b.canon in c.have for b in before)):
                continue
            news.append((t, "contrast", cue))
        elif cue:
            news.append((t, "cue", cue))
        elif t.weak:
            continue
        elif (_PRED.match(sent[t.end:]) or _about_the_act(c, t, body, who)) and not _foreign_topic(sent, t, work, c.line):
            news.append((t, "plain", None))
        elif kind == "time" and (e := _edge_after(sent, t)) and work.get(e):
            news.append((t, "plain", None))        # '15시 20분에 복귀했습니다': 이탈 종료 시각을 말했다
        elif kind == "date" and ok_time and any(re.fullmatch(r"[\s,]*", sent[t.end: s_]) for s_ in ok_time):
            news.append((t, "plain", None))        # 바로 뒤의 시각이 새 값이면 그 앞의 날짜도('11. 4. 22:10경으로 달라졌습니다')
    return news


def _only_target(c: _Claim, new: Tok, cue: str | None) -> tuple[list | None, bool]:
    """옛 값을 말하지 않은 새 값이 바꿀 자리. 돌려줌: (자리 또는 None, None이면 물어야 하는가)."""
    vis = [s for s in c.spots if s[1] in c.seen]
    if len({s[1] for s in vis}) == 1:
        return vis, False                       # 혐의사실 문장에 보이는 그 종류의 값이 하나뿐이다
    if not vis:
        # 문장에 그 종류의 값이 없다: 값을 적는 칸에 넣는다(시각·횟수). 금액은 엔진의 기존 규칙(낱말 앞에 넣기)에 맡긴다
        dflt = {"time": "time_text", "count": "count_text"}.get(c.kind)
        key = cue if cue in ("time_text", "leave_from", "leave_to", "count_text") else dflt
        if not key or len(c.have) > 1:
            return None, c.kind != "amount"
        return c.spots or [(key, None, None)], False
    # 보이는 값이 여럿: 뒤따르는 낱말이 같은 자리로 하나를 가린다
    nxt = re.match(r"\s*(?:경|쯤|씩|에|을|를|이나)?\s*([가-힣]{2})", c.sent[new.end: new.end + 8])
    same = [s for s in vis if s[2] is not None and nxt and re.match(
        r"\s*(?:경|쯤|씩|에|을|를|이나)?\s*" + re.escape(nxt.group(1)), c.work[s[0]][s[2].end:])]
    if len({s[1] for s in same}) == 1:
        return [s for s in vis if s[1] == same[0][1]], False
    return None, True


def _typed_claim(kind: str, sent: str, work: dict[str, str], marker: int | None, case: dict, act: dict,
                 cues: list[tuple[int, int, str]], ok_time: set[int] | None = None) -> tuple[bool, bool, set[int]]:
    """한 문장에서 말한 한 종류의 값으로 그 일을 고친다. 반환: (고쳤는가, 가릴 수 없어 물어야 하는가, 새 값으로 본 자리).
    새 값으로 보는 근거: 지금 값과 견주어 말함('2회가 아니라 3회') / 그 종류의 칸 이름을 말함('횟수만 3회') /
    값 바로 뒤에 서술이 옴('22시경이었다고 합니다') / 횟수·금액 뒤의 낱말이 행위 글에 있음('3회 때렸다고').
    조사한 날짜·시각처럼 근거 없는 값은 건드리지 않는다."""
    c = _claim_of(kind, sent, work, marker, case, act, cues)
    if c is None:
        return False, False, set()
    if kind == "time" and c.before and c.after:
        _as_afternoon(c.before, c.after, c.have)
    if marker is not None and c.after and c.before and c.after[0].canon in c.shown:
        if _fix_stale_fields(c):
            return True, False, {c.after[0].start}
        return "same", False, set()                 # '3회라고 했는데 실제로는 2회': 지금 적힌 값이 맞다
    news = _new_values(c, ok_time)
    if not news:
        return False, False, set()
    if len({t.canon for t, _h, _c in news}) > 1:
        # 시각 두 개가 '부터'·'까지'로 갈리면 이탈 시작·종료를 함께 고친다
        edges = {_edge(sent, t): t for t, _h, _c in news} if kind == "time" else {}
        if len(edges) == len(news) and None not in edges and all(work.get(k) for k in edges):
            for key, t in edges.items():
                _retime(work, key, t)
            return True, False, {t.start for t, _h, _c in news}
        return False, kind != "date", set()         # 날짜 여러 개는 기간·여러 날(엔진의 기존 규칙이 읽는다)
    new, how, cue = news[-1]
    if kind == "date" and work.get("date_mode") not in ("exact", "range"):
        return False, False, set()
    olds = [t for t in c.before if t.canon in c.have] if how == "contrast" else []   # '14시부터 15시까지였습니다'의 14시는 옛 값이 아니다
    if how == "contrast" and not olds:
        return False, True, set()                   # 말한 옛 값이 지금 값과 다르다: 어느 값을 고칠지 짐작하지 않는다
    if olds:
        targets = [s for s in c.spots if s[1] == olds[-1].canon]
    else:
        edge = _edge(sent, new) if kind == "time" else None
        if edge and work.get(edge):
            _retime(work, edge, new)                # 이탈 시작·종료를 가리켜 말했다
            return True, False, {new.start}
        targets, ask = _only_target(c, new, cue)
        if targets is None:
            return False, ask, set()
    if not targets:
        return False, True, set()
    # 뒤에서부터 바꿔야 같은 글 안의 위치가 어긋나지 않는다
    for key, _v, tok in sorted(targets, key=lambda s: (s[0], -(s[2].start if s[2] else 0))):
        _put(work, key, tok, _fmt(kind, key, tok.raw if tok else work.get(key), new))
    return True, False, {new.start}


_CONTRAST_END = re.compile(r"(?:" + _NB.pattern + "|" + _WAS_BUT.pattern + r")\s*$")


_TOPIC_HEAD = re.compile(r"^[가-힣]{1,6}(?:은|는|도)\s")


def _topic_split(parts: list[str]) -> list[str]:
    """쉼표 뒤가 새 주제어로 시작하면('금액은 70만원, 장소는 노래방이었습니다') 그 쉼표에서도 나눈다(날짜·숫자 속 쉼표는 아님)."""
    out: list[str] = []
    for p in parts:
        bits = re.split(r"(?<![\d]),\s+", p)
        cur = bits[0]
        for b in bits[1:]:
            if _TOPIC_HEAD.match(b):
                out.append(cur)
                cur = b
            else:
                cur = f"{cur}, {b}"
        out.append(cur)
    return out


def _units(sent: str) -> list[str]:
    """한 문장을 마디로 나눈다('횟수는 한 번이었고 장소도 화장실이었답니다' → 두 마디). 견주는 말로 끝난 마디
    ('3회라고 했는데', '2회가 아니고')는 다음 마디와 붙여 둔다."""
    out: list[str] = []
    carry = ""
    for c in _topic_split(SH.clauses(sent) or [sent]):
        cur = f"{carry} {c}".strip() if carry else c
        if _CONTRAST_END.search(cur):
            carry = cur
            continue
        out.append(cur)
        carry = ""
    if carry:
        out[-1:] = [f"{out[-1]} {carry}".strip()] if out else [carry]
    return out


# 'A 말고 B도 (같이) 맞았대요'처럼 B 뒤에 보탬 조사 '도'가 붙으면 바꾸는 말이 아니라 더하는 말이다(2026-12-13 실측:
# 상대방이 '피해자 B도 같'으로 저장됨). 더하는 말은 꼴로 바꿀 자리를 정할 수 없어 다시 묻는다.
_ADDS_RX = re.compile(r"^\s*((?:\S+\s+){0,2}?)\S*[가-힣0-9A-Za-z)]도(?:\s|$)(?!\s*아니)")
_CLAUSE_END = re.compile(r"[,.!?~]|(?:이고|이며|이고요|에요|예요|이에요|입니다|이었|였|고|며|요|다)$")


class _Adds:
    """B 말 안(앞 낱말이 마디를 끝내지 않은 채)에서 '도'가 붙었을 때만 더하는 말(다음 마디의 '장소도'는 아님)."""
    @staticmethod
    def search(post: str):
        m = _ADDS_RX.search(post)
        if not m:
            return None
        if any(_CLAUSE_END.search(w) for w in m.group(1).split()):
            return None
        return m


_ADDS = _Adds()


def _split_contrast(sent: str) -> tuple[str, str, int] | None:
    """'A가 아니라 B' / 'A라고 했는데 B' / 'A에서 B로 바뀌었다' → (A쪽, B쪽, B가 시작하는 위치)."""
    for rx in (_NB, _WAS_BUT, _FROM_TO):
        m = rx.search(sent)
        if m and sent[: m.start()].strip() and sent[m.end():].strip():
            if rx is _NB and _ADDS.search(sent[m.end():]):
                return None
            return sent[: m.start()], sent[m.end():], m.end()
    return None


def contrast_kind(sent: str) -> str | None:
    """견주어 말한 꼴의 종류: 'nb'('A가 아니라 B' — 지금 답 안의 설명일 수도 있다), 'was'('A라고 했는데 B' — 앞서 한 말을 가리킨다),
    'moved'('A에서 B로 바뀌었다')."""
    for name, rx in (("nb", _NB), ("was", _WAS_BUT), ("moved", _FROM_TO)):
        m = rx.search(sent or "")
        if m and sent[: m.start()].strip() and sent[m.end():].strip():
            if rx is _NB and _ADDS.search(sent[m.end():]):
                return None
            return name
    return None


def _whole_word(cand: str, texts: list[str]) -> str:
    """말한 옛 값이 적힌 글에서 낱말의 일부로만 나오면('생활관' ↔ '2생활관에서') 그 낱말 전체(조사 뺀 것)가 옛 값이다.
    낱말로 나오는 자리가 있거나, 일부로 나오는 낱말이 여럿이면 말한 그대로(2026-12-07 감사: '2생활관' → '2흡연장')."""
    edge = r"(?<![가-힣A-Za-z0-9])" + re.escape(cand) + r"(?:" + "|".join(_JOSA_ALL) + r")?(?![가-힣A-Za-z0-9])"
    if any(re.search(edge, t) for t in texts):
        return cand
    wider = {_strip_josa(m.group(0))[0] for t in texts for m in re.finditer(r"[가-힣A-Za-z0-9]*" + re.escape(cand) + r"[가-힣A-Za-z0-9]*", t)}
    wider = {w for w in wider if cand in w and w != cand}
    return next(iter(wider)) if len(wider) == 1 else cand


def _find_old(pre: str, vals: dict[str, str]) -> str | None:
    """A쪽 말의 끝에서부터, 그 일에 적힌 글에 들어 있는 가장 긴 구절."""
    words = pre.split()
    if not words:
        return None
    words[-1] = _strip_josa(words[-1])[0]
    texts = [v for k, v in vals.items() if k not in _NO_SWAP]
    for i in range(len(words)):
        cand = " ".join(words[i:])
        if len(_sq(cand)) >= 2 and any(cand in t for t in texts):
            return _whole_word(cand, texts)
    last = words[-1]
    if len(last) == 1 and any(re.search(r"(?<![가-힣A-Za-z0-9])" + re.escape(last) + r"(?:" + "|".join(_JOSA_ALL) + r")?(?=[\s,.]|$)", t) for t in texts):
        return last
    return None


def old_in_acts(case: dict, text: str) -> bool:
    """고쳐 말한 꼴('A라고 했는데 B', 'A가 아니라 B')의 옛 값 A(두 글자 이상)가 어느 일의 값 칸(장소·금액·수단·상대방 등)에
    적힌 값인가. 앞서 한 말을 가리킨 꼴('A라고 했는데 B', 'A에서 B로')이면 값의 종류를 가리키는 낱말('장소·시각')이 없어도
    옛 값이 그 일의 값일 때 혐의사실을 고친 말이다(2026-12-07 감사).
    행위를 적은 글(SENT_KEYS) 속에만 있는 낱말('도박이 아니라 음주')은 값이 아니다: 그 낱말만 바꾸면 글의 뜻이 어긋날 수 있어
    칸 이름을 말했을 때나 달라진 점 질문에서만 바꾼다."""
    sp = _split_contrast(SH.norm(text or ""))
    if not sp or contrast_kind(SH.norm(text or "")) == "nb":
        # 'A가 아니라 B'만으로는 지금 답 안의 설명과 가릴 수 없다: 칸 이름을 함께 말했을 때만 고친다(2026-12-06 규칙, _CUE_RX가 본다)
        return False
    for a in case.get("acts") or []:
        work = _vals(a)
        vals = {k: v for k, v in work.items() if k not in SENT_KEYS}
        old = _find_old(sp[0].strip(), vals) if vals else None
        if old and len(_sq(old)) >= 2:
            return True
        # 꼴로 알 수 있는 값(금액·횟수·시각)은 글 속에 적혀 있어도 값이다('현금 50만원을 받았음'의 50만원)
        for kind in ("amount", "count", "time"):
            said = {t.canon for t in tokens(sp[0], kind) if not t.weak}
            if said and said & {v for _k, v, _t in spots(work, kind)}:
                return True
    return False


def _josa_after(old: str, vals: dict[str, str]) -> str | None:
    for k in SENT_KEYS:
        m = re.search(re.escape(old) + r"(" + "|".join(_JOSA_ALL) + r")(?=[\s,.]|$)", vals.get(k, ""))
        if m:
            return m.group(1)
    return None


def _trim_overlap(new: str, old: str, vals: dict[str, str]) -> str:
    """새 값 끝의 말이 지금 글에서 옛 값 바로 뒤에 이미 있으면 뗀다('탄약고 근무 중' + 지금 글 '위병소 근무 중에' → '탄약고')."""
    ws = new.split()
    for i in range(1, len(ws)):
        tail = " ".join(ws[i:])
        if any(re.search(re.escape(old) + r"\s*" + re.escape(tail), v) for k, v in vals.items() if k not in _NO_SWAP):
            return " ".join(ws[:i])
    return new


def _lead_trim(new: str, old: str, text: str) -> str:
    """새 값 앞머리의 말이 이 글에서 옛 값 바로 앞에 이미 있으면 뗀다('부대 인근 식당'에서 '인근 식당' → '부대 앞 카페' = '부대 앞 카페')."""
    ws = new.split()
    for i in range(len(ws) - 1, 0, -1):
        head = " ".join(ws[:i])
        if re.search(r"(?<![가-힣A-Za-z0-9])" + re.escape(head) + r"\s+" + re.escape(old), text):
            return " ".join(ws[i:])
    return new


def _extend_left(text: str, old: str, new: str) -> str:
    """새 값이 옛 값 앞쪽 낱말부터 다시 말한 꼴이면('부대 인근 식당'의 '식당' → '부대 앞 카페') 옛 값을 그 낱말부터로 넓힌다
    (그대로 바꾸면 '부대 인근 부대 앞 카페'가 된다). 앞 낱말 셋 안에서만."""
    ws = new.split()
    i = text.find(old)
    if len(ws) < 2 or i <= 0:
        return old
    before = text[:i].split()
    for j in range(len(before) - 1, max(len(before) - 4, -1), -1):
        if before[j] == ws[0]:
            start = text.rfind(" ".join(before[j:]), 0, i) if j < len(before) else i
            return text[start:i + len(old)] if start >= 0 else old
    return old


_SIDE = r"(?:(?:왼|오른|양|좌|우|앞|뒤|위|아래|윗|아랫)[가-힣]{0,2}\s+)?"


def _in_sentence(work: dict[str, str], key: str) -> list[str]:
    """값 칸이 비어 있을 때, 행위 글에 적힌 그 요소(부위·수단). 1단계가 '이미 말했는지' 볼 때 쓰는 판별(plan)을 그대로 쓴다."""
    text = work.get("specific") or work.get("content") or ""
    if key == "body_part":
        return list(dict.fromkeys(m.group(0).rstrip("을를") if len(m.group(0)) > 1 else m.group(0)
                                  for m in re.finditer(_SIDE + "(?:" + FR._HAS_BODY.pattern + ")", text)))  # noqa: SLF001
    if key == "means":
        out = []
        for w in text.split():
            base, j = _strip_josa(w.strip(",."))
            if j in ("으로", "로") and FR._HAS_FORCE.search(w):  # noqa: SLF001
                out.append(base)
        return list(dict.fromkeys(out))
    return []


def _set_field(work: dict[str, str], key: str, new: str) -> bool | None:
    """값 칸을 새 값으로. 옛 값이 행위 글에도 적혀 있으면 그 글자도 바꾼다. None: 어느 것을 바꿀지 가릴 수 없다."""
    old = work.get(key)
    if not new or _sq(new) == _sq(old):
        return False
    if key == "circumstance":
        work[key] = new
        return True
    if not old and key in ("body_part", "means"):
        found = _in_sentence(work, key)
        if len(found) > 1:
            return None
        if found:
            if _sq(found[0]) == _sq(new):
                return False
            for k in SENT_KEYS:
                if found[0] in work.get(k, ""):
                    work[k] = swap(work[k], found[0], new)
            return True
    if old:
        for k in list(work):
            if k not in _NO_SWAP and k != key and old in work[k]:
                work[k] = swap(work[k], old, new)
    work[key] = new
    return True


def _np_like(value: str, key: str) -> bool:
    """칸에 넣을 값의 꼴: 짧은 이름 구절(목적어·서술이 딸린 말은 값이 아니다). 동기는 마디라 제한하지 않는다."""
    if _SAME_WORD.match(_sq(value)):  # '장소도 그대로입니다'의 '그대로'는 값이 아니라 바뀌지 않았다는 말
        return False
    if key == "circumstance":
        return 2 <= len(_sq(value)) <= 80
    if not value or len(value) > 40 or len(_sq(value)) < (1 if key == "body_part" else 2):
        return False
    ws = value.split()
    return not any(_strip_josa(w)[1] in ("을", "를", "에게", "한테") or (i < len(ws) - 1 and _strip_josa(w)[1] in ("이", "가", "은", "는"))
                   for i, w in enumerate(ws))


def _person_like(value: str) -> bool:
    """사람을 가리키는 값의 꼴: 계급이 들었거나('박가상 일병') 비식별 표기('피해자 B')."""
    return any(_ranks.is_rank(w) for w in value.split()) or bool(re.fullmatch(r"(?:피해자|목격자|참고인)\s*[A-Z가-힣]", value.strip()))


def _cue_value(rest: str, key: str) -> str | None:
    """칸 이름 뒤의 말에서 새 값: '…는 ○○였습니다', '…가 ○○(으)로 확인됐습니다' 꼴일 때만."""
    rest = re.sub(r"^(?:사실은|실제로는|실제는|알고\s*보니|확인해\s*보니|조사해\s*보니)\s*", "", rest.strip())
    m = _SAID_END.search(rest)
    if not m:
        return None
    seg = m.group(0).lstrip()
    if seg.startswith("였") and (not rest[: m.start()] or _closed(rest[: m.start()].rstrip()[-1:]) or rest[: m.start()].rstrip().endswith(("하", "되"))):
        return None                                  # 받침 뒤의 '였'·'하였'·'되였'은 이름+이다가 아니라 용언의 과거('붙였습니다')
    val = rest[: m.start()].strip(" .,!~…")
    if key == "circumstance":
        val = re.sub(r"(?:가|는|도|요)$", "", val) if _CAUSE_END.search(val) and not val.endswith(("니까", "려고")) else val
    return val if _np_like(val, key) else None


def _swap_everywhere(work: dict[str, str], old: str, new: str) -> bool:
    """옛 값이 적힌 모든 칸에서 그 글자를 새 값으로 바꾼다."""
    changed = False
    for k in list(work):
        if k not in _NO_SWAP and old in work[k]:
            o_k = _extend_left(work[k], old, new)
            nv = swap(work[k], o_k, new if o_k != old else _lead_trim(new, old, work[k]))
            changed = changed or nv != work[k]
            work[k] = nv
    return changed


def _cause_claim(post: str, work: dict[str, str]) -> bool | None:
    """이유를 고쳐 말한 꼴('말을 안 들어서가 아니라 청소를 안 해서')의 뒤쪽을 동기로."""
    ws = post.split()
    cut = next((i for i, w in enumerate(ws) if _CAUSE_END.search(w.strip(" .,!~"))), None)
    if cut is not None:
        reason = " ".join(ws[: cut + 1]).strip(" .,!~")
        return _set_field(work, "circumstance", reason if reason.endswith(("니까", "려고")) else re.sub(r"(?:가|는|도|요)$", "", reason))
    new = new_value(post, clause=True)
    return _set_field(work, "circumstance", new) if _CAUSE_END.search(new) else None


def _contrast_claim(sp, work: dict[str, str], key: str | None, cue_end: int, weak: bool) -> bool | None:
    """'A가 아니라 B' 꼴의 글 값."""
    pre, post, _pos = sp
    whole_pre = pre
    if key and cue_end <= len(pre):
        pre = pre[cue_end:]
    post = (SH.clauses(post) or [post])[0]
    old = _find_old(pre.strip(), work)
    wide = _find_old(whole_pre.strip(), work)   # 칸 이름이 옛 값의 일부일 때('피해자가 피해자 A가 아니라')
    if wide and len(wide) > len(old or ""):
        old = wide
    if old:
        new = _trim_overlap(new_value(post, _josa_after(old, work)), old, work)
        if not new or len(new) > 60 or _sq(new) == _sq(old):
            return False
        if _NOT_A_VALUE.search(new):  # '…라고 돼 있는데 누가 줬는지는 특정이 안 돼요': 새 값이 아니라 확인되지 않았다는 말
            return None
        return _swap_everywhere(work, old, new)
    if key and key not in _KIND_OF_KEY:
        new = new_value(post, clause=key == "circumstance")
        if any(tokens(new, k, "2000-01-01" if k == "date" else None) for k in ("date", "time")):
            return None                         # 글 칸에 날짜·시각을 넣지 않는다
        if weak and not (key == "target" and _person_like(new)):
            return None
        return _set_field(work, key, new) if _np_like(new, key) else None
    return _cause_claim(post, work) if _CAUSE_END.search(pre.strip()) else None


def _text_claim(sent: str, work: dict[str, str], cue: tuple[str, int, bool] | None) -> bool | None:
    """글로 된 값(장소·부위·수단·상대방·동기·낱말): 옛 값을 말했으면 그 글자를, 칸 이름을 말했으면 그 칸을 고친다.
    None: 고쳐 말한 꼴인데 어디를 고칠지 가릴 수 없다."""
    key, cue_end, weak = cue if cue else (None, 0, False)
    sp = _split_contrast(sent)
    if sp:
        return _contrast_claim(sp, work, key, cue_end, weak)
    if key and key not in _KIND_OF_KEY:
        new = _cue_value(sent[cue_end:], key)
        if new and weak and not (key == "target" and _person_like(new)):
            return False
        return _set_field(work, key, new) if new else False
    return False


_NUMERIC = ("time", "date", "count", "amount")


def _has(sent: str, kind: str) -> bool:
    return bool(tokens(sent, kind, "2000-01-01" if kind == "date" else None))


@dataclass(slots=True)
class _Page:
    """읽는 동안의 혐의사실: 일마다 칸 값(고치면 바로 바뀐다)과 결과."""
    case: dict
    acts: list
    works: dict
    out: Read


def _read_units(text: str, n: int | None) -> list[tuple[int | None, str, bool]]:
    """말을 고침 하나씩의 마디로 나눈다: (몇 번째 일, 마디, 다른 칸의 날짜를 말하는가)."""
    # 흔한 오타('이엇음')를 고치고, 조사 바로 뒤에 붙은 숫자는 띄운다('장소가2생활관이아니고' → '장소가 2생활관이아니고')
    text = re.sub(r"(?<=[가-힣])(?<=이|가|은|는|을|를|도|로|에|의|과|와|서)(?=\d)", " ", SH.norm(text))
    units = []
    for raw in SH.sentences(text):
        whole = _LEAD.sub("", raw.strip()).strip()
        sn0 = _nth(whole) or n
        other = bool(OTHER_DT.search(whole))     # 다른 칸의 날짜('…신청일을 12월 4일로 잘못 적었는데 12월 3일로 고쳐 주세요')
        units += [(sn0, _LEAD.sub("", u.strip()).strip(), other) for u in _units(whole)]
    return units


def _holders(pg: _Page, kind: str, sent: str, sn: int | None) -> list | None:
    """이 값을 고칠 수 있는 일의 id."""
    acts, works = pg.acts, pg.works
    # 지금 값과 같은 값을 말했으면 그 값이 적힌 일
    holders = [a["id"] for a in acts if any(t.canon in {c for _k, c, _t in spots(works[a["id"]], kind)}
                                           for t in tokens(sent, kind, _base_date(works[a["id"]])))]
    if not holders and sn is None:
        # 고칠 수 있는 일만: 금액은 금액이 적힌 일, 이탈 시작·종료를 가리킨 시각은 그 칸이 있는 일
        edges = {_edge(sent, t) for t in tokens(sent, "time")} - {None} if kind == "time" else set()
        if edges:
            holders = [a["id"] for a in acts if all(works[a["id"]].get(k) for k in edges)]
        elif kind in ("amount", "count"):
            holders = [a["id"] for a in acts if spots(works[a["id"]], kind)] or None
    return holders


def _read_values(pg: _Page, sent: str, sn: int | None, other: bool, cues: list, marker: int | None) -> tuple[bool, bool]:
    """마디 속 시각·날짜·횟수·금액으로 고친다. 돌려줌: (고쳤거나 이미 같은가, 물어야 하는가)."""
    case, acts, works, out = pg.case, pg.acts, pg.works, pg.out
    done = asked = False
    ok_time: set[int] = set()
    for kind in _NUMERIC:
        if not _has(sent, kind):
            continue
        if other and kind in ("date", "time"):
            continue
        holders = _holders(pg, kind, sent, sn)
        act = _pick_act(acts, works, sn, sent, holders)
        if act is None:
            # 어느 일인지 모른다: 한 일을 골라 읽어 보고, 새 값을 말한 꼴이면 묻는다
            probe = dict(works[acts[0]["id"]])
            ok, ask, _ = _typed_claim(kind, sent, probe, marker, case, acts[0], cues, ok_time)
            if (ok and ok != "same") or ask:
                out.said, out.ask, out.kind, asked = True, "act", kind, True
            continue
        ok, ask, pos = _typed_claim(kind, sent, works[act["id"]], marker, case, act, cues, ok_time)
        if ok == "same":
            out.said = out.same = done = True
            continue
        if ok and kind == "time":
            ok_time = pos
        done = done or ok
        if ok:
            out.said = True
        elif ask:
            out.said, asked = True, True
            out.ask, out.kind = out.ask or "spot", out.kind or kind
    return done, asked


def _read_words(pg: _Page, sent: str, sn: int | None, cues: list, sp) -> None:
    """마디 속 글로 된 값(장소·부위·수단·상대방·동기)으로 고친다."""
    acts, works, out = pg.acts, pg.works, pg.out
    # 글로 된 값: 칸 이름(첫 번째)과 고쳐 말한 꼴
    # 칸 이름: 고쳐 말한 꼴이면 그 앞의 마지막 이름, 아니면 뒤에 값을 말한 꼴('…는 ○○였습니다')이 오는 첫 이름
    named = [(key, e, any(sent[s_: e].startswith(w) for w in _WEAK_CUES)) for s_, e, key in cues if key not in _KIND_OF_KEY]
    if sp:
        cue = next((c for c in reversed(named) if c[1] <= len(sp[0])), None)
    else:
        cue = next((c for c in named if _cue_value(sent[c[1]:], c[0])), None)
    holders = None
    if sp:
        pre = sp[0][cue[1]:] if cue and cue[1] <= len(sp[0]) else sp[0]
        holders = [a["id"] for a in acts if _find_old(pre.strip(), works[a["id"]])]
    # 어느 일인지는 새 값 앞의 말로 가린다(새 값의 낱말이 다른 일의 장소 등과 겹쳐도 그 일로 가지 않게)
    ctx = sp[0] if sp else sent[: cue[1]] if cue else sent
    act = _pick_act(acts, works, sn, ctx, holders)
    if act is None:
        if sp or (cue and not cue[2]):
            out.said, out.ask = True, out.ask or "act"
        return
    if cue and not works[act["id"]].get(cue[0]) and cue[0] not in FR.frame_keys(act):
        cue = None  # 이 일에 없는 요소의 칸('폭행' 사건의 '거리'): 그 칸의 값으로 넣지 않는다(2026-12-07 감사)
    got = _text_claim(sent, works[act["id"]], cue)
    if got:
        out.said = True
    elif got is None:
        out.said, out.ask = True, out.ask or "spot"


def read(case: dict, text: str, n: int | None = None) -> Read:
    """달라진 점을 말한 답 → 혐의사실에서 고칠 항목."""
    acts = [a for a in case.get("acts") or [] if _vals(a)]
    out = Read()
    if not acts or not (text or "").strip():
        return out
    works = {a["id"]: _vals(a) for a in acts}
    orig = {a["id"]: dict(works[a["id"]]) for a in acts}
    pg = _Page(case, acts, works, out)
    for sn, sent, other in _read_units(text, n):
        if not sent or SH.conjecture(sent):
            continue                              # 짐작·가능성으로 말한 값('70만원일 수도 있어요')은 고치지 않는다(2026-12-07 감사)
        sn = _nth(sent) or sn
        if other and (_has(sent, "date") or _has(sent, "time")):
            continue                              # 다른 칸의 날짜·시각을 고친 말: 혐의사실 해석기는 건드리지 않는다
        cues = [(m.start(), m.end(), CUES[m.group(1)]) for m in _CUE_RX.finditer(sent)]
        sp = _split_contrast(sent)
        marker = sp[2] if sp else None
        done, asked = _read_values(pg, sent, sn, other, cues, marker)
        if asked:
            continue
        # 견주어 말한 옛 값이 글로 된 값이면('손바닥이 아니라 주먹으로 3회') 수를 고친 뒤에도 글 값을 고친다
        if done and not (sp and not any(_has(sp[0], k) for k in _NUMERIC)):
            continue
        _read_words(pg, sent, sn, cues, sp)
    for a in acts:
        w, o = works[a["id"]], orig[a["id"]]
        for k in w:
            if w[k] != o.get(k):
                out.items.append({"path": f"/acts/{a['id']}/{k}", "value": w[k], "knowledge_state": "known"})
    return out


_ORD = {"첫": 1, "두": 2, "세": 3, "네": 4, "다섯": 5}
_NTH = re.compile(r"(첫|두|세|네|다섯|\d)\s*번째\s*(?:일|행위|건|사실)?")


def _nth(text: str) -> int | None:
    """말이 가리킨 일의 번호. 뺐거나 그대로라고 한 일은 건너뛴다('두 번째 일 말고 첫 번째 일', '첫 번째는 그대로고 두 번째 …')."""
    for m in _NTH.finditer(text or ""):
        if EY.rejected_after(text, m.end()) or EY.unchanged_after(text, m.end()):
            continue
        return int(m.group(1)) if m.group(1).isdigit() else _ORD[m.group(1)]
    return None
