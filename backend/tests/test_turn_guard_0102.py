"""대화 한 턴은 '하기 전'이나 '다 한 뒤' 둘 중 하나로만 남는다(2027-01-02 근본 검토)."""
from __future__ import annotations

import threading

import pytest

from app.dialogue import engine, turn_guard
from tests.conftest import PASSWORD, close_client, make_api
from tests.test_dialogue_review import _new
from tests.test_stop_turn_1226 import _rows, _send, _Slow, _talk

ACT = "2026년 11월 5일 14시에 2생활관에서 후임병 이가상의 뺨을 손바닥으로 1회 때렸습니다."


class _Died(BaseException):
    """프로세스가 죽은 것처럼: 이 뒤로는 저장소에 아무것도 쓰지 못한다."""


class _Dying:
    """n번째 저장(커밋)까지만 되고 끊기는 연결."""

    def __init__(self, conn, n):
        self.conn, self.left = conn, n

    def __getattr__(self, k):
        return getattr(self.conn, k)

    def execute(self, sql, *a):
        if self.left <= 0:
            raise _Died
        r = self.conn.execute(sql, *a)
        head = sql.lstrip()[:6].upper()
        if head == "COMMIT" or (head in ("INSERT", "UPDATE", "DELETE") and not self.conn.in_transaction):
            self.left -= 1
        return r


def _start(tmp):
    a = make_api(tmp)
    a.session = a.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False).json()["data"]["session"]
    c = _new(a)
    a.post(f"/v1/cases/{c['id']}/dialogue/start", {"step": 1})
    return a, c


def _again(a, tmp):
    close_client(a.c)
    b = make_api(tmp)
    b.session = b.post("/v1/auth/unlock", {"password": PASSWORD}, mutate=False).json()["data"]["session"]
    return b


def _facts(a, cid):
    """사건 정보의 값(판 번호·빈 칸은 빼고)."""
    c = a.get(f"/v1/cases/{cid}").json()["data"]

    def vals(fields):
        return {k: v.get("value") for k, v in fields.items() if v.get("value") is not None}
    return [vals(c["subject"]), vals(c["case_fields"]), [vals(x["fields"]) for x in c["acts"]], [vals(x["fields"]) for x in c["parties"]]]


def _commits(tmp) -> int:
    a, c = _start(tmp)
    db = a.c.app.state.da.require(a.session).db
    db._conn = d = _Dying(db._conn, 10_000)
    assert _send(a, c, ACT).status_code == 201
    db._conn = d.conn
    return 10_000 - d.left


def test_a_turn_cut_anywhere_is_either_undone_or_complete(tmp_path):
    total = _commits(tmp_path / "count")
    assert total >= 5
    for n in range(1, total):
        tmp = tmp_path / str(n)
        a, c = _start(tmp)
        before, said, facts = _rows(a, c["id"])[0], None, _facts(a, c["id"])
        db = a.c.app.state.da.require(a.session).db
        db._conn = d = _Dying(db._conn, n)
        with pytest.raises(BaseException):  # noqa: B017, PT011 — 죽은 것을 흉내낸 오류
            _send(a, c, ACT)
        db._conn = d.conn
        if db._conn.in_transaction:
            db._conn.execute("ROLLBACK")
        b = _again(a, tmp)
        rows = _rows(b, c["id"])[0]
        assert not b.c.app.state.da.require(b.session).db.q("SELECT 1 FROM open_turns")
        if _facts(b, c["id"]) != facts:  # 다 한 뒤: 사실도 다음 질문도 있다(응답 기록만 못 남긴 때)
            assert n >= total - 2 and '"slot"' in rows[-1][5], n
            continue
        assert [r[0] for r in rows[:len(before)]] == [r[0] for r in before], n  # 하기 전
        said = rows[len(before):]
        assert len(said) <= 1 and all("저장하지 않았어요" in r[5] for r in said), n
        assert _send(b, c, ACT).status_code == 201, n  # 같은 말을 다시 보내면 된다
        assert len(b.get(f"/v1/cases/{c['id']}").json()["data"]["acts"]) == 1


def test_an_error_in_the_middle_leaves_nothing_behind(tmp_path, monkeypatch):
    a, c = _start(tmp_path)
    before, facts = _rows(a, c["id"]), _facts(a, c["id"])
    real = engine.handle

    def broken(*x, **k):
        real(*x, **k)
        raise RuntimeError("시험")
    monkeypatch.setattr(engine, "handle", broken)
    with pytest.raises(RuntimeError):
        _send(a, c, ACT)
    monkeypatch.undo()
    after = _rows(a, c["id"])
    assert after[:2] == before[:2] and _facts(a, c["id"]) == facts
    assert _send(a, c, ACT).status_code == 201


def test_locking_while_ai_reads_stops_the_turn_first(tmp_path):
    ready = threading.Event()
    api, c = _talk(tmp_path, _Slow(on_call=ready.set))
    ready.clear()
    before, got = _rows(api, c["id"]), []
    t = threading.Thread(target=lambda: got.append(_send(api, c).status_code))
    t.start()
    assert ready.wait(20)
    assert api.post("/v1/auth/lock", {}, mutate=False).status_code == 200
    t.join(20)
    assert got == [409] and not turn_guard._RUNNING
    api.session = api.post("/v1/auth/unlock", {"password": PASSWORD}, mutate=False).json()["data"]["session"]
    assert _rows(api, c["id"]) == before
