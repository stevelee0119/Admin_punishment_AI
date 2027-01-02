"""문장 다듬기(이음 어미 맺기·기록체 끝맺음)와 답 읽기의 기본 도우미(따옴표 지우기·짧은 부정·칸 값 한 건 만들기).

대화 엔진(engine.py)을 나눈 조각(2026-12-15 구조 정리, 동작 변경 없음). engine이 이 이름들을 그대로 다시 내보낸다.
맨 아래 층이다: shape·style 말고는 대화 모듈을 부르지 않는다. 그래서 답 읽기(late·questions)가 엔진을 거꾸로 부르지 않고
여기서 바로 가져다 쓴다(2026-12-27 질문 단위 재편).
"""
from __future__ import annotations

import re
from ..domain.hangul import NIEUN, RIEUL, SSANG_SIOT, jamo, jong, past_daga, syllable
from . import morph as MO
from . import shape as SH
from . import style as ST
from . import when


# ---------- 문장 다듬기 ----------
def clean(text: str) -> str:
    t = re.sub(r"\s+", " ", (text or "").strip()).rstrip(".!~ ")
    for a, b in (("이에요", ""), ("예요", ""), ("이요", ""), ("입니다", "")):
        if t.endswith(a):
            return t[: -len(a)].rstrip()
    if re.search(SH.REMARK + r"요$", t):  # '요'만 떼면 '…거든'이 남는다(Antigravity 91b21f2)
        return t
    if t.endswith("요") and len(t) > 1 and t[-2] not in "어아었았했되해워와봐줘져":
        return t[:-1].rstrip()
    return t


# 여러 일을 나눌 때 앞 일 끝에 남는 연결 어미('…갚아주지 않고,', '…하며')를 맺는다(2026-12-05 사용자 점검).
# 받침 ㅆ인 음절(했·였·었·았·렀·웠·셨·졌 …): 지난 일 서술 + 이음 어미('질렀고')를 꼴로 가린다(2026-12-14: '…소리를 질렀고.'가 남던 결함)
_PAST_SYL = "".join(syllable(c, v, SSANG_SIOT) for c in range(19) for v in range(21))


_CONNECTIVE_END = ((re.compile(r"지\s*않(?:고|으며)$"), "지 않았음"), (re.compile(rf"([{_PAST_SYL}])(?:고|으며|며)$"), r"\1음"),
                   (re.compile(r"하(?:고|며)$"), "함"), (re.compile(r"되(?:고|며)$"), "됨"),
                   (re.compile(r"(?<=[가-힣])주(?:고|며)$"), "주었음"))


_THEN_END = re.compile(r"(\S+)\s+(?:다음|후|뒤)(?:에)?$")


def _adnominal_past(word: str) -> str | None:
    """관형형 낱말을 과거 '…음' 꼴로: '받은' → '받았음', '발급해준' → '발급해주었음', '한' → '하였음'(모르면 None)."""
    if not word or not ("가" <= word[-1] <= "힣"):
        return None
    last = word[-1]
    lead, vowel, tail = jamo(last)
    if last == "은" and len(word) >= 2 and "가" <= word[-2] <= "힣":
        stem = word[:-1]
        return stem + ("았음" if jamo(stem[-1])[1] in (0, 8) else "었음")
    if tail != NIEUN:  # ㄴ 받침이 아니면 관형형으로 보지 않는다
        return None
    base = syllable(lead, vowel)
    head = word[:-1] + base
    if base == "하":
        return head[:-1] + "하였음"
    if vowel in (0, 4, 1, 5, 6):  # ㅏ·ㅓ·ㅐ·ㅔ·ㅕ: 받침 ㅆ만 붙인다(간 → 갔음, 보낸 → 보냈음)
        return word[:-1] + syllable(lead, vowel, SSANG_SIOT) + "음"
    if vowel == 20:  # ㅣ → ㅕ + ㅆ(훔친 → 훔쳤음, 마친 → 마쳤음)
        return word[:-1] + syllable(lead, 6, SSANG_SIOT) + "음"
    return head + ("았음" if vowel == 8 else "었음")


# 목적어·부사어 뒤 동사 + 이음 '-고'('고함을 지르고', '물건을 숨기고'). 명사 '보고·창고'로 끝난 말은 앞말이 조사로 끝날 때만 본다.
_OBJ_VERB_GO = re.compile(r"(?:을|를|에게|한테|에서|게)\s+(?:(?:마구|크게|계속|다시|함부로|몰래)\s+)?([가-힣]{1,3})고$")


