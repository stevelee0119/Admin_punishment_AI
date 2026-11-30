"""5~10단계 답 해석(계획 6, 대본 docs/superpowers/specs/2026-11-30-대화대본-5-10단계-design.md).

engine._answer가 5~10단계 슬롯을 여기로 넘긴다. 반환은 engine과 같은 (items, cands, follow, flags).
- 날짜·시간은 연도·시간까지 받고, 빠지면 묻는다(연도 추정 없음). 저장 형식: 날짜 YYYY-MM-DD, 일시 YYYY-MM-DD HH:MM.
- 법적 판단(통지 기간 충족 등)은 하지 않는다.
"""
from __future__ import annotations

import re

from . import copy as C
from . import when

SLOTS = {"committee", "referral_date", "hearing", "directions", "notice_delivery", "attend_delivery", "notice_special"}
_YEAR = re.compile(r"(?<!\d)(\d{4})(?!\d)|(?<!\d)(\d{2})\s*년")
_HHMM = re.compile(r"(\d{2}):(\d{2})")


def _e():
    from . import engine  # noqa: PLC0415 — 같은 패키지의 공용 도우미(clean·formal·_it·_short_no)
    return engine


def _cf(case: dict, k: str):
    c = case["case_fields"].get(k) or {}
    return c.get("value") if c.get("knowledge_state") == "known" else None


def _resolve_dt(slot: str, text: str, st: dict, need_time: bool) -> tuple[str | None, str | None, str]:
    """반환: (값 또는 None, 되물을 질문 또는 None, 날짜를 읽은 원문). 연도·시간이 빠지면 pending에 남기고 묻는다."""
    pend = st.get("pending") or {}
    src = text
    if pend.get("slot") == slot and pend.get("need") == "dt_year":
        y = _YEAR.search(text)
        if not y:
            return None, C.ASK["year"], pend["text"]
        year = int(y.group(1)) if y.group(1) else 2000 + int(y.group(2))
        src = pend["text"]
        w = when.parse(src, prev_year=year)
        st.pop("pending", None)
    elif pend.get("slot") == slot and pend.get("need") == "dt_time":
        w2 = when.parse("2000년 1월 1일 " + text)
        st.pop("pending", None)
        m = _HHMM.search(w2.time_text or "")
        if not m:
            return None, C.ASK["time"], pend["text"]
        return f"{pend['date']} {m.group(1)}:{m.group(2)}", None, pend["text"]
    else:
        w = when.parse(text)
        if "year" in w.missing:
            st["pending"] = {"need": "dt_year", "slot": slot, "text": text, "extra": st.get("_extra")}
            return None, C.ASK["year"], text
    if not w.dates:
        return None, None, src
    d = w.dates[0]
    if not need_time:
        return d, None, src
    m = _HHMM.search(w.time_text or "")
    if not m:
        st["pending"] = {"need": "dt_time", "slot": slot, "text": src, "date": d, "extra": st.get("_extra") or pend.get("extra")}
        return None, C.ASK["time"], src
    return f"{d} {m.group(1)}:{m.group(2)}", None, src


def _without_dt(text: str) -> str:
    E = _e()
    t = E._DT_PHRASE.sub(" ", text)
    t = re.sub(r"(?<!\d)\d{4}\s*년\s*", " ", t)
    return E.clean(re.sub(r"\s+", " ", t).strip(" ,.")).strip(" ,")


def answer(slot: str, q, case: dict, text: str, st: dict):
    E = _e()
    it = E._it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    if slot == "committee":
        m = re.search(r"(\S*\s?\S*징계위원회)", text)
        if m:
            items.append(it("/case/committee_name", m.group(1).strip()))
        a = re.search(r"징계권자\S*\s*(?:은|는|이|가)?\s*(\S+?)(?:이에요|예요|이고|입니다|이요|요)?(?:[,.\s]|$)", text)
        if a:
            items.append(it("/case/authority_title", a.group(1)))
        if not items:
            items.append(it("/case/committee_name", E.clean(text)))
    elif slot == "referral_date":
        v, follow, _src = _resolve_dt(slot, text, st, need_time=False)
        if v:
            items.append(it("/case/referral_date", v))
    elif slot == "hearing":
        v, follow, src = _resolve_dt(slot, text, st, need_time=True)
        if v:
            items.append(it("/case/hearing_datetime", v))
            place = _without_dt(src)
            if place and not _cf(case, "hearing_place"):
                items.append(it("/case/hearing_place", place))
    elif slot == "directions":
        items.append(it("/case/hearing_directions", None, "explicitly_none") if E._short_no(text) else it("/case/hearing_directions", E.clean(text)))
    elif slot == "notice_special":
        items.append(it("/case/notice_special", None, "explicitly_none") if E._short_no(text) else it("/case/notice_special", E.formal(text)))
    elif slot in ("notice_delivery", "attend_delivery"):
        pend = st.get("pending") or {}
        extra = pend.get("extra") if pend.get("slot") == slot else None
        if extra:
            targets = extra["targets"]
        else:
            both = re.search(r"둘\s*다|모두|같이|함께|두\s*(?:개|문서|서류)", text)
            targets = ["notice", "attend"] if both else (["attend"] if "출석" in text else ["notice"] if "고지" in text else [slot.split("_")[0]])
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
