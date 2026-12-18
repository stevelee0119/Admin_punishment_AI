"""2026-12-17 점검 9·10·13번: 겹친 요청, 백업 실패·외부 보관 알림, 모델 고정값."""
from __future__ import annotations

import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from app.backup import service as B
from app.inference import llm

BACKEND = Path(__file__).resolve().parents[1]


def _db(api):
    return api.c.app.state.da.require(api.session).db


# ---------- 9 ----------
def _same_time(api, n, key, kind=lambda i: None):
    with ThreadPoolExecutor(n) as ex:
        return list(ex.map(lambda i: api.post("/v1/backups", {"kind": kind(i)}, idem=key), range(n)))


def test_same_request_at_the_same_time_runs_once(api, monkeypatch):
    real, runs = B.create_backup, []

    def slow(*a):
        runs.append(1)
        time.sleep(0.3)
        return real(*a)
    monkeypatch.setattr(B, "create_backup", slow)
    rs = _same_time(api, 4, str(uuid.uuid4()))
    assert [r.status_code for r in rs] == [201] * 4
    assert len(runs) == 1 and len({r.json()["data"]["backup_id"] for r in rs}) == 1


def test_different_body_waits_then_conflicts_and_failure_frees_the_key(api, monkeypatch):
    key = str(uuid.uuid4())
    codes = sorted(r.status_code for r in _same_time(api, 2, key, kind=lambda i: ["manual", "exit"][i]))
    assert codes == [201, 409]
    real = B.create_backup
    monkeypatch.setattr(B, "create_backup", lambda *a: (_ for _ in ()).throw(OSError("x")))
    key = str(uuid.uuid4())
    with pytest.raises(OSError):
        api.post("/v1/backups", {}, idem=key)
    monkeypatch.setattr(B, "create_backup", real)
    assert api.post("/v1/backups", {}, idem=key).status_code == 201  # 실패한 요청이 걸린 채 남지 않는다


# ---------- 10 ----------
def _health(api):
    return api.get("/v1/backups/status").json()["data"]


def test_failed_backup_is_kept_until_one_succeeds(api, monkeypatch):
    api.post("/v1/cases", {})
    ov = api.c.app.state.da.require(api.session)
    ov.backup_since = time.monotonic() - B.AUTO_INTERVAL_SECONDS - 1
    real = B.create_backup
    monkeypatch.setattr(B, "create_backup", lambda *a: (_ for _ in ()).throw(OSError("C:/비밀 경로")))
    assert api.post("/v1/backups/auto", {}).json()["data"] == {"ok": False}
    assert _health(api)["failed_at"]
    monkeypatch.setattr(B, "create_backup", real)
    assert api.post("/v1/backups/auto", {}).json()["data"].get("backup_id")  # 30분을 기다리지 않고 다음 확인 때 다시 한다
    h = _health(api)
    assert h["failed_at"] is None and h["has_changes"] is False


def test_export_reminder(api):
    db = _db(api)
    assert _health(api)["export_due"] is False  # 사건이 없으면 권하지 않는다
    api.post("/v1/cases", {})
    assert _health(api)["export_due"] is False
    db.x("UPDATE cases SET created_at = '2020-01-01T00:00:00.000+00:00'")
    assert _health(api)["export_due"] is True
    bid = api.post("/v1/backups", {}).json()["data"]["backup_id"]
    assert _health(api)["export_due"] is True  # 같은 PC의 백업은 외부 보관이 아니다
    assert api.post(f"/v1/backups/{bid}/export", {}).status_code == 200
    h = _health(api)
    assert h["export_due"] is False and h["has_changes"] is False


# ---------- 13 ----------
def test_only_the_pinned_model_file_is_opened(tmp_path):
    pins = json.loads((BACKEND.parent / "packages/content/models.json").read_text("utf-8"))
    for role in ("llm", "embed"):
        assert llm.pinned(pins[role], role)
        assert not llm.pinned({**pins[role], "sha256": "0" * 64}, role)
    assert not llm.pinned(pins["embed"], "llm")
    # 모델과 manifest를 함께 바꿔 놓아 서로 맞아도 열지 않는다
    import hashlib
    (tmp_path / "m.gguf").write_bytes(b"swapped")
    man = tmp_path / "model-manifest.json"
    man.write_text(json.dumps({**pins["llm"], "file": "m.gguf", "sha256": hashlib.sha256(b"swapped").hexdigest()}), "utf-8")
    st = llm.LlamaAdapter(man).status()
    assert not st.available and "모델 묶음을 다시 설치" in st.reason
