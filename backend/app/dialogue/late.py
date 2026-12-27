"""5~10단계 답 해석의 도우미(계획 6, 대본 docs/superpowers/specs/2026-11-30-대화대본-5-10단계-design.md).

질문마다의 답 읽기는 questions/step5…step9_10의 정의에 있고(2026-12-27 질문 단위 재편), 여기에는 그 읽기가 함께 쓰는 것만 남았다:
일시·위원·표결·처분·받는 곳 읽기, 칸 값 모양(shape), 단계 안내 문장. 이 모듈은 엔진과 questions를 부르지 않는다.
- 날짜·시간은 연도·시간까지 받고, 빠지면 묻는다(연도 추정 없음). 저장 형식: 날짜 YYYY-MM-DD, 일시 YYYY-MM-DD HH:MM.
- 법적 판단(통지 기간 충족 등)은 하지 않는다.
"""
from __future__ import annotations

import re

from ..domain.casefields import case_value
from ..documents.common import command_unit
from ..domain import ranks as _ranks
from . import copy as C, shape as SH
from .engine_text import clean, close_connective, formal, record_sentence
from .late_attend import admission_object, participation_other, participation_parts, participation_text
from .late_members import _ABSENT_WORD, _BARE_COUNT, _COUNT, _KNUM, _PART_LABEL, _WHOLE_BEFORE
from .late_when import _subject_names


_DISP = re.compile(r"(파면|해임|강등|정직|군기교육|감봉|휴가단축|근신|견책|불문|징계하지\s*않(?:음|기로|는))\s*(\d+\s*(?:일|개월|월|계급))?")
_DISP_NAMED = r"(?P<d>파면|해임|강등|정직|군기교육|감봉|휴가단축|근신|견책|불문|징계하지\s*않(?:음|기로|는))\s*(?P<p>\d+\s*(?:일|개월|월|계급))?"
# 처분 기간을 고유어로 말한 것('근신 열흘', '감봉 한 달')을 숫자 기간으로 바꾼다. 처분 이름 바로 뒤에서만(다른 글은 그대로).
_NATIVE_DAYS = {"하루": 1, "이틀": 2, "사흘": 3, "나흘": 4, "닷새": 5, "엿새": 6, "이레": 7, "일주일": 7, "여드레": 8, "아흐레": 9, "열흘": 10, "보름": 15}
_NATIVE_MONTHS = {"한": 1, "두": 2, "석": 3, "세": 3}
_SPOKEN_PERIOD = re.compile(r"(파면|해임|강등|정직|군기교육|감봉|휴가단축|근신|견책)\s*(?:(" + "|".join(_NATIVE_DAYS) + r")|(한|두|석|세)\s*달)")


def spoken_period(text: str) -> str:
    return _SPOKEN_PERIOD.sub(lambda m: f"{m.group(1)} " + (f"{_NATIVE_DAYS[m.group(2)]}일" if m.group(2) else f"{_NATIVE_MONTHS[m.group(3)]}개월"), text or "")


# 표결: '근신 10일 3표', '근신 10일에 3표', '근신 10일(3표)'(괄호는 미리 지움), '3표는 근신 10일'
_KOR_COUNT = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6, "일곱": 7}
_VOTE = re.compile(_DISP_NAMED + r"\s*(?:에|은|는|이|가|로)?\s*(?P<n>\d+)\s*표")
_VOTE_REV = re.compile(r"(?P<n>\d+)\s*표\s*(?:는|은|가|이|로)?\s*" + _DISP_NAMED)
# 전하지 못한 사정(출석통지서·처분서 공통)
UNDELIVERED = re.compile(r"거부|주소\s*불명|전하지\s*못|전달\s*(?:불가|못)|연락\s*(?:두절|안\s*돼)")


def _disp(m) -> str:
    return "징계하지 않음" if m.group(1).startswith("징계하지") else m.group(1)


