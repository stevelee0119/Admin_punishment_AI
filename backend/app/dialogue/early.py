"""2~4단계 답 읽기 보강(2026-12-06, 새 개발 세트에서 찾은 일반 결함).

문장 목록이 아니라 꼴로 읽는다. 이 모듈의 읽기 함수는 글만 본다(사건 정보는 엔진이 넣는다).
- victim_prefs  : 피해자 권리 고지·진술 의사·일정 안내·결과 통보 — 주제 낱말이 나온 조각마다 그 조각의 서술어로 긍정·부정을 읽는다
- crime_status  : 형사처벌·변상 진행 — 형사·변상을 말한 마디의 끝맺음(없다 / 모른다 / 그 밖은 진행 내용)으로 읽는다
- execution     : 집행 여건 — 모든 마디가 '없다'로 끝나면 지장 없음, 아니면 사정 있음
- request_method: 개최일시 안내 신청 방법 — 매체(서면·전화·문자)가 방식(직접·방문)보다 먼저
- material_tidy : 자료 목록 답에서 말머리·끝 서술어·합계를 뗀다
"""
from __future__ import annotations

import re

from . import shape as SH

_END = r"[\s.!~,…]*$"

# ---------- 부정 ----------
# 서술어를 부정하는 꼴. '안내'·'안전'의 '안'은 부정이 아니다(띄어 쓴 '안'이거나 바로 뒤가 용언일 때만).
_NEG = re.compile(r"(?<![가-힣])(?:안|못)\s+[가-힣]|(?<![가-힣])(?:안|못)(?=[하한할해했함받원됐되된줬주준])|않|아니|아닙|아님|없|싫|거부|거절|사양|포기|"
                  r"불필요|불희망|불원|불참|원치|말고(?=\s|$)|(?<![A-Za-z])[Xx](?![A-Za-z])|ㄴㄴ")
# 마디의 마지막 서술어가 '없다·아니다·안 됐다'인 꼴(있고 없음을 말하는 끝맺음)
_NEG_END = re.compile(r"(?:없(?:는|다는|을)\s*(?:것|거|걸|듯)\S*(?:\s*\S+){0,2}|없\S{0,6}|아님\S{0,3}|아닙니다|아니에요|아녜요|아니야|"
                      r"안\s*(?:됐|됨|되었|했|함|받았|받음|잡혔)\S{0,5}|않\S{1,6}|못\s*(?:했|함|받았)\S{0,5}|"
                      r"(?<![A-Za-z])[Xx]|무관\S{0,4}|ㄴㄴ)" + _END)


def neg(text: str) -> bool:
    return bool(_NEG.search(SH.norm(text or "")))


def neg_end(text: str) -> bool:
    return bool(_NEG_END.search(SH.norm(text or "")))


# ---------- 뺀 것('A 말고 B', 'A가 아니라 B', 'A는 안 맞고 B') ----------
_REJECTED = re.compile(r"^\s*(?:은|는|이|가|도)?\s*(?:말고|아니라|아니고|빼고|아닌|아니)")
# 낱말이 든 마디의 끝: 문장 부호나 이음 끝('…고 ', '…지만 ', '…는데 ')
_CLAUSE_CUT = re.compile(r"[,.;!?…]|(?<=[가-힣])(?:고|지만|는데|은데|며|면서|되|니까|어서|아서|해서)(?=\s|$)")


# 그 마디의 서술어가 '그대로다·맞다·같다·변동 없다'인 꼴('첫 번째는 그대로고', '첫 번째 건은 맞고')
_UNCHANGED = re.compile(r"^\s*(?:은|는|도|이|가)?\s*(?:그대로|맞|같|변동\s*없|변경\s*없|문제\s*없|이상\s*없|달라진\s*(?:게|것|점)\s*없)")


def unchanged_after(t: str, end: int) -> bool:
    """t[end:]가 바로 앞 낱말(몇 번째 일)이 달라지지 않았다는 말인가('첫 번째는 그대로고 두 번째는 …')."""
    return bool(_UNCHANGED.match(t[end:]))


def rejected_after(t: str, end: int) -> bool:
    """t[end:]가 바로 앞 낱말(번호·조문·매체)을 빼는 말인가: '말고·아니라'가 붙었거나, 그 낱말이 든 마디의 서술어가 부정이다
    ('1번은 안 맞고 2번이요', '2번은 아닌 것 같고 1번으로', '서면으로 안 하고 전화로'). 문장 목록이 아니라 마디의 끝맺음으로 본다(2026-12-07 감사)."""
    rest = t[end:]
    if _REJECTED.match(rest):
        return True
    m = _CLAUSE_CUT.search(rest)
    clause = rest[: m.end()] if m else rest
    # 번호 뒤에 다른 낱말을 견주어 고친 말('두 번째 자료는 진술서가 아니라 진술조서예요')은 그 낱말을 뺀 것이지 번호를 뺀 것이 아니다:
    # '아니라·말고' 앞에 두 낱말 이상이 있으면 마디의 서술어는 그 뒤다('두 번째 일 말고'처럼 번호의 중심어 하나뿐이면 번호를 뺀 말)
    c = re.search(r"아니라|아니고|말고", clause)
    if c and len(clause[: c.start()].split()) >= 2:
        return neg(clause[c.end():])
    return neg(clause)


def anchored(text: str, anchors: dict[str, re.Pattern]) -> list[tuple[str | None, str]]:
    """글을 주제 낱말이 나오는 자리에서 잘라 (주제, 조각)으로 돌려준다. 첫 주제 낱말 앞의 말은 (None, 조각).
    같은 주제 낱말이 잇달아 나오면 한 조각이다('형사처벌이나 변상')."""
    marks = sorted((m.start(), k) for k, rx in anchors.items() for m in rx.finditer(text)
                   if not re.match(r"상(?![가-힣])", text[m.end():]))  # '일정상 …'의 '일정상'은 까닭을 뜻하는 꾸밈말이다
    if not marks:
        return [(None, text)]
    out: list[tuple[str | None, str]] = []
    if text[: marks[0][0]].strip():
        out.append((None, text[: marks[0][0]]))
    i = 0
    while i < len(marks):
        j = i + 1
        while j < len(marks) and marks[j][1] == marks[i][1]:
            j += 1
        out.append((marks[i][1], text[marks[i][0]: marks[j][0] if j < len(marks) else len(text)]))
        i = j
    return out


