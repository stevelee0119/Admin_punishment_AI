"""고쳐 말한 말의 꼴(2027-01-01): 고치는 말끝, 옛 값과 새 값, 마디 나누기, 적힌 값의 일부 바꾸기. 칸은 모른다."""
from __future__ import annotations

import re

from ..domain import fields as F
from ..domain import ranks
from . import late_when, morph as MO, place as P, revise_words, shape as SH
from .engine_text import clean
from .read_common import _TOPIC


_JOSA = re.compile(r"(?:은|는|이|가|을|를|도|:|：)$")
# 고쳐 달라는·바뀌었다는 말: 값 뒤에 오는 꼴과 값 없이 온 꼴
_CHANGED = r"(?:변경|수정|정정|교체|조정|바꿔|바꾸|바뀌|바뀐|바뀜|바꼈|연기|앞당|늦추|늦춰|옮기|옮겨|옮겼|고쳐|고치|확인(?:되|됐|됨)|확정(?:되|됐|됨)|밝혀)"
_DONE = rf"(?:다시\s*)?{_CHANGED}\S*+(?:\s+(?:주|줘|줄|드리|드립|부탁|바랍|바라|바람|요청|요망|했|합|됐|되|됨|할|하|예정|필요)\S*+){{0,2}}+"  # '변경해 주시기 바랍니다'
_TO = re.compile(rf"^(?P<v>.+?)\s*(?:으로|로)\s*{_DONE}$")
_AFTER = re.compile(rf"(?:으로|로)\s*{_DONE}(?:,\s*|\s+)(?=\S)")  # 고치는 말이 끝난 자리: 뒤는 다른 말이다('…로 정정하고 | 의결요구로 건의합니다')
_TO_BARE = re.compile(r"^(?P<v>.+?)\s*(?:으로|로)$")  # '통보처를 인사처로, (입소 예정일을 …로 변경)': 서술어를 함께 쓰는 나열
_ONLY = re.compile(rf"^{_DONE}$")
_SO = re.compile(rf"^(?P<v>.+?)(?:이니|이므로|이라서?|이어서|여서)\s*{_DONE}$")  # '행정반이니 고쳐 주시고'
_RIGHT = re.compile(r"\s*(?:이|가)\s*맞(?:고|으며|습니다|아요|음|는데요?|네요)[,\s]*$")  # '행정반이 맞고'
_CLOSED = re.compile(r"(?:이고요?|(?:이었|였|했|됐|되었)(?:고요?|으며)|이며|맞고요?|맞으며)[,\s]*$")  # 값을 다 말한 마디의 끝: 뒤는 다른 말이다
_PAIR = re.compile(r"^(?P<a>.+?)\s*(?P<k>→|->|⇒|=>|에서(?=\s)|(?:이|가)?\s*(?:아니라|아니고|아닌|말고)(?=\s)|(?:이)?라고\s*(?:했|적었|썼|말했|말씀드렸)\S*(?=\s))\s*(?P<b>\S.*)$")
_TAIL = re.compile(r"(?:이고요?|이며|이구요|인데요?)[,\s]*$|(?<=[\d일월시분년])(?:고요?|며)[,\s]*$")


def _sq(s: str) -> str:
    return re.sub(r"\s+", "", s)


def _heads(clause: str) -> list[tuple[str, str, str]]:
    """마디 첫머리에서 항목 이름이 될 수 있는 말(긴 것부터): (붙여 쓴 이름, 나머지 말, 조사 — 없으면 '')."""
    ws = clause.split()
    out = []
    for n in range(min(6, len(ws) - 1), 0, -1):
        head, rest = " ".join(ws[:n]), " ".join(ws[n:])
        head = re.sub(r"\([^()]*\)(?=\S{0,2}$)", "", head)  # 화면의 항목 이름에 붙은 풀이('의견제출처(부서·연락처)를')
        bare = _JOSA.sub("", head)
        if bare != head and bare.strip():
            out.append((_sq(bare), rest, head[len(bare):]))
        out.append((_sq(head), rest, ""))
    return out


def _noun(v: str) -> str:
    """'…소회의실이었습니다', '병장이었네요' → 이름만: 마지막 '이다'부터 끝까지가 어미뿐이면 뗀다."""
    tk = MO.toks(v)
    at = max((i for i, t in enumerate(tk) if t.tag == "VCP"), default=None)
    if at and all(t.tag.startswith(("E", "SF", "SP")) or t.tag == "JX" for t in tk[at + 1:]):
        return v[: tk[at].start].rstrip()
    return v


