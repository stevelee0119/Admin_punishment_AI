"""구어 답을 징계혐의사실 기재례 문체로 다듬는다(사용자 점검 2026-11-30 ⑥).

- 주어 정리: 문장 앞의 ‘가해자가/징계혐의자는/제가’ 등은 지운다(혐의사실 문장은 ‘징계혐의자는’으로 시작).
  문장 안의 ‘가해자’는 ‘징계혐의자’로 바꾼다.
- 끝맺음: ‘때렸어(요)’·‘때렸음’ → ‘때렸다’ 형태의 과거 평서문.
- 행위 성격: 신체에 힘을 가한 동사(때리다·밀치다·차다 등)는 ‘…때려 폭행하였다’로 쓴다.
  말에 대한 성격(폭언·욕설·모욕 등)은 사용자가 직접 쓴 낱말(label)이 있을 때만 붙인다(평가를 새로 만들지 않음).
사실(사람·도구·부위·횟수·말)은 바꾸거나 더하지 않는다.
"""
from __future__ import annotations

import re

from . import morph as M
from . import shape as SH  # 말끝 갈래(덧붙이는 말끝)는 shape 한곳에서 정의

_LEAD = re.compile(r"^\s*(?:그럼에도\s*불구하고\s*)?(?:징계\s*혐의자|혐의자|가해자|대상자|본인|제가|내가|걔가|걔는|그\s*(?:병사|친구|인원)|그\s*사람)"
                   r"\s*(?:는|은|가|이|께서)?\s*,?\s*")
_ACTOR = re.compile(r"가해자")
# 구어 과거 끝맺음 → ‘~다’
_PAST_END = re.compile(r"(았|었|였|했|왔|웠|졌|렸|쳤|겼|켰|냈|섰|갔|봤|줬|됐|찼|뤘|녔|셨|썼|잤|샀|탔|팠|껐|챘|렀|랐|났|췄|웠|팠|쳤|겠)"
                       r"(?:어요|어|습니다|음|지요|죠|지|" + SH.REMARK_YO + r"|대요|대|래요|래|답니다)$")
# 신체에 힘을 가한 동사: 과거형 → 이음형(…때려)
_VIOLENT = {"때렸다": "때려", "밀쳤다": "밀쳐", "걷어찼다": "걷어차", "찼다": "차", "꼬집었다": "꼬집어", "쳤다": "쳐",
            "할퀴었다": "할퀴어", "밀었다": "밀어", "던졌다": "던져", "잡아당겼다": "잡아당겨", "비틀었다": "비틀어", "깨물었다": "깨물어",
            "짓밟았다": "짓밟아", "밟았다": "밟아", "눌렀다": "눌러", "조였다": "조여", "졸랐다": "졸라",
            "집어던졌다": "집어던져", "내던졌다": "내던져"}
_VIOLENT_HINT = re.compile(r"주먹|손바닥|발로|발길질|뺨|머리|얼굴|배를|가슴|어깨|정강이|목을|팔을|다리|멱살|몸을")
_SAY = re.compile(r"(라고|하고|다고|냐고|자고)\s*(?:하였다|말하였다|소리쳤다|소리를\s*질렀다|욕하였다)$")
_SAY_CONN = {"말하였다": "말하여", "소리쳤다": "소리쳐", "소리를질렀다": "소리를 질러", "욕하였다": "욕하여"}
_DONE = re.compile(r"(?:폭행|폭언|욕설|모욕|협박|추행|성희롱|가혹행위)(?:을|를)?\s*하였다\.?$")
_SHOUT = re.compile(r"고함(?:을)?\s*(?:질렀다|쳤다|치었다)$")
_REMARK = re.compile(r"(다고|라고|냐고)\s*발언(?:을\s*하였다|하였다|을\s*했다|했다|함|하였음|했음|이다)?$")  # 앞에 '불손한' 등 평가가 있으면 맞지 않음
_LABEL_VERB = {"폭언": "폭언", "욕설": "욕설", "욕을": "욕설", "욕했": "욕설", "모욕": "모욕", "막말": "폭언", "협박": "협박",
               "위협": "위협", "폭행": "폭행", "구타": "폭행", "가혹행위": "가혹행위"}


def label_of(text: str | None) -> str | None:
    """사용자가 처음 말한 내용 속 평가 낱말(폭언·욕설·모욕 등). 없으면 None."""
    from .concrete import has_word  # noqa: PLC0415  '목욕을'의 '욕을'은 평가 낱말이 아님(2026-12-13)
    for w, lab in _LABEL_VERB.items():
        if has_word(text or "", w):
            return lab
    return None