# ---------- 피해자 권리·의사 ----------
V_ANCHORS = {
    "rights": re.compile(r"권리|고지|진술권"),
    "statement": re.compile(r"진술(?!\s*(?:서|조서|권))|출석|참석"),
    "schedule": re.compile(r"일정|개최\s*일시|개최\s*일자|개최\s*(?:날짜|안내)|언제\s*열리|일시\s*안내"),
    "result": re.compile(r"결과|처분\s*(?:내용\s*)?통보"),
}
_GLUED_NEG = re.compile(r"(" + "|".join(rx.pattern for rx in V_ANCHORS.values()) + r")(안|못)(?=[하한할해했함받원])")
# 말머리로 쓴 '○○ 결과'('확인 결과 진술은 안 하겠대요', '면담 결과 일정 안내만 받겠대요': 알아본 끝에): 결과 통보를 바라는 말이 아니다.
# 꼴로 가린다 — 조사 없는 '결과' 뒤에 서술어 없이 곧 다른 주제 낱말(권리·진술·출석·일정)이 온다. '결과'가 제 서술어를 가지면
# ('징계 결과 문자로 알려 달래요', '처분 결과 나오면 알려 달래요') 결과 통보를 말한 것이다(2026-12-07 감사 → 3차 점검에서 좁힘:
# 뒤 낱말 목록에 없으면 모두 말머리로 보던 규칙이 결과 통보를 바라는 말을 지웠다).
_RESULT_OBJ = r"(?:통보|통지|안내|알|받|원|희망|요청|신청|보내|전달)"
_PRED_FORM = r"[^\s.,!?]*(?:고|서|며|면|지만|는데|은데|다|요|니다|까)(?=[\s.,!?~]|$)"
_ADV_RESULT = re.compile(r"(?<=[가-힣]{2})(\s*)결과(?=\s+(?:(?!" + _RESULT_OBJ + r")(?!" + _PRED_FORM + r")[^\s.,!?]+\s+){0,3}?(?:"
                         + "|".join(V_ANCHORS[k].pattern for k in ("rights", "statement", "schedule")) + r"))")
# 서술어 없이 이름만 말한 조각('진술이랑 ', '일정 안내, '): 뒤 조각의 서술어를 함께 쓴다
_FRAG_END = re.compile(r"(?:안내|통보|진술|출석|참석|일정|결과|신청|의사|권리|고지|일시|여부)\s*(?:이랑|랑|와|과|하고|이나|나|도|은|는|만|이|가|을|를|및)?"
                       r"(?:요)?[\s,·/]*$")
# 담당자가 확인만 했다는 말('진술 의사만 확인했어요'): 피해자의 뜻은 뒤 문장이 말한다
_CHECKED = re.compile(r"(?:의사|여부|희망)\S{0,2}\s*(?:만|은|는|도|을|를)?\s*(?:확인|파악|체크)\S*" + _END + r"|(?:물어|여쭤)\s*(?:봤|보았)\S*" + _END)
_ALL_NO = re.compile(r"(?:아무\s*것도|전부|모두|둘\s*다|(?<![가-힣])다)\s*(?:필요\s*없|원하지\s*않|원치\s*않|안\s*원|싫|거부)")
# 피해자가 아직 정하지 못했다는 말(전해 들은 꼴 포함: '진술할지는 아직 모르겠대요', '생각해 보겠대요')
# 동사는 활용꼴 전체로 본다(보다: 보·본·볼·봅·봐·봤, 하다: 해·하·한·합·할·했 — 낱말 한 꼴만 보면 '생각해 본답니다'를 놓친다)
_V_UNSURE = re.compile(r"모르겠|모른대|모른다고|생각\s*(?:중|해\s*[보본볼봅봐봤])|고민\s*(?:중|[해하한합할했])|미정|못\s*정[했한할하해]|정하지\s*못"
                       r"|결정\s*(?:을|은)?\s*(?:못|안)")
# 주제 낱말 없이 '알렸다·안내했다'고만 한 마디: 이 질문에서는 권리를 알렸다는 말이다
_TOLD = re.compile(r"알렸|알려\s*(?:줬|주었|드렸|드림|줌)|(?:안내|설명|고지|말씀)\S{0,2}\s*(?:(?:아직\s*)?(?:안|못)\s*)?"
                   r"(?:했|함|하였|드렸|드림|마쳤|끝냈|완료|해\s*(?:줬|주었|드렸))")


# 할 수 없다는 서술(형용사 '어렵다·힘들다'의 활용꼴 전체와 '곤란·불가·무리'): 바라는 것을 하지 않겠다는 뜻이다.
# 낱말 한 꼴('어렵대요')만 보지 않는다 — '어려워요·어려울 것 같대요·힘듭니다·힘든 상황이래요'도 같은 말이다(2026-12-07 3차 점검).
# '안 된다·못 한다'는 부정 꼴(_NEG)이 읽는다.
_HARD = re.compile(r"(?:어렵|어려[우워운울웠]|힘들|힘든|힘드|힘듭|힘듦|곤란|불가|무리)[가-힣]*")
# 그 서술을 부정한 꼴('어렵지 않대요', '무리 없답니다', '무리는 아니래요'): 할 수 있다는 말이다
_HARD_NOT = re.compile(r"^\s*(?:(?:은|는|도|가|이)\s*)?(?:않|없|아니|아닙|아님)[가-힣]*")
# 까닭·조건·양보로 이어 쓴 끝('어려워서 …', '어려우면 …', '어렵지만 …'): 뒤에 말이 더 있으면 뜻은 뒤 서술어가 정한다
_SUBORD = re.compile(r"(?:서|면|니까|지만|[는은운든인한]데|도)(?:요)?$")


# 양보·배경으로 이어 쓴 끝('어렵지만', '어려운데', '어려워도'): 마디가 여기서 끊겼으면 뒤 마디가 같은 것을 이어 말할 수 있다
_CONCESSIVE = re.compile(r"(?:지만|[는은운든인한]데|도)(?:요)?$")


def _hard(t: str) -> tuple[str, bool]:
    """(부정된 '어렵다'를 뺀 글, 할 수 없다는 서술로 끝났는가)."""
    ms = list(_HARD.finditer(t))
    if not ms:
        return t, False
    m = ms[-1]
    n = _HARD_NOT.match(t[m.end():])
    if n:
        return t[: m.start()] + t[m.end() + n.end():], False
    if _SUBORD.search(m.group(0)) and t[m.end():].strip():
        return t, False
    return t, True


def _hard_but(seg: str) -> bool:
    """조각이 '어렵지만·어려운데'로 끝났는가(뒤 마디가 주제 낱말 없이 서술어만 말하면 그 서술어가 뜻을 정한다: '진술은 힘들지만 하겠답니다')."""
    t = SH.norm(seg).strip()
    ms = list(_HARD.finditer(t))
    return bool(ms) and not t[ms[-1].end():].strip() and bool(_CONCESSIVE.search(ms[-1].group(0)))


