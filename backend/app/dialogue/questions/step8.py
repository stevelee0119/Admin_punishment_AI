"""8단계(처분·교부). 서면경고 경로는 경고장."""
from __future__ import annotations

import re

from ...inference.base import Candidate
from ..engine_text import _it, _short_no, clean, formal
from ..late_when import _cf, _resolve_dt
from ..late import _clauses
from ...domain import route
from .. import copy as C
from ..cells import Question, rec, val
from .ask import _ga, _q
from .spec import Answer, AnswerCtx, QuestionSpec as Q
from ..late import UNDELIVERED


def read_warning_date(c: AnswerCtx) -> Answer:
    slot, case, text, st = c.slot, c.case, c.text, c.st
    it = _it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    # 경고장 날짜와 ①란 일련번호(훈령 제21조③: 수여일 순서). 번호('제3호')는 날짜로 읽지 않게 떼고 읽는다
    num = re.search(r"(?:제\s*)?(\d{1,4})\s*호", text)
    if num and not _cf(case, "warning_serial"):
        items.append(it("/case/warning_serial", num.group(1)))
    rest = text[:num.start()] + " " + text[num.end():] if num else text
    v, follow, _src = _resolve_dt(slot, rest, st, need_time=False)
    if v:
        items.append(it("/case/warning_date", v))
    return Answer(items, [], follow, flags)


def read_disposition_date(c: AnswerCtx) -> Answer:
    slot, text, st = c.slot, c.text, c.st
    it = _it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    v, follow, _src = _resolve_dt(slot, text, st, need_time=False)
    if v:
        items.append(it("/case/disposition_date", v))
    return Answer(items, [], follow, flags)


def read_delivery(c: AnswerCtx) -> Answer:
    slot, text, st = c.slot, c.text, c.st
    it = _it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    pend = st.get("pending") or {}
    if pend.get("slot") != slot and re.search(r"아직|예정", text):
        items.append(it("/case/delivery_status", "not_yet"))
    elif pend.get("slot") != slot and UNDELIVERED.search(text):
        items += [it("/case/delivery_status", "undeliverable"), it("/case/undeliverable_reason", formal(text))]
    else:
        v, follow, _src = _resolve_dt(slot, text, st, need_time=True)
        if v:
            items += [it("/case/delivery_status", "delivered"), it("/case/delivered_at", v)]
    return Answer(items, [], follow, flags)


def read_victim_result(c: AnswerCtx) -> Answer:
    case, text, st = c.case, c.text, c.st
    it = _it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    flags.append("victim_result")
    victims = [p_ for p_ in case["parties"] if (p_["fields"].get("relation") or {}).get("value") == "피해자"]
    cls = _clauses(text)

    def wants(t_: str) -> str:
        return "no" if re.search(r"원하지\s*않|안\s*원|싫|거부|필요\s*없", t_) or (_short_no(t_) and not re.search(r"원했|원한|요청", t_)) else "yes"
    for p_ in victims:
        al = (p_["fields"].get("alias") or {}).get("value") or ""
        mine = [c_ for c_ in cls if al and al in c_]
        v = wants(mine[0] if mine else text)
        if (p_["fields"].get("result_notice") or {}).get("value") != v:  # 3단계 값과 같으면 다시 적지 않는다
            items.append(it(f"/parties/{p_['id']}/result_notice", v))
    if victims and not items:
        st["after"] = "victim_kept"
    return Answer(items, [], follow, flags)


def unknown_delivery(q, case: dict, st: dict) -> tuple[list[dict], list[str]]:
    slot = q.slot
    it = _it
    pend = st.get("pending") or {}
    if pend.get("slot") == slot:
        return [it("/case/delivery_status", "delivered"), it("/case/delivered_at", None, "unknown")], []
    return [it("/case/delivery_status", None, "unknown")], []


def read_subject_duty(c: AnswerCtx) -> Answer:
    text = c.text
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    items.append(_it("/case/subject_duty", clean(text)))
    return Answer(items, cands, follow, flags)


def read_future_attitude(c: AnswerCtx) -> Answer:
    text = c.text
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    items.append(_it("/case/future_attitude", None, "explicitly_none") if _short_no(text) else _it("/case/future_attitude", formal(text)))
    return Answer(items, cands, follow, flags)


def _order_warning(cf: dict) -> Question | None:
    """서면경고 경로의 8단계: 유지했을 때만 경고장 칸(임무·근무자세·수여일)."""
    if val(cf, "warning_decision") != "withdraw":
        if not rec(cf, "subject_duty"):
            return _q("subject_duty")
        if not rec(cf, "future_attitude"):
            return _q("future_attitude")
        if not rec(cf, "warning_date"):
            return _q("warning_date")
        return None
    return None


def order(case: dict, state: dict) -> Question | None:
    """8단계: 처분일 → 처분서 교부 → 피해자 결과 통보. 빈 칸만, 한 번에 하나."""
    cf = case["case_fields"]
    flags = set(state.get("flags", []))
    if route.warning_path(case):  # 징계의결불요구(서면경고) 경로: 위원회를 열지 않는다(2026-12-13, domain/route.py)
        return _order_warning(cf)
    if not rec(cf, "disposition_date"):
        return _q("disposition_date")
    if not rec(cf, "delivery_status"):
        return _q("delivery")
    victims = [p for p in case["parties"] if val(p["fields"], "relation") == "피해자"]
    if victims and "victim_result" not in flags:
        if all(val(p["fields"], "result_notice") == "yes" for p in victims):  # 3단계에서 원했으면 확인만(대본 §5)
            who = "·".join(val(p["fields"], "alias") or "피해자" for p in victims)
            return _q("victim_result", C.ASK["victim_result_confirm"].format(who=who, ga=_ga(who)))
        return _q("victim_result")  # 원하지 않았거나 모르면 다시 묻고 기록
    return None


SPECS = (
    Q("disposition_date", steps=(8,), date_only="disposition_date", late=True, read=read_disposition_date, unknown=("disposition_date",)),
    Q("delivery", steps=(8,), guide="s08_delivery", late=True, read=read_delivery, unknown=unknown_delivery),
    Q("victim_result", steps=(8,), guide="s08_victim", late=True, read=read_victim_result, unknown_flags=("victim_result",)),
    Q("subject_duty", one_field=True, steps=(8,), advice="w08_warning", read=read_subject_duty, unknown=("subject_duty",)),
    Q("future_attitude", one_field=True, steps=(8,), read=read_future_attitude, unknown=("future_attitude",)),
    Q("warning_date", steps=(8,), late=True, read=read_warning_date, unknown=("warning_date",)),
)
