"""프로그램이 업데이트된 뒤 처리 중인 사건을 새 절차로 잇는다(2027-01-02 사용자 결정: 새 프로그램의 업무 절차를 처리 중인 사건에도 적용).

질문 순서는 사건 정보를 보고 그때그때 정하므로(plan.next_question) 아직 마치지 않은 단계는 저절로 새 절차를 따른다. 여기서는 그것만으로
이어지지 않는 세 가지를 맡는다: 이미 마친 단계에 새 질문이 생김, 화면에 남은 질문이 없어지거나 바뀜, 저장된 되물음의 질문이 없어짐.
들은 내용은 지우지 않는다. 대화 상태의 `program`은 그 단계를 마지막으로 이어 준 프로그램 판, `resumed`는 마친 뒤 다시 연 단계라는 표시다.
"""
from __future__ import annotations

from ..domain.util import loads
from ..repositories.db import Database
from ..version import APP_VERSION
from . import cells, copy as C, plan, questions as QS
from .engine_base import _save, _state
from .turn_finish import _finish
from .turn_send import _advice_msgs, _current, _msg, _question_msg


def behind(st: dict) -> bool:
    """예전 판이 진행한 단계인가(표시가 생기기 전에 시작한 단계 포함)."""
    return bool(st.get("started")) and st.get("program") != APP_VERSION


def _next(case: dict, step: int, st: dict) -> cells.Question | None:
    q = plan.next_question(case, step, st)
    return None if q is None or q.slot == "done" else q


def step_notes(db: Database, case: dict) -> dict[int, dict]:
    """단계마다 {"resume": 화면이 열 때 이어 주기를 불러야 하는가, "asks": 지난 단계에 새로 생겨 아직 답하지 않은 질문}."""
    out = {}
    for s in case["steps"] if case["lifecycle"] == "active" else ():
        n = s["step"]
        st = _state(db, case["id"], n) if n <= case["current_step"] and s["state"] != "not_applicable" else {}
        reopened = st.get("resumed") or (st.get("done") and behind(st))
        q = _next(case, n, st) if reopened and n < case["current_step"] else None
        if q or behind(st):
            out[n] = {"resume": behind(st), "asks": q.text if q else None}
    return out


def _last_slot(db: Database, case_id: str, step: int) -> tuple[str | None, str | None]:
    r = db.q1("SELECT payload_json FROM chat_messages WHERE case_id = ? AND step = ? AND role = 'assistant' AND type = 'question' "
              "ORDER BY rowid DESC LIMIT 1", (case_id, step))
    p = (loads(r["payload_json"]) or {}) if r else {}
    return p.get("slot"), p.get("act_id")


def catch_up(db: Database, case: dict, step: int, st: dict, rid) -> list[dict]:
    """예전 판이 진행한 단계를 처음 열 때 한 번: 새 질문을 묻거나, 바뀐 질문으로 바꾼다. 달라진 것이 없으면 아무 말도 하지 않는다."""
    if not behind(st):
        return []
    st["program"] = APP_VERSION
    waiting = (st.get("pending") or {}).get("slot")
    if waiting and waiting not in QS.QUESTIONS:
        st.pop("pending")
    was_done, out = bool(st.get("done")), []
    q = _next(case, step, st) if was_done else _current(case, step, st)
    if q and (was_done or (q.slot, q.act_id) != _last_slot(db, case["id"], step)):
        if was_done:
            st.pop("done")
            st["resumed"] = True
        if q.act_id:
            st["asked_acts"] = sorted(set(st.get("asked_acts", [])) | {q.act_id})
        out.append(_msg(db, case, step, "assistant", "notice", {"text": C.RESUMED_NEW if was_done else C.RESUMED_MOVED}, rid))
        out += _advice_msgs(db, case, step, q.slot, st, rid)
        out.append(_question_msg(db, case, step, q, rid))
    elif q is None and not was_done:
        st["done"] = True
        out += _finish(db, case, step, rid)
    _save(db, case["id"], step, st)
    return out