def _stem_past(stem: str) -> str | None:
    """동사 어간 → 과거 '…었/았' 꼴: '지르' → '질렀', '숨기' → '숨겼', '먹' → '먹었', '잡' → '잡았'(모르면 None)."""
    if not stem or not all("가" <= ch <= "힣" for ch in stem):
        return None
    last = stem[-1]
    lead, vowel, tail = jamo(last)
    if stem.endswith("하"):
        return stem[:-1] + "하였"
    if last == "르" and len(stem) >= 2:  # 르 불규칙: 지르 → 질러, 모르 → 몰라
        c0, v0, t0 = jamo(stem[-2])
        return None if t0 else stem[:-2] + syllable(c0, v0, RIEUL) + ("랐" if v0 in (0, 8) else "렀")
    if tail:  # 받침 있는 어간: 잡 → 잡았, 먹 → 먹었
        return stem + ("았" if vowel in (0, 8) else "었")
    to = {0: 0, 4: 4, 1: 1, 5: 5, 6: 6, 8: 9, 13: 14, 18: 4, 20: 6}.get(vowel)  # ㅏㅓㅐㅔㅕ 그대로, ㅗ→ㅘ, ㅜ→ㅝ, ㅡ→ㅓ, ㅣ→ㅕ
    if to is None:
        return None
    return stem[:-1] + syllable(lead, to, SSANG_SIOT)


_TAILS = r"(?:" + SH.REMARK_YO + r")$"


_PAST_MARK = r"(?<![했됐])(였|었|았|웠|갔|왔|봤|줬|렸|켰|쳤|났|겼|셨|냈|졌)"  # 지난 일 서술의 끝 글자(했·됐은 따로 맺는다)
_COLLOQ_TAIL = (
    (re.compile(r"(?:했|하였)" + _TAILS), "했음"),
    (re.compile(r"(?:됐|되었)" + _TAILS), "됨"),
    (re.compile(_PAST_MARK + _TAILS), r"\1음"),
    (re.compile(r"(있|없)" + _TAILS), r"\1음"),
    (re.compile(r"하" + _TAILS), "함"),
    (re.compile(r"(?:되|돼)" + _TAILS), "됨"),
    (re.compile(r"이" + _TAILS), "임"),
    (re.compile(r"(?<=[가-힣])" + _TAILS), ""),
)


def _because(t: str) -> str:
    """까닭을 말하고 끝난 말: '…합의해서요' → '…합의해서임', '…때문에요' → '…때문임'(2027-01-01: '…해서요함'이 문서 값으로 남던 결함).
    '처분서요'의 '서'는 낱말이라 이음 어미일 때만 바꾼다."""
    if t.endswith("때문에요"):
        return t[:-2] + "임"
    tk = MO.toks(t) if t.endswith("서요") else []
    return t[:-1] + "임" if len(tk) > 1 and tk[-2].tag == "EC" and tk[-2].form.endswith("서") else t


def close_connective(t: str) -> str:
    """끝이 이어지는 말로 끝난 조각을 끝맺는다. 날짜로 나눈 앞 조각('…현금 30만원을 받은 다음')도
    한 항으로 매듭짓는다('…받았음', 2026-12-05 사용자 점검)."""
    t = _because(t.strip().rstrip(",. "))
    # 서술 뒤에 붙은 말끝 '-거든요·-잖아요·-더라고요·-더군요'(까닭·확인·회상을 덧붙이는 말끝)는 서술을 기록 문체로 끝맺는다:
    # '때렸거든요' → '때렸음', '되거든요' → '됨', '하더라고요' → '함'(2026-12-14 감사: '때렸거든요함'·'…있었거든요.'가 서식에 남음;
    # 끝맺음 표는 Antigravity 91b21f2의 _COLLOQ_TAIL을 받아 합침). 서술어 낱말은 바꾸지 않는다.
    for rx, rep in _COLLOQ_TAIL:
        if rx.search(t):
            t = rx.sub(rep, t, count=1).rstrip()
            break
    m = _THEN_END.search(t)
    if m:
        done = _adnominal_past(m.group(1))
        if done:
            return t[: m.start()] + done
    if past_daga(t):
        return t[:-2] + "음"  # '…갔다가'(지난 일 + 이음 어미) → '…갔음'('갔다가함' 방지, 2026-12-12)
    for rx, rep in _CONNECTIVE_END:
        if rx.search(t):
            return rx.sub(rep, t)
    return ST.bare_predicate(t, "함")  # '…결제하도록 요구' → '…요구함'(2026-12-07)


