"""AI가 고른 새 구절의 낱말이 담당자 말에 있는가(한글 수·12시간 시각·활용형까지)."""
from __future__ import annotations

import re

from . import shape as SH
from .revise_values import _sino
from . import revise_values


_JOSA = re.compile(r"(에게서|으로부터|로부터|에게|한테|에서|으로|까지|부터|이랑|랑|하고|을|를|이|가|은|는|의|와|과|로|에|도|만)$")
_NUM_KO = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9, "열": 10,
           "하나": 1, "둘": 2, "셋": 3, "넷": 4}
_NUM_KO_RX = re.compile(r"(?<![가-힣])(" + "|".join(sorted(_NUM_KO, key=len, reverse=True)) + r")\s*(?=[번회차명개대잔장건시])")
# 담당자의 말투가 그대로 들어간 꼴: 결정·약속('…걸로 하겠습니다'), 전해 들은 말끝('…답니다·…더라고요·…래요')
_SPEECH = re.compile(r"(?:겠습니다|하겠|할게요|걸로|것으로\s*하)|(?:답니다|" + SH.REMARK + r"요|대요|래요|랍니다|네요|슴다|음다|습죠)\s*$")
_REPORTED = re.compile(r"진술|주장|변명|(?:라고|다고)\s*(?:함|했|하|말)")


def _said_speech(new: str, said: str) -> bool:
    """새 구절의 '…라고/다고 했' 꼴이 담당자 말에도 같은 꼴('…라고 했대요')로 있다(진술·주장·변명 낱말은 제외)."""
    if re.search(r"진술|주장|변명", new):
        return False
    m = re.search(r"(라고|다고)\s*(?:함|했|하|말)", new)
    return bool(m) and bool(re.search(m.group(1) + r"\s*(?:했|하|말|해|시켰|지시)", said))


_DATETIME = re.compile(r"\d+\s*(?:년|월|일(?!병)|시)|\d{1,2}:\d{2}|\d{4}-\d{2}-\d{2}")  # '10분'만은 걸린 시간(기간)이지 시각이 아니다
_DATE = re.compile(r"\d+\s*(?:년|월|일(?!병))|\d{4}-\d{2}-\d{2}|\d{1,2}\.\s*\d{1,2}\.")   # 날짜는 AI가 고치지 않는다(연도·날짜 짐작 금지)
TIME_KEYS = ("time_text", "leave_from", "leave_to")
_COPULA_END = re.compile(r"(?<=[가-힣)\]])\s*(?:이었|였)(?:습니다|어요|음|대요|답니다)$")
_PERIOD_SAID = re.compile(r"오전|오후|새벽|아침|낮|저녁|밤")
_SINO_RX = re.compile(r"(?<![가-힣])([일이삼사오육칠팔구]?(?:백|십)(?:[일이삼사오육칠팔구]?십)?[일이삼사오육칠팔구]?)(?=만|천|원|이|은|는|을|가|에|으로|로|[^가-힣]|$)")


def _numbers(text: str) -> set[str]:
    nums = set(re.findall(r"\d+", text or ""))
    nums |= {str(_NUM_KO[m]) for m in _NUM_KO_RX.findall(text or "")}
    for m in _SINO_RX.findall(text or ""):  # 끝의 '이'는 수('오십이')일 수도 조사('오십이 아니고')일 수도 있어 둘 다 둔다
        nums |= {str(v) for v in (_sino(m), _sino(m[:-1]) if m.endswith("이") else None) if v}
    return nums


def _words(text: str) -> list[str]:
    """내용 낱말(조사를 뗌, 조사만 남은 낱말 'A와'의 '와'는 뺌)."""
    return [x for x in (_JOSA.sub("", w) for w in re.findall(r"[가-힣]+", text or "")) if x]


_LINK = {"및", "그리고", "또는", "등", "함께", "같이", "도",
         "후", "뒤", "다음", "때", "중", "동안", "이후", "직후"}  # 구절을 잇는 말·앞뒤를 잇는 의존 명사(내용이 아님)


def _glued(text: str) -> str:
    """따옴표·숫자·괄호 바로 뒤에 붙은 한글(''이 새끼야'라고'의 '라고', '10분간'의 '간')은 앞말에 붙은 조사·단위라
    낱말로 세지 않도록 지운다(숫자는 따로 검사)."""
    return re.sub(r"(?<=[\'\"’”)\]0-9])[가-힣]+", "", text or "")


def _noun_of_said(w: str, said_words: list[str]) -> bool:
    """기록체 명사형 한 글자('씀'·'줌'·'봄'·'함': 받침 ㅁ)는 담당자 말의 지난 일 동사('썼다고'·'줬대요')와 첫소리가 같으면
    그 동사의 기록체다(새 내용이 아님)."""
    if len(w) != 1 or not ("가" <= w <= "힣") or (ord(w) - 0xAC00) % 28 != 16:
        return False
    cho = (ord(w) - 0xAC00) // 588
    return any(x and "가" <= x[0] <= "힣" and (ord(x[0]) - 0xAC00) // 588 == cho and (ord(x[0]) - 0xAC00) % 28 == 20
               for x in said_words)


# 어미로 쓰이는 음절(어간 뒤에 붙는 것만 허용하려고 씀 — 사전이 아니라 문법 범주)과 어미가 만드는 받침(ㄴ·ㄹ·ㅁ·ㅆ)
_END_SYL = set("다고며여아어서니나면지게음함됨임았었였했겠는은을던기요냐자라러려으습까죠네데대래세시셨도록")
_END_JONG = {4, 8, 16, 20}


