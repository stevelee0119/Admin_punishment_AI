"""7단계(징계권자 조치). 서면경고 경로는 제출 의견과 유지·철회."""
from __future__ import annotations

import re

from ...domain.casefields import case_value, final_kind
from .. import copy as C
from ..engine_text import _SHORT_YES, _bare, _is_no, _it, formal
from ..late import _DISP, _DISP_NAMED, _REQUESTED, _SAYS_DATE, _disp, deferral_limit_note
from ..late_when import _resolve_dt, _without_dt
from .common_late import read_tracked_date
from ...domain import route
from ..cells import Question, rec, val
from .ask import _q
from .spec import Answer, AnswerCtx, QuestionSpec as Q, ans


def read_legality(c: AnswerCtx) -> Answer:
    slot, text, st = c.slot, c.text, c.st
    items: list[dict] = []
    follow = None
    pend = st.get("pending") or {}
    if pend.get("slot") != slot and re.search(r"아직|안\s*했|못\s*했|하지\s*않|요청\s*전|준비\s*중", text) and not _SAYS_DATE.search(text):
        # '아직이요': 군기교육이라 심사 대상이지만 요청 전 — 요청일은 모름, 회신은 묻지 않는다(2026-12-13 실측)
        items += [_it("/case/legality_review", "applicable"), _it("/case/legality_requested_date", None, "unknown")]
    elif pend.get("slot") != slot and _is_no(text) and not re.search(r"요청|신청", text):
        items.append(_it("/case/legality_review", "not_applicable"))
    elif pend.get("slot") == slot or _SAYS_DATE.search(text) or _REQUESTED.search(text) or _SHORT_YES.fullmatch(_bare(text).strip()):
        items.append(_it("/case/legality_review", "applicable"))
        if pend.get("slot") == slot or _SAYS_DATE.search(text):
            v, follow, _src = _resolve_dt(slot, text, st, need_time=False)
            if v:
                items.append(_it("/case/legality_requested_date", v))
    return ans(items, follow)


def read_deferral_reason(c: AnswerCtx) -> Answer:
    # 별지 제14호 '4. 유예사유'(2026-12-06 사용자 요청)
    return ans([_it("/case/deferral_reason", formal(c.text))])


def read_reply(c: AnswerCtx) -> Answer:
    slot, text = c.slot, c.text
    items: list[dict] = []
    # '아직'은 회신 내용이 아니다(모름으로 두어 되풀이하지 않음, 2026-12-06 감사)
    if re.search(r"아직|안\s*왔|못\s*받|안\s*받|없(?:어|습니다|음)", text) and not re.search(r"승인|적법|\d", text):
        items.append(_it(f"/case/{slot}", None, "unknown"))
    else:
        items.append(_it(f"/case/{slot}", formal(text)))
    return ans(items)


def _legality_said(case: dict, text: str, st: dict) -> Answer | None:
    """조치 질문 차례에 말한 적법성심사 요청일·회신. 그런 말이 아니면 None."""
    has_action = re.search(r"확인|감경|유예|심사\s*청구", text)
    if re.search(r"적법성\s*심사\S*\s*(?:\S+\s+){0,4}\S*(?:요청|신청|의뢰)", text) \
            and not re.search(r"회신|의견|결과", text) and not has_action:
        # 적법성심사 요청일(2026-12-13 실측: 조치 일자로 읽던 결함)
        v, follow, _src = _resolve_dt("legality", text, st, need_time=False)
        return ans([_it("/case/legality_review", "applicable")] + ([_it("/case/legality_requested_date", v)] if v else []), follow)
    if re.search(r"적법성\s*심사\S*\s*(?:회신|의견|결과)", text) and not has_action:
        # 적법성심사 회신은 회신으로 적는다(날짜를 조치 일자로 읽지 않음, 2026-12-13 실측)
        more = [] if case_value(case, "legality_review") == "applicable" else [_it("/case/legality_review", "applicable")]
        return ans([_it("/case/legality_reply", formal(text))] + more)
    return None


def _action_said(text: str) -> str | None:
    """말한 징계권자 조치: 확인·감경·유예·심사청구."""
    no_cut = re.search(r"감경\S*\s*(?:안|않|없)", text)
    if re.search(r"심사\s*(?:\(재심사\)\s*)?청구|재심사", text):
        return "심사청구"
    if re.search(r"유예", text):
        return "유예"
    if re.search(r"감경|낮췄|줄였|가볍게", text) and not no_cut:
        return "감경"
    if re.search(r"확인|의결대로|의결한\s*대로|그대로|같아요|같습니다", text) or no_cut:
        return "확인"
    return None


