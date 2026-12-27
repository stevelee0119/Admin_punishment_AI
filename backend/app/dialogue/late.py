"""5~10단계 답 해석의 도우미(계획 6, 대본 docs/superpowers/specs/2026-11-30-대화대본-5-10단계-design.md).

질문마다의 답 읽기는 questions/step5…step9_10의 정의에 있고(2026-12-27 질문 단위 재편), 여기에는 그 읽기가 함께 쓰는 것만 남았다:
일시·위원·표결·처분·받는 곳 읽기, 칸 값 모양(shape), 단계 안내 문장. 이 모듈은 엔진과 questions를 부르지 않는다.
- 날짜·시간은 연도·시간까지 받고, 빠지면 묻는다(연도 추정 없음). 저장 형식: 날짜 YYYY-MM-DD, 일시 YYYY-MM-DD HH:MM.
- 법적 판단(통지 기간 충족 등)은 하지 않는다.
"""
from __future__ import annotations

import re

from . import copy as C
from . import when
from .engine_text import (
    _DT_PHRASE,
    _it,
    clean,
    close_connective,
    formal,
    record_sentence,
)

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
from ..domain.util import known  # noqa: E402
from ..domain import ranks as _ranks  # noqa: E402  계급 목록 하나(domain/ranks, 진·임 표기 포함)
from . import early  # noqa: E402
from ..services.allegation import josa  # noqa: E402
from ..documents.common import command_unit  # noqa: E402
from . import shape as SH  # noqa: E402
from datetime import datetime  # noqa: E402
from ..services.casefacts import _sexual_case  # noqa: E402
from ..rules import deadlines as DL  # noqa: E402  기한 계산 하나(규칙·기한 표와 같은 기준)
_RANKS = _ranks.ALL
_RANK_ALT = _ranks.BARE
# 계급 바로 뒤를 가리키는 앞보기 묶음('중령과'·'중령(진)과')
_AFTER_RANK = "|".join([f"(?<={r_})" for r_ in _RANKS] + [r"(?<=\(진\))"])
_POSITION_WORD = re.compile(r"장교|장|관|계|사|원|담당|참모|위원|병|반|처|과")
_SURNAMES = set("김이박최정강조윤장임한오서신권황안송전홍유고문양손배백허남심노하곽성차주우구민류나진지엄채원천방공현함변염여추도소석선설마길연위표명기반왕금옥육인맹제모탁국어은편용예경봉")
_ABSENT = re.compile(r"([가-힣]+(?:\s+(?:" + _RANK_ALT + r"))?)\s*(?:은|는|이|가)?\s*(?:불참|결석|참석\s*못|참석하지\s*않|안\s*왔|오지\s*않)\S*")
_VERBISH = re.compile(r"(?:했|어요|습니다|있|없|이고$|에요$|셋|넷|둘|다섯|\d+\s*명)")
_YEAR = re.compile(r"(?<!\d)(\d{4})(?!\d)|(?<!\d)(\d{2})\s*년")
_LIST_SPLIT = re.compile(r"[,.;]|그리고|이고(?=\s)|이며")                # 나열한 말(위원마다의 제척 사유 등)
_JOIN_SPLIT = re.compile(r"(?<=[고며서])\s+|[,.]\s*|그리고\s*")  # 이어진 말(출석·변호인)
# 전하지 못한 사정(출석통지서·처분서 공통)
UNDELIVERED = re.compile(r"거부|주소\s*불명|전하지\s*못|전달\s*(?:불가|못)|연락\s*(?:두절|안\s*돼)")
_HHMM = re.compile(r"(\d{2}):(\d{2})")
_SAME = re.compile(r"같이|함께|동시에|한꺼번에|같은\s*(?:날|때|시간|시각)|위와\s*같|앞과\s*같|똑같|마찬가지|그때")


def _cf(case: dict, k: str):
    return known(case["case_fields"].get(k))


_YEAR_ONLY = re.compile(r"(?<!\d)(20\d{2})(?!\d)(?!\s*(?:호|층|번|동|명|원|차|회|기|대|중|연))|(?<!\d)(\d{2})\s*년")


def dt_parts(text: str) -> dict:
    """말에서 연도·월일·시각을 따로 읽는다(빠진 것은 None). 연도는 짐작하지 않는다.
    예: '12. 3. 14:00' → {y: None, md: '12-03', hm: '14:00'}, '2026' → {y: 2026, md: None, hm: None}."""
    w = when.parse(text)
    y = md = None
    if w.dates:
        y, md = int(w.dates[0][:4]), w.dates[0][5:]
    else:
        ym = _YEAR_ONLY.search(text)
        if ym:
            y = int(ym.group(1)) if ym.group(1) else 2000 + int(ym.group(2))
        w0 = when.parse(text, prev_year=2000)
        if w0.dates:
            md = w0.dates[0][5:]
    tt = (when.parse(text, prev_year=2000).time_text if md else when.parse("2000년 1월 1일 " + text).time_text) or ""
    m = _HHMM.search(tt)
    return {"y": y, "md": md, "hm": f"{m.group(1)}:{m.group(2)}" if m else None}


