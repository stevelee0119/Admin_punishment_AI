"""5~10단계 답 해석(계획 6, 대본 docs/superpowers/specs/2026-11-30-대화대본-5-10단계-design.md).

engine._answer가 5~10단계 슬롯을 여기로 넘긴다. 반환은 engine과 같은 (items, cands, follow, flags).
- 날짜·시간은 연도·시간까지 받고, 빠지면 묻는다(연도 추정 없음). 저장 형식: 날짜 YYYY-MM-DD, 일시 YYYY-MM-DD HH:MM.
- 법적 판단(통지 기간 충족 등)은 하지 않는다.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from . import copy as C
from . import when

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
_RANKS = _ranks.ALL
_RANK_ALT = _ranks.BARE
# 계급 바로 뒤를 가리키는 앞보기 묶음('중령과'·'중령(진)과')
_AFTER_RANK = "|".join([f"(?<={r_})" for r_ in _RANKS] + [r"(?<=\(진\))"])
_POSITION_WORD = re.compile(r"장교|장|관|계|사|원|담당|참모|위원|병|반|처|과")
_SURNAMES = set("김이박최정강조윤장임한오서신권황안송전홍유고문양손배백허남심노하곽성차주우구민류나진지엄채원천방공현함변염여추도소석선설마길연위표명기반왕금옥육인맹제모탁국어은편용예경봉")
_ABSENT = re.compile(r"([가-힣]+(?:\s+(?:" + _RANK_ALT + r"))?)\s*(?:은|는|이|가)?\s*(?:불참|결석|참석\s*못|참석하지\s*않|안\s*왔|오지\s*않)\S*")
_VERBISH = re.compile(r"(?:했|어요|습니다|있|없|이고$|에요$|셋|넷|둘|다섯|\d+\s*명)")
_YEAR = re.compile(r"(?<!\d)(\d{4})(?!\d)|(?<!\d)(\d{2})\s*년")
_HHMM = re.compile(r"(\d{2}):(\d{2})")
_SAME = re.compile(r"같이|함께|동시에|한꺼번에|같은\s*(?:날|때|시간|시각)|위와\s*같|앞과\s*같|똑같|마찬가지|그때")


def _e():
    from . import engine  # noqa: PLC0415 — 같은 패키지의 공용 도우미(clean·formal·_it·_short_no)
    return engine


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
    E = _e()
    t = re.sub(r"(?<!\d)\d{1,2}\s*:\s*\d{2}(?:\s*경)?", " ", text)  # '12. 3. 14:00'의 시각을 먼저 뗀다
    t = re.sub(r"(?<!\d)\d{4}-\d{1,2}-\d{1,2}(?!\d)", " ", t)  # '2026-12-15 14시 본부 회의실'(2026-12-06)
    t = E._DT_PHRASE.sub(" ", t)
    t = re.sub(r"(?<!\d)\d{4}\s*년\s*", " ", t)
    return E.clean(re.sub(r"\s+", " ", t).strip(" ,.")).strip(" ,")


# 일시를 뗀 자리에 남는 이음 끝('2시고 장소는 …'의 '고')과 칸 이름('장소는')은 장소 값이 아니다(2026-12-25)
_LEAD_JOIN = re.compile(r"^\s*(?:이고요?|고요?|이며|며|인데요?|이구요|구요)[,\s]+")
_TRAIL_JOIN = re.compile(r"(?<=[가-힣])(?:이고요?|이며|인데요?|이구요)[,\s]*$")  # '본관 소회의실이고 (12월 15일 14시)'
_PLACE_TOPIC = re.compile(r"^\s*(?:장소|곳)(?:은|는|이|가|도)?[,\s]+(?=\S)")


def _after_dt(text: str) -> str:
    """일시를 뗀 나머지에서 이음 끝 찌꺼기와 '장소는'을 뗀 글."""
    return _TRAIL_JOIN.sub("", _PLACE_TOPIC.sub("", _LEAD_JOIN.sub("", _without_dt(text))))


# 문장이 끝난 뒤 남은 한 글자('대대 회의실이요. 아' — 뒤의 시각을 뗀 나머지)는 장소 이름이 아니다(2027-01-01)
_LEFT_SYLLABLE = re.compile(r"(?<=[요다])[.!?~]+\s+[가-힣]?[\s.,!?~]*$")


def _place(t: str) -> str | None:
    t = _LEFT_SYLLABLE.sub("", t or "")
    t = _e().clean((t or "").strip(" ,."))
    t = re.sub(r"(?:에서|에)\s*(?:열려|열립니다|열렸어|열릴|해요|합니다|예정)\S*$", "", t).strip(" ,")
    if re.search(r"장소(?:은|는)\s", t):  # '비위 장소는 3생활관': 다른 장소를 가리킨 말이다(장소 이름에는 '장소는'이 없다)
        return None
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


_STEP6_LATER = ("gender", "recusal", "notice_special", "held_at", "participation", "admission", "record", "vote", "decision_result")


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


def _ey():
    from . import early  # noqa: PLC0415
    return early


def counsel_name(text: str) -> str | None:
    """'변호인 김철수', '변호인은 김철수였어요', '김철수 변호사' → '김철수'. 서술어('없었어요')는 이름이 아니다."""
    for m in _COUNSEL_NAME.finditer(text or ""):
        name = m.group(1) or m.group(2)
        if name and not re.search(r"[요다음함어았었였]$", name) and not _COUNSEL.search(name) and name not in ("본인", "대상자", "징계심의"):
            return name
    return None


def participation_parts(text: str) -> tuple[bool | None, bool, str | None]:
    """(대상자 출석 여부 또는 None, 변호인이 있었나, 변호인 성명). 마디마다 본다('본인이 출석했고 변호인은 없었어요')."""
    clauses = [c for c in re.split(r"(?<=[고며서])\s+|[,.]\s*|그리고\s*", text or "") if c.strip()]
    attended, counsel = None, False
    for c in clauses:
        if _COUNSEL.search(c):
            counsel = counsel or not _ey().neg(c)
            if _SELF.search(c) and _ATTEND.search(c):  # '대상자와 변호인 홍길동이 출석했어요' — 한 마디에 둘 다
                attended = not _NOT_ATTEND.search(c)
        elif _NOT_ATTEND.search(c):
            attended = False
        elif _ATTEND.search(c) and not _ey().neg(c):
            attended = True
    return attended, counsel, (counsel_name(text) if counsel else None)


def participation_other(text: str) -> bool:
    """출석·변호인 말고 다른 내용을 말한 마디가 있나('중대장이 도움을 줬습니다', '소대장이 같이 왔어요').
    있으면 정해진 문장으로 바꾸지 않고 말한 내용을 기록체로 남긴다(2026-12-12: 12-11 출석란 문장에서 도움 준 사람이 빠지던 퇴보)."""
    clauses = [c for c in re.split(r"(?<=[고며서])\s+|[,.]\s*|그리고\s*", text or "") if c.strip()]
    return any(re.search(r"[가-힣]{2}", c) and not re.search(r"\d", c) and not (_COUNSEL.search(c) or _ATTEND.search(c) or _NOT_ATTEND.search(c) or _SELF.search(c))
               for c in clauses)


def participation_text(attended: bool, name: str | None) -> str:
    if not attended:
        return "징계심의대상자는 출석하지 않았음."
    if name:
        from ..services.allegation import josa  # noqa: PLC0415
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
    it = _e()._it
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


# 기한·확인사항 표의 일자 질문: 질문 이름 → (사건 칸, 시각까지 받는지)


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
    from app.services.advice import _sexual_case  # noqa: PLC0415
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


def unknown(slot: str, case: dict, st: dict) -> tuple[list[dict], list[str]]:
    """'모르겠어요': 그 칸을 '모름'으로 두거나 건너뛰기 표시를 해서 같은 질문을 반복하지 않는다."""
    E = _e()
    it = E._it
    pend = st.get("pending") or {}
    one = SPECS[slot].unknown if slot in SPECS else ()
    if one:
        return [it(f"/case/{k}", None, "unknown") for k in one if not _cf(case, k)] or [it(f"/case/{one[0]}", None, "unknown")], []
    if slot == "hearing":
        return [it(f"/case/{k}", None, "unknown") for k in ("hearing_datetime", "hearing_place") if not _cf(case, k)], []
    if slot in ("notice_delivery", "attend_delivery"):
        targets = (pend.get("extra") or {}).get("targets") or [slot.split("_")[0]]
        if pend.get("slot") == slot:  # 전한 것은 맞고 시각만 모름
            return [x for t in targets for x in (it(f"/case/{t}_doc_status", "delivered"), it(f"/case/{t}_received_at", None, "unknown"))], []
        return [it(f"/case/{t}_doc_status", None, "unknown") for t in targets], []
    if slot == "delivery":
        if pend.get("slot") == slot:
            return [it("/case/delivery_status", "delivered"), it("/case/delivered_at", None, "unknown")], []
        return [it("/case/delivery_status", None, "unknown")], []
    if slot == "legality":
        return [it("/case/legality_review", "unknown")], []
    if slot == "approval":
        return [it("/case/approval_needed", "unknown")], []
    if slot == "recusal":
        return [it(f"/members/{m['id']}/recusal", "확인 필요") for m in case["members"]], ["recusal"]
    return [], {"members": ["members_skip"], "gender": ["gender"], "record": ["record"], "vote": ["vote_skip"],
                "victim_result": ["victim_result"]}.get(slot, [])


# 날짜를 말했는지: '12월 14일'·'14일' 또는 점·빗금으로 적은 날짜('2026. 12. 14.', '26. 12. 15.', '2026-12-14', 2026-12-14 세트 8 개발)
_SAYS_DATE = re.compile(r"\d+\s*월|\d+\s*일|(?<!\d)\d{2,4}\s*[.\-/]\s*\d{1,2}\s*[.\-/]\s*\d{1,2}(?!\d)")


# 요청을 마친 서술(지난 일): '요청했어요', '올렸습니다', '신청함', '접수했어요'. 날짜·요청 사실이 없는 말('요청 날짜는 확인해 볼게요')은
# 값으로 넣지 않고 그 말을 짚어 다시 묻는다(예전: 어떤 말이든 '심사 대상'으로 저장, 2026-12-14 세트 8 개발).
_REQUESTED = re.compile(r"해당\s*(?:돼|됩|되|됨|함|해|이|맞)|(?:요청|신청|접수|의뢰|상신|제출)\s*(?:했|하였|함|됐|되었|완료)|(?:올렸|보냈|냈)")


# 결과 통보를 원한다·했다는 말 / 승인이 필요하다·요청했다는 말(짧은 '네' 포함)
_WANTS = re.compile(r"^\s*(?:네|예|응|넵|옙)(?![가-힣])|원[하한해했함]|희망|바[라란랍]|요청|신청|통보|통지|알[려렸]|받|보[내냈]|전달|그대로|맞")
_APPROVAL = re.compile(r"^\s*(?:네|예|응|넵|옙)(?![가-힣])|승인|건의|요청|신청|상신|올[려렸리]|보[내냈]|필요|했|맞")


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
    from app.documents.catalog_b2 import command_unit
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
    if re.search(_TO[key], quote) or _e().clean(said).strip(" .") == quote.strip():  # 받는 곳만 말한 답('인사계요')
        return True
    verbs = _TO[key].rsplit("(?:", 1)[-1]  # 그 칸의 보내는 동사 묶음
    return bool(re.search(re.escape(quote.strip()) + r"\s*(?:으로|로|에게|께|에)\s*(?:\S+\s+){0,2}?(?:" + verbs, said))  # 사이 목적어 허용('…로 결과보고서를 올려요')


def shape(key: str, text: str, case: dict | None = None) -> str:
    """칸 값의 모양을 한곳에서 정한다: AI 자리 고르기(place.verify)가 고른 원문 구절도 규칙 경로와 같은 값이 되게 한다
    (2026-12-15 외부 감사: AI가 고른 '인사계로 통보해요'·'…소명했어요'가 끝맺음·받는 곳 떼기 없이 그대로 저장됨).
    받는 곳 칸은 받는 곳만, 출석·진술 상황은 정해진 문장, 인정 여부는 '징계심의대상자는 …', 기록 칸은 기록 끝맺음."""
    from . import shape as SH  # noqa: PLC0415
    E = _e()
    t = (text or "").strip()
    if key in _TO:
        r = re.search(_TO[key], t)
        return r.group(1) if r else E.clean(t)
    if key == "participation":
        attended, counsel, name = participation_parts(t)
        if attended is not None and not (counsel and not attended) and not (counsel and not name) and not participation_other(t):
            return participation_text(attended, name)
        return E.formal(t)
    if key == "fact_admission":
        return admission_object(E.record_sentence(t, "징계심의대상자", _subject_names(case) if case else ()))
    if key in _FORMAL_KEYS:
        return E.formal(t)
    if key == "hearing_directions":
        # 서식 괄호 안에 들어가는 안내: 이름 + '이거든요'는 이름만, 서술어 + '거든요'는 기록 끝맺음('…오시면 되거든요' → '…오시면 됨',
        # 2026-12-15 감사 P7a — clean은 '…거든'이 남지 않게 말을 그대로 둔다)
        m = re.search(r"(이)?(?:" + SH.REMARK + r")요\s*[.!~]*$", t)
        if m:
            return t[: m.start()].rstrip() if m.group(1) else E.close_connective(t.rstrip(".!~ "))
    return E.clean(t)


def _read_committee(slot, q, case, text, st):
    E = _e()
    it = E._it
    items: list[dict] = []
    # 원인(사용자 의견 2026-12-02): '본부근무대장이 징계권자입니다'처럼 직위를 앞에 말하면 징계권자를 못 읽어,
    # 두 칸이 다 차야 넘어가는 질문이 그대로 다시 나왔다. 앞뒤 어순을 모두 읽고, 징계권자에서 위원회 이름을 만든다.
    com, auth = committee_parts(text)
    if not com and not auth and not _cf(case, "committee_name") and not re.search(r"징계권자", text) and "위원회" in text:
        # 읽지 못한 말은 위원회 이름이라는 표시('위원회')가 있을 때만 그대로 받는다. 없으면 AI가 자리를 고르고 코드가 검증한다
        # (2026-12-14 감사: '5대대장님이세요'가 위원회 이름 '5대대장님이세'로 저장됨)
        com = E.clean(text) or None
    if not auth and not _cf(case, "authority_title") and _cf(case, "committee_name") and not com:
        auth = E.clean(text) or None  # 위원회만 들은 뒤 '징계권자 직위도…'에 대한 짧은 답('3대대장이요')
    if com and com != _cf(case, "committee_name"):
        items.append(it("/case/committee_name", com))
    if auth:
        items.append(it("/case/authority_title", auth))
        unit = (case.get("settings") or {}).get("unit.name")
        derived = committee_of(auth, unit)
        cur = _cf(case, "committee_name")
        if not com and derived and (not cur or (cur != derived and auto_committee(cur, _cf(case, "authority_title") or auth, unit))):
            items.append(it("/case/committee_name", derived))
    return items, [], None, []


def _read_referral_date(slot, q, case, text, st):
    it = _e()._it
    items: list[dict] = []
    follow = None
    v, follow, _src = _resolve_dt(slot, text, st, need_time=False)
    if v:
        items.append(it("/case/referral_date", v))
    return items, [], follow, []


def _read_hearing(slot, q, case, text, st):
    it = _e()._it
    items: list[dict] = []
    follow = None
    pend = st.get("pending") or {}
    continuing = pend.get("slot") == slot
    if not continuing and not any(dt_parts(text).values()):
        place = _place(_after_dt(text))  # 장소만 말한 경우('장소는 …' 포함)
        if place:
            items.append(it("/case/hearing_place", place))
    else:
        v, follow, src = _resolve_dt(slot, text, st, need_time=True)
        if v:
            items.append(it("/case/hearing_datetime", v))
        if not continuing and not _cf(case, "hearing_place"):
            place = _place(_after_dt(text))
            if place:
                items.append(it("/case/hearing_place", place))
    return items, [], follow, []


def _read_directions(slot, q, case, text, st):
    E = _e()
    it = E._it
    items: list[dict] = []
    items.append(it("/case/hearing_directions", None, "explicitly_none") if E._short_no(text) else it("/case/hearing_directions", shape("hearing_directions", text)))
    return items, [], None, []


def _read_notice_special(slot, q, case, text, st):
    E = _e()
    it = E._it
    items: list[dict] = []
    items.append(it("/case/notice_special", None, "explicitly_none") if E._short_no(text) else it("/case/notice_special", E.formal(text)))
    return items, [], None, []


def _read_notice_delivery(slot, q, case, text, st):
    E = _e()
    it = E._it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    if slot == "attend_delivery" and not (st.get("pending") or {}).get("slot") and _SAME.search(text) and not when.parse(text).dates \
            and _cf(case, "notice_doc_status"):
        # '같이 전달했어요'·'같은 날 줬어요'·'위와 같음': 앞의 고지서 전달을 이어 받는다(사용자 의견 2026-12-02).
        # '같은 날 14시에'처럼 시각만 새로 말하면 날짜만 이어 받는다.
        prev_at = _cf(case, "notice_received_at")
        hm = _HHMM.search(when.parse("2000년 1월 1일 " + text).time_text or "")
        items.append(it("/case/attend_doc_status", _cf(case, "notice_doc_status")))
        if prev_at:
            items.append(it("/case/attend_received_at", f"{prev_at[:10]} {hm.group(1)}:{hm.group(2)}" if hm else prev_at))
    elif slot in ("notice_delivery", "attend_delivery"):
        pend = st.get("pending") or {}
        extra = pend.get("extra") if pend.get("slot") == slot else None
        names = {"notice": bool(re.search(r"고지서", text)), "attend": bool(re.search(r"출석\s*통지서|출석\s*통지", text))}
        if not extra and names["notice"] and names["attend"] and not re.search(r"둘\s*다|모두|같이|함께", text):
            # 문서마다 따로 말한 경우: 마디별로 처리(연도는 다른 마디에서 빌려 쓸 수 있음)
            parts = re.split(r"(?:줬고|주었고|했고|전했고|받았고)\s*|,\s*", text)
            years = [y for y in (_YEAR.search(p_) for p_ in parts) if y]
            for p_ in parts:
                t_ = "notice" if "고지서" in p_ else "attend" if re.search(r"출석\s*통지", p_) else None
                if not t_:
                    continue
                w = when.parse(p_ if _YEAR.search(p_) or not years else f"{years[0].group(0)} {p_}")
                hm = _HHMM.search(w.time_text or "")
                if w.dates and hm:
                    items += [it(f"/case/{t_}_doc_status", "delivered"), it(f"/case/{t_}_received_at", f"{w.dates[0]} {hm.group(1)}:{hm.group(2)}")]
                elif re.search(r"아직|예정", p_):
                    items.append(it(f"/case/{t_}_doc_status", "not_yet"))
            if not items:
                follow = C.ASK["year"] if not years else C.ASK["time"]
            return items, [], follow, flags
        if extra:
            targets = extra["targets"]
        else:
            both = re.search(r"둘\s*다|모두|같이|함께|두\s*(?:개|문서|서류)", text)
            targets = ["notice", "attend"] if both else (["attend"] if names["attend"] else ["notice"] if names["notice"] else [slot.split("_")[0]])
        if not extra and re.search(r"아직|예정", text):
            items += [it(f"/case/{t}_doc_status", "not_yet") for t in targets]
        elif not extra and re.search(r"거부|주소\s*불명|전하지\s*못|전달\s*(?:불가|못)|연락\s*(?:두절|안\s*돼)", text):
            items += [it(f"/case/{t}_doc_status", "undeliverable") for t in targets]
            prev = _cf(case, "notice_special")
            items.append(it("/case/notice_special", ((prev + " / ") if prev else "") + E.formal(text)))
        else:
            st["_extra"] = {"targets": targets}
            v, follow, _src = _resolve_dt(slot, text, st, need_time=True)
            st.pop("_extra", None)
            if v:
                for t in targets:
                    items += [it(f"/case/{t}_doc_status", "delivered"), it(f"/case/{t}_received_at", v)]
    return items, [], follow, flags


def _read_members(slot, q, case, text, st):
    it = _e()._it
    items: list[dict] = []
    follow = None
    cnt = member_count(text)
    ms, problem = ([], None) if cnt else _members(text)
    if cnt:
        total, absent, chair_absent = cnt
        if not MEMBER_MIN <= total <= MEMBER_MAX:
            follow = C.ASK["members_range"].format(n=total)
        elif absent >= total:
            follow = C.ASK["members_count"]
        else:
            # 위원 수만 듣는다: 위원장 1 + 위원(나머지). 불참한 분이 누구인지 말하지 않았으면 위원 칸에 둔다.
            chair_off = bool(chair_absent and absent)
            off = absent - (1 if chair_off else 0)  # 위원 칸에 둘 불참 수
            ms = [{"role": "위원장", "position": None, "rank": None, "attendance": "불참" if chair_off else "출석"}]
            ms += [{"role": "위원", "position": None, "rank": None, "attendance": "불참" if i < off else "출석"}
                   for i in range(total - 1)]
    elif problem == "name":
        follow = C.ASK["members_no_name"]
    elif problem == "unclear" or not ms:
        follow = C.ASK["members_count"]
    for i, m in enumerate(ms, start=1):
        items += [it(f"/members/+{i}/role", m["role"]), it(f"/members/+{i}/attendance", m["attendance"])]
        if m["position"]:
            items.append(it(f"/members/+{i}/position", m["position"]))
        if m["rank"]:
            items.append(it(f"/members/+{i}/rank", m["rank"]))
    return items, [], follow, []


def _read_gender(slot, q, case, text, st):
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    items, follow, skip = _genders(case, text)
    if skip or items:  # 일부만 말해도 다시 묻지 않는다(선택 질문)
        flags.append("gender")
    if items:
        st["after"] = "gender_check"  # 피해자와 같은 성별 위원 3분의 1 이상(징계령 제5조③) 확인(2026-12-06)
    return items, [], follow, flags


def _read_recusal(slot, q, case, text, st):
    E = _e()
    it = E._it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    flags.append("recusal")
    pend = st.get("pending") or {}
    prior = ""
    # 위원 수만 받은 사건: 말에 나온 사람을 위원 자리에 직위로 적어 아래에서 그 위원을 찾을 수 있게 한다(2026-12-05)
    case, labeled = label_unnamed(case, ((pend.get("text") or "") + ", " if pend.get("need") == "recusal_check" else "") + text)
    for mid, who in labeled:
        if who != "위원장":
            items.append(it(f"/members/{mid}/position", who))
    if pend.get("need") == "recusal_check":  # 제30조 원문을 보여 주고 되물은 뒤의 답
        st.pop("pending", None)
        prior = pend.get("text") or ""
        hos = [int(n) for n in re.findall(r"([1-4])\s*호", text)]
        if hos and not E._is_no(text):
            spans = _member_spans(case, text) or _member_spans(case, prior)
            mids = list(dict.fromkeys(mid for _a, _b, mid in spans))
            if mids:  # 위원을 특정하지 못하면 짐작하지 않는다
                by_ho = {ho: d for (_p, ho, d) in RECUSAL_GROUNDS}
                hits0 = {mid: [(f"제{n}호", f"제{n}호", by_ho[f"제{n}호"]) for n in hos] for mid in mids}
                for mb in case["members"]:
                    items.append(it(f"/members/{mb['id']}/recusal", "제척" if mb["id"] in hits0 else "해당 없음"))
                st["after"] = "recusal_advice"
                st["recusal_note"] = recusal_note(case, hits0)
                return items, [], follow, flags
        if not E._is_no(text):
            text = (prior + ", " + text) if prior else text
    kinds = list(re.finditer(r"제척|기피|회피", text))
    hit: dict[str, str] = {}
    for mb in case["members"]:
        pos = (mb["fields"].get("position") or {}).get("value") or ""
        for k in kinds:
            before = re.split(r"[,.]", text[: k.start()])[-1]
            if pos and pos in before:
                hit[mb["id"]] = k.group(0)
    if kinds and not hit and E._is_no(text) and not _member_spans(case, text):
        kinds = []  # 위원을 짚지 않고 '기피 대상자는 없습니다': 제척·기피·회피는 주제어일 뿐이다(2026-12-25)
    reason_hits = {} if kinds else recusal_reasons(case, text)
    if reason_hits:  # '부소대장이 피해자야': 제척 사유(훈령 제30조①)에 해당하는 낱말 → 그 위원은 제척, 조문과 함께 제외 안내
        for mb in case["members"]:
            items.append(it(f"/members/{mb['id']}/recusal", "제척" if mb["id"] in reason_hits else "해당 없음"))
        st["after"] = "recusal_advice"
        st["recusal_note"] = recusal_note(case, reason_hits)
        return items, [], follow, flags
    if not E._is_no(text) and (not kinds or not hit) and not prior:
        # '없다'가 아닌데 제척 사유·위원을 맞추지 못했으면 훈령 제30조 원문을 보여 주고 어느 호에 해당하는지 되묻는다(2026-12-05)
        st["pending"] = {"need": "recusal_check", "text": text}
        st["after"] = "recusal_check"
    for mb in case["members"]:
        if kinds and not hit:
            v = "확인 필요"  # 누구인지 맞추지 못했으면 '해당 없음'으로 두지 않는다
        elif kinds:
            v = hit.get(mb["id"], "해당 없음")
        else:
            v = "해당 없음" if E._is_no(text) else "확인 필요"
        items.append(it(f"/members/{mb['id']}/recusal", v))
    return items, [], follow, flags


def _read_held_at(slot, q, case, text, st):
    it = _e()._it
    items: list[dict] = []
    follow = None
    v, follow, _src = _resolve_dt(slot, text, st, need_time=True)
    if v:
        items.append(it("/case/hearing_held_at", v))
    return items, [], follow, []


def _read_participation(slot, q, case, text, st):
    E = _e()
    it = E._it
    items: list[dict] = []
    follow = None
    pend = st.get("pending") or {}
    if pend.get("need") == "counsel_name":  # 변호인이 있었다고 했고 이름을 되물은 뒤의 답
        st.pop("pending", None)
        name = counsel_name("변호인 " + text.strip())
        if name:
            items.append(it("/case/participation", participation_text(True, name)))
        else:
            items.append(it("/case/participation", E.formal(pend.get("text") or text)))
    else:
        attended, counsel, name = participation_parts(text)
        if attended and counsel and not name:
            st["pending"] = {"slot": slot, "need": "counsel_name", "text": text}
            follow = C.ASK["counsel_name"]
        else:
            items.append(it("/case/participation", participation_text(attended, name)
                            if attended is not None and not (counsel and not attended) and not participation_other(text)
                            else E.formal(text)))
    return items, [], follow, []


def _read_admission(slot, q, case, text, st):
    it = _e()._it
    items: list[dict] = []
    items.append(it("/case/fact_admission", shape("fact_admission", text, case)))
    return items, [], None, []


def _read_record(slot, q, case, text, st):
    from . import place as P  # noqa: PLC0415 — place가 이 모듈을 쓰므로 여기서 불러온다
    E = _e()
    it = E._it
    items: list[dict] = []
    flags: list[str] = []
    flags.append("record")
    if not E._short_no(text):
        # 말에 진술란 칸 이름표('최후 진술'·'위원회 논의') 하나만 있으면 그 칸에(칸 이름표는 place.FIELDS에서 읽음, 낱말 목록 없음).
        # 여러 칸이 섞인 말은 AI가 나누고(engine._place_step) 코드가 원문 구절을 검증한다(2026-12-14 세트 8 개발).
        # 이름표가 나온 자리에서 말을 나눈다(앞부분은 주요 문답): '…답했고, 최후 진술에서는 …'(Antigravity 91b21f2의 나누기를
        # 낱말 목록 없이 칸 이름표로만 일반화).
        from . import place as P  # noqa: PLC0415
        marks = []
        for k in ("main_qa", "final_statement", "deliberation"):
            lab = r"\s*".join(map(re.escape, re.sub(r"\s+", "", P.FIELDS[k][0])))
            m = re.search(lab, text)
            if m:
                marks.append((m.start(), k))
        marks.sort()
        parts = []
        if marks and text[: marks[0][0]].strip(" ,."):
            parts.append(("main_qa", text[: marks[0][0]]))
        for i, (pos, k) in enumerate(marks):
            parts.append((k, text[pos: marks[i + 1][0] if i + 1 < len(marks) else len(text)]))
        done = set()
        for k, seg in (parts or [("main_qa", text)]):
            seg = seg.strip(" ,.")
            if seg and k not in done:
                done.add(k)
                items.append(it(f"/case/{k}", E.record_sentence(seg)))
    return items, [], None, flags


def _read_vote(slot, q, case, text, st):
    it = _e()._it
    items: list[dict] = []
    follow = None
    t = re.sub(r"[()（）\[\]]", " ", text)
    # 표결을 사람 수로 말한 꼴('두 명은 근신 10일, 한 명은 견책'): 고유어 수와 '명'을 표 수로 읽는다(2026-12-14 감사).
    # 합계가 출석 인원과 맞는지는 아래 검사가 그대로 본다.
    # 표결을 읽을 글(tv)에서만 사람 수를 표 수로 본다. 출석 인원('출석 4명')·기권 인원은 원래 글(t)에서 읽는다.
    tv = re.sub(r"(?<![가-힣])(한|두|세|네|다섯|여섯|일곱)\s*(명|표)", lambda m: f"{_KOR_COUNT[m.group(1)]}{m.group(2)}", t)
    # 'N명 중에·가운데'는 전체 인원, '출석·참석·재적·위원 N명'은 출석 인원이라 표 수가 아니다('5명 중에 3명이 …')
    tv = re.sub(r"(?<!출석)(?<!참석)(?<!재적)(?<!위원)(\s?)(\d+)\s*명(?!\s*(?:중|가운데))", r"\1\2표", tv)
    pairs = [(m.group("d"), m.group("p"), m.group("n")) for m in _VOTE.finditer(tv)] or \
            [(m.group("d"), m.group("p"), m.group("n")) for m in _VOTE_REV.finditer(tv)]
    each = re.search(r"각\s*(\d+)\s*표|(\d+)\s*표\s*씩", tv)
    if not pairs and each:  # '군기교육 1일, 감봉 1월, 근신 10일 각 1표'
        n_each = each.group(1) or each.group(2)
        pairs = [(m.group(1), m.group(2), n_each) for m in _DISP.finditer(tv[: each.start()])]
    if not pairs and re.search(r"만장일치|전원\s*일치|모두\s*같", t):
        m = re.search(_DISP_NAMED, t)
        present = [x for x in case["members"] if (x["fields"].get("attendance") or {}).get("value") == "출석"]
        if m and present:  # 출석한 위원 모두 같은 의견
            pairs = [(m.group("d"), m.group("p"), str(len(present)))]
        elif m:
            follow = C.ASK["vote_count"]
    # 표 수 합계가 출석위원 수와 다르면 저장하지 않고 다시 확인한다(2026-12-05 사용자 요청). 답의 출석 인원과 표결로 최종 확정.
    pend = st.get("pending") or {}
    present_n = None
    abstain = _abstain_n(t)
    if pend.get("need") == "vote_mismatch":
        st.pop("pending", None)
        cm = _COUNT.search(_ABSTAIN.sub(" ", t))  # 기권 인원('한 명은 기권')은 출석 인원이 아니다
        if cm:
            present_n = int(cm.group(1)) if cm.group(1).isdigit() else _KNUM[cm.group(1)]
        elif pend.get("present") is not None and abstain is not None:
            present_n = pend["present"]  # 앞서 확인한 출석 인원 그대로, 모자란 표는 기권
        if not pairs:  # '표결은 그대로' → 앞서 말한 표결을 쓴다
            pairs = [tuple(x) for x in pend.get("pairs") or []]
        if abstain is None and pend.get("abstain"):
            abstain = pend["abstain"]
    ms_all = case["members"]
    attending = [x for x in ms_all if (x["fields"].get("attendance") or {}).get("value") == "출석"]
    if pairs and ms_all:
        total = sum(int(n) for _d, _p, n in pairs)
        want = present_n if present_n is not None else len(attending)
        if abstain == -1:
            abstain = max(want - total, 0)
        abstain = abstain or 0
        if abstain:
            st["abstain"] = abstain  # 반영 알림에 '기권 N표'로 보여 준다(기권은 처분 의견이 아니라 표결 행으로 저장하지 않음)
        if total + abstain != want:
            st["pending"] = {"slot": "vote", "need": "vote_mismatch", "pairs": [list(x) for x in pairs], "present": want,
                             "abstain": abstain or None}
            follow = C.ASK["vote_mismatch"].format(total=total + abstain, present=want)
            pairs = []
        elif present_n is not None and present_n != len(attending):
            if present_n > MEMBER_MAX:
                st["pending"] = {"slot": "vote", "need": "vote_mismatch", "pairs": [list(x) for x in pairs]}
                follow = C.ASK["members_range"].format(n=present_n)
                pairs = []
            else:  # 최종 출석위원 수에 맞춘다: 앞에서부터 출석(위원장 먼저), 모자라면 위원을 더한다
                for k, mb in enumerate(ms_all):
                    a = "출석" if k < present_n else "불참"
                    if (mb["fields"].get("attendance") or {}).get("value") != a:
                        items.append(it(f"/members/{mb['id']}/attendance", a))
                for k in range(present_n - len(ms_all)):
                    items += [it(f"/members/+{k + 1}/role", "위원"), it(f"/members/+{k + 1}/attendance", "출석")]
    for i, (d, p_, n) in enumerate(pairs, start=1):
        disp = "징계하지 않음" if d.startswith("징계하지") else d
        items += [it(f"/votes/+{i}/disposition", disp), it(f"/votes/+{i}/count", str(int(n)))]
        if p_:
            items.append(it(f"/votes/+{i}/period", re.sub(r"\s+", "", p_)))
    if pairs:
        st["after"] = "tally"  # 반영 뒤 참고 집계를 보여 준다(engine)
    return items, [], follow, []


def _read_decision_result(slot, q, case, text, st):
    E = _e()
    it = E._it
    items: list[dict] = []
    follow = None
    m = _DISP.search(text)
    prop = st.get("proposal")
    if prop and not m:
        # 제14조제3항 방식으로 계산한 제안을 확인받는다(사용자 결정 2026-12-02). '네/맞아요'면 그 값, 아니면 다시 묻는다.
        if (re.search(r"^\s*(?:네|예|응|맞아|맞습니다|맞아요|그래요|그렇습니다|맞게|그대로)", text)
                or E._AGREE.match(E._bare(text).strip())) and not E._is_no(text):  # 'ㅇㅇ 맞음'·'넵'도 같은 동의 규칙(engine._AGREE)으로
            items.append(it("/case/decision_disposition", prop["disposition"]))
            if prop.get("period"):
                items.append(it("/case/decision_period", prop["period"]))
            elif _cf(case, "decision_period"):
                items.append(it("/case/decision_period", None, "not_applicable"))
            st.pop("proposal", None)
        else:
            st.pop("proposal", None)
            follow = C.ASK["decision_result"]
    elif m:
        st.pop("proposal", None)
        items.append(it("/case/decision_disposition", _disp(m)))
        if m.group(2):
            items.append(it("/case/decision_period", re.sub(r"\s+", "", m.group(2))))
        elif _cf(case, "decision_period"):  # 기간 없는 처분으로 고쳐 말하면 이전 기간을 지운다
            items.append(it("/case/decision_period", None, "not_applicable"))
        if case.get("votes"):
            st["after"] = "tally_cmp"  # 반영 뒤 참고 집계와 다르면 알려 준다(값은 바꾸지 않음, engine)
    return items, [], follow, []


def _read_legality(slot, q, case, text, st):
    E = _e()
    it = E._it
    items: list[dict] = []
    follow = None
    pend = st.get("pending") or {}
    if pend.get("slot") != slot and re.search(r"아직|안\s*했|못\s*했|하지\s*않|요청\s*전|준비\s*중", text) and not _SAYS_DATE.search(text):
        # '아직이요': 군기교육이라 심사 대상이지만 요청 전 — 요청일은 모름, 회신은 묻지 않는다(2026-12-13 실측)
        items += [it("/case/legality_review", "applicable"), it("/case/legality_requested_date", None, "unknown")]
    elif pend.get("slot") != slot and E._is_no(text) and not re.search(r"요청|신청", text):
        items.append(it("/case/legality_review", "not_applicable"))
    elif pend.get("slot") == slot or _SAYS_DATE.search(text) or _REQUESTED.search(text) or E._SHORT_YES.fullmatch(E._bare(text).strip()):
        items.append(it("/case/legality_review", "applicable"))
        if pend.get("slot") == slot or _SAYS_DATE.search(text):
            v, follow, _src = _resolve_dt(slot, text, st, need_time=False)
            if v:
                items.append(it("/case/legality_requested_date", v))
    return items, [], follow, []


def _read_deferral_reason(slot, q, case, text, st):
    E = _e()
    it = E._it
    items: list[dict] = []
    items.append(it("/case/deferral_reason", E.formal(text)))
    return items, [], None, []


def _read_legality_reply(slot, q, case, text, st):
    E = _e()
    it = E._it
    items: list[dict] = []
    # '아직'은 회신 내용이 아니다(모름으로 두어 되풀이하지 않음, 2026-12-06 감사)
    if re.search(r"아직|안\s*왔|못\s*받|안\s*받|없(?:어|습니다|음)", text) and not re.search(r"승인|불승인|적법|부적법|\d", text):
        items.append(it(f"/case/{slot}", None, "unknown"))
    else:
        items.append(it(f"/case/{slot}", E.formal(text)))
    return items, [], None, []


def _read_final(slot, q, case, text, st):
    E = _e()
    it = E._it
    items: list[dict] = []
    follow = None
    if slot == "final" and re.search(r"적법성\s*심사\S*\s*(?:\S+\s+){0,4}\S*(?:요청|신청|의뢰)", text) \
            and not re.search(r"회신|의견|결과|확인|감경|유예|심사\s*청구", text):
        # 조치 질문 차례에 말한 적법성심사 요청일(2026-12-13 실측: 조치 일자로 읽던 결함)
        items.append(it("/case/legality_review", "applicable"))
        v, follow, _src = _resolve_dt("legality", text, st, need_time=False)
        if v:
            items.append(it("/case/legality_requested_date", v))
    elif slot == "final" and re.search(r"적법성\s*심사\S*\s*(?:회신|의견|결과)", text) and not re.search(r"확인|감경|유예|심사\s*청구", text):
        # 조치 질문 차례에 말한 적법성심사 회신은 회신으로 적는다(날짜를 조치 일자로 읽지 않음, 2026-12-13 실측)
        items.append(it("/case/legality_reply", E.formal(text)))
        if _cf(case, "legality_review") != "applicable":
            items.append(it("/case/legality_review", "applicable"))
    elif slot == "final":
        # 징계권자 조치 내용(확인·감경·유예·심사청구)과 조치 일자(2026-12-05 사용자 지정). 의결기록 '(1) 조치'는 자필이라 채우지 않고
        # 징계(원심)사건기록 '조치 결과·일자'에 쓴다. 확인이면 의결 결과가 최종 처분, 감경이면 감경한 처분(처분서용)을 받는다.
        dec, per = _cf(case, "decision_disposition"), _cf(case, "decision_period")
        no_cut = re.search(r"감경\S*\s*(?:안|않|없)", text)
        act = None
        if re.search(r"심사\s*(?:\(재심사\)\s*)?청구|재심사", text):
            act = "심사청구"
        elif re.search(r"유예", text):
            act = "유예"
        elif re.search(r"감경|낮췄|줄였|가볍게", text) and not no_cut:
            act = "감경"
        elif re.search(r"확인|의결대로|의결한\s*대로|그대로|같아요|같습니다", text) or no_cut:
            act = "확인"
        cur_act = act or _cf(case, "authority_action")
        if act and act != _cf(case, "authority_action"):
            items.append(it("/case/authority_action", act))
        # 일자: 처분 기간('근신 10일')을 날짜로 읽지 않도록 처분 표현을 떼고 읽는다
        v, f_dt, _src = _resolve_dt(slot, _DISP.sub(" ", text), st, need_time=False)
        if v:
            items.append(it("/case/action_date", v))
        elif f_dt:
            follow = f_dt
        elif re.search(r"아직|미정|안\s*했", text) and not _cf(case, "action_date"):
            items.append(it("/case/action_date", None, "unknown"))
        if cur_act == "확인" and not dec and not _cf(case, "final_disposition") and _DISP.search(text):
            # 6단계 의결 결과가 비어 있으면(예외 진행 등) '확인' = 의결대로이므로 말한 의결 처분을 의결 결과·최종 조치로 함께 적는다(2026-12-06 사용자 점검)
            m_ = list(_DISP.finditer(text))[-1]
            dec, per = _disp(m_), (re.sub(r"\s+", "", m_.group(2)) if m_.group(2) else None)
            items.append(it("/case/decision_disposition", dec))
            if per:
                items.append(it("/case/decision_period", per))
        if cur_act == "확인" and dec and not _cf(case, "final_disposition"):
            items.append(it("/case/final_disposition", dec))
            if per:
                items.append(it("/case/final_period", per))
            items.append(it("/case/reduction", "none"))
        elif cur_act == "심사청구":
            if not _cf(case, "final_disposition"):
                items.append(it("/case/final_disposition", None, "unknown"))
            if act:
                st["after"] = "review_guide"
        elif cur_act == "유예" and not _cf(case, "final_disposition"):
            items.append(it("/case/final_disposition", None, "unknown"))
        if act == "유예" and act != _cf(case, "authority_action") and deferral_limit_note(case):
            st["after"] = "deferral_limit"  # 유예 대상(장교·준사관·부사관의 근신·견책)이 아니면 조문과 함께 안내(막지 않음)
        elif cur_act == "감경":
            mm = re.search(_DISP_NAMED + r"\s*(?:에서|보다)\s*" + _DISP_NAMED.replace("?P<d>", "?P<d2>").replace("?P<p>", "?P<p2>"), text)
            all_m = list(_DISP.finditer(text))
            disp = period = None
            if mm:
                disp, period = mm.group("d2"), mm.group("p2")
            elif all_m:
                disp, period = _disp(all_m[-1]), all_m[-1].group(2)
            if disp and disp.startswith("징계하지"):
                disp = "징계하지 않음"
            period = re.sub(r"\s+", "", period) if period else None
            if not _cf(case, "reduction"):
                items.append(it("/case/reduction", "reduced"))
            if disp:
                items.append(it("/case/final_disposition", disp))
                if period:
                    items.append(it("/case/final_period", period))
                rest = _DISP.sub(" ", _without_dt(text))
                if len(re.sub(r"[\s.,요이에로으]+|감경\S*", "", rest)) > 3 and not _cf(case, "reduction_reason"):
                    items.append(it("/case/reduction_reason", E.formal(text)))  # '표창 공적이 있어 근신 10일로 감경했어요'
        if not items and not follow:
            follow = C.ASK["final_action"]
    return items, [], follow, []


def _read_approval(slot, q, case, text, st):
    E = _e()
    it = E._it
    items: list[dict] = []
    follow = None
    pend = st.get("pending") or {}
    if pend.get("slot") != slot and E._is_no(text) and not re.search(r"건의|보냈|요청", text):
        items.append(it("/case/approval_needed", "no"))
    elif pend.get("slot") == slot or _SAYS_DATE.search(text) or _APPROVAL.search(E._bare(text)):  # 승인과 무관한 말은 적지 않는다(2027-01-01)
        items.append(it("/case/approval_needed", "yes"))
        if pend.get("slot") == slot or _SAYS_DATE.search(text):
            v, follow, _src = _resolve_dt(slot, text, st, need_time=False)
            if v:
                items.append(it("/case/approval_request_date", v))
        r = re.search(r"(\S+?)(?:으로|로|에|에게)\s*(?:건의|보냈|요청)", text)
        if r:
            items.append(it("/case/recipient_approval", r.group(1)))
    return items, [], follow, []


def _read_opinion_office(slot, q, case, text, st):
    it = _e()._it
    items: list[dict] = []
    items.append(it("/case/opinion_office", re.sub(r"\s*(?:이에요|예요|입니다|이요|요)\.?$", "", text.strip())))
    return items, [], None, []


def _read_opinion(slot, q, case, text, st):
    E = _e()
    it = E._it
    items: list[dict] = []
    if re.search(r"(?:의견|아무\s*것|아무것)\S*\s*(?:없|안\s*냈|안\s*냄|내지\s*않|제출하지\s*않|미제출)", text) or E._is_no(text):
        items.append(it("/case/opinion_summary", "의견 없음"))
    else:
        items.append(it("/case/opinion_summary", E.formal(text)))
    return items, [], None, []


def _read_warning_decision(slot, q, case, text, st):
    it = _e()._it
    items: list[dict] = []
    follow = None
    dec = None
    if re.search(r"철회|취소|안\s*하기로|하지\s*않기로|주지\s*않|안\s*주|없던\s*일", text):
        dec = "withdraw"
    elif re.search(r"유지|그대로|하기로|주기로|수여|진행|경고(?:장)?\s*(?:한|할|해)", text):
        dec = "keep"
    if dec and dec != _cf(case, "warning_decision"):
        items.append(it("/case/warning_decision", dec))
    v, f_dt, _src = _resolve_dt(slot, text, st, need_time=False)
    if v:
        items.append(it("/case/warning_decision_date", v))
    elif f_dt and (dec or _cf(case, "warning_decision")):
        follow = f_dt
    elif re.search(r"아직|미정", text) and not _cf(case, "warning_decision_date"):
        items.append(it("/case/warning_decision_date", None, "unknown"))
    if dec == "withdraw":
        st["after"] = "warning_withdrawn"
    if not items and not follow:
        follow = C.ASK["warning_decision"]
    return items, [], follow, []


def _read_warning_date(slot, q, case, text, st):
    it = _e()._it
    items: list[dict] = []
    follow = None
    num = re.search(r"(?:제\s*)?(\d{1,4})\s*호", text)
    if num and not _cf(case, "warning_serial"):
        items.append(it("/case/warning_serial", num.group(1)))
    rest = text[:num.start()] + " " + text[num.end():] if num else text
    v, follow, _src = _resolve_dt(slot, rest, st, need_time=False)
    if v:
        items.append(it("/case/warning_date", v))
    return items, [], follow, []


def _read_disposition_date(slot, q, case, text, st):
    it = _e()._it
    items: list[dict] = []
    follow = None
    v, follow, _src = _resolve_dt(slot, text, st, need_time=False)
    if v:
        items.append(it("/case/disposition_date", v))
    return items, [], follow, []


def _read_tracked_date(slot, q, case, text, st):
    it = _e()._it
    items: list[dict] = []
    follow = None
    # 기한·확인사항 표에 쓰는 일자(2026-12-05 사용자 요청). '아직'이면 모름으로 두어 같은 질문을 되풀이하지 않는다.
    key, need_time = SPECS[slot].date
    if (st.get("pending") or {}).get("slot") != slot and re.search(r"아직|안\s*했|하지\s*않았|없(?:어|습니다|음)", text) and not re.search(r"\d", text):
        items.append(it(f"/case/{key}", None, "unknown"))
    else:
        v, follow, _src = _resolve_dt(slot, text, st, need_time=need_time)
        if v:
            items.append(it(f"/case/{key}", v))
    return items, [], follow, []


def _read_delivery(slot, q, case, text, st):
    E = _e()
    it = E._it
    items: list[dict] = []
    follow = None
    pend = st.get("pending") or {}
    if pend.get("slot") != slot and re.search(r"아직|예정", text):
        items.append(it("/case/delivery_status", "not_yet"))
    elif pend.get("slot") != slot and re.search(r"거부|주소\s*불명|전하지\s*못|전달\s*(?:불가|못)|연락\s*(?:두절|안\s*돼)", text):
        items += [it("/case/delivery_status", "undeliverable"), it("/case/undeliverable_reason", E.formal(text))]
    else:
        v, follow, _src = _resolve_dt(slot, text, st, need_time=True)
        if v:
            items += [it("/case/delivery_status", "delivered"), it("/case/delivered_at", v)]
    return items, [], follow, []


def _read_victim_result(slot, q, case, text, st):
    E = _e()
    it = E._it
    items: list[dict] = []
    flags: list[str] = []
    flags.append("victim_result")
    victims = [p_ for p_ in case["parties"] if (p_["fields"].get("relation") or {}).get("value") == "피해자"]
    cls = _clauses(text)
    read = False

    def wants(t_: str) -> str | None:
        if re.search(r"원하지\s*않|안\s*원|싫|거부|필요\s*없", t_) or (E._short_no(t_) and not re.search(r"원했|원한|요청", t_)):
            return "no"
        return "yes" if _WANTS.search(t_) else None  # 원한다·통보했다는 말이 없으면 적지 않는다(2027-01-01)
    for p_ in victims:
        al = (p_["fields"].get("alias") or {}).get("value") or ""
        mine = [c_ for c_ in cls if al and al in c_]
        v = wants(mine[0] if mine else text)
        read = read or v is not None
        if v and (p_["fields"].get("result_notice") or {}).get("value") != v:  # 3단계 값과 같으면 다시 적지 않는다
            items.append(it(f"/parties/{p_['id']}/result_notice", v))
    if read and not items:
        st["after"] = "victim_kept"
    return items, [], None, flags


def _read_order(slot, q, case, text, st):
    from . import place as P  # noqa: PLC0415 — place가 이 모듈을 쓰므로 여기서 불러온다
    E = _e()
    it = E._it
    items: list[dict] = []
    r = re.search(_TO_ORDER, text)
    items.append(it("/case/recipient_order", shape("recipient_order", text)))
    # 통보처 뒤에 남은 말: 서술어의 나머지('통보하고'의 '하고')는 떼고, 날짜를 말한 마디는 메모가 아니다.
    # 명령·발령을 말한 날짜(이름표 낱말)는 명령 발령일로 읽는다(2026-12-06, 메모에 '하고 명령은 …'이 들어가던 결함).
    rest = re.sub(r"^\S*", "", text[r.end():]).strip(" ,.") if r else ""
    if P.has_dt(rest):
        w = when.parse(rest)
        if re.search(r"명령|발령", rest) and len(set(w.dates)) == 1 and "year" not in w.missing:
            items.append(it("/case/order_date", w.dates[0]))
    elif len(rest) > 4:
        items.append(it("/case/order_request_note", E.formal(rest)))
    return items, [], None, []


def _read_edu(slot, q, case, text, st):
    it = _e()._it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    flags.append("edu")
    pend = st.get("pending") or {}
    if pend.get("slot") == slot or _SAYS_DATE.search(text):
        v, follow, _src = _resolve_dt(slot, text, st, need_time=False)
        if v:
            items.append(it("/case/edu_planned_date", v))
        if pend.get("slot") == slot:
            text = pend["text"]
    # '(의뢰) 공문은 ○○로 보낼게요': 공문을 보내는 곳(의뢰 수신처)을 말한 마디다. 그 마디의 ○○는 기관(입소 장소)으로 읽지 않는다(2026-12-06).
    doc = re.search(rf"공문(?:은|는|을|를)?\s+(\S+?(?:\s\S+?)?)(?:으로|로|에게|에)\s*(?:의뢰|{_V_SEND}|요청)", text)
    if doc:
        items.append(it("/case/recipient_edu", doc.group(1)))
        text = text[:doc.start()]
    else:
        r = re.search(rf"(\S+(?:\s\S+)?)(?:으로|로|에|에게)\s*(?:의뢰|{_V_SEND}|요청)", text)
        if r and not re.search(r"교육대|부대|기관", r.group(1)):
            items.append(it("/case/recipient_edu", r.group(1)))
    place = _edu_place(_without_dt(text))
    if place:
        items.append(it("/case/edu_place", place))
    return items, [], follow, flags


def _read_edu_recipient(slot, q, case, text, st):
    it = _e()._it
    items: list[dict] = []
    items.append(it("/case/recipient_edu", shape("recipient_edu", text)))
    return items, [], None, []


def _read_result_summary(slot, q, case, text, st):
    it = _e()._it
    items: list[dict] = []
    items.append(it("/case/result_summary", shape("result_summary", text)))
    return items, [], None, []


def _read_remaining(slot, q, case, text, st):
    E = _e()
    it = E._it
    items: list[dict] = []
    items.append(it("/case/remaining_procedures", None, "explicitly_none") if E._short_no(text) else it("/case/remaining_procedures", shape("remaining_procedures", text)))
    return items, [], None, []


def _read_recipient_report(slot, q, case, text, st):
    from . import place as P  # noqa: PLC0415 — place가 이 모듈을 쓰므로 여기서 불러온다
    E = _e()
    it = E._it
    items: list[dict] = []
    pat = _TO_REPORT  # '직근 상급부대 법무실로 보내요'(여러 낱말)
    r = re.search(pat, text)
    if r and P.has_dt(r.group(1)):
        # 받는 곳과 서술어 사이에 날짜를 말한 꼴('연대 법무실로 2026년 12월 22일에 보고할 예정'): 날짜를 떼고 받는 곳을 읽고,
        # 그 날짜는 보고한(할) 날이므로 최종 결과보고일로 읽는다(2026-12-06, 받는 곳에 날짜가 붙어 버려지던 결함)
        r = re.search(pat, _without_dt(text))
        w = when.parse(text)
        if r and len(set(w.dates)) == 1 and "year" not in w.missing:
            items.append(it("/case/report_date", w.dates[0]))
    items.append(it("/case/recipient_report", r.group(1) if r else E.clean(text)))
    return items, [], None, []


def _resized(n: int, case: dict):
    """위원 수 질문 뒤에 위원 수를 다시 말함 → 위원을 더하거나 뺀다."""
    it = _e()._it
    items: list[dict] = []
    flags: list[str] = []
    # 위원 수 질문 뒤에 위원 수를 다시 말함('위원 수는 4명' — 제척 등으로 추가 임명, '위원을 3명으로 바꿔 줘' — 잘못 말한 수를 고침):
    # 위원을 더하거나 빼 의결기록 위원 표도 맞춘다(2026-12-05 더하기, 2026-12-07 빼기)
    have = len(case["members"])
    if not MEMBER_MIN <= n <= MEMBER_MAX:
        return [], [], C.ASK["members_range"].format(n=n), flags
    if n == have:
        return [], [], C.ASK["members_same"].format(n=n), flags
    if n < have:
        # 뒤에서부터, 자리만 있는 위원을 뺀다. 그 사람에 대해 적은 것(직위·성별·제척)이 있는 위원은 짐작해서 빼지 않는다
        plain = [mb for mb in reversed(case["members"]) if _plain_member(mb)][: have - n]
        if len(plain) < have - n:
            return [], [], C.ASK["members_fewer"].format(n=n, have=have), flags
        return [{"path": f"/members/{mb['id']}", "archive": True, "total": n} for mb in plain], [], None, flags
    for k in range(n - have):
        items += [it(f"/members/+{k + 1}/role", "위원"), it(f"/members/+{k + 1}/attendance", "출석"),
                  it(f"/members/+{k + 1}/recusal", "해당 없음")]
    return items, [], None, flags


@dataclass(frozen=True)
class Slot:
    """5~10단계 질문 하나에 딸린 것을 한 줄에 둔다(예전에는 읽기 분기·SLOTS·모름 표·날짜 표가 따로 있어 질문을 더할 때 빠뜨리기 쉬웠다)."""
    read: Callable  # 답을 읽는 함수
    unknown: tuple[str, ...] = ()  # '모르겠어요'라고 하면 '모름'으로 둘 사건 칸(비어 있으면 unknown()이 따로 다룬다)
    date: tuple[str, bool] | None = None  # 날짜만 받아 그대로 적는 질문: (사건 칸, 시각도 필요한가)
    date_only: bool = False  # 날짜만 받는 칸: 같은 날짜를 시각과 함께 다른 일시 칸에 넣었으면 그쪽만 남긴다(engine._drop_shadowed_date)


# 질문을 더하면 읽기 함수를 만들고 여기에 한 줄을 넣는다.
SPECS: dict[str, Slot] = {
    "committee": Slot(_read_committee, ("committee_name", "authority_title")),
    "referral_date": Slot(_read_referral_date, ("referral_date",), date_only=True),
    "hearing": Slot(_read_hearing),
    "directions": Slot(_read_directions, ("hearing_directions",)),
    "notice_special": Slot(_read_notice_special, ("notice_special",)),
    "notice_delivery": Slot(_read_notice_delivery),
    "attend_delivery": Slot(_read_notice_delivery),
    "members": Slot(_read_members),
    "gender": Slot(_read_gender),
    "recusal": Slot(_read_recusal),
    "held_at": Slot(_read_held_at, ("hearing_held_at",)),
    "participation": Slot(_read_participation, ("participation",)),
    "admission": Slot(_read_admission, ("fact_admission",)),
    "record": Slot(_read_record),
    "vote": Slot(_read_vote),
    "decision_result": Slot(_read_decision_result, ("decision_disposition",)),
    "legality": Slot(_read_legality),
    "deferral_reason": Slot(_read_deferral_reason, ("deferral_reason",)),
    "legality_reply": Slot(_read_legality_reply, ("legality_reply",)),
    "approval_reply": Slot(_read_legality_reply, ("approval_reply",)),
    "final": Slot(_read_final, ("authority_action", "action_date", "final_disposition")),
    "approval": Slot(_read_approval),
    "opinion_office": Slot(_read_opinion_office, ("opinion_office",)),
    "opinion": Slot(_read_opinion, ("opinion_summary",)),
    "warning_decision": Slot(_read_warning_decision, ("warning_decision", "warning_decision_date")),
    "warning_date": Slot(_read_warning_date, ("warning_date",)),
    "disposition_date": Slot(_read_disposition_date, ("disposition_date",), date_only=True),
    "delivery": Slot(_read_delivery),
    "victim_result": Slot(_read_victim_result),
    "order": Slot(_read_order, ("recipient_order",)),
    "edu": Slot(_read_edu, ("edu_planned_date",)),
    "edu_recipient": Slot(_read_edu_recipient, ("recipient_edu",)),
    "result_summary": Slot(_read_result_summary, ("result_summary",)),
    "remaining": Slot(_read_remaining, ("remaining_procedures",)),
    "recipient_report": Slot(_read_recipient_report, ("recipient_report",)),
    "victim_notice": Slot(_read_tracked_date, ("victim_notice_at",), date=("victim_notice_at", True)),
    "action_date": Slot(_read_tracked_date, ("action_date",), date=("action_date", False), date_only=True),
    "order_date": Slot(_read_tracked_date, ("order_date",), date=("order_date", False), date_only=True),
    "report_date": Slot(_read_tracked_date, ("report_date",), date=("report_date", False), date_only=True),
    "prenotice_date": Slot(_read_tracked_date, ("prenotice_date",), date=("prenotice_date", False)),
    "prenotice_received": Slot(_read_tracked_date, ("prenotice_received_date",), date=("prenotice_received_date", False)),
    "opinion_deadline": Slot(_read_tracked_date, ("opinion_deadline",), date=("opinion_deadline", False)),
}
SLOTS = frozenset(SPECS)


def answer(slot: str, q, case: dict, text: str, st: dict):
    if slot in ("vote", "decision_result", "final"):
        text = spoken_period(text)
    n = resize_count(text)
    if n is not None and slot in _STEP6_LATER and case.get("members"):
        return _resized(n, case)
    spec = SPECS.get(slot)
    return spec.read(slot, q, case, text, st) if spec else ([], [], None, [])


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
    for clause in re.split(r"[,.;]|그리고|이고(?=\s)|이며", text):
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
    for clause in re.split(r"[,.;]|그리고|이고(?=\s)|이며", text):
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
# 사용자 결정 2026-12-05(계산 방식은 2026-12-31, rules/deadlines): 개최 일시를 받으면 도달 기한을 안내하고, 지금 시각이나 실제 받은 일시가
# 기한을 넘으면 위반 소지를 알린다. 안내·경고만 하고 요건 충족 여부를 자동 판정하지 않는다(단서의 '부득이한 경우'는 담당자 판단).
NOTICE_SOURCES = ["DEC_MDD:제9조", "ADM_3084:제25조"]
_WATCH = ("/case/hearing_datetime", "/case/attend_received_at", "/case/notice_received_at")


def _now():
    from datetime import datetime  # noqa: PLC0415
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
    from ..rules import deadlines as DL  # noqa: PLC0415  기한 계산 하나(규칙·기한 표와 같은 기준)
    hearing, last = DL.hearing_at(case), DL.last_day(case)
    if not hearing:
        return None
    due = f"{last.year}. {last.month}. {last.day}."
    base = (f"개최 일시 {_show(hearing)} 기준으로 출석통지서는 {due}까지 심의대상자(또는 대리인)에게 도달되도록 해야 해요"
            f"(군인 징계령 제9조제1항, 훈령 제25조제1항). 개최일과 도달일을 빼고 그 사이에 온전한 3일을 두는 날짜예요(토요일·공휴일 포함). 요구 고지서도 함께 전달한다면 같은 때까지 전달해 두세요.")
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
                "text": f"{labels}를 받은 일시{when_txt}가 개최 일시 {_show(hearing)} 기준 도달 기한({due}까지)보다 늦어요. {law}{tail}"}
    now = _now()
    if "/case/hearing_datetime" in changed_paths and now.date() > last and not any(_cf(case, k) for k in ("attend_received_at",)):
        return {"level": "warning", "procedural": True, "highlight": ["군인 징계령 제9조제1항 위반 소지가 있어요."],
                "text": f"지금({_show(now)}) 기준으로 개최 일시 {_show(hearing)}까지 온전한 3일이 남지 않았어요. 출석통지서를 {due}까지 "
                        f"도달시킬 수 없어 군인 징계령 제9조제1항 위반 소지가 있어요. 개최 일시를 늦추는 것을 검토해 주세요." + tail}
    if "/case/hearing_datetime" in changed_paths:
        return {"level": "info", "text": base}
    return None
