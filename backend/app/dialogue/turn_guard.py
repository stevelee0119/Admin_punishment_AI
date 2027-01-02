"""대화 한 턴은 '하기 전'이나 '다 한 뒤' 둘 중 하나로만 남는다(2027-01-02 근본 검토).

한 턴은 AI를 기다리는 동안 다른 요청을 막지 않으려고 여러 번에 나누어 저장한다. 도중에 프로그램이 꺼지거나 잠기거나 오류가 나면
사실은 들어갔는데 반영 알림과 다음 질문이 없는 사건이 남았다. 턴을 시작할 때 그때의 상태를 open_turns에 적어 두고, 끝까지 가지 못하면
그 턴이 남긴 메시지·사실·대화 상태를 되돌린다. 바로 되돌리지 못하면(꺼짐·잠금) 다음에 잠금을 풀 때 recover가 되돌린다.
"""
from __future__ import annotations

import time
from contextlib import contextmanager

from .. import logs
from ..domain.errors import ApiError
from ..domain.util import dumps, loads, now_utc
from ..repositories.db import Database
from ..services import cases as case_svc
from . import apply, copy as C
from .turn_send import _msg

_RUNNING: dict[str, object] = {}  # 처리 중인 턴 {요청 id: 멈춤 신호 또는 None}


@contextmanager
def whole(db: Database, case_id: str, step: int, rid: str, *, about: str | None = None, stop=None):
    """이 안의 일은 모두 남거나 하나도 남지 않는다. stop: 잠글 때 이 턴을 먼저 멈추게 할 신호(llm.TurnStop)."""
    row = {"request_id": rid, "case_id": case_id, "step": step, "about": about,
           "last_message": db.q1("SELECT coalesce(max(rowid), 0) AS n FROM chat_messages")["n"],
           "last_change": db.q1("SELECT coalesce(max(seq), 0) AS n FROM fact_history WHERE case_id = ?", (case_id,))["n"],
           "drafts_json": dumps([dict(r) for r in db.q("SELECT * FROM draft_inputs WHERE case_id = ?", (case_id,))]), "started_at": now_utc()}
    db.x(f"INSERT OR REPLACE INTO open_turns({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))  # noqa: S608 — 열 이름은 위의 글
    _RUNNING[rid] = stop
    try:
        yield
        db.x("DELETE FROM open_turns WHERE request_id = ?", (rid,))
    except BaseException:
        try:
            _undo_turn(db, row)
        except Exception as exc:  # noqa: BLE001 — 저장소가 잠겼으면 다음에 잠금을 풀 때 recover가 한다
            logs.once("끝내지 못한 대화를 바로 되돌리지 못함", exc)
        raise
    finally:
        _RUNNING.pop(rid, None)


def _undo_turn(db: Database, t) -> bool:
    """턴이 남긴 것을 되돌린다. 그사이 다른 일이 같은 값을 또 바꿔 되돌릴 수 없으면 사실과 메시지를 그대로 두고 False."""
    case_id, rid = t["case_id"], t["request_id"]
    mine = "case_id = ? AND request_id = ? AND rowid > ?"
    with db.tx():
        ids = [r["id"] for r in db.q(f"SELECT id FROM chat_messages WHERE {mine}", (case_id, rid, t["last_message"]))]  # noqa: S608 — 고정된 글
        ids += [t["about"]] if t["about"] else []
        try:
            for mid in reversed(ids):
                if db.q1("SELECT 1 AS x FROM fact_history WHERE case_id = ? AND message_id = ? AND seq > ?", (case_id, mid, t["last_change"])):
                    apply.undo(db, case_id, mid, case_svc.get_case(db, case_id)["revision"])
            undone = True
        except ApiError:
            undone = False
        if undone:
            db.x(f"DELETE FROM chat_messages WHERE {mine}", (case_id, rid, t["last_message"]))  # noqa: S608 — 고정된 글
            db.x("DELETE FROM draft_inputs WHERE case_id = ?", (case_id,))
            for d in loads(t["drafts_json"]):
                db.x(f"INSERT INTO draft_inputs({', '.join(d)}) VALUES ({', '.join('?' * len(d))})", tuple(d.values()))  # noqa: S608 — 이 표에서 읽은 열 이름
        db.x("DELETE FROM open_turns WHERE request_id = ?", (rid,))
    return undone


def recover(db: Database) -> int:
    """잠금을 풀 때: 도중에 꺼진 턴을 되돌리고, 사용자가 한 말이 있었으면 저장하지 않았다고 알린다."""
    rows = [r for r in db.q("SELECT * FROM open_turns ORDER BY started_at") if r["request_id"] not in _RUNNING]
    for t in rows:
        said = db.q1("SELECT payload_json FROM chat_messages WHERE case_id = ? AND request_id = ? AND rowid > ? AND role = 'user' ORDER BY rowid",
                     (t["case_id"], t["request_id"], t["last_message"]))
        undone = _undo_turn(db, t)
        if said:
            text = (loads(said["payload_json"]) or {}).get("text") or ""
            _msg(db, case_svc.get_case(db, t["case_id"]), t["step"], "assistant", "notice",
                 {"text": (C.TURN_LOST if undone else C.TURN_CUT).format(t=text if len(text) <= 80 else text[:80] + "…")}, t["request_id"])
    return len(rows)


def settle(seconds: float = 3.0) -> bool:
    """잠그기 전에: AI가 말을 읽는 중인 턴은 멈추게 하고, 값을 반영하던 턴은 끝나기를 기다린다. 다 끝났으면 True."""
    for stop in list(_RUNNING.values()):
        if stop is not None and stop.can_stop():
            stop.event.set()
    end = time.monotonic() + seconds
    while _RUNNING and time.monotonic() < end:
        time.sleep(0.02)
    return not _RUNNING