def formal(text: str) -> str:
    """구어 끝맺음을 기록 문체로(‘받았어요’ → ‘받았음’, ‘했대요’ → ‘했다고 함’)."""
    t = close_connective(re.sub(r"\s+", " ", (text or "").strip()).rstrip(".!~ "))
    for a, b in (("아니에요", "아님"), ("아니예요", "아님"), ("아닙니다", "아님"), ("했대요", "했다고 함"), ("였대요", "였다고 함"), ("었대요", "었다고 함"), ("았대요", "았다고 함"), ("대요", "다고 함"),
                 ("했어요", "했음"), ("했습니다", "했음"), ("였어요", "였음"), ("었어요", "었음"), ("았어요", "았음"),
                 ("해요", "함"), ("있어요", "있음"), ("없어요", "없음"), ("이에요", "임"), ("예요", "임")):
        if t.endswith(a):
            return t[: -len(a)] + b
    # 받침 ㅆ인 지난 일 서술 + '어요/습니다'('끝냈어요'·'마쳤어요'·'알렸습니다'): 낱말 목록 대신 꼴로(2026-12-15 감사 F7a — '었·았'만 보던 결함)
    m = re.search(rf"([{_PAST_SYL}])(?:어요|습니다)$", t)
    if m:
        return t[: m.end(1)] + "음"
    return clean(t)


# 기록 문체 끝맺음(의결서 '나. 징계등 심의대상자의 진술' 등, 2026-12-05 사용자 점검): 마지막 말의 끝만 바꾼다.
_RECORD_END = (
    (re.compile(r"(?:했|하였)(?:어요|어|습니다|다|음|고요|지요|죠|네요|" + SH.REMARK_YO + r")?$"), "함"),
    (re.compile(r"(?:됐|되었)(?:어요|어|습니다|다|음|고요|" + SH.REMARK_YO + r")?$"), "됨"),
    (re.compile(r"(했|였|었|았)대요?$"), r"\1다고 함"),
    (re.compile(_PAST_MARK + r"(?:어요|어|습니다|다|고요|" + SH.REMARK_YO + r")$"), r"\1음"),
    (re.compile(r"(있|없)(?:어요|어|습니다|다|네요|" + SH.REMARK_YO + r")$"), r"\1음"),
    (re.compile(r"아니(?:에요|예요|야|다|ㅂ니다)$|아닙니다$"), "아님"),
    (re.compile(r"(?:해요|해|합니다|한다|하" + SH.REMARK_YO + r")$"), "함"),
    (re.compile(r"(?:이에요|예요|이야|입니다|이다|이" + SH.REMARK_YO + r")$"), "임"),
)


# 진술의 주어(징계심의대상자를 가리키는 말)
_SUBJECT_HEAD = re.compile(r"^(?:징계\s*(?:등\s*)?심의\s*대상자|심의\s*대상자|징계\s*혐의자|혐의자|피징계자|대상자|본인|당사자)\s*(?:은|는|이|가|도)\s*")


def record_sentence(text: str, subject: str | None = None, names: tuple[str, ...] = ()) -> str:
    """말한 진술을 기록 문체 한 문장으로 정리한다. 내용 낱말은 바꾸지 않고 끝맺음·주어·마침표만 정리한다.
    - 끝맺음: '인정했어' → '인정함', '부인했대요' → '부인했다고 함', '없었어요' → '없었음'
    - subject를 주면 주어를 그 말로 맞춘다('대상자가 …', '본인은 …', '(계급) 이름은 …' → '징계심의대상자는 …'; 주어가 없으면 앞에 붙임)
    여러 문장이면 문장마다 끝을 정리한다. 이미 정리된 문장은 그대로 둔다(여러 번 불러도 같음)."""
    t = re.sub(r"\s+", " ", (text or "").strip())
    if not t:
        return ""
    sents = [x.strip() for x in re.split(r"(?<=[.!])\s+", t) if x.strip()]
    out = []
    for s in sents:
        s = close_connective(s.rstrip(".!~ "))
        for rx, rep in _RECORD_END:
            if rx.search(s):
                s = rx.sub(rep, s, count=1)
                break
        out.append(s + ".")
    if subject:
        first = out[0]
        heads = [re.escape(n) for n in names if n]
        if heads:
            name_head = re.compile(r"^(?:(?:" + "|".join(heads) + r")\s*)+(?:은|는|이|가|도)\s*")
            first = name_head.sub("", first, count=1) if name_head.match(first) else first
        first = _SUBJECT_HEAD.sub("", first, count=1)
        out[0] = f"{subject}는 {first}"
    return " ".join(out)


