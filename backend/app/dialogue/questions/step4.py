"""4단계(조사결과 보고): 달라진 점·확인서(비위 유형·형사처벌)·건의·징계권자 결정·집행 여건."""
from __future__ import annotations

import re

from ...inference.base import Candidate
from .. import cells as CL
from .. import copy as C
from .. import early as EY
from .. import shape as SH
from .. import when
from ..engine_base import _NO
from ..engine_ctx import _act
from ..read_base import _ap
from ..read_change import _change_items
from ..engine_slots import _OPEN_TYPE, _VIOLATION_FIX, _VT_WORD, _violation_types, authority_choice
from ..engine_text import _is_no, _it, _short_no, formal
from ...domain import route
from ..cells import Question, rec, val
from ..engine_slots import VT_LABEL
from .ask import _q
from .spec import Answer, AnswerCtx, QuestionSpec as Q


def read_change(c: AnswerCtx) -> Answer:
    case, text, st = c.case, c.text, c.st
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    items, follow = _change_items(case, text, st, flags)
    return Answer(items, cands, follow, flags)


def read_more_times(c: AnswerCtx) -> Answer:
    case, text, st = c.case, c.text, c.st
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    flags.append("more_times_done")
    aid2 = st.get("more_times_act")
    a2 = _act(case, aid2)
    w = when.parse("2000년 1월 1일 " + text)
    if a2 and w.time_text and w.time_text != "시간불상":
        first = (CL.val(a2["fields"], "time_text") or "").split(" ·")[0]
        items.append(_it(_ap(aid2, "time_text"), f"{first} · 그 외 {w.time_text}"))
    return Answer(items, cands, follow, flags)


def read_decision(c: AnswerCtx) -> Answer:
    text = c.text
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    # 담당자 건의(사용자 결정 2026-12-02): 징계의결요구 / 징계의결불요구 / 징계의결불요구(서면경고).
    # 징계권자의 결정은 묻지 않는다(출력한 보고서의 '징계권자의 조치'란에 징계권자가 직접 적음).
    warn = re.search(r"서면\s*경고|경고장|경고(?:로|만|를|도|\))", text)
    # '요구는 하지 않을게요'·'요구까지는 안 하려고요'처럼 '요구' 뒤에 조사가 끼어도 부정이면 불요구(2026-12-06)
    if re.search(r"필요\s*없|불\s*요구|요구\s*(?:까지)?(?:는|를|도)?\s*(?:하지\s*(?:않|말|못)|안\s*하|않)|안\s*하(?:기로|고|겠)|하지\s*않기로", text) or warn:
        items.append(_it("/case/referral_decision", "not_required"))
        neg_warn = re.search(r"경고\S*\s*(?:없이|는\s*(?:안|없|하지)|안|하지\s*않|말고)", text)
        items.append(_it("/case/warning_planned", "yes" if warn and not neg_warn else "no"))  # 세 가지 중 '불요구'만 고르면 경고 없음
    elif re.search(r"요구|넘기기로|올리기로", text):
        items.append(_it("/case/referral_decision", "request"))
    return Answer(items, cands, follow, flags)


def _criminal_items(cf: dict, text: str, status: str | None, fix: bool) -> list[dict]:
    """형사처벌·변상 칸. status: 그 낱말이 나온 마디에서 읽은 것(early.crime_status). 앞 답이 있으면 새 사실만 덧붙인다."""
    had = CL.rec(cf, "criminal_status") and not fix
    if status == "<unknown>":
        return [] if had else [_it("/case/criminal_status", None, "unknown")]
    crim = (status if status == "없음" else formal(status)) if status else "없음" if _NO.search(text) and not had else None
    if not had:
        return [_it("/case/criminal_status", crim)] if crim else []
    old = CL.val(cf, "criminal_status")
    if not crim or crim in ("없음", old):
        return []
    return [_it("/case/criminal_status", crim if old == "없음" else f"{old} {crim}")]