def _action_date_items(slot: str, case: dict, text: str, st: dict) -> tuple[list[dict], str | None]:
    """조치 일자: 처분 기간('근신 10일')을 날짜로 읽지 않도록 처분 표현을 떼고 읽는다. 돌려줌: (항목, 되물을 말)."""
    v, follow, _src = _resolve_dt(slot, _DISP.sub(" ", text), st, need_time=False)
    if v:
        return [_it("/case/action_date", v)], None
    if not follow and re.search(r"아직|미정|안\s*했", text) and not case_value(case, "action_date"):
        return [_it("/case/action_date", None, "unknown")], None
    return [], follow or None


def _confirmed_items(case: dict, text: str) -> list[dict]:
    """확인: 의결 결과가 그대로 최종 처분이다."""
    dec, per = case_value(case, "decision_disposition"), case_value(case, "decision_period")
    items: list[dict] = []
    if case_value(case, "final_disposition"):
        return items
    if not dec and _DISP.search(text):
        # 6단계 의결 결과가 비어 있으면(예외 진행 등) '확인' = 의결대로이므로 말한 의결 처분을 의결 결과·최종 조치로 함께 적는다(2026-12-06 사용자 점검)
        m = list(_DISP.finditer(text))[-1]
        dec, per = _disp(m), (re.sub(r"\s+", "", m.group(2)) if m.group(2) else None)
        items.append(_it("/case/decision_disposition", dec))
        if per:
            items.append(_it("/case/decision_period", per))
    if dec:
        items.append(_it("/case/final_disposition", dec))
        if per:
            items.append(_it("/case/final_period", per))
        items.append(_it("/case/reduction", "none"))
    return items


def _reduced_items(case: dict, text: str) -> list[dict]:
    """감경: 감경한 처분(처분서용)과 사유."""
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
    items = [] if case_value(case, "reduction") else [_it("/case/reduction", "reduced")]
    if disp:
        items.append(_it("/case/final_disposition", disp))
        if period:
            items.append(_it("/case/final_period", period))
        rest = _DISP.sub(" ", _without_dt(text))
        if len(re.sub(r"[\s.,요이에로으]+|감경\S*", "", rest)) > 3 and not case_value(case, "reduction_reason"):
            items.append(_it("/case/reduction_reason", formal(text)))  # '표창 공적이 있어 근신 10일로 감경했어요'
    return items


def read_final(c: AnswerCtx) -> Answer:
    """징계권자 조치 내용(확인·감경·유예·심사청구)과 조치 일자(2026-12-05 사용자 지정). 의결기록 '(1) 조치'는 자필이라 채우지 않고
    징계(원심)사건기록 '조치 결과·일자'에 쓴다. 확인이면 의결 결과가 최종 처분, 감경이면 감경한 처분(처분서용)을 받는다."""
    case, text, st = c.case, c.text, c.st
    legality = _legality_said(case, text, st)
    if legality:
        return legality
    act, was = _action_said(text), case_value(case, "authority_action")
    items = [_it("/case/authority_action", act)] if act and act != was else []
    dated, follow = _action_date_items(c.slot, case, text, st)
    items += dated
    cur_act = act or was
    if cur_act == "확인":
        items += _confirmed_items(case, text)
    elif cur_act in ("심사청구", "유예") and not case_value(case, "final_disposition"):
        items.append(_it("/case/final_disposition", None, "unknown"))
    elif cur_act == "감경":
        items += _reduced_items(case, text)
    if act == "심사청구":
        st["after"] = "review_guide"
    if act == "유예" and act != was and deferral_limit_note(case):
        st["after"] = "deferral_limit"  # 유예 대상(장교·준사관·부사관의 근신·견책)이 아니면 조문과 함께 안내(막지 않음)
    return ans(items, follow or (None if items else C.ASK["final_action"]))


# 승인이 필요하다·요청했다는 말(짧은 '네' 포함)
_APPROVAL = re.compile(r"^\s*(?:네|예|응|넵|옙)(?![가-힣])|승인|건의|요청|신청|상신|올[려렸리]|보[내냈]|필요|했|맞")


def read_approval(c: AnswerCtx) -> Answer:
    slot, text, st = c.slot, c.text, c.st
    items: list[dict] = []
    follow = None
    pend = st.get("pending") or {}
    if pend.get("slot") != slot and _is_no(text) and not re.search(r"건의|보냈|요청", text):
        items.append(_it("/case/approval_needed", "no"))
    elif pend.get("slot") == slot or _SAYS_DATE.search(text) or _APPROVAL.search(_bare(text)):  # 승인과 무관한 말은 적지 않는다(2027-01-01)
        items.append(_it("/case/approval_needed", "yes"))
        if pend.get("slot") == slot or _SAYS_DATE.search(text):
            v, follow, _src = _resolve_dt(slot, text, st, need_time=False)
            if v:
                items.append(_it("/case/approval_request_date", v))
        r = re.search(r"(\S+?)(?:으로|로|에|에게)\s*(?:건의|보냈|요청)", text)
        if r:
            items.append(_it("/case/recipient_approval", r.group(1)))
    return ans(items, follow)