def member_count(text: str) -> tuple[int, int, bool] | None:
    """'5명, 1명 불참' → (5, 1, False). (전체 위원 수, 불참 수, 위원장 불참). 위원 수를 말하지 않았으면 None.
    숫자만 말해도('3') 인원이다. 나눠 말한 인원('위원장 1명, 위원 2명')은 더하고, '총·모두 N명'이 있으면 그 수다(2026-12-07)."""
    bare = _BARE_COUNT.fullmatch(text or "")
    if bare:
        return int(bare.group(1)), 0, False
    absent = 0
    parts: list[tuple[int, str]] = []  # 불참이 아닌 인원 (수, 그 앞말)
    hits = list(_COUNT.finditer(text))
    for k, m in enumerate(hits):
        n = int(m.group(1)) if m.group(1).isdigit() else _KNUM[m.group(1)]
        # 앞뒤 말은 쉼표·마침표나 다른 인원수 앞에서 자른다('5명, 1명 불참'의 '불참'은 1명에만)
        nxt = hits[k + 1].start() if k + 1 < len(hits) else len(text)
        after = re.split(r"[,.;]", text[m.end(): nxt])[0][:10]
        before = re.split(r"[,.;]", text[(hits[k - 1].end() if k else 0): m.start()])[-1]
        if _ABSENT_WORD.search(after) or re.search(r"(?:불참|결석)\S*\s*$", before):
            absent += n
        else:
            parts.append((n, before))
    if not parts:
        return None
    whole = next((n for n, b in parts if _WHOLE_BEFORE.search(b)), None)
    if whole is not None:
        total = whole
    elif len(parts) >= 2 and all(_PART_LABEL.search(b) for _n, b in parts):
        total = sum(n for n, _b in parts)  # 자리·계급별로 나눠 말한 인원
    else:
        total = parts[0][0]
    chair_absent = bool(re.search(r"위원장\S*\s*(?:은|는|이|가)?\s*(?:" + _ABSENT_WORD.pattern + ")", text))
    return total, absent, chair_absent


def deferral_limit_note(case: dict) -> str | None:
    """징계유예는 장교·준사관·부사관에 대한 근신·견책 의결에만 할 수 있다(군인 징계령 제21조①, 훈령 제46조①).
    병이거나 의결이 근신·견책이 아니면 안내 문장(사용자가 말한 조치는 그대로 두고 확인을 권함)."""
    rank = ((case.get("subject") or {}).get("rank") or {}).get("value")
    dec = case_value(case, "decision_disposition")
    why = []
    if rank and _ranks.is_enlisted(rank):
        why.append(f"징계심의대상자 계급이 {rank}(병)입니다")
    if dec and dec not in ("근신", "견책"):
        why.append(f"의결 결과가 {dec}입니다")
    return C.DEFERRAL_LIMIT.format(why="·".join(why)) if why else None


# 날짜를 말했는지: '12월 14일'·'14일' 또는 점·빗금으로 적은 날짜('2026. 12. 14.', '26. 12. 15.', '2026-12-14', 2026-12-14 세트 8 개발)
_SAYS_DATE = re.compile(r"\d+\s*월|\d+\s*일|(?<!\d)\d{2,4}\s*[.\-/]\s*\d{1,2}\s*[.\-/]\s*\d{1,2}(?!\d)")
# 요청을 마친 서술(지난 일): '요청했어요', '올렸습니다', '신청함', '접수했어요'. 날짜·요청 사실이 없는 말('요청 날짜는 확인해 볼게요')은
# 값으로 넣지 않고 그 말을 짚어 다시 묻는다(예전: 어떤 말이든 '심사 대상'으로 저장, 2026-12-14 세트 8 개발).
_REQUESTED = re.compile(r"해당\s*(?:돼|됩|되|됨|함|해|이|맞)|(?:요청|신청|접수|의뢰|상신|제출)\s*(?:했|하였|함|됐|되었|완료)|(?:올렸|보냈|냈)")
_EDU_ORG = re.compile(r"(?:(\S+)\s)?(\S*(?:교육대|부대|기관))")
_NOT_NAME_END = re.compile(r"(?:은|는|이|가|을|를|고|며|에|로|서)$")


def _edu_place(text: str) -> str | None:
    """군기교육 기관 이름. '기관은 …'의 '기관'(이름표)은 값이 아니고, 조사·이음 끝으로 끝나는 앞 낱말('공문은', '예정이고')은 이름에 붙이지 않는다."""
    for m in _EDU_ORG.finditer(text or ""):
        pre, core = m.group(1) or "", m.group(2)
        if core in ("기관", "부대"):  # 이름 없이 종류만 말한 낱말
            continue
        return core if not pre or _NOT_NAME_END.search(pre) else f"{pre} {core}"
    return None


