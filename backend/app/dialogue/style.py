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

_LEAD = re.compile(r"^\s*(?:그럼에도\s*불구하고\s*)?(?:징계\s*혐의자|혐의자|가해자|대상자|본인|제가|내가|걔가|걔는|그\s*(?:병사|친구|인원)|그\s*사람)"
                   r"\s*(?:는|은|가|이|께서)?\s*,?\s*")
_ACTOR = re.compile(r"가해자")
# 구어 과거 끝맺음 → ‘~다’
_PAST_END = re.compile(r"(았|었|였|했|왔|웠|졌|렸|쳤|겼|켰|냈|섰|갔|봤|줬|됐|찼|뤘|녔|셨|썼|잤|샀|탔|팠|껐|챘|렀|랐|났|췄|웠|팠|쳤|겠)"
                       r"(?:어요|어|습니다|음|지요|죠|지|거든요|거든|더라고요|더라고|대요|답니다)$")
# 신체에 힘을 가한 동사: 과거형 → 이음형(…때려)
_VIOLENT = {"때렸다": "때려", "밀쳤다": "밀쳐", "걷어찼다": "걷어차", "찼다": "차", "꼬집었다": "꼬집어", "쳤다": "쳐",
            "할퀴었다": "할퀴어", "밀었다": "밀어", "던졌다": "던져", "잡아당겼다": "잡아당겨", "비틀었다": "비틀어", "깨물었다": "깨물어",
            "짓밟았다": "짓밟아", "밟았다": "밟아", "눌렀다": "눌러", "조였다": "조여", "졸랐다": "졸라"}
_VIOLENT_HINT = re.compile(r"주먹|손바닥|발로|발길질|뺨|머리|얼굴|배를|가슴|어깨|정강이|목을|팔을|다리|멱살|몸을")
_SAY = re.compile(r"(라고|하고|다고|냐고|자고)\s*(?:하였다|말하였다|소리쳤다|소리를\s*질렀다|욕하였다)$")
_SAY_CONN = {"말하였다": "말하여", "소리쳤다": "소리쳐", "소리를질렀다": "소리를 질러", "욕하였다": "욕하여"}
_DONE = re.compile(r"(?:폭행|폭언|욕설|모욕|협박|추행|성희롱|가혹행위)(?:을|를)?\s*하였다\.?$")
_LABEL_VERB = {"폭언": "폭언", "욕설": "욕설", "욕을": "욕설", "욕했": "욕설", "모욕": "모욕", "막말": "폭언", "협박": "협박",
               "위협": "위협", "폭행": "폭행", "구타": "폭행", "가혹행위": "가혹행위"}


def label_of(text: str | None) -> str | None:
    """사용자가 처음 말한 내용 속 평가 낱말(폭언·욕설·모욕 등). 없으면 None."""
    for w, lab in _LABEL_VERB.items():
        if w in (text or ""):
            return lab
    return None


def past(text: str) -> str:
    t = re.sub(r"\s+", " ", (text or "").strip()).rstrip(".!~ ")
    t = _PAST_END.sub(r"\1다", t)
    t = re.sub(r"했다$", "하였다", t)
    return t


def written(text: str, label: str | None = None) -> str:
    t = _LEAD.sub("", (text or "").strip())
    t = _ACTOR.sub("징계혐의자", t)
    t = re.sub(r"(?<=[가-힣A-Z)])한테(?=\s|$)", "에게", t)  # 구어 조사 → 문어 조사
    t = past(t)
    if _DONE.search(t):
        return t.rstrip(".") + "."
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
        if t.endswith(verb) and (verb in ("때렸다", "밀쳤다", "걷어찼다", "꼬집었다", "할퀴었다") or _VIOLENT_HINT.search(t)
                                 or label in ("폭행",)):
            return t[: -len(verb)] + f"{conn} 폭행하였다."
    return t + ("" if t.endswith(".") else ".")


_OBJ = re.compile(r"(?<![가-힣])(피해자|상대방|후임|선임|동기|그\s*병사|그\s*친구|그\s*인원|걔)\s*(을|를|에게|한테|의)(?![가-힣])")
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


def place_target(sentence: str, target: str | None) -> tuple[str, bool]:
    """문장 속 ‘피해자를/후임에게’ 같은 자리를 사용자가 말한 상대방으로 바꾼다. (문장, 바꿨는지)"""
    if not target:
        return sentence, False
    tp = target_phrase(target)
    m = _OBJ.search(sentence)
    if not m:
        return sentence, False
    return sentence[: m.start()] + tp + _josa(tp, m.group(2)) + sentence[m.end():], True