# 안긴 물음('진술할지', '받을지는', '원하는지도', '할 건지'): 그 뜻을 정했다는 말이 아니다. 부정의 '-지'('하지 않')는 아니다 —
# 관형형 뒤의 '지'만(받침 ㄹ: '할지·받을지', '-는지·-은지·-ㄴ지·-건지')
_EMBED_TAIL = r"(?:는|도|를|조차|부터|와|과|랑|이랑|나|하고)?(?:요)?"   # 안긴 물음 뒤의 조사(이음 조사 포함: '진술할지와')
_EMBED_NJI = re.compile(r"[가-힣]*(?:는|은|건|런)지" + _EMBED_TAIL + r"$")
# 뒤 서술어가 정하다·알려 주다(앞으로 정하거나 알려 주겠다는 말)면 아직 정해지지 않았다
_DECIDE_LATER = re.compile(r"(?:정한|정할|정하겠|정하기로|결정한|결정할|결정하겠|결정하기로|알려\s*(?:준|줄|주겠|주기로)|답을?\s*(?:준|줄|주겠|주기로)|회신\s*(?:준|줄|주겠|주기로|한|할))\S*" + _END)


# 서술어 없이 이름으로 맺은 조각('진술하는 것과', '진술이든'): 뒤 조각의 서술어가 함께 걸린다
_NOMINAL_END = re.compile(r"(?:(?:것|거)(?:과|이랑|랑|이나|나|도|은|는|이|가|을|를)?|[가-힣](?:이든|든|이든지|든지))(?:요)?[\s,·/]*$")


def _embed_word(w: str) -> bool:
    w = re.sub(r"[.,!?~…]+$", "", w)
    m = re.fullmatch(r"([가-힣]*?)([가-힣])지" + _EMBED_TAIL, w)
    return bool(_EMBED_NJI.match(w) or (m and _jong(m.group(2)) == 8))


def _embedded(t: str) -> tuple[bool, str]:
    """조각에 안긴 물음이 있는가 → (있음, 그 뒤의 말). '할지 말지'·'할지 안 할지'는 한 물음이다."""
    words = t.split()
    idx = [i for i, w in enumerate(words) if _embed_word(w)]
    if not idx:
        return False, ""
    return True, " ".join(words[idx[-1] + 1:])


def _pol(seg: str) -> str | None:
    """조각의 뜻: yes / no / unknown / check(확인만 함) / None(서술어 없는 조각)."""
    t = SH.norm(seg).strip()
    t = _GLUED_NEG.sub(lambda m: m.group(1) + " " + m.group(2), t)
    if _FRAG_END.search(t) and not neg(t):
        return None
    if SH.undecided(t) or _V_UNSURE.search(t):
        return "unknown"
    if _CHECKED.search(t) and not neg(t):
        return "check"
    emb, rest = _embedded(t)
    if (emb and not rest.strip(" .,!~")) or _NOMINAL_END.search(t):
        return None             # '진술할지 (일정 안내 받을지 아직 못 정했대요)', '진술하는 것과 (…)': 뒤 조각의 서술어를 따른다
    if emb and neg(rest) and not _CHECKED.search(rest) and not SH.inquires(rest):
        return "unknown"        # '진술하고 싶은지 아직 말을 안 해요': 뜻을 밝히지 않았다는 말이다('물어보니 안 하겠대요'는 뜻이다)
    if emb and (SH.undecided(rest) or SH.defers(rest)):
        return "unknown"        # '…받을지는 좀 더 생각해 본답니다': 안긴 물음 뒤가 미루는 말이다
    if _DECIDE_LATER.search(t) and (emb or not re.search(r"[가-힣]{1,3}(?:다|라|자)고\s+\S*$", t)):
        return "unknown"        # '진술할지는 다음 주에 정한대요', '상의해 보고 정한대요'('하겠다고 정했대요'는 정한 것이다)
    t, hard = _hard(t)
    return "no" if hard or neg(t) else "yes"


_STATE_WORD = re.compile(r"진술(?!\s*(?:서|조서|권))")


def _statement_pol(seg: str) -> str | None:
    """진술 의사 조각의 뜻. 한 조각에 '진술'과 '출석·참석'을 함께 말했으면 '진술'을 말한 부분이 뜻을 정한다
    ('출석 없이 서면 진술을 원한대요' → 바람): 이 칸은 진술할 뜻이고 출석·참석은 그 방법이다."""
    marks = list(V_ANCHORS["statement"].finditer(seg))
    if len({bool(_STATE_WORD.match(m.group(0))) for m in marks}) < 2:
        return _pol(seg)
    said = [_pol(seg[m.start(): marks[i + 1].start() if i + 1 < len(marks) else len(seg)])
            for i, m in enumerate(marks) if _STATE_WORD.match(m.group(0))]
    said = [p for p in said if p in ("yes", "no", "unknown")]
    return said[-1] if said else _pol(seg)


# 권리를 알렸다는 말의 내용: '…ㄹ 수 있다고/있다는 것·점을', '…에 대해(서는)', '…권·권리·기회를' 바로 뒤(두 낱말 안)에 알렸다는 서술어.
# 그 마디의 주제 낱말(진술·일정 안내·결과 통보)은 알려 준 권리의 내용이지 피해자의 희망이 아니다(희망은 '하겠다고·원한다고').
_RIGHT_CONTENT = re.compile(r"(?:수\s*있(?:다고|다는\s*(?:것|점|건|걸|사실)\S{0,2}|음을)(?:는|도)?|에\s*(?:대해|대하여|관해|관하여)(?:서)?(?:는|도)?"
                            r"|(?:권리|권|기회)(?:이|가|은|는|을|를|도)?)\s*(?:[^\s,.]+\s+){0,2}?$")
_CAN_AND = re.compile(r"수\s*있(?:고|으며)(?:요)?[\s,]*$")


def _told_content(clause: str) -> tuple[str, str] | None:
    """알려 준 권리의 내용을 말한 마디면 (알렸다는 서술어까지, 그 뒤의 말) — '진술할 수 있다고 알려 줬는데 / 진술은 안 하겠대요'.
    아니면 None."""
    t = SH.norm(clause)
    for m in _TOLD.finditer(t):
        if _RIGHT_CONTENT.search(t[: m.start()]):
            cut = re.match(r"\S*", t[m.end():]).end() + m.end()   # 서술어의 끝맺음('…줬는데', '…했지만')까지
            return t[:cut], t[cut:].strip()
    return None