def _closed(word: str) -> bool:
    ch = (word or "")[-1:]
    return bool(ch) and "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 != 0


def _eul(word: str) -> str:
    return "을" if _closed(word) else "를"


def _iga(word: str) -> str:
    return "이" if _closed(word) else "가"


# 입말 → 기재례 표현(뜻이 같은 것만). 숫자·사람·물건 낱말은 건드리지 않는다.
_LEX: list[tuple[re.Pattern, object]] = [
    (re.compile(r"(\S+?)\s+안\s*해\s*놓고"), lambda m: f"{m.group(1)}{_eul(m.group(1))} 하지 않고도"),
    # 앞 낱말에 이미 조사(도·는·은·만·조차)가 붙었으면 목적격 조사를 더하지 않는다('보고도 안 하고' → '보고도 하지 않고',
    # 2026-12-14 감사: '보고도를 하지 않고')
    (re.compile(r"(\S+?)\s+안\s*하고"), lambda m: f"{m.group(1)}{'' if re.search(r'(?:도|는|은|만|조차)$', m.group(1)) else _eul(m.group(1))} 하지 않고"),
    (re.compile(r"근무\s+서다가"), "근무를 서던 중"),
    (re.compile(r"(?<![가-힣])(\S+?)\s+끝나고"), lambda m: f"{m.group(1)}{_iga(m.group(1))} 끝난 후"),
    (re.compile(r"했다고"), "하였다고"),
    (re.compile(r"안\s+갚았"), "갚지 않았"),
    (re.compile(r"(았|었|였)는데\s+합쳐서\s+"), r"\1으며, 그 금액은 합계 "),
    (re.compile(r"술\s+마시고"), "술을 마시고"),
    (re.compile(r"(?<=[가-힣])" + SH.REMARK_YO + r"(?=[\s.,]|$)"), ""),
]
_NOUN_END = re.compile(r"([가-힣])음$")  # 찍음 → 찍었다(받침 있는 어간 + 음)
_COUNT_OBJ = re.compile(r"(\d+\s*(?:장|개|권|병|대|명|건|통|부))\s+(?=[가-힣]+(?:었다|았다|였다)$)")