_AUTH_WORD = r"[가-힣\d○]+(?:장|관|사령관)(?:\s*(?:직무\s*)?대리)?"  # '정비대대장 직무대리'(Antigravity 91b21f2)


def committee_parts(text: str) -> tuple[str | None, str | None]:
    """'3대대 징계위원회이고 징계권자는 3대대장이에요' → ('3대대 징계위원회', '3대대장'), '본부근무대장이 징계권자입니다' → (None, '본부근무대장')."""
    # 이름 앞 낱말은 주제어가 아니어야 한다('위원회는 3대대 징계위원회입니다', '관할은 …'): '…은/는'으로 끝나거나 '위원회'가 든
    # 낱말은 이름에 넣지 않는다. 꾸미는 말이 붙은 이름이 있으면 그것을, 없으면 낱말만('징계위원회')(2026-12-06).
    ms = [re.sub(r"\s+", " ", x.group(1)).strip()
          for x in re.finditer(r"(?<![가-힣\d○])((?:(?![가-힣\d○]*(?:위원회|[은는]\s))[가-힣\d○]+\s)?[가-힣\d○]*\s?징계위원회)", text)]
    com = next((x for x in reversed(ms) if x != "징계위원회"), ms[-1] if ms else None)
    # 직위 뒤 높임 '님'('대대장님입니다')은 직위에 넣지 않고, 조사 없이 이어 말한 꼴('징계권자 대대장')도 읽는다(2026-12-06)
    a = (re.search(r"징계권자(?:\S*?(?:은|는|이|가|:)\s*|\s+)(" + _AUTH_WORD + r")(?:님)?(?=이에요|예요|이세요|이십니다|이시|이고|입니다|이요|요|이며|[,.\s]|$)", text)
         or re.search(r"(" + _AUTH_WORD + r")(?:님)?\s*(?:이|가|께서)?\s*징계권자", text))
    return com, (a.group(1) if a else None)


def committee_of(authority: str | None, unit: str | None = None) -> str | None:
    """징계권자 직위에서 위원회 이름(사용자 결정 2026-12-02): 3대대장 → 3대대 징계위원회, 본부근무대장 → 본부근무대 징계위원회,
    참모총장 → 육군본부 징계위원회, ○○사령관 → ○○사령부 징계위원회."""
    # 부대 이름은 문서 하단 부대명과 같은 규칙(2026-12-06 사용자 요청: 참모총장 → 육군본부, ○○사령관 → ○○사령부)
    # 2026-12-06 사용자 결정: 설정 › 부대 정보의 부대명이 기준('참모차장' → '참모차 징계위원회'가 되던 오류). 없을 때만 직위에서.
    if (unit or "").strip():
        return f"{unit.strip()} 징계위원회"
    t = (authority or "").strip()
    if len(t) < 3:
        return None
    unit = command_unit(t)
    return f"{unit} 징계위원회" if unit else None


def auto_committee(name: str | None, authority: str | None, unit: str | None = None) -> bool:
    """저장된 위원회 이름이 징계권자 직위에서 자동으로 만든 이름(예전 규칙 '참모총 징계위원회' 포함)인지.
    그렇다면 징계권자가 바뀌거나 규칙이 고쳐졌을 때 새 이름으로 바꿔도 된다(사용자가 말한 이름은 그대로)."""
    t = (authority or "").strip()
    if not name or not t:
        return False
    old = f"{t[:-1]} 징계위원회" if t.endswith("장") and len(t) >= 3 else None
    return name in {old, committee_of(t), committee_of(t, unit)} - {None}


def _clauses(text: str) -> list[str]:
    return [c for c in re.split(r"\s*,\s*|(?<=고)\s+|(?<=며)\s+|(?<=[.])\s+", text) if c.strip()]