def _told_split(sent: str) -> list[tuple[str, bool]]:
    """문장을 마디로: (마디, 알려 준 권리의 내용인가)."""
    cls: list[tuple[str, bool]] = []        # (마디, 알려 준 권리의 내용인가)
    for c in SH.clauses(sent, commas=True):
        tc = _told_content(c)
        if tc is None:
            cls.append((c, False))
            continue
        cls.append((tc[0], True))
        if tc[1]:
            cls.append((tc[1], False))      # 알렸다는 말 뒤에 이어진 말은 따로 읽는다('…알려 줬고 진술은 원한다고 했어요')
    for i in range(len(cls) - 2, -1, -1):   # '진술할 수 있고 … 신청할 수 있다고 알려 줬는데': 나란히 이은 앞 마디도 내용이다
        if cls[i + 1][1] and not cls[i][1] and _CAN_AND.search(SH.norm(cls[i][0])):
            cls[i] = (cls[i][0], True)
    return cls


class _Prefs:
    """피해자 의사를 마디마다 읽으며 모은다."""

    def __init__(self):
        self.got: dict[str, str] = {}
        self.carry: list[str] = []   # 앞 문장이 '확인만 했다'고 한 주제
        self.firm = False            # '진술'을 말한 마디로 진술 의사를 정했는가: 출석·참석만 말한 마디가 뒤집지 않는다
        self.new_sentence()

    def new_sentence(self) -> None:
        self.pend: list[str] = []
        self.soft: list[str] = []    # '어렵지만'으로 끝난 조각의 주제: 바로 뒤 마디가 서술어만 말하면 그 뜻으로 바꾼다
        self.said_pred = self.seen = False

    def put(self, keys: list[str], p: str, seg: str | None = None) -> None:
        for a in keys:
            if a == "statement" and seg is not None:
                named = bool(_STATE_WORD.search(seg))
                if self.firm and not named:
                    continue   # '진술은 하고 싶은데 출석은 어렵대요': 진술할 뜻은 그대로다
                self.firm = self.firm or named
            self.got[a] = p

    def told(self, cl: str) -> None:
        """권리를 알렸다는 말."""
        if _TOLD.search(SH.norm(cl)):
            self.got["rights"] = "no" if neg(cl) else "yes"

    def predicate_only(self, cl: str) -> None:
        """주제 낱말이 없는 마디: 앞에서 말한 주제의 서술어일 수 있다."""
        p = _pol(cl)
        if (self.pend or self.carry or self.soft) and p in ("yes", "no", "unknown"):
            self.put(self.soft, p)
            self.put(self.pend + self.carry, p)
            self.pend, self.carry, self.soft, self.said_pred = [], [], [], True
        elif "rights" not in self.got:
            self.told(cl)

    def topic(self, k: str, seg: str) -> None:
        """주제 낱말이 든 조각 하나."""
        if k == "rights":
            self.pend = []   # '개최일시 안내 신청 권리'의 앞말은 권리를 꾸미는 말이다
        p = _statement_pol(seg) if k == "statement" else _pol(seg)
        if p == "check":
            self.carry += [a for a in self.pend + [k] if a not in self.carry]
            self.pend = []
        elif p is None:
            self.pend.append(k)
        else:
            self.put(self.pend, p)
            self.put([k], p, seg)
            self.soft = [k] if p == "no" and _hard_but(seg) else []
            self.pend, self.said_pred = [], True
            self.carry = [a for a in self.carry if a != k]

    def clause(self, cl: str) -> None:
        segs = anchored(cl, V_ANCHORS)
        if all(k is None for k, _ in segs):
            self.predicate_only(cl)
            return
        self.seen, self.soft = True, []
        for k, seg in segs:
            if k is not None:
                self.topic(k, seg)

    def sentence(self, sent: str) -> None:
        self.new_sentence()
        for cl, content in _told_split(sent):
            if content:
                self.told(cl)
                self.pend = []
            else:
                self.clause(cl)
        if self.pend and self.seen and not self.said_pred and not self.carry:
            self.put(self.pend, "yes")   # 문장에 서술어가 없다: 바라는 것을 이름만 말한 답('결과 통보만요')


def victim_prefs(text: str) -> dict[str, str]:
    """말에서 읽은 것만: {'rights'|'statement'|'schedule'|'result': 'yes'|'no'|'unknown'}."""
    text = _ADV_RESULT.sub(lambda m: m.group(1) + "  ", text or "")
    prefs = _Prefs()
    for sent in SH.sentences(text):
        prefs.sentence(sent)
    got = prefs.got
    # 모두를 가리키는 말('아무것도·전부·둘 다')이 있을 때만 세 의사를 함께 적는다. 주제 낱말 없이 '원치 않는다'고만 한 말은
    # 무엇을 바라지 않는지 알 수 없어 적지 않고 다시 묻는다(2026-12-07 2차 점검)
    if not any(k in got for k in ("statement", "schedule", "result")) and _ALL_NO.search(SH.norm(text or "")):
        got.update({"statement": "no", "schedule": "no", "result": "no"})
    return got


# ---------- 개최일시 안내 신청 방법 ----------
_MEDIUM = re.compile(r"서면|문서|신청서|전화|문자|메시지|메신저|카톡|카카오톡|이메일|전자\s*우편|메일|팩스|구두|말로")
_MANNER = re.compile(r"직접|방문|대면")
_METHOD_WORD = {"문서": "서면", "신청서": "서면", "말로": "구두", "카톡": "메신저(카카오톡)", "카카오톡": "메신저(카카오톡)", "메일": "전자우편",
                "이메일": "전자우편", "메시지": "문자"}


def request_method(text: str) -> str | None:
    """신청 방법. 매체(서면·전화·문자…)를 먼저 찾고, 없을 때만 방식(직접·방문)을 쓴다('직접 신청서 서면으로 내고' → 서면)."""
    t = text or ""
    # 뺀 매체('서면이 아니라 전화로', '문자 말고 전화로')는 건너뛴다(2026-12-07 감사)
    m = next((x for rx in (_MEDIUM, _MANNER) for x in rx.finditer(t) if not rejected_after(t, x.end())), None)
    return _METHOD_WORD.get(m.group(0), re.sub(r"\s+", "", m.group(0))) if m else None


# ---------- 형사처벌·변상 ----------
CRIME = re.compile(r"형사|처벌|변상|벌금|수사|입건|기소|송치|공탁|반환|합의금|배상|재판|구속|고소|고발|징역|선고|군사경찰|군검찰|검찰|경찰|법원")
# 형사·변상이 '없다'는 끝맺음. '처벌을 원하지 않는다'처럼 다른 서술의 부정은 넣지 않는다
_CRIME_NONE = re.compile(r"(?:없(?:는|다는|을)\s*(?:것|거|걸|듯)\S*(?:\s*\S+){0,2}|없\S{0,6}|아님\S{0,3}|아닙니다|안\s*(?:됐|됨|되었|했|함|받았|받음)\S{0,5}|"
                         r"(?:진행|입건|기소|처벌|변상|수사|송치)\S{0,3}\s*(?:되지|하지|받지)\s*않\S{1,6}|(?<![A-Za-z])[Xx]|무관\S{0,4}|ㄴㄴ)" + _END)


