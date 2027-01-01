"""4단계 '달라진 점'을 AI가 읽는다(2026-12-13 사용자 지시: 규칙이 읽지 못한 말에 같은 문구로만 되묻지 않게).

규칙(`revise.read`·엔진의 꼴 규칙)이 고칠 곳을 찾지 못한 말만 A.X에게 보인다. AI는 지금 행위 기록과 담당자의 말을 보고
판단 하나와 고칠 구절을 낸다. **반영은 코드가 검증한 것만**:
- '원래' 구절이 그 일의 기록에 글자 그대로 있어야 한다(띄어쓰기 차이만 허용).
- '새' 구절의 낱말은 담당자의 말이나 '원래' 구절에서 온 것이어야 한다(낱말 첫 음절이 담당자 말의 낱말 첫머리에 있음),
  숫자는 담당자 말·원래 구절에 있는 수(한글 수 '세 번'은 3)만.
- 날짜·시각은 AI로 고치지 않는다(일시 칸과 어긋나지 않게 규칙 경로가 맡음).
검증에 걸리거나 AI가 무엇을 고칠지 모르겠다고 하면 저장하지 않는다. 그때도 같은 문구로 되묻지 않고 그 말에 맞는 응답을 한다
(어느 구절을 찾지 못했는지, 새 행위로 보이는지, AI가 만든 구체적인 되물음).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

from . import shape as SH
from . import trace as TR

# 고칠 수 있는 행위 칸(사실 서술 칸). 날짜·시각·건명·의무 근거·AI 표시 칸은 건드리지 않는다.
TEXT_KEYS = ("content", "specific", "act_sentence", "location", "target", "count_text", "means", "amount",
             "circumstance", "on_duty", "title")
ANCHOR_KEYS = ("content", "specific", "act_sentence", "location", "target", "circumstance", "means", "amount")

SYSTEM = """너는 군 징계 사건의 혐의사실 기록을 조사 결과에 맞게 고치는 일을 돕는다.
담당자가 "조사해 보니 처음 말씀과 달라진 점이 있나요?"에 답한 말과 지금 기록을 보고 판단한다.

판단(하나):
- 고침: 기록의 어떤 구절을 바꾸거나, 더하거나, 빼면 된다.
- 없음: 달라진 점이 없다.
- 새행위: 기록에 없는 별도의 행위(다른 날·다른 일)를 더 말한다.
- 불명: 말만으로는 무엇을 어떻게 고칠지 알 수 없다.
- 확인중: 어떤 사실이 아직 확인되지 않았거나 확인하는 중이라 고칠지 정하지 않았다(가능성·짐작으로만 말함). 확인되지 않았다며 빼라고 하면 확인중이 아니라 고침(빼기)이다.
- 보류: 나중에 답하겠다는 말이다.
- 모름: 달라진 점이 있는지 아직 모른다고만 했다.
- 질문: 프로그램에 묻는 말이다.
- 경과: 혐의자가 한 일이 아니라 조사·처리의 경과(수사기관·군사경찰 통보, 보고, 진술을 받음, 조사 일정)나 혐의사실과 관계없는 말이다. 혐의사실은 고치지 않는다. 달라진 점이 없다는 뜻도 아니다.

고침이면 "고칠것" 목록에 {"일": 번호, "원래": "...", "새": "..."}를 넣는다.
- 원래: 기록에 있는 구절을 글자 그대로 짧게(바뀌는 낱말과 그 앞뒤 낱말 하나 정도).
- 새: 그 자리에 들어갈 구절. 담당자가 말한 낱말을 쓰고 기록의 문체(조사·끝맺음)에 맞춘다. 담당자의 말투('~하겠습니다', '~래요')는 쓰지 않고, 횟수는 '1회'처럼 쓴다. 말하지 않은 내용을 지어내지 않는다.
- 더할 때는 원래에 붙일 자리의 구절을, 새에 그 구절과 더할 말을 함께 쓴다.
- 담당자가 빼라고 하거나 사실이 아니라고·확인되지 않았다고 한 구절은 원래에 그 구절을 쓰고 새는 비워 둔다("새": "").
- '다른 장소'처럼 무엇으로 바뀌었는지 말하지 않았으면 고침이 아니라 불명이다.
- 시각이 달라졌으면 원래에 기록의 시각 구절을, 새에 바뀐 시각을 기록과 같은 꼴(24시간, 예: '13시 30분경')로 쓴다. 날짜는 고치지 않는다.
- 일이 여럿인데 어느 일인지 말에서 알 수 없으면 고침이 아니라 불명이다.
불명·새행위면 "물음"에 담당자에게 되물을 질문 한 문장을 쓴다(그 말에 맞게, 무엇을 알려 주면 되는지 구체적으로).