def read_violation(c: AnswerCtx) -> Answer:
    case, text = c.case, c.text
    cf = case["case_fields"]
    items: list[dict] = []
    # 한 번 받은 답은 '고쳐 달라'는 말이 없으면 지우지 않는다(2026-12-06 사용자 점검: '성폭력' 뒤 남은 질문에 '없어요' →
    # 비위 유형이 빈 값으로 돌아가던 오류). 뒤 답의 '없다'는 '앞 답 말고는 없다'로 읽고, 새 유형은 앞 답에 더한다.
    fix = bool(_VIOLATION_FIX.search(text))
    had_types = CL.rec(cf, "violation_types") and not fix
    old_types = list(CL.val(cf, "violation_types") or []) if had_types else []
    types = _violation_types(text)
    # 형사처벌·변상은 그 낱말이 나온 마디의 끝맺음으로 읽는다(2026-12-07): '유형 없고 … 합의금 물어준 건 있어요'를 '없음'으로,
    # '형사처벌·변상 둘 다 아직 확인 전이라 모릅니다'를 답 전체로 저장하던 결함
    status, type_part, type_unknown = EY.crime_status(text, _VT_WORD)
    # 유형을 '…로 볼지', '해당 여부'처럼 열린 물음으로 말하고 모른다고 하면 유형도 모름
    types_unknown = not had_types and ((type_unknown and not types) or (status == "<unknown>" and bool(_OPEN_TYPE.search(type_part))))
    fresh = [t for t in types if t not in old_types]
    if types_unknown:
        items.append(_it("/case/violation_types", None, "unknown"))
    elif fresh or not had_types:
        items.append(_it("/case/violation_types", old_types + fresh))
    return Answer(items + _criminal_items(cf, text, status, fix), [], None, [])


def read_execution(c: AnswerCtx) -> Answer:
    text = c.text
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    # 이미 끝난 일('교육은 이미 했어요')은 앞으로의 집행에 지장이 될 '예정된' 사정이 아니다: 그 마디는 빼고 읽는다(2026-12-07 감사)
    # 다가올 일을 가리키는 말('전역 신청을 이미 했어요', '…부터', '예정')이 있는 마디는 끝난 일로 보지 않는다
    left = [c for c in SH.clauses(text) if not SH.completed(c) or re.search(r"예정|신청|부터|까지|곧|앞으로|다음\s*(?:주|달)", c)]
    if not left:
        return Answer(items, cands, follow, flags)
    text = " ".join(left) if len(left) < len(SH.clauses(text)) else text
    # 사정을 말한 마디가 없고 모든 마디가 '없다'로 끝나면 지장 없음('예정된 휴가나 파견 없이 문제없습니다', 2026-12-07)
    if not EY.excepts(text) and (  # '○○ 말고는 없다'는 ○○이 사정이다
            _short_no(text) or (_is_no(text) and not re.search(r"\d|휴가|전역|파견|교육|입원|출장|훈련", text)) or EY.execution_clear(text)):
        items.append(_it("/case/execution_check", "ok"))
    else:
        items.append(_it("/case/execution_check", "issue"))
        items.append(_it("/case/leave_note" if "휴가" in text and not re.search(r"전역|파견|교육|입원|출장|훈련", text) else "/case/schedule_note", formal(text)))
    return Answer(items, cands, follow, flags)


def read_not_required_reason(c: AnswerCtx) -> Answer:
    text = c.text
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    if not SH.trails_off(text):  # 말끝을 흐린 혼잣말('이유라..')은 사유가 아니다(2026-12-10 D4)
        items.append(_it("/case/not_required_reason", formal(text)))
    return Answer(items, cands, follow, flags)


def read_warning(c: AnswerCtx) -> Answer:
    text = c.text
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    items.append(_it("/case/warning_planned", "no" if _is_no(text) else "yes"))
    return Answer(items, cands, follow, flags)


def read_authority_referral(c: AnswerCtx) -> Answer:
    text = c.text
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    # 징계권자의 최종 결정(2026-12-13 사용자 결정): 이 값이 있을 때만 단계가 바뀐다
    got = authority_choice(text)
    if got == "unknown":
        items.append(_it("/case/authority_referral", None, "unknown"))
        flags.append("authority_pending")
    elif got:
        items.append(_it("/case/authority_referral", got))
        # '서면경고 후 철회하기로 했어요'처럼 철회까지 말했으면 서면경고 철회도 함께 적는다(2026-12-14 사용자 지적).
        # 결정일은 7단계에서 묻는다(짐작하지 않음).
        if got == "warning" and re.search(r"철회|취소", text):
            items.append(_it("/case/warning_decision", "withdraw"))
    else:
        follow = C.ASK["authority_referral"]
    return Answer(items, cands, follow, flags)


