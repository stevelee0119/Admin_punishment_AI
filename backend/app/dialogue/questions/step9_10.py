"""9단계(집행)·10단계(결과 정리)."""
from __future__ import annotations

import re

from .. import place as P
from .. import when
from ..engine_text import _it, _short_no, clean, formal
from ..late import _SAYS_DATE, _TO_ORDER, _TO_REPORT, _V_SEND, _edu_place, shape
from ..late_when import _resolve_dt, _without_dt
from .common_late import read_tracked_date
from ...domain import route
from ..cells import Question, rec, val
from .ask import _q
from .spec import Answer, AnswerCtx, QuestionSpec as Q


def read_order(c: AnswerCtx) -> Answer:
    text = c.text
    it = _it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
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
        items.append(it("/case/order_request_note", formal(rest)))
    return Answer(items, [], follow, flags)


def read_edu(c: AnswerCtx) -> Answer:
    slot, text, st = c.slot, c.text, c.st
    it = _it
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
    return Answer(items, [], follow, flags)


def read_edu_recipient(c: AnswerCtx) -> Answer:
    text = c.text
    it = _it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    # '교육대로 통보해요' → '교육대'(인사명령 통보처와 같은 서술어 꼴, 2026-12-13 실측)
    items.append(it("/case/recipient_edu", shape("recipient_edu", text)))
    return Answer(items, [], follow, flags)


def read_result_summary(c: AnswerCtx) -> Answer:
    text = c.text
    it = _it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    items.append(it("/case/result_summary", shape("result_summary", text)))
    return Answer(items, [], follow, flags)


def read_remaining(c: AnswerCtx) -> Answer:
    text = c.text
    it = _it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    items.append(it("/case/remaining_procedures", None, "explicitly_none") if _short_no(text) else it("/case/remaining_procedures", shape("remaining_procedures", text)))
    return Answer(items, [], follow, flags)


def read_recipient_report(c: AnswerCtx) -> Answer:
    text = c.text
    it = _it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    pat = _TO_REPORT  # '직근 상급부대 법무실로 보내요'(여러 낱말)
    r = re.search(pat, text)
    if r and P.has_dt(r.group(1)):
        # 받는 곳과 서술어 사이에 날짜를 말한 꼴('연대 법무실로 2026년 12월 22일에 보고할 예정'): 날짜를 떼고 받는 곳을 읽고,
        # 그 날짜는 보고한(할) 날이므로 최종 결과보고일로 읽는다(2026-12-06, 받는 곳에 날짜가 붙어 버려지던 결함)
        r = re.search(pat, _without_dt(text))
        w = when.parse(text)
        if r and len(set(w.dates)) == 1 and "year" not in w.missing:
            items.append(it("/case/report_date", w.dates[0]))
    items.append(it("/case/recipient_report", r.group(1) if r else clean(text)))
    return Answer(items, [], follow, flags)


def order_9(case: dict, state: dict) -> Question | None:
    """9단계: 인사명령 통보처 → 군기교육 의뢰 → 명령 발령일. 빈 칸만, 한 번에 하나."""
    cf = case["case_fields"]
    flags = set(state.get("flags", []))
    if route.warning_path(case):  # 징계의결불요구(서면경고) 경로: 위원회를 열지 않는다(2026-12-13, domain/route.py)
        return None  # 이 경로에는 이 단계의 질문이 없다
    if not rec(cf, "recipient_order"):
        return _q("order")
    if val(cf, "final_disposition") == "군기교육" and not rec(cf, "recipient_edu"):
        return _q("edu_recipient" if "edu" in flags or rec(cf, "edu_planned_date") else "edu")
    if not rec(cf, "order_date"):  # 입소 예정일 답이 발령일로 들어가지 않게 마지막에 묻는다
        return _q("order_date")
    return None


def order_10(case: dict, state: dict) -> Question | None:
    """10단계: 결과 요약 → 남은 절차 → 결과보고처 → 보고일. 빈 칸만, 한 번에 하나."""
    cf = case["case_fields"]
    if not rec(cf, "result_summary"):
        return _q("result_summary")
    if not rec(cf, "remaining_procedures"):
        return _q("remaining")
    if not rec(cf, "recipient_report"):
        return _q("recipient_report")
    if not rec(cf, "report_date"):
        return _q("report_date")
    return None


SPECS = (
    Q("order", steps=(9,), guide="s09_order", late=True, read=read_order, unknown=("recipient_order",)),
    Q("order_date", steps=(9,), late=True, date_only="order_date", read=read_tracked_date, unknown=("order_date",)),
    Q("edu", steps=(9,), guide="s09_edu", late=True, read=read_edu, unknown=("edu_planned_date",)),
    Q("edu_recipient", steps=(9,), late=True, read=read_edu_recipient, unknown=("recipient_edu",)),
    Q("remaining", steps=(10,), late=True, read=read_remaining, unknown=("remaining_procedures",)),
    Q("recipient_report", steps=(10,), late=True, read=read_recipient_report, unknown=("recipient_report",)),
    Q("report_date", steps=(10,), late=True, date_only="report_date", read=read_tracked_date, unknown=("report_date",)),
    Q("result_summary", steps=(10,), guide="s10_result", late=True, read=read_result_summary, unknown=("result_summary",)),
)
