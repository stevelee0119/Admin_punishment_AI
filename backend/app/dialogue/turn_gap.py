"""직접 고친 혐의사실 문장에서 고칠 자리를 정하지 못했을 때 묻고 답을 받는다. 반영 뒤 함께 확인할 것(징계건명 표)도 여기서 알린다(2027-01-01)."""
from __future__ import annotations

import re

from ..documents.agree import delivered_changed
from ..services import consistency as CONS
from . import apply as A, copy as C, directedit as DE
from .engine_base import _fresh, _save
from .engine_ctx import _act
from .engine_msgs import _ack
from .engine_text import _bare, _it
from .read_base import _ap
from .turn_send import _applied_msg, _current, _msg, _question_msg, gap_text
from .turn_state import _Turn, _notice


def charge_note(db, case: dict, step: int, rid) -> list[dict]:
    """징계건명이 지금 계급의 표에 없으면 알린다(바꾸지 않는다)."""
    got = CONS.charge_mismatches(case)
    return [_msg(db, case, step, "assistant", "notice", {"level": "warning", "text": C.CHARGE_TABLE.format(items=" ".join(m["text"] for m in got))}, rid)] if got else []


def _delivered_note(db, case: dict, step: int, st: dict, rid) -> list[dict]:
    """이미 전달한 문서의 내용이 달라졌으면 문서마다 한 번 알린다(우측 패널에는 다시 전달할 때까지 계속 보인다)."""
    now = delivered_changed(db, case)
    told = st.get("delivered_told", [])
    if now or told:
        st["delivered_told"] = [d["type_id"] for d in now]
    return [_msg(db, case, step, "assistant", "notice", {"level": "warning", "text": d["text"]}, rid) for d in now if d["type_id"] not in told]


def sentence_gap(db, case, step, st, res, rid, ask: bool) -> list[dict]:
    """반영한 뒤 함께 확인할 것. 직접 고친 문장에서 고칠 자리를 정하지 못했으면 다음 질문으로 묻고(다른 되묻기가 있으면 알림만),
    계급이 바뀌어 징계건명이 그 계급의 표(별표 7·8)에 없거나 이미 전달한 문서의 내용이 달라졌으면 알린다."""
    charge = _delivered_note(db, case, step, st, rid) + (charge_note(db, case, step, rid) if any(c["path"] == "/subject/rank" for c in res.changes) else [])
    if res.gaps and ask and not st.get("pending"):
        st["pending"] = {"need": "sentence_gap", "gaps": res.gaps}
        return charge
    return charge + [_msg(db, case, step, "assistant", "notice", {"level": "warning", "text": gap_text(case, g, C.SENTENCE_GAP_NOTE)}, rid) for g in res.gaps]


def _turn_gap(tn: _Turn):
    """'직접 고친 문장을 어떻게 할까요'의 답: 그대로 / 프로그램 문장 / 새 문장. 다른 말이면 문장은 두고 보통 말로 읽는다."""
    if (tn.st.get("pending") or {}).get("need") != "sentence_gap":
        return None
    gaps = tn.st.pop("pending")["gaps"]
    b, act_id = _bare(tn.text).strip(" .,!~"), gaps[0]["act_id"]
    path, src = _ap(act_id, "act_sentence"), _ap(act_id, "sentence_from")
    if re.fullmatch(r"1(?:번|번이요|번으로\s*\S+)?|(?:지금\s*(?:문장|글)\s*)?그대로(?:\s*\S+){0,2}", b):
        a = _act(tn.case, act_id)
        A.apply_values(tn.db, tn.case, [_it(src, DE.rule(tn.case, a, a["fields"]))], tn.u["id"], source="confirm")  # 확인한 것으로 적는다(작성 완료 때 다시 묻지 않게)
        _notice(tn, C.SENTENCE_KEPT)
    elif re.fullmatch(r"2(?:번|번이요|번으로\s*\S+)?|(?:사건\s*정보로\s*)?다시\s*만든\s*(?:문장|글)\S*(?:\s*\S+){0,2}", b):
        res = A.clear_values(tn.db, tn.case, [path, src], tn.u["id"], source="confirm")
        tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "applied", {"text": C.SENTENCE_RULE, "changes": res.changes[:1], "undo_message_id": tn.u["id"]}, tn.rid))
    elif re.match(r"(?:그럼에도\s*불구하고\s*)?징계혐의자는\s", tn.text.strip()):
        a = _act(tn.case, act_id)
        res = A.apply_values(tn.db, tn.case, [_it(path, tn.text.strip()), _it(src, DE.rule(tn.case, a, a["fields"]))], tn.u["id"], source="confirm")
        tn.out.append(_applied_msg(tn.db, _fresh(tn.db, tn.case["id"]), tn.step, _ack(res.changes, [], tn.st), res.changes, tn.u, tn.rid))
    else:
        return None
    tn.case = _fresh(tn.db, tn.case["id"])
    if gaps[1:]:
        tn.st["pending"] = {"need": "sentence_gap", "gaps": gaps[1:]}
    nq = _current(tn.case, tn.step, tn.st)
    if nq:
        tn.out.append(_question_msg(tn.db, tn.case, tn.step, nq, tn.rid, lead=C.BACK_TO))
    _save(tn.db, tn.case["id"], tn.step, tn.st)
    return tn.out