def _cv(ch: str) -> tuple[int, int]:
    """음절의 첫소리·가운뎃소리(받침 무시): '가'와 '갔'은 같다(줄어든 과거형)."""
    c = ord(ch) - 0xAC00
    return (c // 588, (c // 28) % 21) if 0 <= c < 11172 else (-1, -1)


def _jamo(ch: str) -> tuple[int, int, int] | None:
    c = ord(ch) - 0xAC00
    return (c // 588, (c // 28) % 21, c % 28) if 0 <= c < 11172 else None


def _inflected(x: str, w: str) -> bool:
    """AI 낱말 w가 말·기록 낱말 x의 활용·파생 꼴인지(2026-12-16: 예전에는 첫 글자만 같으면 통과해 '가방'→'가족'·'주걱'→'주먹'도 통과).
    첫 음절은 같거나 받침만 달라야 하고(갔↔가), 같은 앞부분 뒤의 w는 ① 모두 어미 음절이거나 ② 어간 끝 음절이 어미와 줄어든 꼴
    (첫소리가 같은 음절 + 어미 음절: 리↔렸·키↔켰·리↔린; 한 음절로 끝나면 어미 받침이고 말 쪽은 받침 없음·ㅆ 또는 모음이 달라야 함 — '방'↔'발'은 다른 낱말)
    ③ 말의 낱말 전체 뒤에 한 음절(‘욕’ → ‘욕설’)."""
    if not x or len(w) < 2:
        return False
    a, b = _jamo(x[0]), _jamo(w[0])
    if a is None or b is None or a[:2] != b[:2]:
        return False
    p = 1
    while p < len(x) and p < len(w) and x[p] == w[p]:
        p += 1
    rest = w[p:]
    if not rest or all(ch in _END_SYL for ch in rest):
        return True
    if p < len(x):
        xs, ws = _jamo(x[p]), _jamo(rest[0])
        if xs and ws and xs[0] == ws[0] and all(ch in _END_SYL for ch in rest[1:]):
            return bool(rest[1:]) or (ws[2] in _END_JONG and (xs[2] in (0, 20) or xs[1] != ws[1]))
        return False
    return len(rest) == 1


def _from_said(new: str, old: str, said: str, record: str = "") -> str | None:
    """'새' 구절이 담당자 말·기록(원래 구절이 든 일)에서 온 것인지. 아니면 걸린 낱말(지어낸 내용은 받지 않는다)."""
    old = old + " " + record
    if not _numbers(new) <= (_numbers(said) | _numbers(old)):
        return "숫자"
    for tok in re.findall(r"[A-Za-z]+", new):
        if tok not in said and tok not in old:
            return tok
    said_words = re.findall(r"[가-힣]+", said)
    said_stems = said_words + _words(said)  # 조사를 뗀 꼴도('욕도' → '욕')
    old_words = set(_words(old)) | set(re.findall(r"[가-힣]+", old))
    for w in _words(_glued(new)):
        if w in _LINK or w in old_words or w in said or (len(w) >= 2 and w[:2] in said):
            continue
        if _noun_of_said(w, said_words):
            continue
        if len(w) == 1:  # 한 글자 낱말은 그대로 있어야 한다('이는'의 '이')
            return w
        # 활용형·파생: 말의 낱말과 첫 음절이 같거나 받침만 다른 낱말('밀친' → '밀쳤어요', '갔다가' → '가고'),
        # 기록의 낱말과 첫 음절이 같은 낱말(기록의 '때렸어요' → '때리고') — 그중 어간 뒤가 어미 꼴인 것만(2026-12-16: 첫 글자만 같은
        # '가방'→'가족'·'주걱'→'주먹'을 막음. 예전에 거부하던 것은 새로 받지 않는다: 조이기만 함, 실측에서 넓히면 나빠졌다)
        loose = any(len(x) >= 2 and (x[:1] == w[:1] or _cv(x[0]) == _cv(w[0])) for x in said_words) \
            or any(len(x) >= 2 and x[:1] == w[:1] for x in old_words)
        linking = w[0] in "이그저" and w[1:] in _LINK  # 지시어 + 잇는 말('이때'·'그 후'): 내용 낱말이 아님
        if loose and (linking or any(_inflected(x, w) for x in said_stems) or any(_inflected(x, w) for x in old_words)):
            continue
        return w
    return None


_SINO_MIN = re.compile(r"(?<=시)(\s*)((?:[이삼사오]?십)?[일이삼사오육칠팔구]?)\s*분")


def _sino_said(text: str) -> str:
    """담당자 말의 한자어 수를 숫자로: 금액('칠십만 원')과 시각의 분('세시 십분' → '세시 10분')."""
    def mins(m: re.Match) -> str:
        v = _sino(m.group(2)) if m.group(2) else None
        return f"{m.group(1)}{v}분" if v is not None and 0 < v < 60 else m.group(0)
    return _SINO_MIN.sub(mins, revise_values.sino_digits(text))


def _canon_times(text: str) -> list[str]:
    return [c for c in (revise_values.time_of(m.group(0)) for m in revise_values.TIME.finditer(text or "")) if c]


def _no_time(text: str) -> str:
    return revise_values.TIME.sub(" ", text or "")


_COUNT_KO = re.compile(r"(?<![가-힣])(" + "|".join(sorted(_NUM_KO, key=len, reverse=True)) + r")\s*(?:대|번|차례)(?![가-힣])")