# 형사 절차가 진행 중이라는 말('경찰에서 조사 중입니다', '군검찰에서 수사하고 있어요')은 아직 모른다는 말이 아니라 진행 내용이다
_PROCESS = re.compile(r"(?:수사|조사|재판|공판|심리|기소|송치)\s*(?:중|진행|하고\s*있|받고\s*있|되고\s*있)")


def crime_status(text: str, type_word: re.Pattern) -> tuple[str | None, str, bool]:
    """→ (형사·변상 상태, 비위 유형을 말한 부분, 유형을 모른다고 했는가).
    상태: None(말하지 않음) / '없음' / '<unknown>' / 진행 내용(형사·변상을 말한 마디들).
    형사·변상 낱말이 나온 마디만 본다. 그 마디 앞머리에 유형 낱말이 있으면 앞머리는 유형 부분이다('직무태만 해당, 형사처벌 없음')."""
    bodies: list[tuple[str, str]] = []
    type_parts: list[str] = []
    type_unknown = False
    for sent in SH.sentences(SH.norm(text or "")):
        for cl in SH.clauses(sent, commas=True):
            m = CRIME.search(cl)
            if not m:
                type_parts.append(cl)
                type_unknown = type_unknown or SH.undecided(cl)
                continue
            body = cl
            if type_word.search(cl[: m.start()]):
                type_parts.append(cl[: m.start()])
                body = cl[m.start():]
            kind = ("unknown" if SH.undecided(body) and not _PROCESS.search(body)
                    else "none" if _CRIME_NONE.search(body) else "said")
            bodies.append((kind, body.strip()))
    kinds = {k for k, _ in bodies}
    if "said" in kinds:
        status = " ".join(b for _k, b in bodies).strip(" ,")
    elif "unknown" in kinds:
        status = "<unknown>"
    elif "none" in kinds:
        status = "없음"
    else:
        status = None
    return status, " ".join(type_parts), type_unknown


# ---------- 집행 여건 ----------
_TOPIC_ONLY = re.compile(r"^(?:[가-힣]+\s*){1,3}(?:은|는|도|부터|먼저)?(?:요)?[\s.!~,]*$")


# 제외하는 말('휴가 가는 거 말고는 없어요', '입원 중이라 어렵고 그 외엔 없습니다'): 앞에 말한 것이 사정이다
_EXCEPT = re.compile(r"[가-힣A-Za-z0-9]\s*(?:말고(?:는|도|엔)?|(?:이)?외(?:에는|엔|에|에도)|빼고(?:는|도)?|빼면|제외하(?:고(?:는|도)?|면))(?=\s|$)")


def excepts(text: str) -> bool:
    """제외하는 말 앞에 제외한 것을 말했는가('휴가 가는 거 말고는' — 예; '그 외에는 없어요'처럼 가리키는 말뿐이면 아니오)."""
    for c in (c for s in SH.sentences(SH.norm(text or "")) for c in SH.clauses(s)):
        m = _EXCEPT.search(c)
        if m and re.sub(r"(?:^|\s)(?:그|이|저|그거|이거|저거|그것|이것|그런\s*거|그\s*밖|그밖)(?=\s|$)", " ", c[: m.start() + 1]).strip():
            return True
    return False


def execution_clear(text: str) -> bool:
    """집행에 지장이 될 사정이 없다는 답인가: 사정을 말한 마디가 없고 모든 마디가 '없다'로 끝난다.
    '○○ 말고는(외에는) 없다'는 ○○이 사정이다(2026-12-07 감사)."""
    cls = [c for s in SH.sentences(SH.norm(text or "")) for c in SH.clauses(s)]
    cls = [c for c in cls if not (_TOPIC_ONLY.match(c) and not neg(c))]
    if excepts(text):
        return False
    return bool(cls) and all(neg_end(c) for c in cls)


# ---------- 자료 목록 ----------
_MAT_LEAD = re.compile(r"^(?:(?:일단|우선|먼저|그리고|아\s*그리고|그래도|그런데|근데|그러면|그럼|그러니까|다만|하지만|그렇지만|또|또한|아마도?|(?:현재|지금|오늘|이제)(?:까지는?|은|는|로서는|로는))\s+)*(?:(?:(?:증거\s*요지|증거\s*자료|핵심\s*자료|자료|증거)(?:에\s*넣을\s*(?:핵심\s*)?자료)?\s*"
                       r"(?:로는|에는|으로는|은|는|도\s*말씀드리면|도)|(?:받은|받아\s*둔|확보한|넣을|올릴)\s*(?:건|것은|거는))\s+)?(?:(?:일단|우선|아마도?)\s+)?")
_MAT_TAIL = re.compile(r"\s*(?:(?:이렇게|해서)\s*)?(?:(?:으로|로|를|을|도|만)\s*)?(?:넣|올리|올릴|하겠|할게|하려|정리|첨부|제출|포함|추가)\S*"
                       r"(?:\s*(?:예정|생각|계획)\S*|\s*뒀\S*|\s*놨\S*|\s*주\S*|\s*뭐)*" + _END)
_ONE_EACH = re.compile(r"(?<=[가-힣A-Za-z])\s*(?:하나|한\s*(?:개|부|건|장))(?=(?:이랑|랑|과|와|하고)\s|\s+해서|\s*,|\s*$)")


# 자료를 받았다·확보했다·있다는 마디 끝 서술어(자료 이름이 아니다): '진술서는 받았는데', '카톡 캡처도 받았어요', 'CCTV도 확보했습니다'
# 받았다는 동사는 낱말 첫머리일 때만(조사·띄어쓰기 뒤): '부여받았어요'(부여받다)는 자료를 받은 말이 아니다
_MAT_GOT = re.compile(r"(?:\s*(?:은|는|도|을|를|이|가|만|까지)\s*|\s+|^)(?:(?:다|모두|전부|이미|벌써|일단)\s*)?"
                      r"(?:받았|받아\s*(?:뒀|놨|놓았|두었)|받음|확보했|확보함|확보\s*(?:했|완료|됐|되었|돼)|입수했|입수함|제출받았|있)\S*" + _END)