def _canon(p: dict) -> str:
    """합친 부분을 다시 읽을 수 있는 글로(되묻기 상태에 남김)."""
    out = []
    if p.get("y"):
        out.append(f"{p['y']}년")
    if p.get("md"):
        mm, dd = p["md"].split("-")
        out.append(f"{int(mm)}월 {int(dd)}일")
    if p.get("hm"):
        out.append(p["hm"])
    return " ".join(out)


def _finish_dt(slot: str, p: dict, st: dict, need_time: bool, extra, src: str) -> tuple[str | None, str | None, str]:
    """읽은 부분으로 값을 만들고, 빠진 부분만 되묻는다(되묻기 상태에 지금까지 들은 부분을 남긴다)."""
    canon = _canon(p)
    if not p.get("md") or not p.get("y"):
        ask = "date" if p.get("y") and not p.get("md") else "year"
        st["pending"] = {"need": "dt_year", "ask": ask, "slot": slot, "text": canon, "extra": extra}
        return None, C.ASK[ask], src
    d = f"{p['y']:04d}-{p['md']}"
    if not need_time:
        return d, None, src
    if not p.get("hm"):
        st["pending"] = {"need": "dt_time", "slot": slot, "text": canon, "date": d, "extra": extra}
        return None, C.ASK["time"], src
    return f"{d} {p['hm']}", None, src


def _resolve_dt(slot: str, text: str, st: dict, need_time: bool) -> tuple[str | None, str | None, str]:
    """반환: (값 또는 None, 되물을 질문 또는 None, 날짜를 읽은 원문). 연도·시간이 빠지면 pending에 남기고 묻는다.
    되묻는 중이면 앞서 들은 부분에 새 답을 합친다: 빠진 부분은 채우고, 겹치는 부분은 새로 말한 값으로 바꾼다
    (사용자 요청 2026-12-05: '12. 3. 14:00' → '2026'이면 2026-12-03 14:00)."""
    pend = st.get("pending") or {}
    extra = st.get("_extra") or pend.get("extra")
    if pend.get("slot") == slot and pend.get("need") in ("dt_year", "dt_time"):
        old = dt_parts(pend.get("text") or "")
        if pend.get("date"):
            old["y"], old["md"] = old["y"] or int(pend["date"][:4]), old["md"] or pend["date"][5:]
        new = dt_parts(text)
        if pend["need"] == "dt_year" and not new["y"] and when.bare_year(text):  # 연도만 답한 '26'(2026-12-11 사용자 점검)
            new["y"] = when.bare_year(text)
        if not any(new.values()):  # 다시 묻는다(되물음 상태는 그대로 둔다)
            ask = "time" if pend["need"] == "dt_time" else pend.get("ask") or "year"
            return None, C.ASK[ask], pend.get("text") or text
        merged = {k: new[k] or old[k] for k in old}
        st.pop("pending", None)
        return _finish_dt(slot, merged, st, need_time, extra, pend.get("text") or text)
    w = when.parse(text)
    if "year" in w.missing or (not w.dates and any(dt_parts(text).values())):
        return _finish_dt(slot, dt_parts(text), st, need_time, extra, text)
    if not w.dates:
        return None, None, text
    return _finish_dt(slot, dt_parts(text), st, need_time, extra, text)


def _without_dt(text: str) -> str:
    t = re.sub(r"(?<!\d)\d{1,2}\s*:\s*\d{2}(?:\s*경)?", " ", text)  # '12. 3. 14:00'의 시각을 먼저 뗀다
    t = re.sub(r"(?<!\d)\d{4}-\d{1,2}-\d{1,2}(?!\d)", " ", t)  # '2026-12-15 14시 본부 회의실'(2026-12-06)
    t = _DT_PHRASE.sub(" ", t)
    t = re.sub(r"(?<!\d)\d{4}\s*년\s*", " ", t)
    return clean(re.sub(r"\s+", " ", t).strip(" ,.")).strip(" ,")


# 일시를 뗀 자리에 남는 이음 끝('2시고 장소는 …'의 '고')과 칸 이름('장소는')은 장소 값이 아니다(2026-12-25)
_LEAD_JOIN = re.compile(r"^\s*(?:이고요?|고요?|이며|며|인데요?|이구요|구요)[,\s]+")
_PLACE_TOPIC = re.compile(r"^\s*(?:장소|곳)(?:은|는|이|가|도)?[,\s]+(?=\S)")


def _after_dt(text: str) -> str:
    """일시를 뗀 나머지에서 이음 끝 찌꺼기와 '장소는'을 뗀 글."""
    return _PLACE_TOPIC.sub("", _LEAD_JOIN.sub("", _without_dt(text)))


def _place(t: str) -> str | None:
    t = clean((t or "").strip(" ,."))
    t = re.sub(r"(?:에서|에)\s*(?:열려|열립니다|열렸어|열릴|해요|합니다|예정)\S*$", "", t).strip(" ,")
    if len(t) < 2 or re.fullmatch(r"(?:열려|열립니다|열렸어|열릴\s*예정|예정|해요|합니다|없어|몰라|모름)\S*", t):
        return None
    return t


def _disp(m) -> str:
    return "징계하지 않음" if m.group(1).startswith("징계하지") else m.group(1)


def _looks_like_name(pos: str) -> bool:
    return bool(re.fullmatch(r"[가-힣]{2,4}", pos)) and pos[0] in _SURNAMES and not _POSITION_WORD.search(pos[1:])