def unknown_violation(q, case: dict, st: dict) -> tuple[list[dict], list[str]]:
    return [_it("/case/violation_types", None, "unknown"), _it("/case/criminal_status", None, "unknown")], []


def order(case: dict, state: dict) -> Question | None:
    """4단계: 달라진 점 → 건의 → (의결요구) 확인서·집행 여건 / (불요구) 사유·경고·징계권자 결정. 빈 칸만, 한 번에 하나."""
    cf = case["case_fields"]
    flags = set(state.get("flags", []))
    if not rec(cf, "allegation_change"):
        return _q("change")
    if "more_times" in flags and "more_times_done" not in flags:
        return _q("more_times")
    # 조사 의견은 묻지 않는다(2026-12-05 사용자 결정).
    if not rec(cf, "referral_decision"):
        return _q("decision")
    if route.requested(case):  # 건의가 의결요구이거나, 불요구 건의에도 징계권자가 의결요구로 결정했을 때(2026-12-13)
        if not (rec(cf, "violation_types") and rec(cf, "criminal_status")):
            # 한쪽만 들었으면 남은 것만 묻고 앞 답을 알려 준다(2026-12-06 사용자 점검: 같은 질문 반복)
            if rec(cf, "violation_types"):
                got = "·".join(VT_LABEL.get(t, t) for t in (val(cf, "violation_types") or [])) or "해당 없음"
                return _q("violation", C.VIOLATION_CRIMINAL.format(types=got))
            if rec(cf, "criminal_status"):
                return _q("violation", C.VIOLATION_TYPES_ONLY.format(crim=val(cf, "criminal_status")))
            return _q("violation")
        if not rec(cf, "execution_check"):  # 집행 여건 확인(2026-12-03 사용자 점검)
            return _q("execution")
        # '혐의사실을 확정할까요?'는 묻지 않는다(2026-12-13 사용자 의견): '다음 단계로 이동'할 때 그때까지의 혐의사실로 확정한다
        # (workflow/transitions). 말로 '확정해 줘'라고 하면 예전처럼 바로 확정한다(engine confirm_snapshot 처리 유지).
    if val(cf, "referral_decision") == "not_required" and not route.requested(case):
        if not rec(cf, "not_required_reason"):
            return _q("not_required_reason")
        if not rec(cf, "warning_planned"):
            return _q("warning")
        # 단계를 정하는 것은 징계권자의 최종 결정(2026-12-13 사용자 결정): 건의만으로는 단계를 바꾸지 않는다.
        if not rec(cf, "authority_referral"):
            return _q("authority_referral")
        # 경고장 칸(임무·앞으로의 근무자세)은 묻지 않는다: 처분사전통지서를 보내고 의견을 받은 뒤 경고장을 줄지 정하므로
        # 8단계(경고장 수여)에서 묻는다(2026-12-13 사용자 지적).
    return None


SPECS = (
    Q("change", one_field=True, own_fix=True, steps=(4,), why_from="s04_change", read=read_change, unknown=("allegation_change",)),
    Q("more_times", steps=(4,), read=read_more_times, unknown_flags=("more_times_done",)),  # 달라진 점에서 날짜를 여럿 말했을 때만
    Q("violation", steps=(4,), reread=9, read=read_violation, unknown=unknown_violation),
    Q("decision", one_field=True, steps=(4,), guide="s04_decision", reread=4, read=read_decision, unknown=("referral_decision",)),
    Q("authority_referral", steps=(4,), read=read_authority_referral, unknown=("authority_referral",)),
    Q("not_required_reason", one_field=True, steps=(4,), reread=5, read=read_not_required_reason, unknown=("not_required_reason",)),
    Q("warning", one_field=True, steps=(4,), reread=6, read=read_warning, unknown=("warning_planned",)),  # 건의가 불요구인데 경고 여부가 비어 있을 때만
    Q("execution", one_field=True, steps=(4,), guide="s04_schedule", reread=7, read=read_execution, unknown=("execution_check",)),
)
