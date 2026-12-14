"""구체화 판정(사용자 결정 2026-11-30): '폭언'처럼 평가가 담긴 말로 행위를 설명하면 실제 말·행동을 예시와 함께 다시 묻는다.
혐의사실(의무위반행위)에는 평가 대신 실제 말·행동이 들어가야 하기 때문이다(기재례 방식)."""
from __future__ import annotations

import re

from . import shape as SH

WORDS: dict[str, tuple[str, ...]] = {
    "speech": ("폭언", "욕설", "욕을", "욕했", "모욕", "언어폭력", "막말", "비하", "인격모독"),
    "violence": ("폭행", "구타", "가혹행위", "때렸다고만", "얼차려"),
    "threat": ("협박", "위협", "겁을 줬", "겁을 주"),
    "abuse": ("괴롭힘", "괴롭혔", "따돌림", "따돌렸", "갑질", "직권남용", "부당한 지시", "강요"),
    "sexual": ("성희롱", "추행", "성추행", "부적절한 행동", "부적절한 신체"),
    "duty": ("근무지 이탈", "근무지를 이탈", "무단이탈", "무단 이탈", "근무태만", "근무 태만", "직무태만", "근무를 소홀"),
}
PROMPT = {
    "speech": "실제로 한 말을 그대로 알려 주세요. 예를 들어 ‘바보 멍청이라고 욕을 했다.’와 같은 형식이면 됩니다.",
    "violence": "어떤 행동을 했는지 구체적으로 알려 주세요. 예를 들어 ‘주먹으로 왼쪽 어깨를 2회 때렸다.’, ‘30분 동안 엎드려뻗쳐를 시켰다.’와 같은 형식이면 됩니다.",
    "threat": "어떤 말이나 행동으로 겁을 주었는지 알려 주세요. 예를 들어 ‘휴가 못 가게 하겠다고 말했다.’와 같은 형식이면 됩니다.",
    "abuse": "무엇을 시키거나 어떻게 대했는지 알려 주세요. 예를 들어 ‘개인 빨래를 대신 하게 했다.’와 같은 형식이면 됩니다.",
    "sexual": "어떤 말이나 신체 접촉이 있었는지 사실만 알려 주세요. 예를 들어 ‘어깨를 손으로 주물렀다.’와 같은 형식이면 됩니다.",
    "duty": "어떤 근무 중에 무엇을 하지 않았거나 어디로 갔는지 알려 주세요. 예를 들어 ‘위병 근무 중 허가 없이 PX에 가서 20분간 자리를 비웠다.’와 같은 형식이면 됩니다.",
    "general": "실제로 무엇을 어떻게 했는지 알려 주세요. 예를 들어 ‘출장비 영수증의 금액을 30만 원으로 고쳐 청구했다.’와 같은 형식이면 됩니다.",
}
# 이미 구체적인 설명: 따옴표 인용, 신체 동작·도구, '~라고 말'
_SPECIFIC = re.compile(r"[“”\"'‘’]|라고\s*(?:말|소리|했|하며)|때렸|밀쳤|발로|주먹|손으로|손바닥|꼬집|걷어|던졌|"
                       r"(?:PX|매점|자판기|숙소|생활관|흡연장|외부|영외)\S*\s*(?:에|로)\s*(?:가|갔|다녀)|자리를\s*비웠|졸았|잠을\s*잤")


# 평가 낱말 바로 앞에 그 내용을 담은 마디가 있으면 이미 구체적이다(2026-12-11 사용자 점검):
# '…자료를 완성하라고 강요', '…똑바로 하라며 폭언', '…청소를 하도록 강요'.
# 낱말 목록이 아니라 꼴: 전하는 말·시키는 말의 어미(-라고/-다고/-자고/-냐고/-라며/-다며/-도록; '-게'는 '심하게'·'선임답게' 같은 꾸밈말과 꼴로 갈리지 않아 뺌) 뒤 바로 또는 낱말 하나('계속') 건너.
_CONTENT_BEFORE = re.compile(r"[가-힣](?:라고|다고|자고|냐고|라며|다며|자며|냐며|도록)\s+(?:\S*[^고며서면데\s]\s+)?$")  # 사이 낱말은 하나, 마디를 잇는 말이 아님