# 위원 수(2026-12-05 사용자 요청: 구성 대신 위원 수를 묻고 의결기록 위원 표 줄 수를 맞춘다).
# 범위는 군인 징계령 제5조제1항·훈령 제18조제1항 '위원장 1명을 포함하여 3명 이상 7명 이하'(원문 대조).
MEMBER_MIN, MEMBER_MAX = 3, 7
MEMBER_SOURCES = ["DEC_MDD:제5조", "ADM_3084:제18조"]
_KNUM = {"한": 1, "하나": 1, "두": 2, "둘": 2, "세": 3, "셋": 3, "석": 3, "네": 4, "넷": 4, "다섯": 5, "여섯": 6, "일곱": 7,
         "여덟": 8, "아홉": 9, "열": 10}
_COUNT = re.compile(r"(\d+|" + "|".join(sorted(_KNUM, key=len, reverse=True)) + r")\s*(?:명|분|사람|인(?=(?:이요|요|입니다|이에요|으로|로)?(?:[\s,.!~]|$)))")
_KN = "|".join(sorted(_KNUM, key=len, reverse=True))
# 기권: '나머지 한 명은 기권', '1명 기권', '기권 1표'(2026-12-06 사용자 점검: '한명'을 출석 1명으로 읽던 오류)
_ABSTAIN = re.compile(r"(\d+|" + _KN + r")\s*(?:명|표|분|사람)?\s*(?:은|는|이|가|도)?\s*기권|기권\s*(?:이|은|는|가)?\s*(\d+|" + _KN + r")\s*(?:명|표)?|(나머지|남은)\s*(?:위원|분|사람)?\s*(?:은|는|이|가)?\s*기권")


def _abstain_n(t: str) -> int | None:
    m = _ABSTAIN.search(t)
    if not m:
        return None
    g = m.group(1) or m.group(2)
    if g:
        return int(g) if g.isdigit() else _KNUM[g]
    return -1  # '나머지는 기권': 출석 수와 표 수의 차이


_ABSENT_WORD = re.compile(r"불참|결석|참석\s*(?:못|안|하지\s*않)|안\s*(?:왔|나왔|나와)|오지\s*않|빠졌|빠져")


_BARE_COUNT = re.compile(r"\s*(\d)\s*(?:이요|요)?[\s.!~]*")
_WHOLE_BEFORE = re.compile(r"(?:총|모두|합계|합쳐서?|전체|전부|포함\S*)\s*$")
_PART_LABEL = re.compile(r"(?:위원장|위원|" + _RANK_ALT + r")\s*(?:은|는|이|가)?\s*$")


# ---- 6단계 출석·변호인(2026-12-11 사용자 점검) ----
# 의결서 '당사자 및 본인 참여여부': 변호인이 없으면 '징계심의대상자 본인이 출석하였음.', 있으면 성명까지 '징계심의대상자 및 변호인 ○○○이 출석함.'
_COUNSEL = re.compile(r"변호인|변호사|조력인|대리인")
_NOT_ATTEND = re.compile(r"불\s*출석|불참|결석|(?:출석|참석)\s*(?:하지|안|않|못)|(?:안|못)\s*(?:나왔|나오|왔|와|출석|참석)|나오지\s*(?:않|못)")
_ATTEND = re.compile(r"출석|참석|나왔|나와|참여")
_SELF = re.compile(r"본인|대상자|당사자")
_NAME_TAIL = r"(?:\s*(?:변호사|씨|님))?(?:(?:이었|였)(?:어요|습니다|음|다)?|이에요|예요|입니다|이고|이며|이|가|와|과|도|은|는)?(?=[\s,.!]|$)"
_COUNSEL_NAME = re.compile(r"(?:변호인|조력인|대리인)\s*(?:은|는|이|으로|로|:)?\s*([가-힣]{2,4}?)" + _NAME_TAIL + r"|([가-힣]{2,4})\s*변호사")


_ADMIT_VERB = re.compile(r"(?:인정|부인|시인|자백|부정)(?:함|하였음|했음|하지\s*않음|하지\s*않았음)")


def admission_object(sentence: str) -> str:
    """'징계심의대상자는 모두 인정함.' → '징계심의대상자는 징계심의대상사실을 모두 인정함.' — 무엇을 인정했는지 드러나게
    (2026-12-11 사용자 점검). 첫 문장에 인정·부인 서술어가 있고 그 앞에 무엇을 가리키는 말(…을/를/은/는/이/가/도)이 없을 때만 넣는다
    ('모두·일부만'처럼 정도만 말한 경우)."""
    head = "징계심의대상자는 "
    if not sentence.startswith(head):
        return sentence
    first, dot, rest = sentence[len(head):].partition(".")
    m = _ADMIT_VERB.search(first)
    if not m or re.search(r"[가-힣](?:을|를|은|는|이|가|도)(?:\s|$)", first[: m.start()]):  # '폭행 사실은 인정함'은 무엇을 말함
        return sentence
    return f"{head}징계심의대상사실을 {first}{dot}{rest}"


