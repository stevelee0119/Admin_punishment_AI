"""혐의사실 문장 다듬기(2026-12-09, 사용자 결정 2026-12-07 'AI 적극 활용'의 '문장 다듬기').

규칙(services/allegation.compose_act)이 엮은 의무위반행위 문장을 AI가 한 번 다듬는다 — 어색한 조사·어순·이음말·겹친 표현·끝맺음.
사실은 AI가 바꾸지 못한다: 코드가 다듬은 문장을 규칙 문장과 대조하고(check), 하나라도 걸리면 규칙 문장을 그대로 쓴다.

대조 항목(모두 꼴로, 낱말 목록 없음)
- 숫자: 숫자 토막(날짜·시각·횟수·금액)의 종류와 개수가 같다
- 인용: 따옴표 안의 말이 글자 그대로 있다
- 체언: 조사가 붙은 낱말의 몸통(사람·장소·물건·때)이 모두 그대로 있고, 주어·목적어·받는 사람의 격이 서로 바뀌지 않았다
- 부정: 부정 표현(않·안·못·없·아니·말)의 수가 같다
- 새 낱말: 규칙 문장과 문체 표현에 없는 글자 조각(2글자)이 NOVEL_MAX개를 넘지 않는다
- 빠진 내용: 규칙 문장의 글자 조각 가운데 사라진 것이 LOST_MAX개를 넘지 않는다(끝맺음 글자는 세지 않음)
- 틀: 앞머리('징계혐의자는')·지난 일 끝맺음·문장 수·길이
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Callable

Polisher = Callable[[str], "str | None"]

LEAD = "징계혐의자는 "
NOVEL_MAX = 2
LOST_MAX = 3
MAX_TOKENS = 320

SYSTEM = (
    "너는 군 징계 문서의 문장을 교정한다. 주어진 글을 뜻과 사실을 바꾸지 않고 자연스러운 문어체로 다듬는다.\n"
    "고쳐도 되는 것: 어색한 조사, 어순, 이음말, 겹쳐 쓴 표현, 끝맺음(지난 일은 '…하였다.').\n"
    "바꾸면 안 되는 것: 사람·장소·물건의 이름, 누가 누구에게 무엇을 했는지. "
    "없는 내용을 더하지 않고 있는 내용을 빼지 않는다. 낱말을 다른 낱말로 바꾸지 않는다. 문장 수를 바꾸지 않는다.\n"
    "<1>, <2> 같은 번호표는 날짜·시각·숫자·인용한 말을 가린 것이다. 번호표는 하나도 빼거나 더하지 말고 그대로 한 번씩 쓴다.\n"
    "고칠 곳이 없으면 글을 그대로 돌려준다.\n"
    'JSON 한 줄로만 답한다. 형식: {"text":"다듬은 글"}\n'
    "보기 1\n"
    "글: 담당자는 <1>경 회의실에서 참석자 김보기에게 자료를 나눠 주지 않고도 나눠 주었다고 보고를 하였다.\n"
    '답: {"text":"담당자는 <1>경 회의실에서 자료를 나눠 주지 않고도 참석자 김보기에게 나눠 주었다고 보고하였다."}\n'
    "보기 2\n"
    "글: 담당자는 <1>경 창고에서 상자 <2>개를 옮기던 중 상자를 떨어뜨려서 파손을 하였다.\n"
    '답: {"text":"담당자는 <1>경 창고에서 상자 <2>개를 옮기던 중 상자를 떨어뜨려 파손하였다."}\n'
    "보기 3\n"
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
_JOSA = re.compile(r"(에게서|으로부터|로부터|에게|한테|에서|으로|까지|부터|을|를|이|가|은|는|의|와|과|로|에|도)$")
_ROLE = {"이": "S", "가": "S", "은": "S", "는": "S", "을": "O", "를": "O", "에게": "D", "한테": "D"}
_NEG = re.compile(r"않|(?<![가-힣])안\s|(?<![가-힣])못\s|없|아니|(?:지|치)\s*말")
_SENT_END = re.compile(r"다\.(?=\s|$)")
_END_SKIP = "음함됨임다"


def _jong(ch: str) -> int:
    return (ord(ch) - 0xAC00) % 28 if "가" <= ch <= "힣" else -1


def _bigrams(text: str) -> Counter:
    c: Counter = Counter()
    for w in _HANGUL.findall(text):
        for i in range(len(w) - 1):
            c[w[i:i + 2]] += 1
    return c


def _stems(text: str) -> list[tuple[str, str]]:
    """조사가 붙은 낱말의 (몸통, 조사). 한 글자 몸통·서술어 꼴(받침 ㅆ으로 끝나는 몸통 등)은 뺀다."""
    out = []
    for w in re.findall(r"[가-힣A-Za-z0-9]+", _QUOTED.sub(" ", text)):
        m = _JOSA.search(w)
        if not m or len(w) - len(m.group(1)) < 2:
            continue
        stem = w[: m.start()]
        if _jong(stem[-1]) == 20:  # '했…' 같은 서술어 줄기
            continue
        out.append((stem, m.group(1)))
    return out


def _bare_words(text: str) -> list[str]:
    """조사 없이 쓰인 낱말(이름·계급·꾸밈말·이음 꼴 서술어). 두 글자 이상, 문장의 마지막 낱말은 뺀다(끝맺음은 고칠 수 있다)."""
    out = []
    for sent in re.split(r"(?<=다\.)\s", _QUOTED.sub(" ", text)):
        ws = re.findall(r"[가-힣]+", sent)
        out += [w for w in ws[:-1] if len(w) >= 2 and not _JOSA.search(w)]
    return out


def _roles(text: str) -> dict[str, set[str]]:
    r: dict[str, set[str]] = {}
    for stem, j in _stems(text):
        if j in _ROLE:
            r.setdefault(stem, set()).add(_ROLE[j])
    return r


def _past_end(text: str) -> bool:
    t = text.rstrip()
    return len(t) >= 3 and t.endswith("다.") and _jong(t[-3]) == 20


def check(rule: str, cand: str, style: str = "") -> str | None:
    """다듬은 글(cand)이 규칙 문장(rule)의 사실을 그대로 담았는가. 문제가 있으면 사유, 통과하면 None."""
    a, b = rule.strip(), (cand or "").strip()
    if not b:
        return "빈 글"
    if "\n" in b:
        return "줄바꿈"
    head = a[: a.find(LEAD) + len(LEAD)] if LEAD in a else ""
    if head and not b.startswith(head):
        return "앞머리"
    if not 0.7 * len(a) <= len(b) <= 1.3 * len(a) + 4:
        return "길이"
    if not _past_end(a):
        return "끝맺지 않은 글"  # 규칙 문장이 지난 일 서술로 끝나지 않으면 AI가 서술어를 지어낸다('집합 지시' → '지시를 받았다')
    if not _past_end(b):
        return "끝맺음"
    if len(_SENT_END.findall(a)) != len(_SENT_END.findall(b)):
        return "문장 수"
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
    for stem, _j in _stems(a):
        if stem not in b:
            return f"빠진 말({stem})"
    flat = re.sub(r"\s", "", b)
    for w in _bare_words(a):
        # 이음 어미는 고칠 수 있다('때려서' → '때려'): 세 글자 이상은 끝 글자를 뺀 몸통, 두 글자는 이음 어미로 끝나지 않을 때 통째로
        core = w[:-1] if len(w) >= 3 else ("" if w[-1] in "서고며면" else w)
        if core and core not in flat:
            return f"빠진 말({w})"
    ra, rb = _roles(a), _roles(b)
    for stem, roles in rb.items():
        if stem in ra and not roles <= ra[stem]:
            return f"격 바뀜({stem})"
    if len(_NEG.findall(a)) != len(_NEG.findall(b)):
        return "부정 표현"
    ga, gb = _bigrams(a), _bigrams(b)
    allowed = set(ga) | set(_bigrams(style))
    novel = [g for g in gb if g not in allowed]
    if len(novel) > NOVEL_MAX:
        return "새 표현(" + ",".join(sorted(novel)[:6]) + ")"
    lost = [g for g, n in ga.items() if gb[g] < n and g[1] not in _END_SKIP]
    if len(lost) > LOST_MAX:
        return "빠진 내용(" + ",".join(sorted(lost)[:6]) + ")"
    return None


def ask_with(complete_json: Callable[..., dict], sentence: str) -> str | None:
    """AI에게 다듬은 글을 받는다(검사 전). 날짜·숫자·인용은 번호표로 가려 보내고 코드가 되돌린다. 실패하면 None."""
    masked, kept = mask(sentence)
    try:
        raw = complete_json(SYSTEM, "글: " + masked + "\n답:", {"required": ["text"]}, MAX_TOKENS)
    except Exception:  # noqa: BLE001 — 실패하면 규칙 문장을 쓴다
        return None
    t = raw.get("text") if isinstance(raw, dict) else None
    if not (isinstance(t, str) and t.strip()):
        return None
    return unmask(" ".join(t.split()), kept)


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
    return (sentence, why) if why else (cand.strip(), None)


def changed_spans(before: str, after: str) -> list[tuple[int, int]]:
    """다듬은 글(after)에서 규칙 문장(before)과 달라진 곳의 글자 범위(우측 초안 노란 표시, 2026-12-11 사용자 요청).
    낱말(띄어쓰기 단위)로 견준다: 바뀌거나 더해진 낱말을 표시하고, 지운 것만 있는 자리는 바로 앞 낱말을 표시한다."""
    import difflib  # noqa: PLC0415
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
