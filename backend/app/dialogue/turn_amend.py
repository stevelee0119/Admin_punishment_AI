"""이미 답한 항목을 고쳐 말한 마디를 반영하고 알린다(2027-01-01). 무엇을 무엇으로 고치는지는 amend가 읽는다."""
from __future__ import annotations

import re

from ..retrieval import knowledge
from ..services import allegation as A_
from . import amend as AM, apply as A, cells, copy as C, late_when, place as P, questions as QS
from .amend_prose import prose
from .engine_base import _fresh, _save
from .engine_msgs import _HIDE, _ack
from .engine_text import _it
from .turn_gap import sentence_gap
from .turn_send import _applied_msg, _current, _msg, _question_msg
from .turn_state import _Turn, _notice


def _topic_josa(text: str) -> str:
    """안내 글의 '은(는)·을(를)'을 앞 낱말에 맞춘다."""
    text = re.sub(r"(\S+?)을\(를\)", lambda m: A_.josa(m.group(1), "을/를"), text)
    text = re.sub(r"(\S)’\(이\)라고", lambda m: m.group(1) + "’" + ("이라고" if A_.josa(m.group(1), "이/가").endswith("이") else "라고"), text)
    text = re.sub(r"(\S)’\(으\)로", lambda m: m.group(1) + "’" + A_.josa(m.group(1), "으로/로")[1:], text)
    return re.sub(r"(\S+?)([’\"]?)은\(는\)", lambda m: m.group(1) + m.group(2) + A_.josa(m.group(1), "은/는")[len(m.group(1)):], text)


def _write(tn: _Turn, am: AM.Amend, source: str) -> None:
    """고친 값을 사건 정보에 넣고 반영 알림과 그에 딸린 안내(도달 기한·확정본)를 붙인다."""
    fresh_snap = bool(tn.case.get("allegation_snapshot") and tn.case["allegation_snapshot"]["is_current"])
    if tn.step == 4 and cells.rec(tn.case["case_fields"], "allegation_change") and any(i["path"].startswith("/acts/") for i in am.items):
        am.items.append(_it("/case/allegation_change", "changed"))  # 4단계에서 혐의사실을 고쳐 말함: 달라진 점이 있는 것이다
    res = A.apply_values(tn.db, tn.case, am.items, tn.u["id"], source=source)
    tn.case = _fresh(tn.db, tn.case["id"])
    fixed = [c for c in res.changes if c["old"] not in (None, "") and c["old"] != c["new"] and not c["path"].endswith(_HIDE + ("/date_text",))]
    tn.out.append(_applied_msg(tn.db, tn.case, tn.step, _ack(res.changes, fixed, tn.st, cells.material_date_names(tn.case)), res.changes, tn.u, tn.rid))
    tn.out += sentence_gap(tn.db, tn.case, tn.step, tn.st, res, tn.rid, ask=not (am.rest.strip() or am.ask))
    npn = late_when.notice_period_note(tn.case, {c["path"] for c in res.changes})
    if npn:
        tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {**npn, "sources": knowledge.get_articles(tn.db, late_when.NOTICE_SOURCES)}, tn.rid))
    if fresh_snap and not tn.case["allegation_snapshot"]["is_current"]:
        _notice(tn, C.SNAPSHOT_STALE, level="warning")


def _ask_or_resume(tn: _Turn, am: AM.Amend) -> bool:
    """고칠 것을 되묻거나, 남은 말을 지금 질문의 답으로 넘기거나, 하던 질문을 다시 보인다. 돌려줌: 이 턴을 끝냈는가."""
    ask, rest = am.ask, am.rest.strip()
    if ask and not (rest and "cands" not in ask):  # 새 값을 묻는 말 뒤에 다른 질문이 이어지면 그 답을 새 값으로 받지 않는다(번호 고르기만 이어 받음)
        tn.st["amend"] = {k: v for k, v in ask.items() if k != "text"}  # 비었으면 다음 말은 항목 이름으로 다시 읽는다
    if rest:
        tn.text = am.rest
        if ask:
            _notice(tn, _topic_josa(ask["text"]) + ("" if "cands" in ask or not ask.get("target") else C.AMEND_BY_NAME))
        return False
    if ask:
        tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "question", {"slot": "amend", "text": _topic_josa(ask["text"])}, tn.rid))
    else:
        nq = _current(tn.case, tn.step, tn.st)
        if nq:
            tn.out.append(_question_msg(tn.db, tn.case, tn.step, nq, tn.rid, lead=C.BACK_TO))
    _save(tn.db, tn.case["id"], tn.step, tn.st)
    return True


def _turn_amend(tn: _Turn):
    """이미 답한 항목을 항목 이름으로 다시 말한 마디를 먼저 떼어 고친다(모든 단계 공통). 남은 말이 없으면 이 턴을 끝낸다."""
    cur = _current(tn.case, tn.step, tn.st)
    if cur is not None and QS.of(cur.slot).new_act:
        tn.text = prose(tn.text) or tn.text  # 개조식('일시: … 장소: …')으로 적은 비위사실은 한 문장으로 이어 읽는다
    told_which = AM.answer(tn.case, tn.step, tn.st, tn.text, tn.extractor, cur)  # 어느 것을 고칠지 되물은 것의 답
    am = told_which or AM.take(tn.case, tn.step, tn.st, cur, tn.text, tn.extractor, tn.fixer)
    if not am:
        tn.text = am.rest or tn.text
        return None
    if am.items:
        _write(tn, am, "confirm" if told_which else A.said())
    if am.placed:
        _notice(tn, P.note(P.Placement(placed=am.placed)))
    told = [C.AMEND_SAME.format(label=x) for x in am.same] + am.notes
    if told:
        _notice(tn, _topic_josa(" ".join(told)))
    return tn.out if _ask_or_resume(tn, am) else None