def counsel_name(text: str) -> str | None:
    """'변호인 김철수', '변호인은 김철수였어요', '김철수 변호사' → '김철수'. 서술어('없었어요')는 이름이 아니다."""
    for m in _COUNSEL_NAME.finditer(text or ""):
        name = m.group(1) or m.group(2)
        if name and not re.search(r"[요다음함어았었였]$", name) and not _COUNSEL.search(name) and name not in ("본인", "대상자", "징계심의"):
            return name
    return None


def participation_parts(text: str) -> tuple[bool | None, bool, str | None]:
    """(대상자 출석 여부 또는 None, 변호인이 있었나, 변호인 성명). 마디마다 본다('본인이 출석했고 변호인은 없었어요')."""
    clauses = [c for c in _JOIN_SPLIT.split(text or "") if c.strip()]
    attended, counsel = None, False
    for c in clauses:
        if _COUNSEL.search(c):
            counsel = counsel or not early.neg(c)
            if _SELF.search(c) and _ATTEND.search(c):  # '대상자와 변호인 홍길동이 출석했어요' — 한 마디에 둘 다
                attended = not _NOT_ATTEND.search(c)
        elif _NOT_ATTEND.search(c):
            attended = False
        elif _ATTEND.search(c) and not early.neg(c):
            attended = True
    return attended, counsel, (counsel_name(text) if counsel else None)


def participation_other(text: str) -> bool:
    """출석·변호인 말고 다른 내용을 말한 마디가 있나('중대장이 도움을 줬습니다', '소대장이 같이 왔어요').
    있으면 정해진 문장으로 바꾸지 않고 말한 내용을 기록체로 남긴다(2026-12-12: 12-11 출석란 문장에서 도움 준 사람이 빠지던 퇴보)."""
    clauses = [c for c in _JOIN_SPLIT.split(text or "") if c.strip()]
    return any(re.search(r"[가-힣]{2}", c) and not re.search(r"\d", c) and not (_COUNSEL.search(c) or _ATTEND.search(c) or _NOT_ATTEND.search(c) or _SELF.search(c))
               for c in clauses)


def participation_text(attended: bool, name: str | None) -> str:
    if not attended:
        return "징계심의대상자는 출석하지 않았음."
    if name:
        return f"징계심의대상자 및 변호인 {josa(name, '이/가')} 출석함."
    return "징계심의대상자 본인이 출석하였음."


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


# 위원 수를 다시 말한 꼴(2026-12-07 사용자 점검: 5명으로 적힌 뒤 3명이라고 고쳐 말해도 5명 그대로):
# '위원 수는 3명', '위원을 3명으로 바꿔 줘', '위원은 3명이야', '위원장 포함 3명으로 고쳐 주세요'. 인원 뒤에 다른 서술이 이어지는 말
# ('위원 2명은 여성', '위원 1명이 피해자의 친척')은 위원 수를 말한 것이 아니다.
_RESIZE = re.compile(r"위원(?:장\s*포함\S*)?\s*(?:수|인원)?\s*(?:은|는|을|를|이|가|도)?\s*(?:위원장\s*(?:을|를)?\s*포함\S*\s*)?(?:총|모두|전체)?\s*" + _COUNT.pattern
                     + r"\s*(?:으로|로)?\s*(?:이에요|예요|이야|입니다|이다|임|이요|요|(?:바꿔|고쳐|고칠|수정|정정|변경|줄여|늘려|해)[가-힣]*(?:\s*(?:줘|주세요|줄래요?))?)?[\s.!~]*$")
_RESIZE_OLD = re.compile(r"위원\s*(?:수|인원)\S*\s*" + _COUNT.pattern)


def resize_count(text: str) -> int | None:
    """위원 수를 다시 말한 말이면 그 수."""
    m = _RESIZE.search(text or "") or _RESIZE_OLD.search(text or "")
    if not m or _ABSENT_WORD.search(text):
        return None
    g = m.group(1)
    return int(g) if g.isdigit() else _KNUM[g]


def _plain_member(mb: dict) -> bool:
    """자리만 있는 위원인가(직위·계급·성별·제척 사유처럼 그 사람에 대해 적은 것이 없음). 이런 위원만 수를 줄일 때 뺀다."""
    f = mb["fields"]

    def v(k):
        return known(f.get(k))
    return v("role") == "위원" and not any(v(k) for k in ("position", "rank", "gender")) and v("recusal") in (None, "해당 없음", "확인 필요")


