"""5~10단계 답 해석(계획 6, 대본 docs/superpowers/specs/2026-11-30-대화대본-5-10단계-design.md).

engine._answer가 5~10단계 슬롯을 여기로 넘긴다. 반환은 engine과 같은 (items, cands, follow, flags).
- 날짜·시간은 연도·시간까지 받고, 빠지면 묻는다(연도 추정 없음). 저장 형식: 날짜 YYYY-MM-DD, 일시 YYYY-MM-DD HH:MM.
- 법적 판단(통지 기간 충족 등)은 하지 않는다.
"""
from __future__ import annotations

import re

from . import copy as C
from . import when

SLOTS = {"committee", "referral_date", "hearing", "directions", "notice_delivery", "attend_delivery", "notice_special",
         "members", "recusal", "held_at", "participation", "admission", "record", "vote", "decision_result",
         "legality", "legality_reply", "final", "reduction", "approval",
         "disposition_date", "delivery", "victim_result", "order", "edu", "result_summary", "remaining", "recipient_report"}
DISPOSITIONS = ("강등", "군기교육", "감봉", "휴가단축", "근신", "견책", "불문", "징계하지 않음")
_DISP = re.compile(r"(강등|군기교육|감봉|휴가단축|근신|견책|불문|징계하지\s*않(?:음|기로|는))\s*(\d+\s*(?:일|개월|월|계급))?")
_VOTE = re.compile(_DISP.pattern + r"\s*(\d+)\s*표")
_RANKS = ("이병", "일병", "상병", "병장", "하사", "중사", "상사", "원사", "준위", "소위", "중위", "대위", "소령", "중령", "대령",
          "준장", "소장", "중장", "대장")
_POSITION_END = re.compile(r"(?:장|관|사|원|담당|참모|위원)$")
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


def _disp(m) -> str:
    return "징계하지 않음" if m.group(1).startswith("징계하지") else m.group(1)