def read_opinion(c: AnswerCtx) -> Answer:
    text = c.text
    items: list[dict] = []
    # 처분사전통지에 대한 제출 의견(행정절차법 제27조) — 없으면 '의견 없음'(제27조④: 의견이 없는 것으로 봄)
    if re.search(r"(?:의견|아무\s*것|아무것)\S*\s*(?:없|안\s*냈|안\s*냄|내지\s*않|제출하지\s*않|미제출)", text) or _is_no(text):
        items.append(_it("/case/opinion_summary", "의견 없음"))
    else:
        items.append(_it("/case/opinion_summary", formal(text)))
    return ans(items)


def read_warning_decision(c: AnswerCtx) -> Answer:
    slot, case, text, st = c.slot, c.case, c.text, c.st
    items: list[dict] = []
    follow = None
    # 서면경고 유지·철회와 결정일(행정절차법 제27조의2①)
    dec = None
    if re.search(r"철회|취소|안\s*하기로|하지\s*않기로|주지\s*않|안\s*주|없던\s*일", text):
        dec = "withdraw"
    elif re.search(r"유지|그대로|하기로|주기로|수여|진행|경고(?:장)?\s*(?:한|할|해)", text):
        dec = "keep"
    if dec and dec != case_value(case, "warning_decision"):
        items.append(_it("/case/warning_decision", dec))
    v, f_dt, _src = _resolve_dt(slot, text, st, need_time=False)
    if v:
        items.append(_it("/case/warning_decision_date", v))
    elif f_dt and (dec or case_value(case, "warning_decision")):
        follow = f_dt
    elif re.search(r"아직|미정", text) and not case_value(case, "warning_decision_date"):
        items.append(_it("/case/warning_decision_date", None, "unknown"))
    if dec == "withdraw":
        st["after"] = "warning_withdrawn"
    if not items and not follow:
        follow = C.ASK["warning_decision"]
    return ans(items, follow)


def unknown_legality(q, case: dict, st: dict) -> tuple[list[dict], list[str]]:
    if (st.get("pending") or {}).get("slot") == q.slot:
        return [], []  # 요청한 것은 맞고 날짜의 연도만 모름: 요청일을 '모름'으로 적으면 '아직 요청 전'으로 읽히므로 빈칸으로 둔다
    return [_it("/case/legality_review", "unknown")], []


def unknown_approval(q, case: dict, st: dict) -> tuple[list[dict], list[str]]:
    if (st.get("pending") or {}).get("slot") == q.slot:  # 요청한 것은 맞고 날짜만 모름
        return [_it("/case/approval_request_date", None, "unknown")], []
    return [_it("/case/approval_needed", "unknown")], []


def _order_warning(cf: dict) -> Question | None:
    """서면경고 경로의 7단계: 제출 의견 → 서면경고 유지·철회와 결정일."""
    if not rec(cf, "opinion_summary"):
        return _q("opinion")
    if not rec(cf, "warning_decision") or not rec(cf, "warning_decision_date"):
        return _q("warning_decision", C.ASK["warning_decision_date"] if rec(cf, "warning_decision") else None)
    return None


def _legality_lead(cf: dict) -> str:
    """군기교육: 적법성심사 의견 회신 → 그에 따른 조치 순서를 안내하는 앞말(2026-12-13 사용자 요청)."""
    lr = val(cf, "legality_review")
    not_yet = rec(cf, "legality_requested_date") and not val(cf, "legality_requested_date")
    if lr not in ("applicable", "not_applicable") or (lr == "applicable" and not_yet):
        return C.LEGALITY_NOT_REQUESTED
    return C.LEGALITY_BEFORE_ACTION if lr == "applicable" and not val(cf, "legality_reply") else ""


def _order_legality(cf: dict) -> Question | None:
    """적법성심사 요청·회신(군기교육으로 의결한 사건)."""
    if not rec(cf, "legality_review"):
        return _q("legality")
    if val(cf, "legality_review") == "applicable" and not rec(cf, "legality_reply") \
            and not (rec(cf, "legality_requested_date") and not val(cf, "legality_requested_date")):  # 요청 전('아직')이면 회신을 묻지 않음
        return _q("legality_reply")
    return None