def _members(text: str) -> tuple[list[dict], str | None]:
    """위원 문장 → 사람별 {role, position, rank, attendance}. 문제: 'name'(이름으로 보임), 'unclear'(사람으로 나눌 수 없음)."""
    absents: list[tuple[str, str | None]] = []

    def take(m):
        toks = m.group(1).split()
        pos = re.sub(r"(?:은|는|이|가)$", "", toks[0])
        absents.append((pos, toks[1] if len(toks) > 1 else None))
        return " "
    body = _ABSENT.sub(take, text)
    chair = None
    mc = re.search(r"([가-힣]+(?:\s+(?:" + _RANK_ALT + r"))?)\s*(?:이|가)\s*위원장(?:이고|이며|이에요|입니다|이요)?", body)
    if mc:
        chair = mc.group(1)
        body = body[:mc.start()] + " , " + body[mc.end():]
    body = re.sub(r"\s*(?:이|가)?\s*위원(?!장)(?:들)?(?:이에요|입니다|이고|이며|이요|예요)?(?=[\s,.]|$)", " ", body)
    segs = [chair] if chair else []
    segs += re.split(r"\s*[,，.]\s*|\s*(?:이고|이며|그리고)\s+|\s+및\s+|(?:" + _AFTER_RANK + r")(?:과|와)\s+", body)
    out, role, chair_set = [], "위원", False
    for seg in segs:
        seg = (seg or "").strip(" .")
        if not seg:
            continue
        m = re.match(r"^(위원장|위원)\s*(?:은|는|이|가|으로|로)?\s*", seg)
        if m:
            role = m.group(1)
            seg = seg[m.end():]
        seg = re.sub(r"(?:이에요|예요|이요|요|입니다)$", "", seg).strip()
        seg = re.sub(r"(?:" + _AFTER_RANK + r")(?:이|가)$", "", seg).strip()
        if not seg:
            continue
        if _VERBISH.search(seg):
            return [], "unclear"
        toks = seg.split()
        rank = _ranks.canonical(toks[-1]) if _ranks.is_rank(toks[-1]) and len(toks) >= 2 else None
        pos = " ".join(toks[:-1] if rank else toks)
        if _looks_like_name(pos):
            return [], "name"
        r = "위원장" if (seg == chair or (chair and pos == chair.split()[0])) else role
        if r == "위원장":
            if chair_set:
                r = "위원"
            chair_set = True
        out.append({"role": r, "position": pos, "rank": rank, "attendance": "출석"})
        if role == "위원장":
            role = "위원"
    for pos, rank in absents:  # 불참한 분: 목록에 있으면 불참으로, 없으면 불참 위원으로 더한다
        hit = next((x for x in out if x["position"] == pos), None)
        if hit:
            hit["attendance"] = "불참"
            hit["rank"] = hit["rank"] or rank
        elif not _looks_like_name(pos):
            out.append({"role": "위원", "position": pos, "rank": rank, "attendance": "불참"})
    return out, None


_FEM = r"여성|여자|여군|(?<![가-힣])여(?=$|[\s,.]|이|예|요)"
_MAL = r"남성|남자|남군|(?<![가-힣])남(?=$|[\s,.]|이|예|요)"
_SKIP = re.compile(r"넘어갈|넘어가|생략|건너뛰|안\s*적|적지\s*않|말하지\s*않|안\s*할래|패스")


def _genders(case: dict, text: str) -> tuple[list[dict], str | None, bool]:
    """위원 성별(선택): '모두 남성', '인사과장이 여성이고 나머지는 남성', '여성 위원은 없어요'.
    반환 (items, 되물을 질문, 건너뛰기). 이름·직위로 맞추지 못한 인원수만 있는 답은 되묻는다."""
    it = _it
    ms = case["members"]
    if _SKIP.search(text) or not ms:
        return [], None, True
    pos = {m["id"]: ((m["fields"].get("position") or {}).get("value") or "") for m in ms}

    def g_of(t: str) -> str | None:
        f, m_ = re.search(_FEM, t), re.search(_MAL, t)
        if f and not m_:
            return "여"
        if m_ and not f:
            return "남"
        return None
    if re.search(r"(?:" + _FEM + r")\S*\s*(?:위원\S*\s*)?(?:은|는|이)?\s*(?:없|한\s*명도\s*없)", text):
        return [it(f"/members/{i}/gender", "남") for i in pos], None, False
    if re.search(r"(?:" + _MAL + r")\S*\s*(?:위원\S*\s*)?(?:은|는|이)?\s*(?:없|한\s*명도\s*없)", text):
        return [it(f"/members/{i}/gender", "여") for i in pos], None, False
    got: dict[str, str] = {}
    rest = None
    for cl in re.split(r"\s*[,，.]\s*|(?<=고)\s+|(?<=며)\s+|(?<=고)(?=나머지|그\s*외|다른)", text):
        g = g_of(cl)
        if not g:
            continue
        if re.search(r"나머지|그\s*외|다른\s*(?:분|위원)", cl):
            rest = g
            continue
        if re.search(r"모두|전원|전부|다\s", cl) and not any(p_ and p_ in cl for p_ in pos.values()):
            rest = g
            continue
        for i, p_ in sorted(pos.items(), key=lambda x: -len(x[1])):
            if p_ and p_ in cl and i not in got and not any(p_ in q_ and p_ != q_ and q_ in cl for q_ in pos.values()):
                got[i] = g
    if rest:
        for i in pos:
            got.setdefault(i, rest)
    if not got:
        g = g_of(text)
        n = re.search(r"(\d+)\s*명", text)
        if g and not n and len(ms) == 1:
            got = {next(iter(pos)): g}
        else:
            return [], C.ASK["gender_who"], False
    return [it(f"/members/{i}/gender", g) for i, g in got.items()], None, False


_V_FEM = re.compile(r"여성|여자|여군|여직원|여주무관|여군무원|여하사|여중사|여소위|여중위|여대위")
_V_MAL = re.compile(r"남성|남자|남군|남직원|남주무관")


