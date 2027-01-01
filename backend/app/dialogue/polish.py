"""혐의사실 문장 다듬기(2026-12-09, 사용자 결정 2026-12-07 'AI 적극 활용'의 '문장 다듬기').

규칙(services/allegation.compose_act)이 엮은 의무위반행위 문장을 AI가 한 번 다듬는다 — 어색한 조사·어순·이음말·겹친 표현·끝맺음.
사실은 AI가 바꾸지 못한다: 코드가 다듬은 문장을 규칙 문장과 대조하고(check), 하나라도 걸리면 규칙 문장을 그대로 쓴다.

막는 유형(사용자가 승인한 것만, 2026-12-11 사용자 결정 — 원칙은 AI 수정을 막지 않음; 모두 꼴로, 낱말 목록 없음)
- 앞머리: '징계혐의자는'으로 시작한다
- 끝맺음: 지난 일 서술('…하였다.')로 끝난다
- 숫자: 숫자 토막(날짜·시각·횟수·금액)의 종류·개수·표기가 같다
- 인용: 따옴표 안의 말이 글자 그대로 있다
- 부정: 부정 표현(않·안·못·없·아니·말)의 수가 같다
- 누가 누구에게: 주어·목적어·받는 사람의 격이 서로 바뀌지 않고, 원문에 없는 받음·당함('강요받았다')이 없다
- 새 내용: 원문·기재례 문체에 없는 내용 낱말이 NEW_WORDS_MAX개를 넘지 않는다
막지 않는 것: 원문 낱말이 빠짐·원문에 없는 동사로 끝맺음·길이·문장 수(사용자 결정)
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Callable
from ..domain.hangul import jong
import difflib
from . import trace as TR
from .shape import CASE_JOSA

Polisher = Callable[[str], "str | None"]

LEAD = "징계혐의자는 "
MAX_TOKENS = 320

SYSTEM = (
    "너는 군 징계 문서의 징계혐의사실 문장을 교정한다. 주어진 글을 적극적으로 검토해 문법적으로 완성된 한 문장 이상의 문어체로 고친다.\n"
    "반드시 고칠 것: 끝맺지 않았거나 서술어가 어색한 글은 내용에 맞는 서술어를 넣어 '…하였다.'처럼 지난 일로 끝맺는다"
    "(명사로 끝난 글은 그 명사를 서술어로: '폭행' → '폭행하였다', '부적절한 발언' → '부적절한 발언을 하였다'). "
    "'…했다고 합니다' 같은 전해 들은 말끝은 떼고 사실로 쓴다. 같은 말이 겹치면 하나만 남긴다. "
    "빠진 조사를 넣고, 어순·이음말을 자연스럽게 고친다. 행위가 둘이면 두 문장으로 나누어도 된다.\n"
    "바꾸면 안 되는 것: 사람·장소·물건의 이름, 누가 누구에게 무엇을 했는지(행위한 사람은 징계혐의자다. '…받았다·…당했다'로 뒤집지 않는다), "
    "원문에 없는 행위·사실. 원문에 있는 내용은 빼지 않는다.\n"
    "징계혐의사실에는 징계혐의자가 한 일만 쓴다. 조사·처리에 관한 말(증거를 받거나 확보한 것, 인정·부인·주장한 것, 피해자의 처벌 의사, "
    "누가 신고·발견·적발했는지, 평판)은 혐의사실이 아니므로 그 마디를 통째로 뺀다. 징계혐의자가 한 일은 하나도 빼지 않는다.\n"
    "<1>, <2> 같은 번호표는 날짜·시각·숫자·인용한 말을 가린 것이다. 번호표는 하나도 빼거나 더하지 말고 그대로 한 번씩 쓴다.\n"
    "고칠 곳이 없으면 글을 그대로 돌려준다.\n"
    'JSON 한 줄로만 답한다. 형식: {"text":"고친 글"}\n'
    "보기 1\n"
    "글: 담당자는 <1>경 회의실에서 참석자 김보기에게 자료를 나눠 주지 않고도 나눠 주었다고 보고를 하였다.\n"
    '답: {"text":"담당자는 <1>경 회의실에서 자료를 나눠 주지 않고도 참석자 김보기에게 나눠 주었다고 보고하였다."}\n'
    "보기 2\n"
    "글: 담당자는 <1>경 창고 창고에서 상자 <2>개 무단 반출.\n"
    '답: {"text":"담당자는 <1>경 창고에서 상자 <2>개를 무단으로 반출하였다."}\n'
    "보기 3\n"
    "글: 담당자는 <1>경 사무실에서 이보기에게 서류 정리를 떠넘기는 부당한 지시, 그리고.\n"
    '답: {"text":"담당자는 <1>경 사무실에서 이보기에게 서류 정리를 떠넘기는 부당한 지시를 하였다."}\n'
    "보기 4\n"
    "글: 담당자는 <1>경 창고에서 상자를 몰래 가져갔고, 관리자가 이를 발견하였다. 본인도 인정하였다.\n"
    '답: {"text":"담당자는 <1>경 창고에서 상자를 몰래 가져갔다."}\n'
    "보기 5\n"
    "글: 담당자는 <1>경 사무실에서 이보기에게 <2>고 말하였다.\n"
    '답: {"text":"담당자는 <1>경 사무실에서 이보기에게 <2>고 말하였다."}'
)

_MASKED = re.compile(r"'[^']+'|\"[^\"]+\"|‘[^’]+’|“[^”]+”|\d(?:[\d.:,]|\s(?=\d))*")
_TAG = re.compile(r"<(\d+)>")


def mask(text: str) -> tuple[str, list[str]]:
    """날짜·시각·숫자·인용한 말을 번호표로 가린다(AI가 표기를 바꾸지 못하게). (가린 글, 원래 글 목록)."""
    kept: list[str] = []

    def sub(m: re.Match) -> str:
        v = m.group(0)
        tail = v[len(v.rstrip()):]
        kept.append(v.rstrip())
        return f"<{len(kept)}>" + tail

    return _MASKED.sub(sub, text), kept


def unmask(text: str, kept: list[str]) -> str | None:
    """번호표를 원래 글로 되돌린다. 번호표가 빠졌거나 두 번 쓰였거나 없는 번호면 None."""
    tags = _TAG.findall(text)
    if sorted(tags, key=int) != [str(i + 1) for i in range(len(kept))] or re.search(r"\d", _TAG.sub("", text)):
        return None
    return _TAG.sub(lambda m: kept[int(m.group(1)) - 1], text)


_HANGUL = re.compile(r"[가-힣]+")
_NUM = re.compile(r"\d+")
_NUMRUN = re.compile(r"\d(?:[\d.:,]|\s(?=\d))*")  # 날짜·시각·수량 표기 한 덩이('2026. 12. 2.', '14:30', '3. 5')
_QUOTED = re.compile(r"'([^']+)'|\"([^\"]+)\"|‘([^’]+)’|“([^”]+)”")
# 격을 나타내는 조사(낱말 끝). 몸통 = 낱말에서 이 조사를 뗀 것.
_JOSA = re.compile(rf"({CASE_JOSA})$")
_ROLE = {"이": "S", "가": "S", "은": "S", "는": "S", "을": "O", "를": "O", "에게": "D", "한테": "D"}
_QCH = "'\"‘’“”"
_NEG = re.compile(r"않|(?<![가-힣])안\s|(?<![가-힣])못\s|없|아니|(?:지|치)\s*말")






def _stems(text: str) -> list[tuple[str, str]]:
    """조사가 붙은 낱말의 (몸통, 조사). 한 글자 몸통·서술어 꼴(받침 ㅆ으로 끝나는 몸통 등)은 뺀다."""
    out = []
    for w in re.findall(r"[가-힣A-Za-z0-9]+", _QUOTED.sub(" ", text)):
        m = _JOSA.search(w)
        if not m or len(w) - len(m.group(1)) < 2:
            continue
        stem = w[: m.start()]
        if jong(stem[-1]) == 20:  # '했…' 같은 서술어 줄기
            continue
        out.append((stem, m.group(1)))
    return out




def _roles(text: str) -> dict[str, set[str]]:
    r: dict[str, set[str]] = {}
    for stem, j in _stems(text):
        if j in _ROLE:
            r.setdefault(stem, set()).add(_ROLE[j])
    return r


def _past_end(text: str) -> bool:
    t = text.rstrip()
    return len(t) >= 3 and t.endswith("다.") and jong(t[-3]) == 20


_PASSIVE = re.compile(r"받았|받은|되었|됐|당했|당하였")
NEW_WORDS_MAX = 2
_ENDING_WORDS = re.compile(r"^(?:하였|했|하여|해|하고|하며|있|없|되었|됐)")


def _new_words(rule: str, cand: str, style: str) -> list[str]:
    """고친 글에 새로 생긴 내용 낱말(원문·기재례 문체에 없는 몸통). 문체를 고치는 것은 막지 않고, 새 사실('세게', '전치 상해')만 센다(2026-12-11)."""
    known = re.sub(r"\s", "", rule + _QUOTED.sub(" ", style))
    out = []
    for w in _HANGUL.findall(_QUOTED.sub(" ", cand)):
        stem = _JOSA.sub("", w) or w
        if len(stem) < 2 or _ENDING_WORDS.match(stem) or stem[:2] in known:
            continue
        out.append(stem)
    return out



# 조사 정보 빼기(2026-12-12 사용자 결정 '④ 측정 후 결정'): AI가 통째로 뺀 마디는 문장 끝쪽 마디만 허용한다.
# 마디 = '…다.' 문장 끝, '…고,'·'…며,' 이음 뒤. 앞·가운데 마디가 통째로 빠지면 행위 내용이 빠진 것으로 보고 버린다.
_CLAUSE_CUT = re.compile(r"(?<=다\.)\s+|(?<=[고며]),\s*")


_HEAD = re.compile(r"^징계혐의자는\s+(?:일시불상경|일시가?\s*불상인?\s*경에?|[\d.\s:]+경?)?\s*")


def _clauses(text: str) -> list[str]:
    return [c for c in _CLAUSE_CUT.split(text.strip()) if c.strip()]


def _gone(clause: str, cand: str) -> bool:
    """이 마디의 내용 낱말이 다듬은 글에서 거의 다 사라졌는가(앞 두 글자로 견줌, 숫자·인용 가림 뒤)."""
    body = _HEAD.sub("", clause.strip())  # 앞머리 '징계혐의자는 (일시)'는 다듬은 글에도 늘 있으니 빼고 견준다
    words = [w for w in _HANGUL.findall(_QUOTED.sub(" ", body)) if len(w) >= 2]
    if len(words) < 2:
        return False
    squashed = re.sub(r"\s+", "", cand)
    missing = sum(1 for w in words if w[:2] not in squashed)
    return missing / len(words) >= 0.7


def dropped(rule: str, cand: str) -> list[str]:
    """규칙 문장에서 통째로 빠진 끝쪽 마디들(뺀 조사 정보로 알림에 보임). 첫 마디는 대상이 아니다."""
    cs = _clauses(rule)
    out: list[str] = []
    for c in reversed(cs[1:]):
        if not _gone(c, cand):
            break
        out.insert(0, c)
    return out


def _inner_drop(rule: str, cand: str) -> bool:
    """끝쪽이 아닌 마디(첫 마디 포함)가 통째로 빠졌는가."""
    cs = _clauses(rule)
    tail = len(dropped(rule, cand))
    return any(_gone(c, cand) for c in cs[: len(cs) - tail])


def _without(rule: str, drops: list[str]) -> str:
    """끝쪽 마디를 뺀 규칙 문장(숫자·인용·부정·격 검사를 남은 마디로 한다)."""
    t = rule.strip()
    for c in reversed(drops):
        i = t.rfind(c)
        if i > 0:
            t = t[:i].rstrip(" ,")
    return t

def _values_changed(a: str, b: str) -> str | None:
    """숫자·날짜·시각·인용한 말이 바뀌었는가(바뀌었으면 사유)."""
    if Counter(_NUM.findall(a)) != Counter(_NUM.findall(b)):
        return "숫자"
    for run in _NUMRUN.findall(a):
        if run.strip() not in b:
            return f"숫자 표기({run.strip()})"
    for m in _QUOTED.finditer(a):
        q = next(x for x in m.groups() if x)
        if q not in b:
            return f"인용({q})"
    if len(_QUOTED.findall(a)) != len(_QUOTED.findall(b)):
        return "인용 수"
    if sum(map(a.count, _QCH)) != sum(map(b.count, _QCH)):
        return "인용 부호"  # 짝 없는 따옴표를 지우면 어디까지가 한 말인지 사라짐('죽는다"라고' → '죽는다라고')
    return None


def _roles_changed(a: str, b: str) -> str | None:
    """누가 누구에게가 바뀌었는가(바뀌었으면 사유)."""
    ra, rb = _roles(a), _roles(b)
    bare = set(re.findall(r"[가-힣]{2,}", _QUOTED.sub(" ", a))) - set(ra)
    for stem, roles in rb.items():
        if stem in ra and not roles <= ra[stem]:
            return f"격 바뀜({stem})"
        if stem not in ra and stem in bare and "S" in roles and stem != LEAD.strip()[:-1]:
            return f"주어 생김({stem})"  # 조사 없던 사람·낱말을 주어로 세움('김가상 중위 소대원들에게' → '김가상 중위가 …') — 누가 했는지 바뀜
    if _PASSIVE.search(_QUOTED.sub(" ", b)) and not _PASSIVE.search(a):
        return "받음·당함"  # 행위를 뒤집음('강요.' → '강요받았다', '집합 지시' → '지시를 받았다')
    return None


def check(rule: str, cand: str, style: str = "") -> str | None:
    """다듬은 글(cand)이 규칙 문장(rule)의 사실을 그대로 담았는가. 문제가 있으면 사유, 통과하면 None."""
    a, b = rule.strip(), (cand or "").strip()
    if not b:
        return "빈 글"
    if _inner_drop(a, b):
        return "행위 마디 빠짐"  # 앞·가운데 마디가 통째로 빠짐 — 조사 정보로 뺄 수 있는 것은 끝쪽 마디뿐
    drops = dropped(a, b)
    if drops:
        a = _without(a, drops)
    if "\n" in b:
        return "줄바꿈"
    head = a[: a.find(LEAD) + len(LEAD)] if LEAD in a else ""
    if head and not b.startswith(head):
        return "앞머리"
    # 막는 유형은 사용자가 승인한 것만(2026-12-11 사용자 결정): 앞머리·지난 일 끝맺음·숫자·날짜·시각·인용·부정·누가 누구에게·원문에 없는 내용.
    # 원문 낱말이 빠지는 것·원문에 없는 동사로 끝맺는 것·길이 변화는 막지 않는다(AI가 적극적으로 고치도록).
    if not _past_end(b):
        return "끝맺음"  # 지난 일로 끝맺지 않음('…한다.', '…이다.', '…신고하면.')
    why = _values_changed(a, b) or _roles_changed(a, b)
    if why:
        return why
    if len(_NEG.findall(a)) != len(_NEG.findall(b)):
        return "부정 표현"
    fresh = _new_words(a, b, style)
    if len(fresh) > NEW_WORDS_MAX:
        return "새 내용(" + ",".join(fresh[:6]) + ")"  # 원문에 없는 내용('세게 때려 전치 상해를 입혀')
    return None


def ask_with(complete_json: Callable[..., dict], sentence: str) -> str | None:
    """AI에게 다듬은 글을 받는다(검사 전). 날짜·숫자·인용은 번호표로 가려 보내고 코드가 되돌린다. 실패하면 None."""
    masked, kept = mask(sentence)
    try:
        raw = complete_json(SYSTEM, "글: " + masked + "\n답:", {"required": ["text"]}, MAX_TOKENS)
    except Exception:  # noqa: BLE001 — 실패하면 규칙 문장을 쓴다
        TR.dropped("polish", "호출 실패")
        return None
    t = raw.get("text") if isinstance(raw, dict) else None
    if not (isinstance(t, str) and t.strip()):
        return None
    out = unmask(" ".join(t.split()), kept)
    if out:  # 가린 값 뒤에 붙어 있던 글자를 AI가 띄웠으면('1인당' → '1 인당') 원래대로 붙인다
        for v in kept:
            m = re.search(re.escape(v) + r"(\S)", sentence)
            if m and not m.group(1).isspace():
                out = out.replace(v + " " + m.group(1), v + m.group(1))
        # 기재례의 날짜는 조사 없이 쓴다: AI가 붙인 '11. 9.에'의 '에'는 원문에 없으면 뗀다(2026-12-12 실측 5/80)
        out = re.sub(r"(\d{1,2}\.)에(?=\s)", lambda m: m.group(0) if m.group(0) in sentence else m.group(1), out)
    return out


def polish(sentence: str, asker: Polisher | None, style: str = "") -> tuple[str, str | None]:
    """(쓸 문장, 다듬지 않은 까닭). 다듬은 글이 검사를 통과하고 규칙 문장과 다를 때만 다듬은 글을 돌려준다."""
    if asker is None:
        return sentence, "AI 없음"
    cand = asker(sentence)
    if cand is None:
        return sentence, "AI 응답 없음"
    if cand.strip() == sentence.strip():
        return sentence, "그대로"
    why = check(sentence, cand, style)
    if why:
        TR.dropped("polish", "검사에 걸림")  # 까닭 글에는 담당자 말이 섞여 있어 적지 않는다
    return (sentence, why) if why else (cand.strip(), None)


def changed_spans(before: str, after: str) -> list[tuple[int, int]]:
    """다듬은 글(after)에서 규칙 문장(before)과 달라진 곳의 글자 범위(우측 초안 노란 표시, 2026-12-11 사용자 요청).
    낱말(띄어쓰기 단위)로 견준다: 바뀌거나 더해진 낱말을 표시하고, 지운 것만 있는 자리는 바로 앞 낱말을 표시한다."""
    tok = lambda s: [(m.start(), m.end()) for m in re.finditer(r"\S+", s)]  # noqa: E731
    ta, tb = tok(before), tok(after)
    wa, wb = [before[s:e] for s, e in ta], [after[s:e] for s, e in tb]
    spans: list[tuple[int, int]] = []
    for op, _i1, _i2, j1, j2 in difflib.SequenceMatcher(a=wa, b=wb, autojunk=False).get_opcodes():
        if op in ("replace", "insert") and j2 > j1:
            spans.append((tb[j1][0], tb[j2 - 1][1]))
        elif op == "delete" and tb:
            k = max(0, j1 - 1)
            spans.append(tb[k])
    merged: list[tuple[int, int]] = []
    for s, e in sorted(set(spans)):
        if merged and s <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return merged
