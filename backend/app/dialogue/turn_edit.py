"""말로 고치기·지우기·구절 바꾸기·되돌리기."""
from __future__ import annotations

from ..domain.errors import ApiError
from ..repositories.db import Database
from ..services import allegation as A_
from . import apply as A, copy as C, edit as ED, questions as QS, revise as RV
from .engine_base import _fresh, _save, _state
from .engine_ctx import _CHANGER, _DB, _RECOMMENDER, _act
from .engine_interp import _SWAP_SKIP
from .read_fix import _without_old_side
from .engine_msgs import _ack
from .questions.step2 import _cite_duty_items
from .read_base import _ap
from .engine_text import _it
from .engine_text import clean
from .turn_gap import sentence_gap
from .turn_send import _applied_msg, _current, _msg, _question_msg
from . import cells
from . import late_when
from . import revise_words


def _back_to_question(db, case, step, st, rid, out: list[dict]) -> list[dict]:
    """고친 뒤: 하던 질문을 다시 보이고 대화 상태를 저장한다."""
    nq = _current(case, step, st)
    if nq:
        out.append(_question_msg(db, case, step, nq, rid, lead=C.BACK_TO))
    _save(db, case["id"], step, st)
    return out


def _edit_target_act(case: dict, step: int, st: dict, cmd) -> dict | None:
    acts = case["acts"]
    if cmd.nth:
        return next((a for a in acts if a["position"] == cmd.nth), None)
    if len(acts) == 1:
        return acts[0]
    cur = _current(case, step, st)
    return _act(case, cur.act_id) if cur and cur.act_id else None


def _apply(db, case, step, items, u, rid, st, say) -> tuple[dict, list[dict]]:
    """값을 반영하고 (새 사건 정보, 알림)을 돌려준다. say(반영 결과) → 알림 글."""
    res = A.apply_values(db, case, items, u["id"], source=A.said())
    case = _fresh(db, case["id"])
    return case, [_applied_msg(db, case, step, say(res), res.changes, u, rid)] + sentence_gap(db, case, step, st, res, rid, ask=True)


def _swap_phrase(db, case, step, st, cmd, u, rid) -> list[dict] | None:
    """행위 기록(내용·실제 말·행동·상대방·장소 등) 속 구절 old를 new로 바꾼다(2026-12-13 사용자 점검: 4단계
    '‘소령 김한솔’을 ‘중령 정민영, 소령 김한솔’로 바꿔줘'가 반영되지 않음). 구절이 기록에 없으면 None(보통 답으로 읽음)."""
    acts = [a for a in case["acts"] if cmd.nth is None or a["position"] == cmd.nth]
    items = []
    for a in acts:
        for k, cell in (a.get("fields") or {}).items():
            v = (cell or {}).get("value")
            if k in _SWAP_SKIP or (cell or {}).get("knowledge_state") != "known" or not isinstance(v, str) or cmd.label not in v:
                continue
            items.append(_it(_ap(a["id"], k), revise_words.swap(v, cmd.label, cmd.value)))
    if not items:
        return None
    if step == 4 and _asking_change(case, step, st):
        items.append(_it("/case/allegation_change", "changed"))  # 달라진 점 질문에서 행위 내용을 고쳤다
    text = C.SWAPPED.format(old=cmd.label, new=cmd.value, ro=A_.josa(cmd.value, "으로/로")[len(cmd.value):])
    case, out = _apply(db, case, step, items, u, rid, st, lambda _res: text)
    return _back_to_question(db, case, step, st, rid, out)


def _values_to_set(db, case, step, st, act, cmd, extractor, rid) -> tuple[list[dict], list[dict] | None]:
    """'○○을 …로 바꿔 줘'의 새 값을 그 칸의 규칙으로 읽는다. 돌려줌: (넣을 값, 되물어 끝낼 메시지 또는 None)."""
    if act and cmd.key in ED._ACT_SLOT:
        slot = ED._ACT_SLOT[cmd.key]
        if cmd.key == "when":  # 일시는 통째로 다시 받는다
            st.pop("pending", None)
        items, _c, follow, _f = QS.answer(slot, cells.Question(slot, "", None, act["id"]), case, cmd.value, st, extractor)
        if follow and not items:
            _save(db, case["id"], step, st)
            return [], [_msg(db, case, step, "assistant", "question", {"slot": slot, "text": follow, "act_id": act["id"]}, rid)]
        if cmd.key == "count_text" and cells.val(act["fields"], "count_text") is None:  # 행위 글에 적힌 횟수가 하나면 그것을 고친다(2027-01-01)
            items = RV.read(case, f"횟수는 {cmd.value}", act["position"]).items or items
    elif cmd.ftype in ("date", "datetime"):
        v, follow, _src = late_when._resolve_dt("edit", cmd.value, st, need_time=cmd.ftype == "datetime")
        st.pop("pending", None)
        if not v:
            return [], [_msg(db, case, step, "assistant", "notice", {"text": C.EDIT_DATE}, rid)]
        items = [_it(f"/{cmd.scope}/{cmd.key}", v)]
    else:
        path = _ap(act["id"], cmd.key) if act else f"/{cmd.scope}/{cmd.key}"
        items = [_it(path, cmd.value.strip() if cmd.key == "act_sentence" else clean(cmd.value))]  # 직접 고친 문장은 그대로
    return items, None


