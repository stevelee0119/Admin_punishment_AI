"""달라진 점 읽기의 말: 어느 칸을 가리키는 낱말인지, 새 값이 놓이는 꼴, 조사 맞추기."""
from __future__ import annotations

import re

from ..domain.hangul import jong
from ..domain import fields as F
from . import edit as ED, shape as SH
from .revise_values import Tok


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
        if spec.key in SENT_KEYS:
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
    return re.compile("|".join(sorted(map(re.escape, words), key=lambda w: (-len(w), w))))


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
_WRONGLY = r"(?:잘못\s*|처음에\s*|틀리게\s*)?"
_WAS_BUT = re.compile(r"(?:이)?(?:라고|라|다고)\s*" + _WRONGLY + r"(?:했|적었|말씀\s*드렸|말했|보고했|알았|알고\s*있었|들었|되어\s*있|돼\s*있|기재)\S*?(?:는데|지만|으나|으니|더니)\s*,?\s*"
                      r"|(?:인\s*줄|인\s*걸로|으로|로)\s*" + _WRONGLY + r"(?:알았|알고\s*있었|적었|보고했|되어\s*있|돼\s*있)\S*?(?:는데|지만|으나)\s*,?\s*")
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
_QUOTING = r"(?:이)?(?:라고|라)\s*(?:하|합|해|했|한|진술|말|들었|확인)"  # 값을 옮겨 말한 꼴('…(이)라고 진술')
_SAID = (r"(?:(?:으로|로)\s*" + _CHANGE_VERB + r"\S*(?:\s+\S+){0,2}"
         r"|" + _REQ_VERB +
         r"|(?:이|가)\s*(?:맞|옳|정확|사실)\S*(?:\s+\S+){0,1}"
         r"|" + _QUOTING + r"\S*(?:\s+\S+){0,1}"
         r"|" + _COPULA + r")")
_TAIL = re.compile(r"\s*(?:" + _SAID + r"|이요|요|야|(?:이었|였)(?:고|으며|으나)|이고|이며)[\s.!~…]*$")
_SAID_END = re.compile(r"\s*" + _SAID + r"[\s.!~…]*$")          # 값을 말한 꼴(‘…는 ○○였습니다’) — 끝의 '요'만으로는 아니다
# 값 바로 뒤에 온 서술('22시경이었다고 합니다', '3회로 바뀌었어요'): 그 값이 이 문장이 말하는 내용이다
_PRED = re.compile(r"\s*(?:경|쯤|정도|가량|씩|이나)?\s*(?:부터|까지)?\s*(?:(?:으로|로)\s*" + _CHANGE_VERB + r"|(?:이|가)\s*(?:맞|옳|정확)|" + _QUOTING +
                   r"|이었|였|(?:이)?(?:랍니다|래요|래(?![가-힣])|라네요)|이에요|예요|이야|입니다|임(?![가-힣]))")
_JOSA_PAIRS = (("을", "를"), ("이", "가"), ("은", "는"), ("으로", "로"), ("과", "와"), ("이랑", "랑"), ("아", "야"))
_JOSA_ONE = ("에서", "에게", "한테", "께", "에", "의", "도", "만", "까지", "부터")
_JOSA_ALL = sorted({j for p in _JOSA_PAIRS for j in p} | set(_JOSA_ONE), key=len, reverse=True)
_CAUSE_END = re.compile(r"(?:아서|어서|해서|여서|라서|워서|니까|때문에?|때문이|다는\s*이유로?|라는\s*이유로?|려고|기\s*위해서?|기\s*위하여)(?:가|는|도|요)?$")


def _closed(word: str) -> bool:
    ch = word[-1:] if word else ""
    if "가" <= ch <= "힣":
        return jong(ch) != 0
    return ch in "0136780" or ch.upper() in "LMNR"  # 숫자·영문은 소리로(영·일·삼·육·칠·팔 / 엘·엠·엔·알)


def _rieul(word: str) -> bool:
    ch = word[-1:] if word else ""
    return jong(ch) == 8 or ch in "178"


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