def _noun_end(t: str) -> str:
    m = _NOUN_END.search(t)
    if not m or not _closed(m.group(1)) or (ord(m.group(1)) - 0xAC00) % 28 == 20:  # ㅆ 받침(…었음)은 past()가 처리
        return t
    stem = m.group(1)
    vowel = ((ord(stem) - 0xAC00) // 28) % 21  # 0=ㅏ, 8=ㅗ
    return t[: m.start()] + stem + ("았다" if vowel in (0, 8) else "었다")


# 맨 명사로 끝난 행위(개조식 끝맺음, 2026-12-07 사용자 점검: '…저녁 식사 비용을 결제하도록 요구'가 '요구.'로 끝남).
# 우리말은 서술어가 맨 끝에 오므로, 격조사·이음말이 붙은 말(…을/를·…에게·…에서·…(으)로·…에·…도록·…다고/라고·… 중·… 후)이 앞에 있고
# 마지막 낱말이 끝맺음 없는 한글 낱말이면 그 낱말이 서술어 자리의 동작 명사다 → '…하다'를 붙인다('요구' → '요구하였다').
# 어떤 낱말인지는 보지 않는다(낱말 목록 없음). 보는 것은 꼴뿐이다:
#  - 마지막 낱말: 한글 두 글자 이상, 어미 꼴('…했다·…해요·…하며')이 아니고 ㅁ 받침으로 끝나지 않음('때림·다툼'처럼 이미 명사형일 수 있어 그대로 둠)
#  - 앞 말: 마지막 낱말 앞 세 낱말 안에 조사·이음말이 붙은 말이 있고, 그 사이는 꾸밈 낱말뿐('무단 이탈', '출장비 청구')
#  - 사이에 꾸미는 꼴('근무한 병장 김가상'의 '근무한', '…의·…는·…던')이 있으면 마지막 낱말은 서술어가 아니라 이름이다
# 조사가 하나도 없는 이름·목록('저녁 식사', '근신 10일', '피해자 A')은 그대로 둔다.
_ARG_END = re.compile(r"(?:[을를]|에게|한테|께|에서|[가-힣]로|\S에|도록|[가-힣]게|[다라자냐]고|하고|하며|해서|함께|같이)$|^(?:중|후|뒤|때|중에|후에|뒤에|때에)$")
_WITH_END = re.compile(r"[가-힣][와과]$")   # '후임과 도박': 바로 앞 낱말일 때만('인사과 ○○ 대위'의 부서 이름과 가르려고)
_ADNOMINAL = re.compile(r"(?:의|는|던)$|[가-힣]{2,}[한된]$")  # 꾸미는 꼴이 뚜렷한 것만('사진·시간·군인' 같은 명사와 겹치는 한 글자 끝은 보지 않음)
# 마지막 낱말이 이미 끝맺은 꼴(어미)인지. '대·래'는 전하는 말끝('했대·간대·할래')일 때만 — 앞 글자 받침(ㅆ·ㄴ·ㄹ)으로 가른다('학대·접대·거래'는 명사).
# '고·지·면·서'로 끝나는 두 글자 낱말은 이음 어미('먹고·가면')와 명사('신고·금지·수면')를 꼴로 가를 수 없어 그대로 둔다(잘못 붙이지 않는 쪽).
_ENDING_LIKE = re.compile(r"(?:다|음|함|됨|임|고|며|서|지|데|면|니|까|야|어|아|해|줘|봐|와|워|져|네|죠|게|라|중|때|후|등|들)$|(?:[해어아에예세이죠네데래대까]|" + SH.REMARK + r"|고|구)요$")
_HANGUL_WORD = re.compile(r"[가-힣]{2,}")
_MODIFIER = re.compile(r"[가-힣]+(?:한|된|적인)$")   # 마지막 낱말을 바로 앞에서 꾸미는 꼴
_SAY_TO = re.compile(r"(?:에게|한테|께|[다라자냐]고)$")  # 받는 사람·전하는 말: 뒤에 말·요구의 서술어가 온다


def _reported_end(word: str) -> bool:
    if word[-1] not in "대래":
        return False
    prev = word[-2]
    jong = (ord(prev) - 0xAC00) % 28
    return jong in (4, 8, 20) or prev in "하이되"


def bare_predicate(text: str, end: str) -> str:
    """맨 명사 서술어로 끝나면 end('함'·'하였다')를 붙인다. 아니면 그대로."""
    t = (text or "").rstrip()
    words = t.split()
    if len(words) < 2:
        return text
    last = words[-1]
    if M.on("c"):
        done = M.fact_clause(t)  # '…후임을 때린 사실' → '…후임을 때렸다'('사실하였다' 방지, 2026-12-26)
        if done:
            return done if end.endswith("다") else done[:-1] + "음"
        if not _MODIFIER.search(words[-2]) and M.modified_noun_end(t):
            return text  # '…후임을 때린 병장' — 꾸밈을 받는 명사는 서술어가 아니다
    if "가" <= last[-1] <= "힣" and (ord(last[-1]) - 0xAC00) % 28 == 20:
        # 받침 ㅆ으로 끝난 말('…때렸', 끝맺음이 잘리거나 빠진 과거형)은 명사가 아니라 동사다: '하였다'를 붙이지 않고 맺는다
        # ('때렸하였고' 방지, 2026-12-14). 맺는 꼴은 end를 따른다('…다' 또는 '…음').
        return t + ("다" if end.endswith("다") else "음")
    if not _HANGUL_WORD.fullmatch(last) or _ENDING_LIKE.search(last) or _reported_end(last) or (ord(last[-1]) - 0xAC00) % 28 == 16:
        return text
    # 바로 앞 낱말이 꾸미는 꼴('부적절한 부탁', '심한 욕설', '사적인 요구')이면 마지막 낱말은 명사로 남아야 하므로
    # '…을/를 하였다'로 맺는다('부적절한 부탁하였다'는 틀린 말). 꾸미는 꼴이 동사일 수도 있어('행정반에서 근무한 후임')
    # 받는 사람·전하는 말('…에게', '…라고')이 앞에 있을 때만 서술어로 본다 — 곳·때만으로는 붙이지 않는다.
    modified = bool(_MODIFIER.search(words[-2]))
    strict = modified and bool(_ADNOMINAL.search(words[-2]))
    closed = t + (_josa(last, "을") + " " + end if modified else end)
    for k, w in enumerate(reversed(words[:-1])):
        if k > (3 if modified else 2):
            break
        if k == 0 and modified:
            continue
        if (_SAY_TO.search(w) if strict else _ARG_END.search(w)) or (k == 0 and _WITH_END.search(w)):
            return closed
        if _ADNOMINAL.search(w):
            break
    return text


def past(text: str) -> str:
    t = re.sub(r"\s+", " ", (text or "").strip()).rstrip(".!~ ")
    if t.endswith("다가") and len(t) > 2 and "가" <= t[-3] <= "힣" and (ord(t[-3]) - 0xAC00) % 28 == 20:
        t = t[:-1]  # 날짜에서 나눈 앞 일이 '…갔다가'(이음 어미)로 끝나면 '…갔다'로 맺는다('갔다가하였다' 방지, 2026-12-12)
    # 키보드 오타로 틀린 끝맺음('욕햇음', '하겟습니다')은 끝맺음을 바꾸기 전에 바로잡는다(마지막 낱말만, shape의 오타 표 그대로).
    head, _, last = t.rpartition(" ")
    t = (head + " " if head else "") + SH.norm(last)
    t = bare_predicate(t, "하였다")
    t = _PAST_END.sub(r"\1다", t)
    t = re.sub(r"했다$", "하였다", t)
    t = _noun_end(t)
    t = re.sub(r"(이)?야$", "이다", t) if re.search(r"[가-힣]\s*(?:원|개|명)이?야$", t) else t  # '15만 원이야' → '15만 원이다'
    return t


def _join(parts: list[str]) -> str:
    """여러 문장을 기재례처럼 한 문장으로: 앞 문장의 '~하였다/~었다'를 '~하였고,'로 잇는다."""
    out = []
    for i, p in enumerate(parts):
        if i < len(parts) - 1:
            p = re.sub(r"(였|었|았|했|하였)다$", r"\1고,", p)
            if p.endswith("다") and len(p) > 1 and "가" <= p[-2] <= "힣" and (ord(p[-2]) - 0xAC00) % 28 == 20:  # 냈다 → 냈고,
                p = p[:-1] + "고,"
            if not p.endswith(","):
                p += ","
        out.append(p)
    return " ".join(out)


_INJURY = re.compile(r"[,\s]*(?:그래서\s*|그\s*결과\s*)?(?:\S+(?:이|가|는|은)\s*)?전치\s*(\d+)\s*주\S*.*$")
_CONN_PAST = {"때려": "때렸다", "밀쳐": "밀쳤다", "걷어차": "걷어찼다", "차": "찼다", "꼬집어": "꼬집었다", "쳐": "쳤다",
              "던져": "던졌다", "집어던져": "집어던졌다", "할퀴어": "할퀴었다"}


def written(text: str, label: str | None = None) -> str:
    t = _LEAD.sub("", (text or "").strip())
    injury = None
    m = _INJURY.search(t)
    if m:  # '때려서 전치 2주 진단이 나왔어요' → 상해(주 수만 옮김), 남은 '때려서'는 '때렸다'로
        injury = m.group(1)
        t = t[: m.start()].rstrip(" ,.")
        last = t.split()[-1] if t.split() else ""
        for conn, pst in sorted(_CONN_PAST.items(), key=lambda x: -len(x[0])):
            if re.fullmatch(rf"{conn}(?:서|고)?", last):
                t = t[: len(t) - len(last)] + pst
                break
    t = _ACTOR.sub("징계혐의자", t)
    t = re.sub(r"(?<=[가-힣A-Z)])한테(?=\s|$)", "에게", t)  # 구어 조사 → 문어 조사
    for pat, rep in _LEX:
        t = pat.sub(rep, t)
    sents = [x for x in re.split(r"(?<=[가-힣%])[.!?]\s+", t.strip()) if x.strip()]
    if len(sents) > 1:  # 여러 문장은 각각 끝맺음을 바꾼 뒤 한 문장으로 잇는다
        t = _join([past(x) for x in sents])
    t = past(t)
    t = _COUNT_OBJ.sub(lambda m: m.group(1) + _eul(m.group(1)) + " ", t)
    if _DONE.search(t):
        return t.rstrip(".") + "."
    # 사용자 결정(2026-12-13): 고함을 지른 것은 '…고함을 질러 폭언하였다', '…다고 발언'은 '…다고 부적절한 발언을 하였다'
    m = _SHOUT.search(t)
    if m:
        return t[: m.start()] + f"고함을 질러 {label if label in ('욕설', '모욕', '협박', '위협') else '폭언'}하였다."
    m = _REMARK.search(t)
    if m:
        return t[: m.start()] + f"{m.group(1)} 부적절한 발언을 하였다."
    m = _SAY.search(t)
    if m:  # 말한 동사는 그대로 두고(소리쳤다 등), 사용자가 쓴 평가 낱말이 있을 때만 성격을 붙인다
        head = t[: m.start()] + m.group(1)
        verb = t[m.end(1):].strip()
        if verb == "하였다":
            verb = "말하였다"
        if label in ("폭언", "욕설", "모욕", "협박", "위협"):
            conn = _SAY_CONN.get(verb.replace(" ", ""), "말하여")
            return f"{head} {conn} {label}하였다."
        return f"{head} {verb}."
    for verb, conn in _VIOLENT.items():
        if t.endswith(verb) and (verb in ("때렸다", "밀쳤다", "걷어찼다", "꼬집었다", "할퀴었다", "집어던졌다", "내던졌다")
                                 or _VIOLENT_HINT.search(t) or re.search(r"(?:에게|한테|향해)", t) and "던" in verb or label in ("폭행",) or injury):
            # 사용자 결정(2026-12-01): 기본은 '폭행', '전치 N주' 표현이 있으면 '상해'
            return t[: -len(verb)] + (f"{conn} 전치 {injury}주의 상해를 가하였다." if injury else f"{conn} 폭행하였다.")
    return t + ("" if t.endswith(".") else ".")


_OBJ = re.compile(r"(?<![가-힣])(피해자|상대방|후임|선임|동기|그\s*병사|그\s*친구|그\s*인원|걔)(\([^()]*\))?\s*(을|를|에게|한테|의)(?![가-힣])")
_LATIN_CLOSED = set("LMNR")  # 엘·엠·엔·알: 받침이 있는 소리


def target_phrase(target: str) -> str:
    """‘후임 일병(피해자 A)’ → ‘피해자 A(후임 일병)’: 기재례처럼 가명을 앞에 쓴다."""
    m = re.match(r"^(.*?)\s*\(((?:피해자|목격자|참고인|관련자)\s?[A-Z갑을병정])\)$", (target or "").strip())
    return f"{m.group(2)}({m.group(1)})" if m and m.group(1) else (target or "").strip()


def _josa(word: str, kind: str) -> str:
    base = re.sub(r"\([^)]*\)$", "", word).strip()
    last = base[-1:]
    if "가" <= last <= "힣":
        closed = (ord(last) - 0xAC00) % 28 != 0
    else:
        closed = last.upper() in _LATIN_CLOSED
    if kind in ("을", "를"):
        return "을" if closed else "를"
    return kind if kind in ("에게", "의") else "에게"


def place_target(sentence: str, target: str | None, body_part: str | None = None) -> tuple[str, bool]:
    """문장 속 ‘피해자를/후임에게’ 같은 자리를 사용자가 말한 상대방으로 바꾼다. 부위가 있으면 ‘…의 왼쪽 뺨을’. (문장, 바꿨는지)"""
    if not target:
        return sentence, False
    tp = target_phrase(target)
    m = _OBJ.search(sentence)
    if not m:
        return sentence, False
    if m.group(2) and "(" not in tp:  # '피해자(후임 일병)의': 그 사람의 관계를 함께 쓴다. 상대방에 관계가 적혀 있으면 그것을 쓴다(2027-01-01)
        tp += m.group(2)
    if body_part and m.group(3) in ("을", "를") and body_part not in sentence:
        return sentence[: m.start()] + f"{tp}의 {body_part}{_eul(body_part)}" + sentence[m.end():], True
    return sentence[: m.start()] + tp + _josa(tp, m.group(3)) + sentence[m.end():], True


_DRIVE = re.compile(r"(?:술\S*\s*(?:을|를)?\s*(?:마시|먹)\S*\s*)?(?:\S*(?:차|차량|오토바이)\S*\s*(?:을|를)?\s*)?운전하였(?:다|고)")


def _base(word: str) -> str:
    return re.sub(r"\([^)]*\)$", "", word).strip()


def frame(sentence: str, raw: str, f: dict, kind: str | None = None) -> str:
    """비위 유형별 기재례 틀(사용자가 말한 값만 넣는다).
    음주운전: ‘혈중알코올농도 0.080%의 술에 취한 상태로 승용차량을 약 3km 운전하였다’
    보안위규: ‘개인 휴대폰으로 작전계획 문서(군사 3급 비밀)를 촬영하였다’ / 도박: ‘…, 그 금액은 합계 30만 원이다’"""
    bac = f.get("bac")
    if bac and "운전하였" in sentence:
        veh = f.get("means") or "차량"
        dist = f.get("distance")
        m = _DRIVE.search(sentence)
        if m:
            head = re.sub(r"\s*혈중\s*알코올\s*농도.*$", "", sentence[: m.start()]).rstrip(" ,")
            route = f"{dist} " if dist and "까지" in dist else ""
            far = f"{dist} " if dist and "까지" not in dist else ""
            return (head + " " if head else "") + f"{route}혈중알코올농도 {bac}%의 술에 취한 상태로 {veh}{_eul(_base(veh))} {far}운전하였다."
    cl, means = f.get("classified"), f.get("means")
    if kind == "security" and cl and cl not in sentence:
        tool = f"{means}{'로' if not _closed(_base(means)) or _base(means).endswith('ㄹ') else '으로'} " if means and means not in sentence else ""
        new = re.sub(r"사진\s*(?:을|를)?\s*(?:찍었다|촬영하였다)\.?$", f"{tool}{cl}{_eul(_base(cl))} 촬영하였다.", sentence)
        if new != sentence:
            return new
        return f"{cl}과 관련하여 " + sentence
    amt = f.get("amount")
    if kind == "gambling" and amt and amt not in sentence:
        total = re.sub(r"^합계\s*", "", amt)
        return join_sentences([sentence, f"그 금액은 합계 {total}이다."])
    doc = f.get("document")
    if kind == "forgery":
        before, after = f.get("before_text"), f.get("after_text")
        name = doc or _doc_in(raw)
        if before and after and name:  # 변조: '휴가증에 기재된 ‘11월 3일’을 ‘11월 5일’로 고쳐 변조하였다'
            return f"{name}에 기재된 ‘{before}’{_eul(before)} ‘{after}’{_ro(after)} 고쳐 변조하였다."
        author = f.get("doc_author")
        if author:  # 위조: '작성권자인 중대장의 허락 없이 외출증을 …만들어 위조하였다'
            perm = f.get("doc_permission") or ""
            head = f"작성권자인 {author}의 허락 없이 " if "없" in perm else f"작성권자가 {author}인 문서와 관련하여 "
            body = re.sub(r"(만들었다|작성하였다)\.?$", lambda m: ("만들어" if m.group(1) == "만들었다" else "작성하여") + " 위조하였다.", sentence)
            if doc and doc not in body:
                body = f"{doc}에 관하여 " + body
            return head + body
        if doc and doc not in sentence:
            return f"{doc}에 관하여 " + sentence
    return sentence


_DOCWORD = re.compile(r"(\S*(?:증|일지|문서|대장|보고서|명부|서류|기록|장부|확인서|신청서|일보))")


def _doc_in(raw: str) -> str | None:
    m = _DOCWORD.search(raw or "")
    return re.sub(r"(?:을|를|의|에)$", "", m.group(1)) if m else None


def _ro(w: str) -> str:
    ch = (w or "")[-1:]
    if not ("가" <= ch <= "힣"):
        return "로"
    jong = (ord(ch) - 0xAC00) % 28
    return "로" if jong in (0, 8) else "으로"


def join_sentences(parts: list[str]) -> str:
    return _join([p.rstrip(".") for p in parts]) + "."


def insert_means(sentence: str, means: str) -> str:
    """폭행: 유형력의 행사 수단이 문장에 없으면 동사 앞에 넣는다(‘등을 때려’ → ‘등을 손바닥으로 때려’)."""
    if means in sentence:
        return sentence
    ro = "로" if not _closed(means) or (ord(means[-1]) - 0xAC00) % 28 == 8 else "으로"
    return re.sub(r"(\S+)\s+(폭행하였다|전치 \d+주의 상해를 가하였다)\.$",
                  lambda m: f"{means}{ro} {m.group(1)} {m.group(2)}.", sentence, count=1)


def duration(count: str, sentence: str) -> str | None:
    """근무지 이탈 등 ‘30분쯤’ → ‘약 30분간’(문장에 이미 있으면 None)."""
    m = re.search(r"(\d+\s*(?:분|시간))", count or "")
    if not m or m.group(1).replace(" ", "") in sentence.replace(" ", ""):
        return None
    return f"약 {m.group(1)}간"


# ---------- 상대방·동기(2026-12-04 사용자 지적) ----------
from ..domain.ranks import ALT as _RANKS, BARE as _RANKS_BARE  # noqa: E402  계급 목록 하나(domain/ranks, 진·임 표기 포함)
# '후임병 이서현을', '후임 일병 이서현에게', '일병 이서현의' — 관계나 계급에 이름까지 있어야 상대방으로 본다(장소·물건과 구별).
# '후임을'처럼 이름이 없으면 누구인지 특정되지 않으므로 상대방 질문으로 묻는다.
PERSON_OBJ = re.compile(
    rf"(?<![가-힣])((?:후임|선임|동기|상관|부하|간부)(?:병사|병)?(?:\s*(?:{_RANKS_BARE}))?\s+(?!(?:{_RANKS})(?![가-힣]))[가-힣]{{2,4}}?"
    rf"|(?:{_RANKS})\s*(?!(?:{_RANKS})(?![가-힣]))[가-힣]{{2,4}}?"
    # 이름 뒤에 계급('과장이던 이철호 대령에게', '이진석 중령을', 2026-12-06 사용자 점검). '때린 상병'처럼 꾸밈말은 이름이 아님
    rf"|(?!(?:후임|선임|동기|상관|부하|간부|피해자)(?![가-힣]))[가-힣]{{2,4}}(?<![던한된린친])\s+(?:{_RANKS}))\s*(을|를|에게|한테|의)(?=\s|$)")


def person_in(text: str) -> str | None:
    """행위 문장 속 상대방 구절('후임병 이서현을 한대 때렸어' → '후임병 이서현'). 없으면 None."""
    for m in PERSON_OBJ.finditer(text or ""):
        who = re.sub(r"\s+", " ", m.group(1)).strip()
        words = who.split(" ")
        if not re.fullmatch(_RANKS, words[-1]) or (len(words) >= 2 and not re.fullmatch(_RANKS, words[0])
                                                   and not re.match(r"(?:후임|선임|동기|상관|부하|간부)", words[0])):
            return who  # '후임 일병을'은 이름이 없다. '이철호 대령'은 이름 뒤 계급(2026-12-06)
    return None


_REPORT_TAIL = re.compile(r"\s*(?:그랬|그런|때렸|때린|했|한|라고\s*했|라고\s*함|그러)[가-힣\s]*[.!~]*$")
_QUOTED_REASON = re.compile(r"^(.+?)(?:다고|라고)\s*(?:그랬|했|하더|그러|함|합니다)?[가-힣]*\s*$")


def _add_ss(syl: str) -> str | None:
    """받침 없는 글자에 'ㅆ' 받침(들어 → 들었, 해 → 했, 때려 → 때렸). 받침이 있으면 None."""
    code = ord(syl) - 0xAC00
    if not (0 <= code < 11172) or code % 28:
        return None
    return chr(ord(syl) + 20)


# 감정·상태로 끝나는 동기(2026-12-06 사용자 점검: '보고서를 반복해서 수정하라고 해서 화가났대'
# → '보고서를 반복해서 수정하라고 해 화가 난다는 이유로'). 사용자가 쓴 낱말만 쓰고 끝맺음만 기재례 문체로 바꾼다.
_EMOTION = [(r"화가\s*났|화났", "화가 난다"), (r"짜증이\s*났|짜증\s*났", "짜증이 난다"), (r"기분이\s*나빴", "기분이 나쁘다"),
            (r"기분이\s*상했", "기분이 상한다"), (r"억울했", "억울하다"), (r"힘들었", "힘들다"), (r"귀찮았", "귀찮다"),
            (r"싫었", "싫다"), (r"답답했", "답답하다"), (r"서운했", "서운하다"), (r"불만이\s*있었", "불만이 있다"),
            (r"열\s*받았", "열 받는다"), (r"스트레스를\s*받았", "스트레스를 받는다")]
_EMO_TAIL = r"(?:대요?|어요?|었어요?|다|다고\s*(?:했|함|그랬|하더|합니다)[가-힣]*|답니다|습니다|음|던데|더라|대더라|)"
_CONN_CUT = {"해서": "해", "어서": "어", "아서": "아", "여서": "여", "워서": "워", "라서": "라", "와서": "와", "져서": "져", "서": ""}


def _emotion_motive(t: str) -> str | None:
    for pat, present in _EMOTION:
        m = re.fullmatch(rf"(.+?)(해서|어서|아서|여서|워서|라서|와서|져서|(?<=[가-힣])서)\s+(?:{pat}){_EMO_TAIL}", t) \
            or re.fullmatch(rf"(.+?)(해서|어서|아서|여서|워서|라서|와서|져서)(?:{pat}){_EMO_TAIL}", t)
        if m:
            return f"{m.group(1)}{_CONN_CUT[m.group(2)]} {present}는 이유로"
        m = re.fullmatch(rf"(?:{pat}){_EMO_TAIL}", t)
        if m:  # 까닭 없이 '화가 났대'만 말한 경우
            return f"{present}는 이유로"
    return None


# 목적 동기(2026-12-06 사용자 점검): '선처를 받기 위해서 합의를 하려고 했어' → '선처를 받기 위해서'.
# 목적 표현 뒤의 말('합의를 하려고 했어')은 행위 문장과 겹치는 구어 꼬리라 뺀다(사용자가 쓴 낱말만 남김).
_PURPOSE = re.compile(r"^(.*?[가-힣](?:기\s*)?위(?:해서|하여|해))(?=\s|$)(.*)$")
_PURPOSE_TRY = re.compile(r"^(.*[가-힣]려고)\s+(?:했|그랬|하였|하더|한)[가-힣]*$")
_SPOKEN_END = re.compile(r"(?:했|그랬|하였|였|었|았|이었|이야|이에요|예요|" + SH.REMARK + r"|대|래|어|아|요|습니다|다)$")


def _purpose_motive(t: str) -> str | None:
    m = _PURPOSE.match(t)
    if m:
        rest = m.group(2).strip()
        if not rest:
            return m.group(1)
        if _SPOKEN_END.search(rest):  # 뒤가 '…했어'처럼 말로 끝나는 서술이면 목적 표현까지만
            return m.group(1)
        return None
    m = _PURPOSE_TRY.match(t)  # '합의를 하려고 했어' → '합의를 하려고'
    return m.group(1) if m else None


def motive(text: str | None) -> str | None:
    """동기·경위를 기재례 문체로(2026-12-04 사용자 지적: '말을 안들어서 그랬대' → '말을 안들었다는 이유로').
    사용자가 쓴 낱말만 쓴다(새 내용을 보태지 않음). 모양을 알 수 없으면 원문 그대로."""
    t = re.sub(r"\s+", " ", (text or "").strip()).rstrip(".!~ ")
    if not t:
        return text
    t = re.sub(r"이유로\s*요$", "이유로", t)
    t = re.sub(r"(?<=[다라]는 )이유(?:입니다|이?에요|예요|임|였\S{1,3}|이었\S{1,3})?$", "이유로", t)  # '…안 했다는 이유였어요' → '…안 했다는 이유로'
    t = re.sub(r"(?<=서)(?:입니다|이?에요|예요|임|였\S{1,3}|이었\S{1,3})$", "", t)  # '…안 들어서였어요' → '…안 들어서'(아래에서 이유 꼴로)
    done = re.match(r"^(.*[다라]는 이유로)(?=\s|$)(.*)$", t)
    if done and (not done.group(2).strip() or _REPORT_TAIL.fullmatch(done.group(2))):
        return done.group(1)  # 이미 기재례 문체다: '청소를 안 했다는 이유로'의 '했다는 …'을 전하는 말끝으로 보고 지우지 않는다(2027-01-01)
    emo = _emotion_motive(t)
    if emo:
        return emo
    pur = _purpose_motive(t)
    if pur:
        return pur
    neg = re.search(r"지\s*(않|못하|못함|아니하|아니함|않음)\S{0,2}$", t)  # 메모체: '말을 듣지 않음' → '말을 듣지 않았다는 이유로'(2027-01-01)
    if neg and re.search(r"(?:않|못하|아니하)(?:음)?$|(?:못|아니)함$", t):
        return re.sub(r"(?:않음?|(못|아니)(?:함|하))$", lambda x: (x.group(1) + "하였" if x.group(1) else "않았"), t) + "다는 이유로"
    m = re.search(r"^(.*[가-힣])서(?=\s|$)(.*)$", t)  # 마지막 '…어서/아서/해서/여서' + (그랬대 등 전하는 말)
    if m and (not m.group(2).strip() or _REPORT_TAIL.fullmatch(m.group(2))):
        head = m.group(1)
        if re.search(r"(?:이)?라$", head):  # '병사라서' → '병사라는 이유로'
            return head + "는 이유로"
        ss = _add_ss(head[-1])
        if ss and head[-1] not in "에의로부":  # '생활관에서'처럼 장소를 나타내는 '에서'는 동기가 아님
            return head[:-1] + ss + "다는 이유로"
    q = _QUOTED_REASON.match(t)
    if q and not t.endswith("이유로"):  # '말을 안 듣는다고 그랬대' → '말을 안 듣는다는 이유로'
        return q.group(1) + ("다는 이유로" if t[len(q.group(1)):].startswith("다고") else "라는 이유로")
    tail = re.match(r"^(.*(?:때문에|이유로))(?=\s)(.*)$", t)
    return tail.group(1) if tail and _REPORT_TAIL.fullmatch(tail.group(2)) else t
