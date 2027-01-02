"""버전 한 곳 관리, 더 새 저장소 거절, 구조를 바꾸기 전 백업(자동 업데이트 작업 1, 2027-01-03)."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from app import version as V
from app.backup import service as B
from app.domain.errors import ApiError
from app.repositories import db as D
from app.updates import service as U
from tests.conftest import PASSWORD, close_client, make_api

ROOT = Path(__file__).resolve().parents[2]
LATEST = max(int(f.name[:4]) for f in D.MIGRATIONS_DIR.glob("[0-9][0-9][0-9][0-9]_*.sql"))


def _json(rel: str) -> dict:
    return json.loads((ROOT / rel).read_text("utf-8"))


def _state(api):
    return api.c.app.state.da


def _open_db(api):
    return _state(api)._open.db  # noqa: SLF001


@pytest.fixture
def first_release(tmp_path, monkeypatch):
    """첫 구조(0001)로만 만든 저장소. 돌려줌: 지금 판으로 같은 자료를 여는 함수."""
    old = tmp_path / "old-migrations"
    old.mkdir()
    shutil.copy(next(D.MIGRATIONS_DIR.glob("0001_*.sql")), old)
    data = tmp_path / "data"
    with monkeypatch.context() as m:
        m.setattr(D, "MIGRATIONS_DIR", old)
        a = make_api(data)
        _state(a).setup(PASSWORD)
        _open_db(a).x("INSERT INTO cases(id, internal_number, created_at, updated_at) VALUES ('c1', '2612-001', 't', 't')")
        close_client(a.c)
    return lambda: make_api(data)


def test_one_version_everywhere():
    want = _json("packages/content/app-version.json")["version"]
    assert V.APP_VERSION == want == _json("apps/desktop/package.json")["version"]
    assert B.APP_VERSION == U.APP_VERSION == want


def test_version_parts_compare_as_numbers():
    assert V.parts("0.1.10") > V.parts("0.1.9") and V.parts("0.1.0-dev") == (0, 1, 0) and V.parts("판") == (0,)


def test_stamp_writes_both_files(tmp_path):
    for rel in ("packages/content/app-version.json", "apps/desktop/package.json"):
        (tmp_path / rel).parent.mkdir(parents=True)
        shutil.copy(ROOT / rel, tmp_path / rel)
    run = lambda v: subprocess.run([sys.executable, "-I", str(ROOT / "scripts/stamp_version.py"), v, "--root", str(tmp_path)],  # noqa: E731
                                   capture_output=True, text=True, encoding="utf-8")
    assert run("0.1.530").returncode == 0
    assert json.loads((tmp_path / "packages/content/app-version.json").read_text("utf-8"))["version"] == "0.1.530"
    desk = json.loads((tmp_path / "apps/desktop/package.json").read_text("utf-8"))
    assert desk["version"] == "0.1.530" and desk["build"]["productName"] == "DisciplineAssistant"
    assert run("v0.1").returncode == 2


def test_newer_database_is_refused(tmp_path):
    a = make_api(tmp_path)
    _state(a).setup(PASSWORD)
    _open_db(a)._conn.execute("PRAGMA user_version = 999")  # noqa: SLF001
    a.post("/v1/auth/lock", mutate=False)
    r = a.post("/v1/auth/unlock", {"password": PASSWORD}, mutate=False)
    assert r.status_code == 409 and r.json()["error"]["code"] == "DATA_TOO_NEW"
    assert "업데이트" in r.json()["error"]["message"] and not _state(a).status()["unlocked"]


def test_backup_is_made_before_migration(first_release):
    a = first_release()
    _state(a).unlock(PASSWORD)
    db = _open_db(a)
    rows = [(r["kind"], r["schema_version"]) for r in db.q("SELECT kind, schema_version FROM backup_history")]
    assert rows == [("pre_update", 1)] and db.schema_version == LATEST
    assert db.q1("SELECT count(*) AS n FROM cases")["n"] == 1
    path = next(_state(a).settings.backups_dir.glob("*.dabk"))
    assert B.inspect_backup(path, password=PASSWORD)["case_count"] == 1


def test_second_unlock_makes_no_more_backup(first_release):
    a = first_release()
    _state(a).unlock(PASSWORD)
    _state(a).lock()
    _state(a).unlock(PASSWORD)
    assert _open_db(a).q1("SELECT count(*) AS n FROM backup_history")["n"] == 1


def test_failed_backup_leaves_database_untouched(first_release, monkeypatch):
    a = first_release()
    with monkeypatch.context() as m:
        m.setattr(B.container, "write", lambda *_: (_ for _ in ()).throw(OSError(28, "No space left on device")))
        with pytest.raises(ApiError) as e:
            _state(a).unlock(PASSWORD)
        assert e.value.code == "PRE_UPDATE_BACKUP_FAILED" and not _state(a).status()["unlocked"]
    seen = []
    real = B.backup_and_prune
    monkeypatch.setattr(B, "backup_and_prune", lambda db, *r, **k: seen.append(db.schema_version) or real(db, *r, **k))
    _state(a).unlock(PASSWORD)  # 공간이 생기면 다시 열 때 정상으로 이어진다
    assert seen == [1] and _open_db(a).schema_version == LATEST


def test_new_vault_makes_no_backup(tmp_path):
    a = make_api(tmp_path)
    _state(a).setup(PASSWORD)
    assert _open_db(a).q("SELECT * FROM backup_history") == []


def test_backup_from_newer_app_is_refused_with_reason(tmp_path, monkeypatch):
    a = make_api(tmp_path)
    _state(a).setup(PASSWORD)
    ov = _state(a)._open  # noqa: SLF001
    s = _state(a).settings
    res = B.create_backup(ov.db, _state(a).header, ov.keys, s.blobs_dir, s.backups_dir, "manual")
    few = tmp_path / "few"
    few.mkdir()
    shutil.copy(next(D.MIGRATIONS_DIR.glob("0001_*.sql")), few)
    monkeypatch.setattr(D, "MIGRATIONS_DIR", few)  # 옛 판 프로그램에서 연 것과 같다
    with pytest.raises(ApiError) as e:
        B.inspect_backup(Path(res["path"]), password=PASSWORD)
    assert e.value.code == "DATA_TOO_NEW"