def _says_old(p: re.Match, now: str) -> bool:
    """'A에서 B'·'A가 아니라 B'의 A가 옛 값인가: '본부에서 떨어진 창고'의 '에서'는 옛 값을 가리키지 않는다."""
    a, b = p.group("a"), p.group("b")
    return (p.group("k") != "에서" or _sq(ranks.canonical(a)) in _sq(now) or _sq(a) in _sq(now)
            or all(any(late_when.dt_parts(_dotted(x)).values()) for x in (a, b)))


def _value(rest: str, josa: str = "", now: str = "") -> tuple[str, bool, str]:
    """(새 값을 말한 부분, 고치는 말이 있었나, 말한 옛 값). 값 없이 바뀌었다고만 했으면 ('', True, '')."""
    t = rest.strip().rstrip(".!~ ").strip()
    if _ONLY.match(t):
        return "", True, ""
    m = _TO.match(t) or (_TO_BARE.match(t) if josa in ("을", "를") else None)
    v, cue = (m.group("v"), True) if m else (t, False)
    so = None if m else _SO.match(t)
    v, cue = (so.group("v"), True) if so else (v, cue)
    p, old = _PAIR.match(v), ""
    if p and _says_old(p, now):
        v, cue, old = p.group("b"), True, p.group("a").strip("‘’'\"“” ,")
    v = revise_words._LEAD.sub("", v.strip())  # '확인해 보니 3생활관'
    v = _TAIL.sub("", _noun(_RIGHT.sub("", v)).strip().strip("‘’'\"“” ")).strip()
    return clean(v).strip(" ,"), cue, old


def _sentence_like(v: str) -> bool:
    """값 속에 문장 조각이 있는가(이음·끝맺음 어미, 주어·목적어·주제 조사). 이름·장소·부대 칸에 넣지 않는다 — 혐의사실 문장이 깨진다."""
    return any(t.tag in ("EC", "EF", "JKS", "JKO", "VCP") or (t.tag == "JX" and t.form in ("은", "는", "도")) for t in MO.toks(v))


def _predicate(v: str) -> bool:
    """서술어로 끝나는 말인가(이름·부대·장소 같은 값은 명사로 끝난다)."""
    tk = [t for t in MO.toks(v) if not t.tag.startswith("S") or t.tag in ("SN", "SL", "SH")]
    if tk:
        return tk[-1].tag in ("EF", "EC", "ETN", "EP", "ETM")
    return bool(re.search(r"(?:다|요|죠|음|함|됨)$", v))


def _dotted(v: str) -> str:
    """값 끝의 마침표를 떼면서 날짜의 점까지 떨어진 것을 되돌린다('12. 4' → '12. 4.')."""
    return v + "." if re.search(r"(?<!\d)\d{1,2}\.\s*\d{1,2}$", v) else v


def _memo_ok(said: str) -> bool:
    """조사도 고치는 말도 없이 '항목 값'으로만 적은 메모의 값인가: 짧은 명사구(조사가 붙은 낱말이 있으면 다른 문장이다)."""
    return len(said) <= 40 and not any(t.tag in ("JKS", "JKO", "JKB", "JKC", "JX", "JKQ") for t in MO.toks(said))


def _stems(v: str) -> set[str]:
    """말의 내용 낱말(명사·동사·형용사의 으뜸꼴)."""
    return {t.form for t in MO.toks(v) if t.tag.split("-")[0] in ("NNG", "NNP", "VV", "VA", "XR")} - F.GENERIC_WHY


# 프로그램에 고쳐 달라는 말('…로 고쳐 주세요', '오타가 있네요', '잘못 적었습니다')과, 고치는 말일 수도 있는 말('… 아니라 …', '…가 맞습니다')
_ASK_FIX = re.compile(r"(?:변경|수정|정정|교체|바꿔|바꾸|고쳐|고치|맞춰)\S*\s*(?:주|줘|부탁|바랍|바라|바람|요청|요망|드리|드립|합니다|해야|할게|하겠)|(?:바꿔|고쳐)야|오타|오기"
                      r"|(?:잘못|틀리게)\s*(?:\S+\s+)?(?:적|쓴|썼|입력|기재|기록|들어|넣|됐|되)|틀렸|틀린")
_MAY_FIX = re.compile(_CHANGED + r"|아니라|아니고|아닌|말고|맞습|맞아|맞는|맞음|실제로는|→|->|라고\s*(?:했|적었|썼|말)|라\s*(?:했|적었|썼)|적었는데|잘못")