def _has_content(text: str, word: str) -> bool:
    """text 속 word가 나오는 곳마다 그 앞에 내용 마디가 있는가(하나라도 없으면 False)."""
    spots = [m.start() for m in re.finditer(re.escape(word), text)]
    return bool(spots) and all(_CONTENT_BEFORE.search(text[max(0, i - 40):i]) for i in spots)


# 행동 없이 죄명·평가 명사만 말한 행위(감사 6.2-3 → 규칙 보완, 2026-12-12 사용자 결정): 낱말 목록이 아니라 문장 꼴로 본다.
# 첫 문장이 [받는 사람(에게·한테)] + 명사 1~3낱말(+조사) + '하다·치다·저지르다·있다·심하다'의 활용(+전하는 말)뿐이고
# 목적어·수단·인용·숫자 같은 다른 내용이 없을 때. 예: '사기를 쳤어요', '횡령했대요', '보안위반 했어요', '도박함', '부정 수령을 했다고 합니다'.
_BARE_CHARGE = re.compile(
    r"^(?:\S+(?:에게|한테|께|에서)\s+)?(?P<n>[가-힣]{2,}(?<![을를로에와과도만은는며])(?:\s[가-힣]{2,}(?<![을를로에와과도만은는며])){0,2}?)(?:을|를|이|가)?\s*"
    r"(?:했|햇|함|하였|합니|하고\s*다녔|쳤|침|저질렀|저지름|있었|있음|있습니|심했|심함|심하|임)[가-힣]*"
    r"(?:\s*(?:합니다|해요|하네요|함|하" + SH.RECALL + r"요|들었어요|들었습니다))?[.!~ ]*(?:\s+\S+(?:에게|한테|상대로|으로|로|관련))?[.!~ ]*$")
# 서술어 없이 명사로만 된 메모('군사비밀 유출 건', '지시불이행 수차례', '근태 불량'): 명사 1~3낱말 + (건)
_BARE_NOUNS = re.compile(r"^(?P<n>[가-힣]{2,}(?<![을를로에와과도만은는며다요음됨])(?:\s[가-힣]{2,}(?<![을를로에와과도만은는며다요음됨])){0,2})(?:\s*건)?[.!~ ]*$")
_FIRST_SENTENCE = re.compile(r"(?<=[^\d\s][.!?])\s+")
_LEAD_WHEN = re.compile(r"^(?:(?:\S*\d\S*|오전|오후|새벽|밤|저녁|아침|낮|점심|어제|그저께|지난주|지난달|올해|작년|경|쯤|무렵|에|께)\s*)+")


def bare_charge(text: str) -> str | None:
    """행동 없이 죄명·평가 명사만 말한 첫 문장이면 그 명사(질문 앞머리 '‘사기’라고 하셨는데'에 씀)."""
    first = _FIRST_SENTENCE.split((text or "").strip())[0].strip()
    first = _LEAD_WHEN.sub("", first)  # 앞머리 날짜·시각('11월 3일 22시경')은 행동 내용이 아니다
    if not first or re.search(r"\d", first) or _SPECIFIC.search(first):
        return None
    m = _BARE_CHARGE.match(first) or _BARE_NOUNS.match(first)
    if not m:
        return None
    return re.sub(r"(?:을|를|이|가)$", "", m.group("n")).strip() or None


# 다른 낱말 속에 흔히 들어 있는 짧은 평가 낱말은 낱말 첫머리일 때만 본다(2026-12-13 사용자 점검:
# '심포지엄을 준비하면서'의 '준·비하'를 '비하'로 읽어 '‘비하’라고 하셨는데'를 물음, '목욕을'·'목욕했'도 같은 꼴).
_WORD_START = ("비하", "욕을", "욕했", "막말", "강요", "위협")


def has_word(text: str, w: str) -> bool:
    if w not in _WORD_START:
        return w in text
    return bool(re.search(rf"(?<![가-힣]){w}", text) or re.search(rf"인격\s*{w}", text))


