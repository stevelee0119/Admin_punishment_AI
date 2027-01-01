"""3단계 자료 목록 읽기: 서류 이름과 말끝, 아직 없는 자료, 고쳐 말한 자료."""
from __future__ import annotations

import re

from ..domain.hangul import jong
from . import shape as SH
from .polarity import _END, neg, neg_end


# ---------- 자료 목록 ----------
_MAT_LEAD = re.compile(r"^(?:(?:일단|우선|먼저|그리고|아\s*그리고|그래도|그런데|근데|그러면|그럼|그러니까|다만|하지만|그렇지만|또|또한|아마도?|(?:현재|지금|오늘|이제)(?:까지는?|은|는|로서는|로는))\s+)*(?:(?:(?:증거\s*요지|증거\s*자료|핵심\s*자료|자료|증거)(?:에\s*넣을\s*(?:핵심\s*)?자료)?\s*"
                       r"(?:로는|에는|으로는|은|는|도\s*말씀드리면|도)|(?:받은|받아\s*둔|확보한|넣을|올릴)\s*(?:건|것은|거는))\s+)?(?:(?:일단|우선|아마도?)\s+)?")
_MAT_TAIL = re.compile(r"\s*(?:(?:이렇게|해서)\s*)?(?:(?:으로|로|를|을|도|만)\s*)?(?:넣|올리|올릴|하겠|할게|하려|정리|첨부|제출|포함|추가)\S*"
                       r"(?:\s*(?:예정|생각|계획)\S*|\s*뒀\S*|\s*놨\S*|\s*주\S*|\s*뭐)*" + _END)
_ONE = r"(?:하나|한\s*(?:개|부|건|장))"
_ONE_EACH = re.compile(r"(?<=[가-힣A-Za-z])\s*" + _ONE + r"(?=(?:이랑|랑|과|와|하고)\s|\s+해서|\s*,|\s*$)")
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
_MAT_JUST = re.compile(r"\s*" + _ONE + r"?\s*뿐(?:만)?$")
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
            if not (jong(prev) == 20 or prev in "없않" or _MAT_VERB_GO.search(head)):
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
    has = jong(prev) > 0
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
        if jong(w[-1]) == 4 and any(_doc_word(x) for x in words[i + 1:]):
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
    return (t.endswith("니다") or any(jong(c) == 20 for c in last) or bool(re.search(r"려고$", last))
            or bool(re.search(r"[가-힣]게$", last) and jong(last[-2]) == 8))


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