# 서술어 마디를 잇는 끝: '…는데·…지만' 뒤, 그리고 '…고' 가운데 서술어 뒤의 것(지난 일·있다 — 받침 ㅆ, 없다·않다, 넣다·올리다·받다).
# 이름을 잇는 '하고·랑'('진술서하고 영상')에서는 나누지 않는다
_MAT_JOIN = re.compile(r"(?:(?:는|은|인|한|건|던)데|지만|(?P<go>고))(?:요)?\s*,?\s+")
_MAT_VERB_GO = re.compile(r"(?:^|\s)(?:넣|올리|받|(?:첨부|포함|제출|확보|추가)하)$")
# 아직 받지 못했다는 끝맺음('녹취록은 아직입니다')·내지 않았다는 서술('진술서는 거부했습니다')
_MAT_NOT_YET = re.compile(r"(?:^|\s)아직(?![가-힣]*\s*(?:도\s*)?(?:있|갖|가지|보관))")   # '아직' — 끝나지 않은 일이다('아직 정리 중인데', '아직입니다')
# 서류·증거 낱말의 끝('…서·…록·…본·…일지·…영상·…사진·…자료·…기록·…문서·…파일·…내역·…명부')
DOC_END = r"(?:서|록|본|일지|영상|사진|자료|기록|문서|파일|내역|명부)"
_DOCLIKE = re.compile(r"(?:[가-힣A-Za-z](?:(?<![에해래면아어여])서|록|본)|일지|영상|사진|자료|기록|문서|파일|내역|명부)$")
# 내지 않았다는 말: 낱말 '거부·거절·불응'이 마디의 서술어일 때만(서류 이름 속의 '진술 거부 확인서', '거절 문자'는 아니다)
_MAT_REFUSED = re.compile(r"(?:거부|거절|불응)(?P<verb>(?:당)?(?:했|하였|해|하고|하며|한|함|하는|할|합|됐|되었|된))?")
# 'X 말고는(외에는·밖에) 없다': X가 자료다
_MAT_ONLY = re.compile(r"^(?P<x>.+?)\s*(?P<mk>밖에|(?:이)?외에(?:는|도)?|(?:이)?외엔|말고(?:는|도)?|빼고(?:는|도)?|빼면)(?P<rest>(?:요)?(?:\s.*)?)$")
_MAT_SWAP = re.compile(r"^(?P<a>.+?[가-힣A-Za-z0-9)])(?:이|가|은|는)?\s*(?:말고|아니라|아니고|빼고)\s+(?P<y>\S.*)$")
# 앞 자료에 덧붙여 말한 마디('그걸 넣으려고 합니다', '둘 다 원본입니다'): 가리키는 말로 시작한다 — 새 자료 이름이 아니다
_MAT_ANAPHOR = re.compile(r"^(?:그거|그것|이거|이것|저거|저것|그게|이게|그건|이건|그걸|이걸|(?:둘|셋|넷|두\s*개|세\s*개)\s*다|모두|전부|각각|다)(?=\s|$)")
# 자료를 차례로 꼽는 말머리('하나는 …, 다른 하나는 …', '첫째는 …', '나머지는 …')
_MAT_ENUM = re.compile(r"^(?:(?:또\s*)?(?:다른|또)\s*)?(?:하나|한\s*(?:개|건|가지)|[첫둘셋넷]째|(?:첫|두|세|네)\s*번째(?:\s*(?:것|거))?|나머지)(?:은|는)\s+")
# 자료에 단 토('아직 원본은 아니지만 …', '정식 문서는 아닌데 …'): 무엇이 아니라는 양보 마디는 자료가 없다는 말이 아니다
_MAT_NOT_BUT = re.compile(r"(?:(?:아직|비록)\s+)?[^\s,]+(?:은|는|이|가)\s+(?:아니(?:지만|긴\s*하지만|긴\s*한데)|아닌데)(?:요)?\s+(?=\S)")
# 무엇이 아니라는 이음 마디('원본은 아닌데요', '정식 문서는 아니고요'): 앞 자료에 단 토다 — 자료 이름이 아니다
_MAT_NOT_COP = re.compile(r"(?:아니(?:고|지만|라서|어서|긴\s*하지만|긴\s*한데)|아닌데)(?:요)?$")
# 'X 말고는(외에는) 다 받았다': X만 빠졌다는 말 — 받은 자료의 이름은 말하지 않았다
_MAT_ALL = re.compile(r"^(?:다|모두|전부|나머지는?)(?=\s|$)")
# 이름 끝의 '뿐'('진술서뿐입니다', '확인서 하나뿐이에요'): 그것만 있다는 말
_MAT_JUST = re.compile(r"\s*(?:하나|한\s*(?:개|부|건|장))?\s*뿐(?:만)?$")
# 이름 뒤에 덧붙인 말의 첫머리('계좌 내역 이 정도 넣으면 …'): 혼자 선 가리킴말 뒤에 서류 낱말이 없으면 이름은 그 앞까지다
_MAT_POINT = re.compile(r"^(?:이|그|저|이런|그런|이렇게|그렇게)$")
_DEICTIC = re.compile(r"(?:^|\s)(?:그|이|저|그거|이거|저거|그것|이것|그런\s*거|그\s*밖|그밖)(?=\s|$)")
# 이름 뒤의 맺음('…입니다', '…이에요', '…이었습니다', '…이고', '…인데')
_MAT_COPULA = re.compile(r"(?:입니다|이에요|예요|이요|(?:이었|였)(?:습니다|어요?|고요?|는데요?)|이고요?|인데요?|(?<=[가-힣A-Za-z0-9)])요)" + _END)
# 이름 없이 답만 한 마디('네', '음')와 합계만 말한 마디('이렇게 두 개')
_MAT_INTERJ = re.compile(r"^(?:네|예|넵|넹|응|음|어|아|글쎄)(?:요)?$")
_MAT_COUNT_ONLY = re.compile(r"^(?:(?:이렇게|총|모두|다\s*해서|합쳐서|합해서|해서)\s*)*(?:\d+|한|두|세|네|다섯|여섯)\s*(?:개|건|가지|종|부|장)$")
_MAT_CASE = "을를은는이가도만"
# 앞 자료를 풀이한 마디('진술서 두 건인데 피해자랑 동료 겁니다'): 의존 명사 '것'에 맺음이 붙어 끝난다 — 새 자료 이름이 아니다
_MAT_ITS = re.compile(r"(?:(?:것|거)(?:입니다|이에요|예요|이고요?|고요?|인데요?)|겁니다|거죠)" + _END)


_jong = SH._jong  # noqa: SLF001 — 받침 번호(같은 함수를 한 곳에)