def _asks_fix(p: str) -> bool:
    """프로그램에 고쳐 달라는 말인가. '김가성으로 적어야 합니다'(값 + 조사 '(으)로' + 적다)도 — '따로 써야 하는'의 '로'는 조사가 아니다."""
    if _ASK_FIX.search(p):
        return True
    tk = MO.toks(p)
    return any(a.tag == "JKB" and a.form in ("로", "으로") and b.tag == "VV" and b.form in ("적", "쓰") and c.form in ("어야", "아야")
               for a, b, c in zip(tk, tk[1:], tk[2:]))


def _asks(clause: str) -> bool:
    return "?" in clause or MO.asks(clause) or bool(P._WHWORD.search(clause))


def _swap(now: str, old: str, new: str) -> str:
    """적힌 값의 일부를 바꾼다. 새 값 끝의 낱말이 바로 뒤에 이미 적혀 있으면 겹쳐 쓰지 않는다('본관 2층 회의실' + 2층 → '3층 회의실')."""
    tail, ws = now[now.find(old) + len(old):].split(), new.split()
    n = next((k for k in range(min(len(tail), len(ws) - 1), 0, -1) if ws[-k:] == tail[:k]), 0)
    return revise_words.swap(now, old, " ".join(ws[: len(ws) - n]))


def _old_part(now: str, before: str) -> str:
    """새 값 앞에서 말한 옛 값이 적힌 값의 일부이면 그 부분('2층이 아니라 3층 회의실' — 적힌 값 '본관 2층 회의실' → '2층')."""
    m = _PAIR.match(before + "x") or re.match(r"^(?P<a>.+?)(?:이|가)?\s*(?:아니라|아니고|아닌|말고)\s*$", before)
    a = (m.group("a") if m else "").split()
    for n in range(len(a), 0, -1):
        part = " ".join(a[-n:])
        if part == now:
            return ""  # 적힌 값 전체를 옛 값으로 말했다: 새 값이 통째로 들어간다
        if len(part) >= 2 and part in now:
            return part
    return ""


def _as_typed(clause: str, nm: str) -> str:
    """띄어쓰기를 뺀 이름을 담당자가 친 그대로('위원회개최일시' → '위원회 개최 일시')."""
    m = re.search(r"\s*".join(map(re.escape, nm)), clause)
    return m.group() if m else nm


def _clauses(text: str, starts) -> list[str]:
    """문장으로, 문장 안에서는 쉼표·이음 어미 뒤가 항목 이름으로 시작할 때만 나눈다."""
    out: list[str] = []
    for sent in SH.sentences((text or "").strip()):  # 날짜의 마침표('2026. 12. 16.')는 문장 끝이 아니다
        cur = ""
        for piece in re.split(r"(?<=,)\s+|\s*[;/]\s+|\n+", sent):
            for c in (MO.split_clauses(piece) if MO.on("k") else [piece]):
                if cur and (starts(c) or (starts(cur) and (_TOPIC.match(c) or (_CLOSED.search(cur) and not _ONLY.match(c.rstrip(".!~ ")))))):  # 항목을 말한 마디 뒤의 새 주제('건의는 …')
                    out.append(cur)
                    cur = c
                else:
                    cur = f"{cur} {c}".strip()
        if cur.strip():
            out.append(cur)
    cut: list[str] = []
    for c in out:
        m = _AFTER.search(c) if starts(c) else None
        cut += [c[: m.end()], c[m.end():]] if m else [c]
    out = cut
    return [x.strip(" ,") for x in out if x.strip(" ,")]


_ANNOUNCE = re.compile(r"^[가-힣\s]{0,16}?(?:고칠게요|고치겠습니다|고칩니다|(?:정정|수정)(?:하겠습니다|할게요|합니다|드립니다|드릴게요|함|사항(?:입니다|임)?))[.!\s:]*$")


def _join(keep: list[str], text: str) -> str:
    """남은 마디를 잇는다. 사이에서 떼어 낸 말이 없으면 친 그대로 잇고, 있으면 문장으로 끊는다
    ('사유는 합의했고 초범이라서요'에서 '사유는'만 떼었는데 '합의했고. 초범이라서요'가 되지 않게)."""
    if len(keep) < 2:
        return keep[0] if keep else ""
    out, at = "", 0
    for x in keep:
        i = text.find(x, at)
        between = text[at:i] if i >= 0 else None
        if out and between is not None and not re.search(r"[가-힣A-Za-z0-9]", between):
            out += re.sub(r"\s+", " ", between) or " "
        elif out:
            out += " " if out.endswith((".", "!", "?")) else ". "
        out += x
        at = i + len(x) if i >= 0 else at
    return out if out.endswith((".", "!", "?")) else out + "."