def _order_approval(cf: dict) -> Question | None:
    """강등 승인. 승인 회신은 규칙 P07_APPROVAL이 확인하는 값이라 묻지 않으면 강등 사건은 늘 '회신 없음'으로 막혔다(2026-12-06 감사)."""
    if not rec(cf, "approval_needed"):
        return _q("approval")
    if val(cf, "approval_needed") == "yes" and not rec(cf, "approval_reply"):
        return _q("approval_reply")
    return None


def unknown_final(q, case: dict, st: dict) -> tuple[list[dict], list[str]]:
    keys = [k for k in ("authority_action", "action_date", "final_disposition") if not case_value(case, k)]
    # '확인'한 처분을 모름(의결 결과가 없는 사건): 처분은 값이 있어야 묻기를 마치므로 물었다는 표시를 남긴다(끝없이 되묻지 않게)
    return [_it(f"/case/{k}", None, "unknown") for k in keys], ["final_unknown"] if case_value(case, "authority_action") else []


def order(case: dict, state: dict) -> Question | None:
    """7단계: 적법성심사(군기교육) → 징계권자 조치·일자 → 감경·유예 사유 → 승인(강등). 빈 칸만, 한 번에 하나."""
    cf = case["case_fields"]
    if route.warning_path(case):  # 징계의결불요구(서면경고) 경로: 위원회를 열지 않는다(2026-12-13, domain/route.py)
        return _order_warning(cf)
    # 사용자 결정(2026-12-02): 적법성심사는 군기교육일 때만(훈령 제42조①, 군인사법 제59조의2③),
    # 승인은 강등일 때만(군인사법 제58조③). 기준은 최종 조치(감경 뒤 처분), 정하기 전이면 의결 결과.
    disp = final_kind(case)
    if disp == "군기교육" and (q := _order_legality(cf)):
        return q
    # 징계권자 조치 내용(확인·감경·유예·심사청구)과 일자를 한 질문으로 받는다(2026-12-05 사용자 지정).
    # 의결기록 '(1) 조치'는 징계권자 자필이라 채우지 않고, 징계(원심)사건기록 '조치 결과·일자'와 기한·확인사항 표에 쓴다.
    act, adate = rec(cf, "authority_action"), rec(cf, "action_date")
    if not act or not adate:
        text = C.ASK["final_date"] if act and not adate else (C.ASK["final_action"] if adate and not act else C.ASK["final"])
        if disp == "군기교육" and not act:
            text = _legality_lead(cf) + text
        return _q("final", text)
    if val(cf, "authority_action") == "확인" and not val(cf, "final_disposition") and "final_unknown" not in state.get("flags", []):
        return _q("final", C.ASK["final_confirmed"])  # 6단계 의결 결과가 비어 있으면 '확인'의 처분을 알 수 없다
    if val(cf, "authority_action") == "감경" and not rec(cf, "final_disposition"):
        return _q("final", C.ASK["final_reduced"])  # 처분서에 들어갈 감경한 처분
    if val(cf, "authority_action") == "유예" and not rec(cf, "deferral_reason"):
        return _q("deferral_reason")  # 별지 제14호 징계유예 통지서 '4. 유예사유'(훈령 제46조①, 2026-12-06 사용자 요청)
    return _order_approval(cf) if final_kind(case) == "강등" else None


SPECS = (
    Q("legality", steps=(7,), guide="s07_legality", late=True, read=read_legality, unknown=unknown_legality, topic="적법성심사 요청"),
    Q("legality_reply", steps=(7,), late=True, read=read_reply, unknown=("legality_reply",)),
    Q("final", steps=(7,), guide="s07_final", late=True, period_words=True, read=read_final, unknown=unknown_final),
    Q("action_date", asked=False, late=True, date_only="action_date", read=read_tracked_date, unknown=("action_date",)),  # 7단계 조치 질문(final)이 일자를 함께 받으면서 따로 묻지 않는다(2026-12-05)
    Q("approval", steps=(7,), guide="s07_approval", late=True, read=read_approval, unknown=unknown_approval, topic="승인 요청"),
    Q("approval_reply", steps=(7,), guide="s07_approval", late=True, read=read_reply, unknown=("approval_reply",)),
    Q("deferral_reason", steps=(7,), late=True, read=read_deferral_reason, unknown=("deferral_reason",)),
    Q("opinion", steps=(7,), advice="w07_opinion", late=True, read=read_opinion, unknown=("opinion_summary",)),
    Q("warning_decision", steps=(7,), late=True, read=read_warning_decision, unknown=("warning_decision", "warning_decision_date")),
)
