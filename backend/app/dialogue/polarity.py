"""2~4단계 답의 긍정·부정·모름을 마디의 끝맺음으로 가르기."""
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


_jong = SH._jong  # noqa: SLF001 — 받침 번호(같은 함수를 한 곳에)