def _mat_clauses(sent: str) -> list[str]:
    """한 문장 → 서술어 마디. 경계는 이음 끝의 꼴로 본다(문장 목록 없음)."""
    out, start = [], 0
    for m in _MAT_JOIN.finditer(sent):
        if m.group("go"):
            prev = sent[m.start() - 1] if m.start() else ""
            head = sent[start:m.start()]
            hw = head.split()
            if hw and _DOCLIKE.search(hw[-1]) and any(w[-1] in "은는" and _josa_fits(w) for w in hw[:-1]):
                # '○○는 …서고 △△는 …'(무엇은 무엇이고): 서류 낱말 바로 뒤의 '고'는 맺음 '(이)고'다 — 여기서 나누고 '고'는 이름에 넣지 않는다.
                # 주제어 없이 늘어놓은 '진술서고 뭐고 없어요'는 끝 서술어가 모두에 걸리므로 나누지 않는다
                out.append(head.strip())
                start = m.end()
                continue
            if not (_jong(prev) == 20 or prev in "없않" or _MAT_VERB_GO.search(head)):
                continue
        out.append(sent[start:m.end()].strip())
        start = m.end()
    out.append(sent[start:].strip())
    return [c for c in out if c]


def _josa_fits(word: str) -> bool:
    """낱말 끝 글자가 앞 글자 받침에 맞는 격조사인가('사진이'·'일지가'·'영상도'; '코이'는 아니다)."""
    if len(word) < 2 or word[-1] not in _MAT_CASE:
        return False
    j, prev = word[-1], word[-2]
    if not ("가" <= prev <= "힣"):
        return True
    has = _jong(prev) > 0
    return j in "도만" or (has if j in "이을은" else not has)


def _doc_word(w: str) -> bool:
    """낱말이 서류·증거 낱말인가(붙은 조사·이음말·맺음은 떼고 본다)."""
    w = re.sub(r"(?:입니다|이에요|예요|이요|요|이고|인데|이랑|랑|하고|[을를은는이가도만와과의])?[\s.,!~…]*$", "", w)
    return bool(_DOCLIKE.search(w))


def _refused(bare: str) -> bool:
    """그 자료를 내지 않았다는 마디인가: '거부·거절·불응'이 마디의 서술어다 — 마지막 낱말에 있거나,
    서술어 꼴('거부한', '거부하고')이고 그 뒤에 서류 낱말이 없다('거부한 상태입니다'). 서류 이름 속 낱말은 아니다."""
    words = bare.split()
    for i, w in enumerate(words):
        m = _MAT_REFUSED.search(w)
        if m and (i == len(words) - 1 or (m.group("verb") and not any(_doc_word(x) for x in words[i + 1:]))):
            return True
    return False


def _not_yet(bare: str) -> bool:
    """아직 받지 못했다는 마디인가. '아직 …한 ○○서'처럼 '아직'이 서류 낱말을 꾸미는 말 안에 있으면
    ('아직 서명 전인 확인서 초안') 그 자료는 있는 것이다 — 꾸미는 말이 받지 못했다는 말일 때만 뺀다('아직 못 받은 진술서')."""
    m = _MAT_NOT_YET.search(bare)
    if not m:
        return False
    words = bare[m.end():].split()
    for i, w in enumerate(words):
        if _jong(w[-1]) == 4 and any(_doc_word(x) for x in words[i + 1:]):
            mod = " ".join(words[: i + 1])
            return bool(neg(mod) and re.search(r"받|확보|입수|제출", mod))
    return True


def _mneg(t: str) -> bool:
    """자료 답의 부정: 서류 이름 속 '거부·거절'('진술 거부 확인서')은 부정이 아니다 — 서술어일 때만."""
    return _refused(t) or neg(re.sub(r"거부|거절", "", t))


def _also(mk: str, rest: str) -> bool:
    """'A 외에 B', 'A 말고도 B', 'A 말고 B도': A에 B를 더한 말인가(아니면 A 대신 B다)."""
    if mk.endswith("도") or "외" in mk:
        return True
    return any(len(w) >= 3 and w.endswith("도") and _josa_fits(w) for w in rest.split()[:-1])


def _ends_finite(t: str) -> bool:
    """마디가 서술어로 끝나는가: '…니다', 마지막 낱말에 지난 일·있다의 받침 ㅆ, '…려고', '…ㄹ게'. 자료 이름은 명사구라 이렇게 끝나지 않는다."""
    t = re.sub(r"(?:요)?[\s.!~…]*$", "", t)
    if not t:
        return False
    last = t.split()[-1]
    return (t.endswith("니다") or any(_jong(c) == 20 for c in last) or bool(re.search(r"려고$", last))
            or bool(re.search(r"[가-힣]게$", last) and _jong(last[-2]) == 8))


def material_strip(clause: str) -> str:
    """마디 끝의 맺음('…입니다')과 자료를 받았다·넣겠다는 서술어만 뗀다(그 밖의 서술어는 그대로)."""
    t = _MAT_LEAD.sub("", clause.strip()).rstrip(".")
    for _ in range(3):
        t2 = _MAT_JUST.sub("", _MAT_GOT.sub("", _MAT_TAIL.sub("", _MAT_COPULA.sub("", t))).strip())
        if t2 == t:
            break
        t = t2
    return t


def _mat_name(clause: str) -> str:
    """자료를 말한 마디에서 이름만: 맺음·끝 서술어를 뗀다. 서술어가 남으면 그 앞의 조사 붙은 낱말까지가 이름이다
    ('상해진단서를 넣으려고 합니다' → '상해진단서')."""
    raw = _MAT_LEAD.sub("", clause.strip()).split()
    for i in range(1, len(raw) - 1):
        if _MAT_POINT.match(raw[i]) and not any(_doc_word(x) for x in raw[i + 1:]):
            clause = " ".join(raw[:i])
            break
    t = material_strip(clause)
    words = t.split()
    finite = bool(t) and _ends_finite(t)
    # 조사 붙은 낱말 가운데 그 뒤에 서류 낱말이 없는 것(뒤는 서술어·꾸밈말): 서류 낱말이면 그것이 이름의 끝이다
    # ('경위서는 본인이 썼고' → '경위서', '진술서는 확실히' → '진술서'). 서술어로 끝난 마디는 서류 낱말이 아니어도 마지막 조사 낱말까지
    cands = [j for j in range(max(0, len(words) - 5), len(words) - 1)
             if _josa_fits(words[j]) and not any(_DOCLIKE.search(re.sub(r"[" + _MAT_CASE + r"]$", "", w)) or _DOCLIKE.search(w) for w in words[j + 1:])]
    doc = [j for j in cands if _DOCLIKE.search(words[j][:-1])]
    j = doc[-1] if doc else (cands[-1] if cands and finite else None)
    if j is not None:
        return " ".join(words[:j] + [words[j][:-1]])
    return t