def _close_verb_go(t: str) -> str:
    """행위 마디가 '목적어 + 동사 + -고'로 끝나면 과거로 맺는다: '…고함을 지르고' → '…고함을 질렀음'
    (2026-12-13 사용자 점검: 날짜로 나눈 앞 일이 '지르고'로 끝남). 행위 마디에만 쓴다 — 일반 끝맺음(close_connective)은
    '술을 마시고'를 그대로 두는 2026-12-07 규칙을 지킨다."""
    m = _OBJ_VERB_GO.search(t)
    # 이미 지난 일인 어간('했고'·'하였고' — 받침 ㅆ)은 다른 규칙이 맺는다('했었다'·'하였었다'가 되지 않게)
    if m and jong(m.group(1)[-1]) != 20:
        done = _stem_past(m.group(1))
        if done:
            return t[: m.start(1)] + done + "음"
    return t


def _content_of(clause: str) -> str:
    t = clause.strip().rstrip(",. ")
    t = re.sub(r"(했|였|었|았)(?:고|어요|습니다|다)$", r"\1음", t)
    return close_connective(_close_verb_go(t))


_NEG = re.compile(r"없|아니|아닙|아뇨|않|안\s*(?:했|받|줬|주|줄|할|하|됐|되|원|해)|못\s*받|싫|거부|말아|마세요|하지\s*마")


_QUOTED = re.compile(r"[“\"‘'][^”\"’']*[”\"’']")


_DT_PHRASE = re.compile(r"(?:\d{2,4}\s*[년.]\s*)?\d{1,2}\s*[월.]\s*\d{1,2}\s*일?\.?\s*(?:,\s*\d{1,2}\s*일)*\s*(?:에는|에)?|"
                        r"(?:" + when.DAYPART + r")?\s*\d{1,2}\s*시\s*(?:\d{1,2}\s*분|반)?\s*(?:쯤|경|께|부터|까지)?\s*(?:에는|에)?|\d{1,2}:\d{2}")


# 따옴표 없이 옮긴 말 끝의 물음표('…안 해?라고 소리를 질렀대요', '…안 해? 라고 …'): 질문이 아니라 한 말의 인용이다(2026-12-13 사용자 점검)
_SAID_AFTER = r"(?:이?라고|하고|하며|하면서|라며|라면서|라는|란\s*말)"


_SAID_Q = re.compile(r"[?？](?=\s*[”\"’']?\s*" + _SAID_AFTER + ")")


def _bare(text: str) -> str:
    """따옴표 안(실제로 한 말 인용)을 지운 문장 — 모름·부정·질문 판정용."""
    return _SAID_Q.sub(" ", _QUOTED.sub(" ", text or ""))


def _is_no(text: str) -> bool:
    return bool(_NEG.search(_bare(text)))


def _short_no(text: str) -> bool:
    """'없어요'·'아닙니다'처럼 짧게 부정만 한 답(사실을 함께 말한 문장은 아님)."""
    b = _bare(text).strip(" .,!~")
    return len(b) <= 12 and _is_no(b)


def _it(path: str, value, state: str = "known") -> dict:
    return {"path": path, "value": value if state == "known" else None, "knowledge_state": state}


_SHORT_YES = re.compile(r"(?:네|예|응|넵|옙)(?:요)?[\s,.!~]*(?:알렸\S*|했\S*|맞\S*|그렇\S*|그래\S*)?[\s.!~]*")


# 되묻기('…인가요?')에 대한 짧은 동의. 부정('아니요')은 _short_no로 먼저 가른다.
_AGREE = re.compile(r"^(?:네|넵|넹|예|응|어|ㅇㅇ|ㅇㅋ)(?:$|[\s,.!~]|요$)|^(?:맞아|맞습|맞음|맞는|그래|그렇|좋아|좋습|오케이|넣어)")