def _members(text: str) -> tuple[list[dict], bool]:
    """'위원장은 부대대장 중령, 위원은 작전과장 소령, …, 군수과장은 불참했어요' → 사람별 {role, position, rank, attendance}.
    이름으로 보이는 말(직위 끝말이 아닌 2~4글자 + 계급)이 있으면 (빈 목록, True)."""
    absent = {re.sub(r"(?:은|는|이|가)$", "", m.group(1)) for m in re.finditer(r"(\S+?)\s*(?:불참|결석|참석\s*못|참석하지\s*않)", text)}
    body = re.split(r"(?<=[.요])\s+(?=\S+\s*(?:은|는|이|가)?\s*(?:불참|결석|참석))", text)[0]
    out, role = [], "위원"
    for seg in re.split(r"\s*[,，]\s*|\s*(?:이고|이며|그리고)\s+", body):
        seg = seg.strip(" .")
        if not seg:
            continue
        m = re.match(r"^(위원장|위원)\s*(?:은|는|이|가|으로|로)?\s*", seg)
        if m:
            role = m.group(1)
            seg = seg[m.end():]
        seg = re.sub(r"(?:이에요|예요|이요|요|입니다)$", "", seg).strip()
        toks = seg.split()
        if not toks:
            continue
        rank = toks[-1] if toks[-1] in _RANKS and len(toks) >= 2 else None
        pos = " ".join(toks[:-1] if rank else toks)
        if rank and not _POSITION_END.search(pos) and re.fullmatch(r"[가-힣]{2,4}", pos):
            return [], True  # 이름으로 보임
        out.append({"role": role, "position": pos, "rank": rank, "attendance": "불참" if pos in absent else "출석"})
        if role == "위원장":
            role = "위원"
    return out, False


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
    elif slot == "members":
        ms, named = _members(text)
        if named:
            follow = C.ASK["members_no_name"]
        for i, m in enumerate(ms, start=1):
            items += [it(f"/members/+{i}/role", m["role"]), it(f"/members/+{i}/position", m["position"]),
                      it(f"/members/+{i}/attendance", m["attendance"])]
            if m["rank"]:
                items.append(it(f"/members/+{i}/rank", m["rank"]))
    elif slot == "recusal":
        flags.append("recusal")
        hit = {}
        for m in re.finditer(r"(\S+?)(?:은|는|이|가)?\s*(제척|기피|회피)", text):
            hit[re.sub(r"(?:은|는|이|가)$", "", m.group(1))] = m.group(2)
        for mb in case["members"]:
            pos = (mb["fields"].get("position") or {}).get("value")
            items.append(it(f"/members/{mb['id']}/recusal", hit.get(pos, "해당 없음") if hit or E._is_no(text) else "확인 필요"))
    elif slot == "held_at":
        v, follow, _src = _resolve_dt(slot, text, st, need_time=True)
        if v:
            items.append(it("/case/hearing_held_at", v))
    elif slot == "participation":
        items.append(it("/case/participation", E.formal(text)))
    elif slot == "admission":
        items.append(it("/case/fact_admission", E.formal(text)))
    elif slot == "record":
        flags.append("record")
        if not E._short_no(text):
            items.append(it("/case/main_qa", E.formal(text)))
    elif slot == "vote":
        for i, m in enumerate(_VOTE.finditer(text), start=1):
            items += [it(f"/votes/+{i}/disposition", _disp(m)), it(f"/votes/+{i}/count", str(int(m.group(3))))]
            if m.group(2):
                items.append(it(f"/votes/+{i}/period", re.sub(r"\s+", "", m.group(2))))
        if items:
            st["after"] = "tally"  # 반영 뒤 참고 집계를 보여 준다(engine)
    elif slot == "decision_result":
        m = _DISP.search(text)
        if m:
            items.append(it("/case/decision_disposition", _disp(m)))
            if m.group(2):
                items.append(it("/case/decision_period", re.sub(r"\s+", "", m.group(2))))
    elif slot == "legality":
        pend = st.get("pending") or {}
        if pend.get("slot") != slot and E._is_no(text) and not re.search(r"요청|신청", text):
            items.append(it("/case/legality_review", "not_applicable"))
        else:
            items.append(it("/case/legality_review", "applicable"))
            if pend.get("slot") == slot or re.search(r"\d+\s*월|\d+\s*일", text):
                v, follow, _src = _resolve_dt(slot, text, st, need_time=False)
                if v:
                    items.append(it("/case/legality_requested_date", v))
    elif slot == "legality_reply":
        items.append(it("/case/legality_reply", E.formal(text)))
    elif slot == "final":
        dec, per = _cf(case, "decision_disposition"), _cf(case, "decision_period")
        m = _DISP.search(text)
        if m:
            disp, period = _disp(m), (re.sub(r"\s+", "", m.group(2)) if m.group(2) else None)
        elif re.search(r"의결대로|의결한\s*대로|그대로|같아요|같습니다", text) and dec:
            disp, period = dec, per
        else:
            disp = period = None
        if disp:
            items.append(it("/case/final_disposition", disp))
            if period:
                items.append(it("/case/final_period", period))
            if dec and disp == dec and (period or None) == (per or None):
                items.append(it("/case/reduction", "none"))
    elif slot == "reduction":
        if re.search(r"감경|낮췄|줄였|가볍게", text) and not re.search(r"감경\S*\s*(?:안|않|없)", text):
            items += [it("/case/reduction", "reduced"), it("/case/reduction_reason", E.formal(text))]
        else:
            items.append(it("/case/reduction", "none"))
    elif slot == "approval":
        pend = st.get("pending") or {}
        if pend.get("slot") != slot and E._is_no(text) and not re.search(r"건의|보냈|요청", text):
            items.append(it("/case/approval_needed", "no"))
        else:
            items.append(it("/case/approval_needed", "yes"))
            if pend.get("slot") == slot or re.search(r"\d+\s*월|\d+\s*일", text):
                v, follow, _src = _resolve_dt(slot, text, st, need_time=False)
                if v:
                    items.append(it("/case/approval_request_date", v))
            r = re.search(r"(\S+?)(?:으로|로|에|에게)\s*(?:건의|보냈|요청)", text)
            if r:
                items.append(it("/case/recipient_approval", r.group(1)))
    elif slot == "disposition_date":
        v, follow, _src = _resolve_dt(slot, text, st, need_time=False)
        if v:
            items.append(it("/case/disposition_date", v))
    elif slot == "delivery":
        pend = st.get("pending") or {}
        if pend.get("slot") != slot and re.search(r"아직|예정", text):
            items.append(it("/case/delivery_status", "not_yet"))
        elif pend.get("slot") != slot and re.search(r"거부|주소\s*불명|전하지\s*못|전달\s*(?:불가|못)|연락\s*(?:두절|안\s*돼)", text):
            items += [it("/case/delivery_status", "undeliverable"), it("/case/undeliverable_reason", E.formal(text))]
        else:
            v, follow, _src = _resolve_dt(slot, text, st, need_time=True)
            if v:
                items += [it("/case/delivery_status", "delivered"), it("/case/delivered_at", v)]
    elif slot == "victim_result":
        flags.append("victim_result")
        no = E._is_no(text) and not re.search(r"원했|원한|요청했", text)
        for p_ in case["parties"]:
            if (p_["fields"].get("relation") or {}).get("value") == "피해자":
                items.append(it(f"/parties/{p_['id']}/result_notice", "no" if no else "yes"))
    elif slot == "order":
        r = re.search(r"(\S+?)(?:으로|로|에|에게)\s*(?:통보|보내|요청|알려)", text)
        items.append(it("/case/recipient_order", r.group(1) if r else E.clean(text)))
        rest = text[r.end():].strip(" ,.") if r else ""
        if len(rest) > 4:
            items.append(it("/case/order_request_note", E.formal(rest)))
    elif slot == "edu":
        pend = st.get("pending") or {}
        if pend.get("slot") == slot or re.search(r"\d+\s*월|\d+\s*일", text):
            v, follow, _src = _resolve_dt(slot, text, st, need_time=False)
            if v:
                items.append(it("/case/edu_planned_date", v))
            if pend.get("slot") == slot:
                text = pend["text"]
        r = re.search(r"(\S+?)(?:으로|로|에|에게)\s*(?:의뢰|보내|요청)", text)
        if r:
            items.append(it("/case/recipient_edu", r.group(1)))
        pl = re.search(r"(\S+(?:교육대|부대|기관))", text)
        if pl:
            items.append(it("/case/edu_place", pl.group(1)))
    elif slot == "result_summary":
        items.append(it("/case/result_summary", E.formal(text)))
    elif slot == "remaining":
        items.append(it("/case/remaining_procedures", None, "explicitly_none") if E._short_no(text) else it("/case/remaining_procedures", E.formal(text)))
    elif slot == "recipient_report":
        r = re.search(r"(\S+?)(?:으로|로|에|에게|께)\s*(?:보고|보내|올려)", text)
        items.append(it("/case/recipient_report", r.group(1) if r else E.clean(text)))
    return items, [], follow, flags