def _mat_untimed(name: str) -> tuple[str, bool]:
    """자료 이름 끝에 남은 때 낱말을 뗀다('CCTV는 내일' → 'CCTV', '다음 주' 두 낱말도). 반환: (이름, 뗀 것이 있는가).
    때 낱말을 떼고 남은 끝 낱말의 주제 조사('은·는')도 뗀다."""
    words = name.split()
    n = len(words)
    while words and (SH.when_word(words[-1]) or (len(words) >= 2 and SH.when_word(" ".join(words[-2:])))):
        words = words[:-2] if not SH.when_word(words[-1]) else words[:-1]
    if len(words) == n:
        return name, False
    if words and len(words[-1]) >= 2 and words[-1][-1] in "은는" and _josa_fits(words[-1]):
        words[-1] = words[-1][:-1]
    return " ".join(words), True


def _attribute_lack(bare: str) -> str | None:
    """'X는 Y가 없다'(자료 X에 Y가 빠졌다: '진술서는 서명이 없지만')의 X. 'X는 없다'·'X는 받은 게 없다'는 X가 없다는 말이다."""
    words = bare.split()
    for i, w in enumerate(words[:-2]):
        if len(w) >= 2 and w[-1] in "은는" and _josa_fits(w):
            y = words[i + 1]
            if len(y) >= 2 and y[-1] in "이가" and _josa_fits(y) and y[:-1] not in ("것", "거", "게", "자료", "증거") and neg(" ".join(words[i + 2:])):
                return " ".join(words[:i] + [w[:-1]])
            return None
    return None


class _Materials:
    """자료 목록을 마디마다 읽으며 모으는 이름들."""

    def __init__(self):
        self.kept: list[str] = []
        self.dropped = False    # 뺀 자료(없다·아직·거부)가 있었는가

    def keep(self, said: str) -> None:
        self.kept.append(_mat_name(said))

    def keep_new(self, name: str) -> None:
        if name and name not in self.kept:
            self.kept.append(name)


_NO_PAREN = re.compile(r"\([^()]*\)")


def _mat_core(c: str) -> tuple[str, str]:
    """(괄호 속 설명을 뺀 마디, 끝 문장부호까지 뗀 마디). 괄호 속 설명('(서명 없음)')은 마디의 끝맺음이 아니다."""
    bare = _NO_PAREN.sub(" ", c).strip()
    return bare, re.sub(r"[\s.!~,…]+$", "", bare)


def _mat_contrast(m: _Materials, c: str, core: str) -> tuple[str | None, bool]:
    """'A 말고 B'·'A 외에 B도'·'A뿐 아니라 B': A를 가려 두고 이어 읽을 말을 돌려준다(더 읽을 것이 없으면 None).
    둘째 값: 견주어 말한 꼴이었는가."""
    only = _MAT_ONLY.match(core)
    if only:
        rest = only.group("rest")
        names = bool(_DEICTIC.sub(" ", only.group("x")).strip())
        if not rest.strip(" 요") or _mneg(rest):
            if names:
                m.keep(only.group("x"))
            else:
                m.dropped = True    # '그 외에는 없어요': 가리키는 말뿐이면 더 없다는 말
            return None, True
        if _MAT_ALL.match(rest.strip()) and not _MAT_COUNT_ONLY.match(_MAT_COPULA.sub("", rest).strip()):
            return None, True       # 'X 말고는 다 받았습니다': 받은 자료의 이름이 없다
        if _also(only.group("mk"), rest):   # 'A 외에 B도 있다', 'A 말고도 B': A와 B 모두
            if names:
                m.keep(only.group("x"))
            return rest.strip(), True
    nb = _MAT_SWAP.match(core)
    if nb and not _mneg(nb.group("y")):
        a = re.sub(r"\s*뿐(?:만)?$", "", nb.group("a"))
        if a != nb.group("a") and a.strip():   # 'A뿐 아니라 B': A와 B 모두
            m.keep(a)
        return nb.group("y"), True             # 'A 말고 B', 'A가 아니라 B': 자료는 B다
    return c, nb is not None


def _mat_clause(m: _Materials, c: str) -> None:
    """마디 하나를 읽어 자료 이름을 모은다."""
    bare, core = _mat_core(c)
    if not core or _MAT_INTERJ.match(core) or _MAT_COUNT_ONLY.match(_MAT_COPULA.sub("", core).strip()):
        return
    said, contrast = _mat_contrast(m, c, core)
    if said is None:
        return
    if contrast:
        core = bare = _mat_core(said)[1]
    lack = _attribute_lack(core)
    if lack:
        if _mat_name(lack) not in m.kept:
            m.keep(lack)
        return
    if SH.undecided(bare) or neg_end(bare) or _not_yet(bare) or _refused(bare):
        m.dropped = True
        return
    if _MAT_NOT_COP.search(core) or (m.kept and (_MAT_ITS.search(core) or _MAT_ANAPHOR.match(core))):
        return                      # 앞 자료에 단 토·누구 것인지 풀이한 말·앞 자료를 가리켜 덧붙인 말
    name, later = _mat_untimed(_mat_name(said))
    if later and not name:
        m.dropped = True            # '나머지는 내일 정리할게요': 때만 남았다 — 받은 자료가 아니라 나중에 하겠다는 말
        return
    words = name.split()
    if _MAT_POINT.match(words[0] if words else "") and not any(_doc_word(w) for w in words):
        return                      # '그 정도입니다': 가리키는 말뿐이다
    m.keep_new(name)


def _material_clauses(text: str) -> tuple[str, bool]:
    """자료 목록 답을 서술어 마디로 나눠 자료 이름만 남긴다(2026-12-07 점검·2차 점검). → (이름들(쉼표로 이음), 뺀 자료가 있었는가).
    마디의 꼴: 'X 말고는 없다' → X / 'X는 Y가 없다' → X / 아직·없다·못 받았다·거부했다 → 그 자료는 뺀다 / 그 밖 → 끝 서술어를 뗀 이름."""
    m = _Materials()
    for sent in SH.sentences(text):
        for c in _mat_clauses(_MAT_NOT_BUT.sub("", sent)):
            _mat_clause(m, ", ".join(_MAT_ENUM.sub("", _MAT_LEAD.sub("", p.strip())) for p in c.split(",")))
    return ", ".join(k for k in m.kept if k.strip()), m.dropped


def material_tidy(text: str) -> str | None:
    """자료 목록 답에서 말머리('증거요지에는')·끝 서술어('넣으려고요', '올릴 예정입니다', '받았어요')·자료마다 붙인 '하나'를 뗀다
    (자료 이름은 그대로). 아직 없거나 받지 못한 자료의 마디는 뺀다 — 모든 마디가 그렇다면 빈 글, 자료 이름을 하나도 읽지 못했으면 None."""
    body, dropped = _material_clauses((text or "").strip())
    if not body:
        return "" if dropped else None
    return _ONE_EACH.sub("", body).strip()