def victim_gender(case: dict) -> str | None:
    """혐의사실·관련자 기록에 적힌 피해자 성별('같은 과에 근무하는 여성 주무관 피해자 A'). 양쪽이 다 나오거나 없으면 None(짐작하지 않음)."""
    parts = []
    for a in case.get("acts", []):
        f = a["fields"]
        parts += [str((f.get(k) or {}).get("value") or "") for k in ("target", "specific", "content", "title", "act_sentence")]
    for p in case.get("parties", []):
        parts += [str(v.get("value") or "") for v in p["fields"].values() if isinstance(v, dict)]
    t = " ".join(parts)
    fem, mal = bool(_V_FEM.search(t)), bool(_V_MAL.search(t))
    return "여" if fem and not mal else "남" if mal and not fem else None


def gender_composition_note(case: dict) -> tuple[str, bool] | None:
    """성폭력범죄·성희롱 사건: 피해자와 같은 성별의 위원이 3분의 1 이상인지(군인 징계령 제5조제3항, 2026-12-06 사용자 요청).
    반환 (안내 문장, 위법 소지 여부). 위원 성별을 다 알지 못하거나 피해자 성별을 모르면 확인을 부탁한다(계산하지 않음)."""
    if not _sexual_case(case) or not case.get("members"):
        return None
    vg = victim_gender(case)
    gs = [((m["fields"].get("gender") or {}).get("value")) for m in case["members"]]
    total = len(gs)
    if vg is None:
        return (C.GENDER_VICTIM_UNKNOWN, False)
    word = "여성" if vg == "여" else "남성"
    if any(g not in ("남", "여") for g in gs):
        return (C.GENDER_MEMBER_UNKNOWN.format(word=word), False)
    same = sum(1 for g in gs if g == vg)
    need = -(-total // 3)
    if same * 3 >= total:
        return (C.GENDER_OK.format(word=word, same=same, total=total), False)
    return (C.GENDER_SHORT.format(word=word, same=same, total=total, need=need, more=need - same), True)


def deferral_limit_note(case: dict) -> str | None:
    """징계유예는 장교·준사관·부사관에 대한 근신·견책 의결에만 할 수 있다(군인 징계령 제21조①, 훈령 제46조①).
    병이거나 의결이 근신·견책이 아니면 안내 문장(사용자가 말한 조치는 그대로 두고 확인을 권함)."""
    rank = ((case.get("subject") or {}).get("rank") or {}).get("value")
    dec = _cf(case, "decision_disposition")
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


# ---- 제척 사유 찾기(2026-12-05 사용자 요청: '부소대장이 피해자야' → 조문의 제척 사유에 맞춰 제외 안내) ----
# 훈령 제30조제1항(군인사법 제58조의3제1항) 각 호. 낱말은 사용자가 위원과의 관계를 말할 때 쓰는 표현.
RECUSAL_GROUNDS = (
    (re.compile(r"피해자|가해자|이해\s*관계|당사자"), "제2호", "위원과 직접적인 이해관계가 있는 안건인 경우"),
    # 일상어(친척·인척·조카·처가 등)도 '친족'으로 본다(사용자 요청 2026-12-05). '사돈'은 민법상 친족이 아니어서 넣지 않는다.
    (re.compile(r"친족|친척|친인척|인척|혈족|일가|집안\s*(?:사람|어른|식구)|가족|식구|배우자|아내|남편|부인|아버지|어머니|아빠|엄마|부모|"
                r"형제|자매|남매|형이|동생|누나|언니|오빠|형부|제부|처제|처형|동서|사촌|육촌|팔촌|[2-8이삼사오육칠팔]\s*촌|삼촌|숙부|숙모|당숙|"
                r"이모|고모|외삼촌|조카|할아버지|할머니|외할|손자|손녀|처남|처가|매형|매제|장인|장모|사위|며느리|시아버지|시어머니|시댁|시누"),
     "제1호", "위원 또는 그 배우자나 배우자이었던 사람이 심의대상자 또는 그 대리인과 친족 관계에 있거나 있었던 경우"),
    (re.compile(r"증언|증인|진술서|진술했|진술을\s*했|감정"), "제3호", "위원이 징계대상 사건에 대하여 감정을 하거나 증언 등을 한 경우"),
    (re.compile(r"대리인|변호"), "제4호", "위원이 징계대상 사건에 대하여 대리인으로 관여하고 있거나 관여하였던 경우"),
)
_NEG = re.compile(r"^\S{0,4}\s*(?:아니|아냐|않)")


_SUBJECT = re.compile(r"([가-힣○]{2,12}?(?:장|관|원사|상사|중사|하사))\s*(?:이|가|은|는|의)(?=\s|$)")


def label_unnamed(case, text: str) -> tuple[dict, list[tuple[str, str]]]:
    """위원 수만 받은 사건(직위 없음)에서 제척 사유와 함께 말한 사람('인사과장이 피해자야')을 위원 한 자리에 직위로 적는다.
    '위원장'은 위원장 자리, 그 밖의 직위는 아직 직위가 없는 위원 자리에 순서대로 둔다. 사유 낱말이 없는 문장의 사람은 적지 않는다.
    반환: (직위를 반영한 사건 사본, [(위원 id, 직위)])"""
    ms = case.get("members") or []
    if not ms or any(((m["fields"].get(k) or {}).get("value")) for m in ms for k in ("position", "name")):
        return case, []
    free = [m for m in ms if ((m["fields"].get("role") or {}).get("value")) == "위원"]
    chair = next((m for m in ms if ((m["fields"].get("role") or {}).get("value")) == "위원장"), None)
    got: list[tuple[str, str]] = []
    for clause in _LIST_SPLIT.split(text):
        if not any(pat.search(clause) for pat, _h, _d in RECUSAL_GROUNDS):
            continue
        for sm in _SUBJECT.finditer(clause):
            who = sm.group(1)
            if any(w == who for _i, w in got):
                continue
            if who == "위원장" and chair is not None:
                got.append((chair["id"], "위원장"))
            elif who != "위원장" and free:
                got.append((free.pop(0)["id"], who))
    if not got:
        return case, []
    pos = dict(got)
    case2 = dict(case, members=[dict(m, fields=dict(m["fields"], position={"value": pos[m["id"]], "knowledge_state": "known"}))
                                if m["id"] in pos else m for m in ms])
    return case2, got


def _member_spans(case, clause: str) -> list[tuple[int, int, str]]:
    spans = []
    for mb in case["members"]:
        for key in ("position", "name"):
            w = ((mb["fields"].get(key) or {}).get("value") or "").strip()
            if len(w) >= 2:
                for m in re.finditer(re.escape(w), clause):
                    spans.append((m.start(), m.end(), mb["id"]))
    # '부소대장' 안의 '소대장'처럼 더 긴 이름에 들어 있는 짧은 이름은 버린다
    return [sp for sp in spans if not any(o[0] <= sp[0] and sp[1] <= o[1] and (o[1] - o[0]) > (sp[1] - sp[0]) for o in spans)]


def recusal_reasons(case, text: str) -> dict[str, list[tuple[str, str, str]]]:
    """위원별로 말에서 찾은 제척 사유: {member_id: [(낱말, 호, 호 내용)]}. 위원을 특정하지 못하면 비운다(짐작하지 않음)."""
    out: dict[str, list[tuple[str, str, str]]] = {}
    for clause in _LIST_SPLIT.split(text):
        spans = _member_spans(case, clause)
        if not spans:
            continue
        for pat, ho, desc in RECUSAL_GROUNDS:
            for m in pat.finditer(clause):
                if _NEG.match(clause[m.end():]):  # '피해자가 아니야'
                    continue
                for _s, _e, mid in spans:
                    out.setdefault(mid, [])
                    if (m.group(0), ho, desc) not in out[mid]:
                        out[mid].append((m.group(0), ho, desc))
    return out


RECUSAL_KEY = "이 위원은 해당 안건의 심의·의결에서 빠져야 해요"


def recusal_highlights(note: str) -> list[str]:
    """제척 안내에서 화면에 형광 표시할 핵심(위원별 제척 사유 줄과 '심의·의결에서 빠져야' 문장, 2026-12-05 사용자 요청)."""
    return [x for x in re.findall(r"[^/.:]+: ‘[^’]+’ → 제30조제1항제\d+호\([^)]*\)", note)] + ([RECUSAL_KEY] if RECUSAL_KEY in note else [])


_EXCLUDED = ("제척", "기피", "회피")


def recusal_shortfall(case) -> str | None:
    """제척·기피·회피로 빠지는 위원을 뺀 인원이 군인 징계령 제5조제1항(위원장 1명을 포함하여 3명 이상)에 못 미치면
    위원 추가 임명을 안내한다(2026-12-05 사용자 요청). 위원장이 빠지면 제5조제2항(위원 중 최상위 서열자)도 알린다.
    요건 충족 여부를 자동 판정하지 않고 안내만 한다."""
    ms = case.get("members") or []
    out = [m for m in ms if ((m["fields"].get("recusal") or {}).get("value")) in _EXCLUDED]
    if not out:
        return None
    left = len(ms) - len(out)
    chair_out = any(((m["fields"].get("role") or {}).get("value")) == "위원장" for m in out)
    parts = []
    if left < MEMBER_MIN:
        parts.append(f"제척·기피·회피로 빠지는 위원 {len(out)}명을 제외하면 남는 위원은 {left}명이라, 군인 징계령 제5조제1항"
                     f"(위원장 1명을 포함하여 3명 이상 7명 이하)에 못 미쳐요. 징계권자가 위원을 {MEMBER_MIN - left}명 이상 추가로 임명해야 해요"
                     "(제5조제2항). 부대에 위원 자격이 있는 사람이 모자라면 다른 부대 또는 기관에 소속한 장교 및 부사관 중에서 임명할 수 있어요(제5조제4항).")
    if chair_out:
        parts.append("위원장이 빠지므로, 남은 위원 중 최상위 서열자가 위원장이 돼요(제5조제2항).")
    if not parts:
        return None
    return " ".join(parts) + " 추가 임명한 뒤 위원 수가 바뀌면 ‘위원 수는 4명’처럼 알려 주세요."


def recusal_note(case, hits: dict) -> str:
    rows = []
    for mb in case["members"]:
        if mb["id"] not in hits:
            continue
        f = mb["fields"]
        who = " ".join(x for x in ((f.get("position") or {}).get("value"), (f.get("name") or {}).get("value")) if x) or "해당 위원"
        why = "; ".join(f"‘{w}’ → 제30조제1항{ho}({desc})" for w, ho, desc in hits[mb["id"]])
        rows.append(f"{who}: {why}")
    kin = any(ho == "제1호" for v in hits.values() for _w, ho, _d in v)
    return ("말씀하신 내용을 위원 제척 조문에 맞춰 보면 다음 위원은 제척 사유에 해당해요. "
            + " / ".join(rows)
            + (". ‘친족’은 민법 제777조의 친족(8촌 이내의 혈족, 4촌 이내의 인척, 배우자)을 말해요. 위원 본인뿐 아니라 위원의 배우자(배우자였던 사람 포함)와"
               " 심의대상자(또는 대리인) 사이의 관계도 해당하고, 지금은 관계가 끝났어도 해당해요. 촌수가 이 범위를 넘으면 제척 사유가 아니니 그때는 고쳐 주세요"
               if kin else "")
            + ". 훈령 제30조제1항(군인사법 제58조의3제1항)에 따라 " + RECUSAL_KEY + ". 위원 구성에서 제외하고"
              " 필요하면 다른 위원으로 바꿔 주세요(위원 수가 모자라지 않은지도 확인). 제척으로 적었어요. 해당하지 않으면 ‘제척 아니야’라고 고쳐 주세요.")


# ---- 출석통지서 도달 기한(군인 징계령 제9조①·훈령 제25조①: 개최일 3일 전 도달, 부득이하면 단축 가능) ----
# 사용자 결정 2026-12-05: 개최 일시를 받으면 '개최 일시 − 3일'을 도달 기한으로 안내하고, 지금 시각이나 실제 받은 일시가
# 기한을 넘으면 위반 소지를 알린다. 안내·경고만 하고 요건 충족 여부를 자동 판정하지 않는다(단서의 '부득이한 경우'는 담당자 판단).
NOTICE_SOURCES = ["DEC_MDD:제9조", "ADM_3084:제25조"]
_WATCH = ("/case/hearing_datetime", "/case/attend_received_at", "/case/notice_received_at")


def _now():
    return datetime.now()


def _show(d) -> str:
    return f"{d.year}. {d.month}. {d.day}. {d:%H:%M}"


def _subject_names(case: dict) -> tuple[str, ...]:
    """진술의 주어로 쓰였을 수 있는 징계심의대상자 이름·계급(사건 정보에 있는 값만)."""
    sub = case.get("subject") or {}
    val = [x.get("value") if isinstance(x, dict) else x for x in (sub.get("rank"), sub.get("name"))]
    return tuple(x for x in val if isinstance(x, str) and x)


def notice_period_note(case: dict, changed_paths: set[str]) -> dict | None:
    """개최 일시·전달 일시가 새로 들어왔을 때 도달 기한 안내(또는 경고). 반환: {'level', 'text'} 또는 None."""
    if not changed_paths & set(_WATCH):
        return None
    hearing, due = DL.hearing_at(case), DL.due(case)
    if not hearing:
        return None
    base = (f"개최 일시 {_show(hearing)} 기준으로 출석통지서는 {_show(due)} 이전까지 심의대상자(또는 대리인)에게 도달되도록 해야 해요"
            f"(군인 징계령 제9조제1항, 훈령 제25조제1항). 요구 고지서도 함께 전달한다면 같은 때까지 전달해 두세요.")
    tail = " 부득이한 사정으로 기간을 줄였다면 그 사정을 ‘통지 관련 특별한 사정’에 적어 두세요(제9조제1항 단서)."
    got_at = None
    late_docs = [(label, got) for _k, label, got in DL.late_docs(case)]
    if late_docs:
        same = len({g for _l, g in late_docs}) == 1
        labels = "·".join(lab for lab, _g in late_docs)
        got_at = late_docs[0][1] if same else None
        when_txt = f"({_show(got_at)})" if got_at else ""
        att = any(lab == "출석통지서" for lab, _g in late_docs)
        law = ("군인 징계령 제9조제1항(개최일 3일 전 도달) 위반 소지가 있어요." if att
               else "요구 고지서는 3일 기준 조문이 따로 없지만, 출석통지서와 함께 늦어지지 않았는지 확인해 주세요.")
        # highlight: 화면에서 형광 표시로 돋보이게 할 위반 소지 문장(2026-12-05 사용자 요청)
        return {"level": "warning", "procedural": True, "highlight": [law] if att else [],
                "text": f"{labels}를 받은 일시{when_txt}가 개최 일시 {_show(hearing)} 기준 도달 기한({_show(due)})보다 늦어요. {law}{tail}"}
    now = _now()
    if "/case/hearing_datetime" in changed_paths and now > due and not any(_cf(case, k) for k in ("attend_received_at",)):
        return {"level": "warning", "procedural": True, "highlight": ["군인 징계령 제9조제1항 위반 소지가 있어요."],
                "text": f"지금({_show(now)}) 기준으로 개최 일시 {_show(hearing)}까지 3일이 남지 않았어요. 출석통지서를 {_show(due)} 이전까지 "
                        f"도달시킬 수 없어 군인 징계령 제9조제1항 위반 소지가 있어요. 개최 일시를 늦추는 것을 검토해 주세요." + tail}
    if "/case/hearing_datetime" in changed_paths:
        return {"level": "info", "text": base}
    return None