def category(text: str) -> str | None:
    if not text or _SPECIFIC.search(text):
        return None
    for cat, words in WORDS.items():
        hit = [w for w in words if has_word(text, w)]
        if hit and not all(_has_content(text, w) for w in hit):
            return cat
    if bare_charge(text):
        return "general"
    return None


def lead_word(text: str, cat: str) -> str:
    """구체화 질문 앞머리에 되풀이할 낱말('‘폭언’이라고 하셨는데')."""
    if cat == "general":
        return bare_charge(text) or ""
    return next((w for w in WORDS.get(cat, ()) if has_word(text or "", w)), "")


def prompt(cat: str) -> str:
    return PROMPT[cat]


_PHYSICAL = re.compile(r"때렸|때리|밀쳤|걷어|발로\s*찼|꼬집|할퀴|멱살|뺨을|주먹으로|발길질|목을\s*졸|짓밟|"
                       r"(?:에게|한테|을\s*향해|를\s*향해)\s*\S*\s*(?:집어\s*)?(?:던졌|던지|내던)")  # 사람에게 물건을 던진 것도 유형력 행사
_SPEECH = re.compile(r"[“”\"'‘’].+[“”\"'‘’]\s*(?:이?라고|하고)|욕을\s*했|욕했")


_GAMBLING = re.compile(r"도박|토토|베팅|배팅|판돈|화투|사다리\s*게임|돈을\s*걸")
_FORGERY = re.compile(r"위조|변조|가짜|몰래\s*만들|(?:증|서|문서|일지|대장)\S*\s*(?:을|를)?\s*(?:임의로\s*|몰래\s*)?만들|(?:날짜|내용|숫자|서명)\S*\s*(?:을|를)?\s*고쳐|허위\S*\s*(?:로)?\s*(?:작성|기재|입력)|조작")
_DRUNK = re.compile(r"음주\s*운전|술\S*\s*(?:을|를)?\s*(?:마시|먹)\S*\s.*운전|혈중\s*알코올")
_SECURITY = re.compile(r"보안\s*(?:구역|위규|규정)|비밀\S*\s*(?:을|를)?\s*(?:파기|유출|반출|복사)|휴대\s*폰\S*\s*(?:으로)?\s*(?:사진|촬영)|무단\s*(?:촬영|반출)")
_LATE = re.compile(r"까지\s*(?:출근|복귀)\S*\s*(?:해야|하여야|했어야)|늦게\s*(?:출근|복귀)|지각")
_ABSENCE = re.compile(r"(?:허가|허락)\s*(?:없이|도\s*없이|받지\s*않고)|무단\s*(?:이탈|외출|퇴영)|자리를\s*비웠|근무지\S*\s*이탈")


def kind(text: str) -> str | None:
    """상대방이 있는 행위인지 보기 위한 종류. 구체적으로 말한 경우(‘주먹으로 때렸어’)도 종류를 돌려준다."""
    if not text:
        return None
    for cat, words in WORDS.items():
        if any(has_word(text, w) for w in words):
            if cat == "duty" and _LATE.search(text):
                return "absence"  # 늦은 출근·복귀('…까지 출근해야 하는데 …에 출근')는 근무지 이탈 틀(근무 장소·이탈 시작·종료 시간·동기)
            return cat
    if _PHYSICAL.search(text):
        return "violence"
    if _DRUNK.search(text):
        return "drunk_driving"
    if _GAMBLING.search(text):
        return "gambling"
    if _FORGERY.search(text):
        return "forgery"
    if _SECURITY.search(text):
        return "security"
    if _ABSENCE.search(text):
        return "absence"
    if _SPEECH.search(text):
        return "speech"
    return None


_ALTER = re.compile(r"변조|고쳐|고친|고쳤|바꿔|바꾼|바꿨|수정|지우고|지웠|덧붙|덧써")


def forgery_type(text: str) -> str:
    """공문서 위·변조 구분(사용자 결정 2026-12-01): 이미 있는 문서의 내용을 바꾸면 '변조', 새로 만들면 '위조'."""
    return "alteration" if _ALTER.search(text or "") else "forgery"