보기(다른 사건):
기록: 1. 내용: 2026년 5월 2일 23시경 부대 앞 도로에서 술에 취한 상태로 승용차를 운전했음
담당자 말: 승용차가 아니라 회사 트럭이었대요
답: {"판단": "고침", "고칠것": [{"일": 1, "원래": "승용차를", "새": "회사 트럭을"}], "물음": ""}
담당자 말: 혈중알코올농도 말고도 좀 다른 게 있어요
답: {"판단": "불명", "고칠것": [], "물음": "어느 부분이 달라졌나요? 운전한 차량이나 장소처럼 바뀐 내용을 알려 주세요."}
담당자 말: 운전한 건 11시가 아니라 10시 반부터였대요
답: {"판단": "고침", "고칠것": [{"일": 1, "원래": "23시경", "새": "22시 30분경"}], "물음": ""}
담당자 말: 차종이 트럭이었을 수도 있는데 아직 확인하는 중이에요
답: {"판단": "확인중", "고칠것": [], "물음": ""}
담당자 말: 부대 앞 도로라는 건 확인이 안 됐대요, 빼 주세요
답: {"판단": "고침", "고칠것": [{"일": 1, "원래": "부대 앞 도로에서", "새": ""}], "물음": ""}

설명 없이 JSON 하나만 출력한다: {"판단": "...", "고칠것": [...], "물음": "..."}"""

KINDS = ("고침", "없음", "새행위", "불명", "확인중", "보류", "모름", "질문", "경과")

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


@dataclass
class Reading:
    kind: str = "불명"
    edits: list[dict] = field(default_factory=list)   # 검증을 통과한 고칠 것: {"act": act dict, "old": str, "new": str}
    refused: list[str] = field(default_factory=list)  # 검증에 걸린 까닭(사람에게 보일 말)
    ask: str = ""                                     # AI가 만든 되물음(검사 통과한 것만)
    hint: str = ""                                    # 다시 물을 때 AI에게 알려 줄 까닭(문체)
    unsure: bool = False                              # 말 전체가 가능성·확인 전 꼴이라 고침을 받지 않았다


Asker = Callable[[str], "dict | None"]


def _squash(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def _val(fields: dict, key: str) -> str:
    v = fields.get(key)
    if isinstance(v, dict):
        v = v.get("value")
    return v if isinstance(v, str) else ""


def record_lines(acts: list[dict]) -> str:
    """AI에게 보이는 기록: 일마다 내용·동기."""
    out = []
    for a in acts:
        f = a["fields"]
        line = f"{a['position']}. 내용: {_val(f, 'act_sentence') or _val(f, 'content')}"  # 직접 고친 문장이 있으면 그 글이 문서에 쓰인다
        for key, name in (("location", "장소"), ("target", "상대방"), ("means", "수단"), ("amount", "금액"), ("circumstance", "동기"),
                          ("leave_from", "이탈 시작(나간 때)"), ("leave_to", "이탈 종료(복귀한 때)")):
            if _val(f, key):
                line += f" / {name}: {_val(f, key)}"
        out.append(line)
    return "\n".join(out)


_SINO = {"일": 1, "이": 2, "삼": 3, "사": 4, "오": 5, "육": 6, "칠": 7, "팔": 8, "구": 9}
_SINO_RX = re.compile(r"(?<![가-힣])([일이삼사오육칠팔구]?(?:백|십)(?:[일이삼사오육칠팔구]?십)?[일이삼사오육칠팔구]?)(?=만|천|원|이|은|는|을|가|에|으로|로|[^가-힣]|$)")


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


# 빼라는 말·사실이 아니라는 말('빼 주세요', '사실이 아니래요', '확인 안 됐어요', '근거가 없어요', '특정이 안 돼요')
_DROP = re.compile(r"빼|뺍|지우|지워|삭제|사실이\s*아니|사실\s*아님|확인(?:이)?\s*안\s*(?:됐|되|돼)|확인되지\s*않|근거(?:가)?\s*없|특정(?:이)?\s*안|특정되지|모르는\s*걸로|없던\s*걸로|아니었")
_VAGUE = re.compile(r"^(?:다른|다르|달라|달랐|바뀐|바뀌|바꼈|틀린|틀리|딴|그|그런|어떤|무슨|어디|뭔가|이상한)")


_WHOLE_KEYS = ("location", "target", "means", "amount", "circumstance")


def _whole_value(act: dict, old: str) -> str:
    """빼는 구절이 짧은 칸 값의 일부이면('부대 인근 식당'의 '식당') 그 칸 값 전체를 뺀다(남은 '부대 인근'이 문장에 붙지 않게)."""
    core = _squash(_JOSA.sub("", old))
    for k in _WHOLE_KEYS:
        v = _val(act["fields"], k)
        if v and core and core in _squash(v) and core != _squash(v):
            return v
    return old


_ACT_TAIL = re.compile(r"(?:했|였|렸|쳤|웠|었|았|졌)(?:음|다|어요|습니다|대요|대)|하였다|함$|음$|(?:하|리|치)(?:며|면서)")


def _motive_only(act: dict, old: str) -> bool:
    """고칠 구절이 동기(circumstance) 칸에만 있다."""
    keys = {k for k in ANCHOR_KEYS if _squash(old) in _squash(_val(act["fields"], k))}
    # 만든 문장 칸(specific·act_sentence)은 동기를 함께 담으므로 보지 않는다: 동기 칸에 있고 행위 내용에는 없으면 동기 구절
    return "circumstance" in keys and "content" not in keys


_NEG = re.compile(r"지\s*않|지\s*못|아니|아님|아닙|않았|없었|없음|안\s*(?:했|하|갔|받)")
_VALUE_KEYS = ("amount", "count_text", "time_text", "leave_from", "leave_to")


def _noun_field(act: dict, old: str) -> bool:
    """고칠 구절이 행위 내용·동기 같은 문장 칸이 아니라 이름 칸(장소·상대방·수단·금액 등)의 값 전체다."""
    return any(_squash(_val(act["fields"], k)) == _squash(old) for k in act["fields"]
               if k not in ("content", "specific", "act_sentence", "title", "circumstance", "duty_basis", "charge_category"))


def _negates(old: str, new: str) -> bool:
    """새 구절이 원래 구절의 낱말을 가져와 부정한 꼴(원래 구절에는 부정이 없음)."""
    last = new.split()[-1]  # 부정이 마지막 낱말에 있어야 한다('근무하지 않았음'); '…하지 않았다는 이유로'는 이유를 고친 말
    if _NEG.search(old) or not _NEG.search(last + " ") and not (len(new.split()) > 1 and re.fullmatch(r"(?:않|없|아니)\S*", last)):
        return False
    ow = {w[:2] for w in _words(old) if len(w) >= 2}
    return any(w[:2] in ow for w in _words(new) if len(w) >= 2)


def _appends_value(act: dict, old: str, new: str) -> bool:
    """값 칸의 값 그대로 뒤에 다른 값을 덧붙였다('30만 원' → '30만 원 + 10만 원')."""
    o, n = _squash(old), _squash(new)
    return any(_squash(_val(act["fields"], k)) == o for k in _VALUE_KEYS) and n.startswith(o) and len(n) > len(o) + 1


def _adds_act(old: str, new: str) -> bool:
    """새 구절이 옛 구절의 앞부분(동기)을 그대로 두고 그 뒤에 행위 서술을 붙인 꼴
    ('…이유로' → '…이유로 욕설을 했음', '…이유로 그랬대' → '…이유로 때리면서 욕설을 했대요')."""
    o, n = _squash(old), _squash(new)
    p = 0
    while p < min(len(o), len(n)) and o[p] == n[p]:
        p += 1
    if p < max(4, len(o) // 2):  # 동기의 앞부분을 그대로 두지 않았다 → 동기 자체를 고친 말
        return False
    extra, rest = n[p:], o[p:]
    return len(extra) > len(rest) + 2 and bool(_ACT_TAIL.search(extra))


def _retime_text(text: str, a_t: str, b_t: str) -> str:
    """글 속의 시각 a_t(어떤 꼴이든: '14시경'·'14:00')를 같은 꼴의 b_t로."""
    from . import revise as RV  # noqa: PLC0415

    def sub(m: re.Match) -> str:
        if RV.time_of(m.group(0)) != a_t:
            return m.group(0)
        if ":" in m.group(0):
            return b_t
        h, mi = int(b_t[:2]), int(b_t[3:])
        return f"{h}시" + (f" {mi}분" if mi else "")
    return RV.TIME.sub(sub, text)


def _record_times(text: str, canons: list[str]) -> str:
    """글 속 시각 가운데 검증된 새 시각(canons, 24시간 'HH:MM')을 기록 꼴 'H시 M분경'으로 쓴다."""
    from . import revise as RV  # noqa: PLC0415

    def sub(m: re.Match) -> str:
        c = RV.time_of(m.group(0))
        hit = next((b for b in canons if c in (b, RV._pm(b)) or RV._pm(c) == b), None)  # noqa: SLF001
        if hit is None or ":" in m.group(0):
            return m.group(0)
        h, mi = int(hit[:2]), int(hit[3:])
        return f"{h}시" + (f" {mi}분" if mi else "") + "경"
    out = RV.TIME.sub(sub, text)
    return re.sub(r"경\s*(?:쯤|경|께|가량)", "경", out)


_SINO_MIN = re.compile(r"(?<=시)(\s*)((?:[이삼사오]?십)?[일이삼사오육칠팔구]?)\s*분")


def _sino_said(text: str) -> str:
    """담당자 말의 한자어 수를 숫자로: 금액('칠십만 원')과 시각의 분('세시 십분' → '세시 10분')."""
    from . import revise as RV  # noqa: PLC0415
    def mins(m: re.Match) -> str:
        v = _sino(m.group(2)) if m.group(2) else None
        return f"{m.group(1)}{v}분" if v is not None and 0 < v < 60 else m.group(0)
    return _SINO_MIN.sub(mins, RV.sino_digits(text))


def _canon_times(text: str) -> list[str]:
    from . import revise as RV  # noqa: PLC0415
    return [c for c in (RV.time_of(m.group(0)) for m in RV.TIME.finditer(text or "")) if c]


def _no_time(text: str) -> str:
    from . import revise as RV  # noqa: PLC0415
    return RV.TIME.sub(" ", text or "")


def _time_edit(old: str, new: str, said: str) -> list[tuple[str, str]] | None:
    """시각을 고친 구절의 검증: 옛·새 구절의 시각 수가 같고, 새 시각마다 담당자 말에 그 시각이 있다
    (말한 12시간 꼴 '1시 반'을 '13시 30분'으로 읽은 것도 인정). 통과하면 (옛 시각, 새 시각) 짝들."""
    from . import revise as RV  # noqa: PLC0415
    o, n = _canon_times(old), _canon_times(new)
    heard = set(_canon_times(said)) | set(_canon_times(_sino_said(said)))  # 한글 수로 말한 시각('일곱시 반'·'세시 십분')도
    heard |= {RV._pm(c) for c in heard}  # noqa: SLF001
    if not n or len(o) != len(n) or any(c not in heard for c in n) or o == n:
        return None
    return [(a, b) for a, b in zip(o, n) if a != b]


def _named(old: str, said: str) -> bool:
    """담당자 말이 그 구절을 가리켰는가: 구절의 두 글자 이상 내용 낱말이 모두 담당자 말의 낱말 첫머리에 있다
    ('매점에 다녀왔고' ↔ '매점 다녀왔다는', '납품업체 직원에게서' ↔ '납품업체 직원한테서')."""
    ws = [w for w in _words(old) if len(w) >= 2]
    said_ws = re.findall(r"[가-힣]+", said)
    return bool(ws) and all(any(x.startswith(w[:2]) for x in said_ws) for w in ws)


def _vague(new: str) -> bool:
    """새 구절의 내용 낱말이 '다른·바뀐' 같은 가리킴뿐이고 칸 이름만 남는가('다른 장소에서')."""
    if re.search(r"[A-Za-z0-9]", new):
        return False
    ws = [w for w in _words(new) if w not in _LINK]
    return any(_VAGUE.match(w) for w in ws) and all(_VAGUE.match(w) or w in _FIELD_NAMES for w in ws)


_FIELD_NAMES = {"장소", "곳", "데", "시간", "시각", "금액", "돈", "액수", "횟수", "상대", "상대방", "피해자", "이유", "동기", "수단", "방법", "물건", "내용"}


def check(acts: list[dict], raw: dict | None, said: str) -> Reading:
    """AI 답을 검증해 받을 것만 남긴다."""
    r = Reading()
    if not isinstance(raw, dict):
        return r
    kind = str(raw.get("판단") or "").strip()
    r.kind = kind if kind in KINDS else "불명"
    ask = str(raw.get("물음") or "").strip()
    if ask and len(ask) <= 120 and _numbers(ask) <= (_numbers(said) | _numbers(record_lines(acts))) and "<" not in ask:
        r.ask = ask
    if r.kind != "고침":
        return r

    if unsure_said(said):
        # 말 전체가 가능성·확인 전 꼴(이미 쓰는 꼴 검사): 사실로 고치지 않는다 — 까닭을 알려 AI가 다시 판단하게 하고,
        # 그래도 고치려 하면 받지 않는다(확인되지 않은 내용을 혐의사실에 적지 않음)
        r.hint = "담당자는 가능성이나 확인 전인 내용만 말했어요. 확인된 사실이 아니니 고치지 말고 판단을 '확인중'으로 하세요."
        r.unsure = True
        return r
    by_pos = {a["position"]: a for a in acts}
    for e in raw.get("고칠것") or []:
        if not isinstance(e, dict):
            continue
        old, new = str(e.get("원래") or "").strip(" '\"‘’“”"), str(e.get("새") or "").strip(" '\"‘’“”")
        new = record_style(new)
        try:
            pos = int(e.get("일") or (1 if len(acts) == 1 else 0))
        except (TypeError, ValueError):
            pos = 0
        act = by_pos.get(pos) if len(acts) > 1 else acts[0] if acts else None
        if _COPULA_END.search(new) and (not _COPULA_END.search(old) or (act and _noun_field(act, old))):
            new = _COPULA_END.sub("", new)  # 명사 값을 말투째 옮겨 적은 것('…(바카라)였습니다') → 명사만
        if new in ("-", "없음", "(없음)", "빈칸"):
            new = ""
        if not act or not old or _squash(old) == _squash(new):
            continue
        if len(acts) > 1 and sum(any(_squash(old) in _squash(_val(a["fields"], k)) for k in ANCHOR_KEYS) for a in acts) > 1:
            r.refused.append("여러일:" + old)  # 고칠 구절이 여러 일에 있으면 어느 일인지 짐작하지 않는다
            continue
        if not new:  # 빼기: 담당자가 빼라고·사실이 아니라고 한 말에서만(코드 검사)
            if not _DROP.search(said):
                r.refused.append("근거없음:" + old)
                continue
            if not any(_squash(old) in _squash(_val(act["fields"], k)) for k in ANCHOR_KEYS):
                r.refused.append("찾지못함:" + old)
                continue
            if _DATETIME.search(old):
                r.refused.append("일시")
                continue
            r.edits.append({"act": act, "old": _whole_value(act, old), "new": ""})
            continue
        if _vague(new):  # '다른 장소'처럼 무엇으로 바뀌었는지 없는 말은 값이 아니다
            r.refused.append("모호:" + old)
            continue
        if _REPORTED.search(new) and not _REPORTED.search(old) and not _said_speech(new, said):
            # 혐의사실은 사실을 적는다: '…라고 진술함'처럼 옮긴 말로 바꾸지 않는다. 다만 담당자가 그 사람이 한 말 자체를 행위로
            # 말했으면('보고하지 말라고 했대요', '‘이 새끼야’라고 했어요') 그 말을 한 것은 사실이다
            r.hint = f"‘{new}’은 누가 그렇게 말했다는 꼴이에요. 혐의사실에는 조사로 확인된 사실만 기록 문체로 쓰세요."
            r.refused.append("근거없음:" + old)
            continue
        if _SPEECH.search(new):
            r.hint = f"‘{new}’은 담당자의 말투예요. 같은 내용을 기록 문체(…했음, …했어요)로 다시 쓰세요."
            r.refused.append("근거없음:" + old)
            continue
        times = None
        if _DATE.search(old) or _DATE.search(new):
            r.refused.append("일시")
            continue
        if _DATETIME.search(old) or _DATETIME.search(new):
            times = _time_edit(old, new, said)  # 시각: 새 시각이 담당자 말에서 왔는지 코드가 확인(12시간 꼴은 오후로 읽은 것까지)
            if times is None:
                from . import revise as RV  # noqa: PLC0415
                heard = [c if RV._pm(c) == c else f"{c} 또는 {RV._pm(c)}" for c in dict.fromkeys(_canon_times(_sino_said(said)))]  # noqa: SLF001
                if heard:
                    rec = ", ".join(f"{k} {_val(act['fields'], k)}" for k in TIME_KEYS if _val(act["fields"], k))
                    r.hint = r.hint or (f"새 시각 ‘{new}’은 담당자가 말한 시각이 아니에요. 담당자가 말한 시각은 {', '.join(heard)}뿐이에요(오전·오후는 기록과 문맥으로)."
                                        f" 기록의 시각({rec}) 가운데 어느 것이 바뀌었는지 문맥(시작·복귀 등)으로 정해 그 시각만 고치세요.")
                r.refused.append("일시")
                continue
            flip = [(a_t, b_t) for a_t, b_t in times if int(a_t[:2]) >= 12 > int(b_t[:2]) and not _PERIOD_SAID.search(said)]
            if flip:  # 기록은 오후인데 오전으로 썼다: 짐작하지 않고 까닭을 알려 AI가 문맥으로 다시 판단하게 한다
                r.hint = (f"기록의 시각은 {flip[0][0]}(오후)인데 새 시각을 {flip[0][1]}(오전)로 썼어요. 담당자가 오전·오후를 말하지 않았으니"
                          " 기록과 문맥에 맞춰 판단하고, 24시간 꼴(예: '13시 30분경')로 쓰세요.")
                r.refused.append("일시")
                continue
        if not any(_squash(old) in _squash(_val(act["fields"], k)) for k in ANCHOR_KEYS) and not (
                times and all(any(a_t in _val(act["fields"], k) for k in TIME_KEYS) for a_t, _b in times)):
            r.refused.append("찾지못함:" + old)  # 시각은 시각 칸(이탈 종료 등)에만 있어도 된다
            continue
        if new and _negates(old, new):
            # 원래 구절을 부정문으로 바꿔 넣은 꼴('위병소 근무 중' → '근무하지 않았음'): 사실이 아니면 빠질 내용이다(검증 → 다시 묻기)
            r.hint = (f"‘{new}’은 원래 구절을 부정한 꼴이라 문장에 넣으면 어색해요. 그 내용이 사실이 아니라면 ‘새’를 빈칸으로 해서 빼고,"
                      " 다른 사실로 바뀐 것이면 바뀐 사실을 쓰세요.")
            r.refused.append("근거없음:" + old)
            continue
        if new and _appends_value(act, old, new):
            # 값 칸('30만 원')에 다른 값을 덧붙인 꼴('30만 원 + 10만 원'): 더해진 일은 값을 합치지 않고 행위 내용에 넣는다
            r.hint = (f"‘{new}’은 원래 값에 다른 값을 덧붙인 꼴이에요. 같은 값이 바뀐 것이 아니라 더해진 일이면, ‘원래’에 행위 내용의 끝 구절을"
                      " 쓰고 ‘새’에 그 구절과 더해진 일을 함께 쓰세요.")
            r.refused.append("근거없음:" + old)
            continue
        if _motive_only(act, old) and _adds_act(old, new):
            # 동기('…다는 이유로') 칸 구절 뒤에 새 행위를 붙였다: 행위는 행위 내용에 넣어야 한다(검증 → 까닭을 알려 다시 묻기)
            r.hint = (f"‘{new}’은 동기(이유) 칸에 행위를 붙인 꼴이에요. 더해진 행위는 동기가 아니라 행위 내용에 넣으세요"
                      " — ‘원래’에 행위 내용의 끝 구절을 쓰고 ‘새’에 그 구절과 더해진 행위를 함께 쓰세요.")
            r.refused.append("근거없음:" + old)
            continue
        bad = _from_said(_no_time(new) if times else new, _no_time(old) if times else old, said,
                         " ".join(_val(act["fields"], k) for k in ANCHOR_KEYS))
        if bad and _DROP.search(said) and _named(old, said) and not _DATETIME.search(old):
            # 빼라는·사실이 아니라는 말에서 담당자가 그 구절을 직접 가리켰다('매점 다녀왔다는 건 사실이 아니래요'):
            # 모델이 다른 말로 바꿔 쓴 것은 받지 않고, 담당자가 말한 대로 그 구절을 뺀다
            r.edits.append({"act": act, "old": _whole_value(act, old), "new": ""})
            continue
        if bad:
            r.hint = r.hint or f"새 구절의 ‘{bad}’는 담당자가 말하지 않은 내용이에요. 담당자가 말한 내용만 쓰세요."
            r.refused.append("근거없음:" + old)
            continue
        if len(new) > len(old) + 40:
            r.refused.append("근거없음:" + old)
            continue
        if times:  # 검증된 새 시각은 기록의 시각 꼴로('오후 6시 40분쯤' → '18시 40분경'; 값은 그대로, 표기만)
            new = _record_times(new, [b for _, b in times])
        r.edits.append({"act": act, "old": old, "new": new, "times": times or []})
    _check_result_shape(r)
    if not r.edits and not r.refused:
        r.kind = "불명"
    return r


_HEARSAY_PAST = re.compile(r"([가-힣])(?:답니다|대요|대|래요|" + SH.RECALL + r"요|다네요|다" + SH.RECALL + r"요|다고\s*해요|다고\s*합니다)$")


_COUNT_KO = re.compile(r"(?<![가-힣])(" + "|".join(sorted(_NUM_KO, key=len, reverse=True)) + r")\s*(?:대|번|차례)(?![가-힣])")


def record_style(new: str) -> str:
    """지난 일을 전해 들은 말끝을 기록 문체로: '찼답니다'·'찼대요'·'찼습니다' → '찼음'(받침 ㅆ인 지난 일 꼴만, 내용은 그대로).
    고유어 횟수('한 대'·'두 번')는 기록의 횟수 꼴 'N회'로."""
    new = _COUNT_KO.sub(lambda m: f"{_NUM_KO[m.group(1)]}회", new)
    new = re.sub(r"(\d{1,2})시\s*0{1,2}분", r"\1시", new)  # '22시 0분경' → '22시경'(기록의 시각 꼴)
    m = _HEARSAY_PAST.search(new)
    if m and (ord(m.group(1)) - 0xAC00) % 28 == 20 and m.group(1) != "겠":
        return new[:m.start()] + m.group(1) + "음"
    return new


_DANGLE = re.compile(r"(?:을|를|의|에게서|에게|한테|에서|으로|로|와|과|이랑|하고)$")


def _ends_pred(text: str) -> bool:
    """문장이 끊기지 않았다: 마지막 낱말이 목적어·꾸밈·부사 조사로 끝나 뒤의 서술어를 기다리는 꼴('…뺨을')이 아니다."""
    last = (text or "").strip().rstrip(".").split()[-1:] or [""]
    return not _DANGLE.search(last[0])


def _check_result_shape(r: "Reading") -> None:
    """고친 결과 문장의 꼴을 검증한다: 서술어까지 지워 문장이 끊기거나, 이름 바로 뒤 괄호 설명('피해자 A(후임 일병)') 앞에
    다른 사람을 덧붙여 설명이 엉뚱한 사람에게 붙으면 받지 않고 까닭을 알려 AI가 다시 판단하게 한다."""
    for e in list(r.edits):
        cont = _val(e["act"]["fields"], "content")
        old, new = e["old"], e["new"]
        if not cont or _squash(old) not in _squash(cont):
            continue
        got = _drop(cont, old) if not new else _replace(cont, old, new)
        if got is None:
            continue
        if _ends_pred(cont) and not _ends_pred(got):
            r.edits.remove(e)
            r.hint = r.hint or (f"‘{old}’를 바꾸면 문장이 ‘…{got[-12:]}’에서 끊겨요. 서술어(행위)는 남기고, 빼거나 바꿀 구절만 ‘원래’에 쓰세요.")
            r.refused.append("근거없음:" + old)
            continue
        i = cont.find(old)
        if new and i >= 0 and cont[i + len(old):].startswith("(") and _squash(new).startswith(_squash(old)) and len(_squash(new)) > len(_squash(old)):
            paren = cont[i + len(old):].split(")")[0] + ")"
            r.edits.remove(e)
            r.hint = r.hint or (f"‘{old}{paren}’의 괄호 설명은 {old}의 것이라 그 앞에 다른 사람을 붙이면 설명이 엉뚱한 사람에게 붙어요."
                                f" ‘원래’에 ‘{old}{paren}’ 전체를 쓰고, ‘새’에 그 뒤로 더해진 사람과 담당자가 말한 그 사람의 설명을 함께 쓰세요.")
            r.refused.append("근거없음:" + old)


def _replace(text: str, old: str, new: str) -> str | None:
    """띄어쓰기 차이를 허용해 old를 new로(한 번). 새 구절 끝 조사가 바로 뒤 글과 겹치면 하나만 둔다('화장실에서'+'에서')."""
    i = text.find(old)
    if i >= 0:
        start, end = i, i + len(old)
    else:
        pat = r"\s*".join(re.escape(ch) for ch in old.replace(" ", ""))
        m = re.search(pat, text)
        if not m:
            return None
        start, end = m.start(), m.end()
    j = _JOSA.search(new)
    if j and text[end:].startswith(j.group(1)):
        new = new[:j.start()]
    return text[:start] + new + text[end:]


def _drop(text: str, old: str) -> str | None:
    """구절 빼기: 바로 뒤에 붙은 조사('부대 인근 식당'+'에서')도 함께 뺀다('19시경 에서'가 되지 않게)."""
    i = text.find(old)
    if i < 0:
        return _replace(text, old, "")
    end = i + len(old)
    j = re.match(r"(?:에게서|으로부터|로부터|에게|한테|에서|으로|까지|부터|을|를|이|가|은|는|의|와|과|로|에|도)(?=\s|$)", text[end:])
    if j:
        end += j.end()
    return re.sub(r"\s{2,}", " ", text[:i] + text[end:]).strip(" ,")


def _changed_span(old: str, new: str) -> tuple[str, str]:
    """옛·새 구절에서 앞뒤 같은 어절을 떼고 남은 부분('휴대전화로 온라인 도박을' → '사지방 PC로 온라인 도박을'이면
    ('휴대전화로', '사지방 PC로')). 어절 끝 조사만 다른 것은 같은 어절로 보지 않는다."""
    a, b = (old or "").split(), (new or "").split()
    i = 0
    while i < len(a) and i < len(b) and a[i] == b[i]:
        i += 1
    j = 0
    while j < len(a) - i and j < len(b) - i and a[len(a) - 1 - j] == b[len(b) - 1 - j]:
        j += 1
    return " ".join(a[i:len(a) - j]), " ".join(b[i:len(b) - j])


def items(r: Reading, path_of: Callable[[str, str], str]) -> list[dict]:
    """검증한 고칠 것 → 칸 값 바꾸기(그 구절이 든 사실 칸 모두)."""
    out: dict[str, str] = {}
    for e in r.edits:
        a = e["act"]
        for k in TEXT_KEYS:
            path = path_of(a["id"], k)
            cur = out[path] if path in out else _val(a["fields"], k)
            if not cur:
                continue
            if not e["new"] and _squash(_JOSA.sub("", e["old"])) == _squash(cur):  # 칸 값 통째로 빼기 → 모름
                out[path] = None
                continue
            got = _replace(cur, e["old"], e["new"]) if e["new"] else _drop(cur, e["old"])
            if not got and k not in ("content", "specific", "act_sentence", "title", "circumstance"):
                # 짧은 칸(장소·대상·수단·금액)은 조사를 뗀 값끼리('2생활관에서' → '화장실에서'면 장소 '2생활관' → '화장실')
                o2, n2 = _JOSA.sub("", e["old"]), _JOSA.sub("", e["new"])
                if o2 and n2 and o2 != n2:
                    got = _replace(cur, o2, n2)
            if got and got != cur:
                out[path] = got
        removed, added = _changed_span(e["old"], e["new"])
        core = _squash(_JOSA.sub("", removed))
        for k in ("location", "target", "means", "amount"):  # 바뀐 부분이 짧은 칸 값 그대로이면 그 칸도 맞춘다
            path = path_of(a["id"], k)
            if path in out or not core:
                continue
            cur = _val(a["fields"], k)
            if cur and _squash(cur) == core:
                out[path] = _JOSA.sub("", added).strip() or None
        for a_t, b_t in e.get("times") or []:  # 검증된 시각 고침은 그 시각이 적힌 모든 자리에(시각 칸·문장 속 '14시경')
            for k in TIME_KEYS:
                path = path_of(a["id"], k)
                cur = out[path] if path in out else _val(a["fields"], k)
                if cur and a_t in cur:
                    out[path] = cur.replace(a_t, b_t)
            for k in ("content", "specific", "act_sentence", "title"):
                path = path_of(a["id"], k)
                cur = out[path] if path in out else _val(a["fields"], k)
                if cur:
                    got = _retime_text(cur, a_t, b_t)
                    if got != cur:
                        out[path] = got
    return [{"path": p, "value": v, "knowledge_state": "known" if v else "unknown"} for p, v in out.items()]


def unsure_said(said: str) -> bool:
    """말 전체가 가능성·확인 전 꼴(이미 쓰는 꼴 검사 shape.conjecture·undecided)이다. 빼라는 말은 제외."""

    sents = [x for x in SH.sentences(said) if x.strip()] or [said]
    return all(SH.conjecture(x) or (SH.undecided(x) and not _DROP.search(x) and not SH.requests(x)) for x in sents)


def unused_values(acts: list[dict], r: Reading, said: str) -> list[str]:
    """말 속 시각·금액·횟수 가운데 고침에도 지금 기록에도 없는 것(오후로 읽은 시각은 같은 값)."""
    from . import revise as RV  # noqa: PLC0415
    blob = record_lines(acts) + " " + " ".join(f"{e.get('new', '')} {' '.join(b for _, b in e.get('times') or [])}" for e in r.edits)
    out = []
    for kind in ("time", "amount", "count"):
        have = {x.canon for x in RV.tokens(blob, kind)}
        for t in RV.tokens(_sino_said(said), kind):
            if t.weak or t.canon in have or (kind == "time" and RV._pm(t.canon) in have):  # noqa: SLF001
                continue
            out.append(t.raw)
    have = {x.canon for x in RV.tokens(blob, "count")}
    for m in _HITS.finditer(said):  # 때린 횟수를 '다섯 대'로 말한 꼴('N대'는 횟수 칸에 'N회'로 적는다)
        v = int(m.group(1)) if m.group(1).isdigit() else _NUM_KO.get(m.group(1))
        if v and v not in have and m.group(0) not in out:
            out.append(m.group(0))
    return out


_HITS = re.compile(r"(\d{1,2}|한|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s*대(?=\s*(?:를|을|나|정도|쯤|씩|때|맞|더)|\s*$|\s)")


def ask_with(complete_json, acts: list[dict], said: str) -> Reading | None:
    """AI에게 묻는다. 호출이 실패하면 None(예전 규칙 응답)."""
    user = "기록:\n" + record_lines(acts) + "\n담당자 말: " + said + "\n답:"
    try:
        r = check(acts, complete_json(SYSTEM, user, {"required": ["판단"]}, 320), said)
        if r.hint and not r.edits:  # 코드 검사에 걸린 까닭을 알려 주고 한 번 더(검증 → 다시 묻기)
            r2 = check(acts, complete_json(SYSTEM, user + " (앞 답의 문제: " + r.hint + ")\n답:", {"required": ["판단"]}, 320), said)
            if r2.edits or r2.kind != "고침":
                r = r2
            elif r.unsure:  # 다시 물어도 고치려 한다: 확인되지 않은 말이므로 '확인중'으로 둔다
                r.kind = "확인중"
        elif r.edits:
            left = unused_values(acts, r, said)
            if left:  # 말한 값 일부를 빠뜨렸다: 그 값을 짚어 한 번 더 — 더 많이 반영한 답만 받는다
                hint = f"담당자 말의 ‘{'’, ‘'.join(left)}’도 기록에 반영해야 해요. 빠뜨린 값까지 모두 고칠것에 넣으세요."
                r2 = check(acts, complete_json(SYSTEM, user + " (앞 답의 문제: " + hint + ")\n답:", {"required": ["판단"]}, 320), said)
                if r2.edits and len(unused_values(acts, r2, said)) < len(left):
                    r = r2
    except Exception:  # noqa: BLE001 — 모델 오류·대기 상한 초과는 규칙 결과로
        TR.dropped("change", "호출 실패")
        return None
    if r.hint and not r.edits:
        TR.dropped("change", "검사에 걸림")
    return r