def _asking_change(case: dict, step: int, st: dict) -> bool:
    """지금 질문이 4단계 '달라진 점'인가."""
    cq = _current(case, step, st)
    return cq is not None and cq.slot == "change"


def _paths_to_clear(cmd, act: dict | None) -> list[str]:
    """지울 칸. '일시'는 날짜·시각 칸 모두."""
    if cmd.key == "when":
        return [_ap(act["id"], k) for k in ("date_mode", "date_exact", "date_start", "date_end", "date_text", "time_text")]
    return [_ap(act["id"], cmd.key) if act else f"/{cmd.scope}/{cmd.key}"]


def _edit(db, case, step, st, cmd, text, extractor, u, rid) -> list[dict] | None:
    """말로 고치기·지우기. 처리하지 못하면 None(보통 답으로 읽는다)."""
    out: list[dict] = []
    act = None
    if cmd.kind == "swap":
        return _swap_phrase(db, case, step, st, cmd, u, rid)
    if cmd.scope == "act" and cmd.kind != "drop_act" and _CHANGER.get() is not None and _asking_change(case, step, st):
        return None  # '달라진 점' 질문의 고치기 말은 그 질문의 처리기(AI가 읽고 코드가 검증, 문장·'변경 있음' 함께)가 맡는다
    if cmd.scope == "act" or cmd.kind == "drop_act":
        act = _edit_target_act(case, step, st, cmd)
        if not act:
            if not case["acts"] or _asking_change(case, step, st):  # '달라진 점' 질문에서는 그 질문의 읽기(규칙·AI, 어느 일인지 가림)에 맡긴다
                return None
            return [_msg(db, case, step, "assistant", "notice", {"text": C.EDIT_WHICH.format(label=cmd.label)}, rid)]
    if cmd.kind == "set":
        cmd = _without_old_side(case, act, cmd)
    if cmd.kind == "drop_act":
        A.archive_act(db, case, act["id"], u["id"], source=A.said())
        case = _fresh(db, case["id"])
        out.append(_msg(db, case, step, "assistant", "applied", {"text": C.DROPPED.format(nth=C.NTH.get(cmd.nth, f"{cmd.nth}번째")),
                                                                  "changes": [], "undo_message_id": u["id"]}, rid))
    elif cmd.kind == "clear":
        res = A.clear_values(db, case, _paths_to_clear(cmd, act), u["id"], source=A.said())
        if not res.changes:
            return [_msg(db, case, step, "assistant", "notice", {"text": C.EDIT_EMPTY.format(label=cmd.label)}, rid)]
        case = _fresh(db, case["id"])
        out.append(_msg(db, case, step, "assistant", "applied", {"text": C.CLEARED.format(label=A_.josa(cmd.label, "을/를")),
                                                                  "changes": res.changes, "undo_message_id": u["id"]}, rid))
    else:  # set
        items, stop = _values_to_set(db, case, step, st, act, cmd, extractor, rid)
        if stop is not None:
            return stop
        if not items:
            return None
        if step == 4 and act is not None and _asking_change(case, step, st):
            items = items + [_it("/case/allegation_change", "changed")]  # 달라진 점 질문에서 행위 내용을 고쳤다
        items = _cite_duty_items(db, case, items)
        case, told = _apply(db, case, step, items, u, rid, st, lambda res: _ack(
            res.changes, [c for c in res.changes if c["old"] not in (None, "") and c["old"] != c["new"]], st))
        out += told
    case = _fresh(db, case["id"])
    return _back_to_question(db, case, step, st, rid, out)


def _cancel(db: Database, case: dict, step: int, rid) -> list[dict]:
    mid = A.last_undoable(db, case["id"], step)
    if not mid:
        out = [_msg(db, case, step, "assistant", "notice", {"text": C.NOTHING_TO_UNDO}, rid)]
    else:
        try:
            A.undo(db, case["id"], mid, case["revision"])
        except ApiError as e:
            if e.status != 409:
                raise
            return [_msg(db, case, step, "assistant", "notice", {"level": "warning", "text": e.message}, rid)]
        case = _fresh(db, case["id"])
        out = [_msg(db, case, step, "assistant", "applied", {"text": C.UNDONE, "changes": []}, rid)]
    return out + reask(db, _fresh(db, case["id"]), step, rid)


def reask(db: Database, case: dict, step: int, rid, recommender=None) -> list[dict]:
    """되돌리기 뒤 지금 물을 것을 다시 묻는다(되돌린 칸이 비면 그 질문이 다시 나온다)."""
    _RECOMMENDER.set(recommender)
    _DB.set(db)
    st = _state(db, case["id"], step)
    st.pop("pending", None)
    st.pop("correcting", None)
    q = _current(case, step, st)
    out = []
    if q:
        st.pop("done", None)
        out.append(_question_msg(db, case, step, q, rid))
    _save(db, case["id"], step, st)
    return out
