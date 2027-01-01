"""백업 보관(2026-12-31 사용자 결정, 12-04 '하나만'을 대신함): 가장 새 백업 + 앞선 날의 가장 새 백업 하나.
새 백업을 다시 읽어 확인한 뒤에만 이전 백업을 지운다."""
from datetime import datetime, timedelta

import pytest

from app.backup import service as B
from tests.test_workflow import new_case


@pytest.fixture()
def clock(monkeypatch):
    """PC 시간대의 날짜로 세므로 현지 시각으로 준다."""
    def at(day, hour=10):
        t = datetime(2026, 12, day, hour).astimezone()
        monkeypatch.setattr(B, "now_utc", lambda: t.astimezone(B.timezone.utc).isoformat(timespec="milliseconds"))
    return at


def _files(tmp_path):
    return {p.name for p in (tmp_path / "backups").glob("*.dabk")}


def _make(api, kind=None):
    r = api.post("/v1/backups", {"kind": kind} if kind else {})
    assert r.status_code == 201, r.text
    return r.json()["data"]["file_name"]


def _listed(api):
    return {b["file_name"] for b in api.get("/v1/settings").json()["data"]["backups"]}


def test_keeps_latest_and_last_of_an_earlier_day(api, tmp_path, clock):
    clock(1, 9); a1 = _make(api)
    clock(1, 17); a2 = _make(api)
    assert _files(tmp_path) == {a2} and a1 != a2        # 같은 날은 새 것만
    clock(2, 9); b1 = _make(api)
    assert _files(tmp_path) == {a2, b1}
    clock(2, 11); b2 = _make(api, "exit")
    assert _files(tmp_path) == {a2, b2}                  # 오늘 여러 번 해도 앞선 날의 것은 남는다
    clock(5, 9); c1 = _make(api)
    assert _files(tmp_path) == {b2, c1} == _listed(api)  # 며칠 쉬어도 앞선 날의 가장 새 것 하나


def test_day_is_local_not_utc(api, tmp_path, monkeypatch):
    """한국 시간 새벽(UTC로는 전날)에 만든 백업도 그날 백업이다."""
    import time
    monkeypatch.setenv("TZ", "Asia/Seoul")
    if not hasattr(time, "tzset"):
        pytest.skip("시간대를 바꿀 수 없는 환경")
    time.tzset()
    try:
        monkeypatch.setattr(B, "now_utc", lambda: "2026-12-01T23:30:00.000+00:00")  # 한국 12. 2. 08:30
        _make(api)
        monkeypatch.setattr(B, "now_utc", lambda: "2026-12-02T08:00:00.000+00:00")  # 한국 12. 2. 17:00
        last = _make(api)
        assert _files(tmp_path) == {last}
    finally:
        monkeypatch.undo()
        time.tzset()


def test_missing_earlier_file_falls_back_to_one_that_exists(api, tmp_path, clock):
    clock(1); a = _make(api)
    clock(2); b = _make(api)
    (tmp_path / "backups" / b).unlink()  # 사용자가 폴더에서 지움
    clock(3); c = _make(api)
    assert _files(tmp_path) == {a, c} == _listed(api)


def test_safety_backups_stay_one_per_kind(api, tmp_path, clock):
    db = api.c.app.state.da.require(api.session)
    st = api.c.app.state.da
    out = tmp_path / "backups"
    make = lambda kind: B.backup_and_prune(db.db, st.header, db.keys, tmp_path / "vault/blobs", out, kind)["file_name"]  # noqa: E731
    clock(1); r1 = _make(api); make("pre_restore")
    clock(2); p2 = make("pre_restore")
    assert _files(tmp_path) == {r1, p2}


@pytest.mark.parametrize("damage", ["cut", "flip"])
def test_unreadable_new_backup_keeps_the_previous_one(api, tmp_path, clock, monkeypatch, damage):
    clock(1); good = _make(api)
    new_case(api)
    clock(2)
    real = B.os.fsync

    def broken(fd):  # 디스크에 쓰인 내용이 만든 내용과 다름
        real(fd)
        p = next((tmp_path / "backups").glob("*.partial"))
        data = p.read_bytes()
        p.write_bytes(data[:-200] if damage == "cut" else data[:-50] + bytes([data[-50] ^ 1]) + data[-49:])
    monkeypatch.setattr(B.os, "fsync", broken)
    r = api.post("/v1/backups", {})
    assert r.status_code >= 400
    assert _files(tmp_path) == {good} == _listed(api) and not list((tmp_path / "backups").glob("*.partial"))  # 읽지 못한 새 파일은 남기지 않고 이전 것은 그대로
    st = api.get("/v1/backups/status").json()["data"]
    assert st["failed_at"] and st["has_changes"]           # 화면 알림, 다음 확인 때 다시


def test_damaged_database_inside_is_not_accepted(api, tmp_path, clock, monkeypatch):
    clock(1); good = _make(api)
    clock(2)
    db = api.c.app.state.da.require(api.session).db
    monkeypatch.setattr(type(db), "backup_to", lambda self, dest, key: dest.write_bytes(b"not a database" * 400))
    assert api.post("/v1/backups", {}).status_code >= 400
    assert _files(tmp_path) == {good}


def test_new_backup_is_marked_verified(api):
    _make(api)
    assert [b["verified_state"] for b in api.get("/v1/settings").json()["data"]["backups"]] == ["verified"]