# 받는 곳을 말할 때 쓰는 동사의 활용꼴: 보내요·보낼게요·보냈어요·보낸·보냄 / 올려요·올렸어요·올릴게요 / 알려요·알렸어요·알릴게요
_V_SEND = r"보[내낼냈낸냄]"
_V_RAISE = r"올[려렸릴린림리]"
_V_TELL = r"알[려렸릴린림리]"
# 받는 곳 + 서술어('인사계로 통보해요', '연대 법무실로 보내요')에서 받는 곳(칸마다 받는 동사가 다르다)
_TO_ORDER = rf"(\S+?)(?:으로|로|에|에게)\s*(?:통보|{_V_SEND}|요청|{_V_TELL})"
_TO_EDU = rf"(\S+(?:\s\S+)?)(?:으로|로|에|에게)\s*(?:의뢰|통보|{_V_SEND}|요청|{_V_TELL})"
_TO_REPORT = rf"^\s*(.+?)\s*(?:으로|로|에게|께|에)\s*(?:보고|{_V_SEND}|{_V_RAISE})"
_TO = {"recipient_order": _TO_ORDER, "recipient_edu": _TO_EDU, "recipient_report": _TO_REPORT}
# 말을 기록 문체로 적는 칸(규칙 경로 answer와 같은 끝맺음)
_FORMAL_KEYS = {"notice_special", "deferral_reason", "legality_reply", "approval_reply", "reduction_reason", "opinion_summary",
                "undeliverable_reason", "order_request_note", "result_summary", "remaining_procedures"}


def sent_to(key: str, quote: str, said: str) -> bool:
    """받는 곳 칸이 아니면 참. 받는 곳 칸이면 고른 구절이 원문에서 받는 곳으로 쓰였는지 본다: 구절 안에 '…로 보고/보내/통보'가 있거나,
    원문에서 구절 바로 뒤에 받는 말 조사와 보내는 동사가 온다(2026-12-15 외부 감사 P10b: 남은 절차 답의 '군기교육대 입교'를
    AI가 결과보고 받는 곳으로 골라 저장)."""
    if key not in _TO:
        return True
    if re.search(_TO[key], quote) or clean(said).strip(" .") == quote.strip():  # 받는 곳만 말한 답('인사계요')
        return True
    verbs = _TO[key].rsplit("(?:", 1)[-1]  # 그 칸의 보내는 동사 묶음
    return bool(re.search(re.escape(quote.strip()) + r"\s*(?:으로|로|에게|께|에)\s*(?:\S+\s+){0,2}?(?:" + verbs, said))  # 사이 목적어 허용('…로 결과보고서를 올려요')


def shape(key: str, text: str, case: dict | None = None) -> str:
    """칸 값의 모양을 한곳에서 정한다: AI 자리 고르기(place.verify)가 고른 원문 구절도 규칙 경로와 같은 값이 되게 한다
    (2026-12-15 외부 감사: AI가 고른 '인사계로 통보해요'·'…소명했어요'가 끝맺음·받는 곳 떼기 없이 그대로 저장됨).
    받는 곳 칸은 받는 곳만, 출석·진술 상황은 정해진 문장, 인정 여부는 '징계심의대상자는 …', 기록 칸은 기록 끝맺음."""
    t = (text or "").strip()
    if key in _TO:
        r = re.search(_TO[key], t)
        return r.group(1) if r else clean(t)
    if key == "participation":
        attended, counsel, name = participation_parts(t)
        if attended is not None and not (counsel and not attended) and not (counsel and not name) and not participation_other(t):
            return participation_text(attended, name)
        return formal(t)
    if key == "fact_admission":
        return admission_object(record_sentence(t, "징계심의대상자", _subject_names(case) if case else ()))
    if key in _FORMAL_KEYS:
        return formal(t)
    if key == "hearing_directions":
        # 서식 괄호 안에 들어가는 안내: 이름 + '이거든요'는 이름만, 서술어 + '거든요'는 기록 끝맺음('…오시면 되거든요' → '…오시면 됨',
        # 2026-12-15 감사 P7a — clean은 '…거든'이 남지 않게 말을 그대로 둔다)
        m = re.search(r"(이)?(?:" + SH.REMARK + r")요\s*[.!~]*$", t)
        if m:
            return t[: m.start()].rstrip() if m.group(1) else close_connective(t.rstrip(".!~ "))
    return clean(t)
