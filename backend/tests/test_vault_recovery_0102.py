"""저장소가 깨졌을 때 로그인 전에 되살린다(2027-01-02 근본 검토).

정전·디스크 오류로 데이터 폴더의 파일 하나가 없어지거나 깨져도, 언제나 잠금이 풀리거나 백업으로 돌아와야 한다.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.services import deletion

from .conftest import PASSWORD, close_client, make_api

OTHER = "가상 시험용 다른 비밀번호 456"
QUESTIONS = [{"question": f"가상 질문 {i}", "answer": f"가상의답{i}"} for i in range(3)]


def _new_case(a) -> str:
    r = a.post("/v1/cases", {})
    assert r.status_code == 201, r.text
    return r.json()["data"]["id"]


def _login(a, password: str = PASSWORD):
    r = a.post("/v1/auth/unlock", {"password": password}, mutate=False)
    if r.status_code == 200:
        a.session = r.json()["data"]["session"]
    return r


def _vault(tmp: Path, *, backup: bool = True) -> tuple[str, str]:
    """사건 하나를 백업하고, 백업 뒤에 하나를 더 만든 저장소. (백업에 든 사건, 백업 뒤 사건)."""
    a = make_api(tmp)
    a.session = a.post("/v1/auth/setup", {"password": PASSWORD, "questions": QUESTIONS}, mutate=False).json()["data"]["session"]
    first = _new_case(a)
    if backup:
        assert a.post("/v1/backups", {}).status_code == 201
    second = _new_case(a)
    close_client(a.c)
    return first, second


def _cases(a) -> set[str]:
    r = a.get("/v1/cases")
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    return {c["id"] for c in (d["items"] if isinstance(d, dict) else d)}


def _vault_state(a) -> dict:
    r = a.get("/v1/auth/status")
    assert r.status_code == 200, r.text
    return r.json()["data"]["vault"]


def _restore(a, password: str = PASSWORD) -> None:
    rows = a.get("/v1/recovery").json()["data"]["backups"]
    r = a.post("/v1/restores/inspect", {"backup_id": rows[0]["id"], "password": password}, mutate=False)
    assert r.status_code == 200, r.text
    r = a.post("/v1/restores/commit", {"inspect_token": r.json()["data"]["inspect_token"], "replace_ack": True}, mutate=False)
    assert r.status_code == 200, r.text


def _back_in(a) -> str:
    """사용자가 하는 대로 들어간다: 로그인 → 안 되면 복구 화면에서 비밀번호로 다시 열기 → 안 되면 백업에서 복원."""
    if _vault_state(a)["state"] == "ok":
        r = _login(a)
        if r.status_code == 200:
            return "unlocked"
        assert r.json()["error"]["code"] == "VAULT_DAMAGED", r.text
    assert _vault_state(a)["state"] == "damaged"
    r = a.post("/v1/recovery/reopen", {"password": PASSWORD}, mutate=False)
    if r.status_code == 200:
        a.session = r.json()["data"]["session"]
        return "reopened"
    _restore(a)
    assert _login(a).status_code == 200
    return "restored"


DAMAGE = {
    "없음": lambda p: p.unlink(missing_ok=True),
    "0바이트": lambda p: p.write_bytes(b""),
    "절반": lambda p: p.write_bytes(p.read_bytes()[: max(1, p.stat().st_size // 2)] if p.exists() else b'{"a": [1, "'),
    "무작위": lambda p: p.write_bytes(os.urandom(max(64, p.stat().st_size if p.exists() else 0))),
}
FILES = ("vault-header.json", "vault-header.copy.json", "vault/cases.db", "restore-journal.json", "blob-cleanup.json",
         "hangul-cleanup.json", "preferences.json", "update/content.json")


@pytest.mark.parametrize("how", DAMAGE)
@pytest.mark.parametrize("name", FILES)
def test_any_one_broken_file_still_lets_the_user_back_in(tmp_path, name, how):
    first, second = _vault(tmp_path)
    p = tmp_path / name
    p.parent.mkdir(parents=True, exist_ok=True)
    DAMAGE[how](p)
    a = make_api(tmp_path)
    way = _back_in(a)
    if name == "vault/cases.db":
        assert way == "restored" and _cases(a) == {first}
    else:  # 저장소 본체가 멀쩡하면 백업 뒤에 넣은 것까지 그대로
        assert way == "unlocked" and _cases(a) == {first, second}


@pytest.mark.parametrize("how", DAMAGE)
def test_both_key_files_broken_reopens_with_the_envelope_in_a_backup(tmp_path, how):
    first, second = _vault(tmp_path)
    for n in ("vault-header.json", "vault-header.copy.json"):
        DAMAGE[how](tmp_path / n)
    a = make_api(tmp_path)
    assert _vault_state(a)["state"] == "damaged"
    assert a.post("/v1/recovery/reopen", {"password": OTHER}, mutate=False).status_code == 401
    assert _back_in(a) == "reopened"
    assert _cases(a) == {first, second}
    close_client(a.c)
    assert _login(make_api(tmp_path)).status_code == 200  # 다시 켜도 그대로 열린다


def test_password_changed_after_the_backup_opens_with_the_old_password_only(tmp_path):
    """봉투가 모두 깨지면 백업 속 봉투를 쓰므로 그 백업 당시의 비밀번호가 필요하다."""
    _vault(tmp_path)
    a = make_api(tmp_path)
    _login(a)
    assert a.post("/v1/auth/change-password", {"current_password": PASSWORD, "new_password": OTHER}, mutate=False).status_code == 200
    close_client(a.c)
    for n in ("vault-header.json", "vault-header.copy.json"):
        (tmp_path / n).write_bytes(b"")
    a = make_api(tmp_path)
    assert a.post("/v1/recovery/reopen", {"password": OTHER}, mutate=False).status_code == 401
    assert a.post("/v1/recovery/reopen", {"password": PASSWORD}, mutate=False).status_code == 200


def test_copy_of_the_key_file_follows_password_and_question_changes(tmp_path):
    _vault(tmp_path)
    a = make_api(tmp_path)
    _login(a)
    a.post("/v1/auth/change-password", {"current_password": PASSWORD, "new_password": OTHER}, mutate=False)
    assert (tmp_path / "vault-header.json").read_bytes() == (tmp_path / "vault-header.copy.json").read_bytes()
    close_client(a.c)
    (tmp_path / "vault-header.json").write_bytes(b"")
    a = make_api(tmp_path)
    assert _login(a).status_code == 401
    assert _login(a, OTHER).status_code == 200


def test_old_store_without_a_copy_gets_one_when_unlocked(tmp_path):
    _vault(tmp_path)
    (tmp_path / "vault-header.copy.json").unlink()
    assert _login(make_api(tmp_path)).status_code == 200
    assert (tmp_path / "vault-header.copy.json").read_bytes() == (tmp_path / "vault-header.json").read_bytes()


def test_restore_replaces_the_copy_too(tmp_path):
    _vault(tmp_path)
    a = make_api(tmp_path)
    _login(a)
    a.post("/v1/auth/change-password", {"current_password": PASSWORD, "new_password": OTHER}, mutate=False)
    rows = a.get("/v1/settings").json()["data"]["backups"]
    r = a.post("/v1/restores/inspect", {"backup_id": rows[-1]["id"], "password": PASSWORD}, mutate=False).json()["data"]
    assert a.post("/v1/restores/commit", {"inspect_token": r["inspect_token"], "replace_ack": True}, mutate=False).status_code == 200
    close_client(a.c)
    (tmp_path / "vault-header.json").write_bytes(b"")
    a = make_api(tmp_path)
    assert _login(a).status_code == 200


def test_missing_database_is_not_replaced_by_an_empty_one(tmp_path):
    """예전에는 맞는 비밀번호로 열면 빈 저장소를 새로 만들어 사건이 모두 사라진 것처럼 보였다."""
    _vault(tmp_path)
    (tmp_path / "vault/cases.db").unlink()
    a = make_api(tmp_path)
    assert _vault_state(a) == {"state": "damaged", "code": "db_missing"}
    assert _login(a).status_code == 409
    assert not (tmp_path / "vault/cases.db").exists()


def test_first_setup_is_refused_while_data_is_left(tmp_path):
    _vault(tmp_path)
    for n in ("vault-header.json", "vault-header.copy.json"):
        (tmp_path / n).unlink()
    a = make_api(tmp_path)
    r = a.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False)
    assert r.status_code == 409 and r.json()["error"]["code"] == "VAULT_DAMAGED"
    assert not (tmp_path / "vault-header.json").exists()


def test_recovery_is_closed_while_the_store_is_healthy(tmp_path):
    """복구 화면이 로그인을 건너뛰는 길이 되면 안 된다."""
    _vault(tmp_path)
    a = make_api(tmp_path)
    assert a.get("/v1/recovery").status_code == 401
    assert a.post("/v1/recovery/reopen", {"password": PASSWORD}, mutate=False).status_code == 401
    assert a.post("/v1/recovery/start-over", {"ack": True}, mutate=False).status_code == 401
    name = next((tmp_path / "backups").glob("*.dabk")).name
    assert a.post("/v1/restores/inspect", {"file_name": name, "password": PASSWORD}, mutate=False).status_code == 401
    assert a.post("/v1/restores/commit", {"inspect_token": "x", "replace_ack": True}, mutate=False).status_code == 401


def test_restore_before_login_needs_the_backup_password(tmp_path):
    _vault(tmp_path)
    (tmp_path / "vault/cases.db").write_bytes(b"")
    a = make_api(tmp_path)
    row = a.get("/v1/recovery").json()["data"]["backups"][0]
    assert a.post("/v1/restores/inspect", {"backup_id": row["id"], "password": OTHER}, mutate=False).status_code == 401
    assert row["questions"] == [q["question"] for q in QUESTIONS]
    r = a.post("/v1/restores/inspect", {"backup_id": row["id"], "answers": [q["answer"] for q in QUESTIONS]}, mutate=False)
    assert r.status_code == 200 and r.json()["data"]["case_count"] == 1
    assert not any("안전 백업합니다" in n for n in r.json()["data"]["notices"])  # 깨진 저장소는 안전 백업을 만들 수 없다


def test_broken_store_is_kept_aside_when_restored(tmp_path):
    _vault(tmp_path)
    junk = os.urandom(4096)
    (tmp_path / "vault/cases.db").write_bytes(junk)
    a = make_api(tmp_path)
    assert _back_in(a) == "restored"
    assert [p.read_bytes() for p in tmp_path.glob("vault.old-*/cases.db")] == [junk]


def test_new_pc_starts_from_a_backup(tmp_path):
    first, _ = _vault(tmp_path / "old")
    new = tmp_path / "new"
    (new / "backups").mkdir(parents=True)
    src = next((tmp_path / "old/backups").glob("*.dabk"))
    (new / "backups" / src.name).write_bytes(src.read_bytes())
    a = make_api(new)
    _restore(a)
    assert _login(a).status_code == 200 and _cases(a) == {first}


def test_restore_on_an_empty_pc_that_fails_leaves_it_empty(tmp_path, monkeypatch):
    from app.backup import container
    _vault(tmp_path / "old")
    new = tmp_path / "new"
    (new / "backups").mkdir(parents=True)
    src = next((tmp_path / "old/backups").glob("*.dabk"))
    (new / "backups" / src.name).write_bytes(src.read_bytes())
    a = make_api(new)
    row = a.get("/v1/recovery").json()["data"]["backups"][0]
    tok = a.post("/v1/restores/inspect", {"backup_id": row["id"], "password": PASSWORD}, mutate=False).json()["data"]["inspect_token"]
    monkeypatch.setattr(container, "digest", lambda p: "다름")
    assert a.post("/v1/restores/commit", {"inspect_token": tok, "replace_ack": True}, mutate=False).status_code == 500
    monkeypatch.undo()
    assert not (new / "vault").exists() and not (new / "vault-header.json").exists()
    _restore(a)
    assert _login(a).status_code == 200


def test_start_over_keeps_everything_aside(tmp_path):
    _vault(tmp_path, backup=False)
    (tmp_path / "vault/cases.db").write_bytes(b"")
    a = make_api(tmp_path)
    assert a.post("/v1/recovery/start-over", {}, mutate=False).status_code == 422
    r = a.post("/v1/recovery/start-over", {"ack": True}, mutate=False)
    assert r.status_code == 200, r.text
    kept = tmp_path / r.json()["data"]["folder"]
    assert (kept / "vault/cases.db").exists() and (kept / "vault-header.json").exists()
    assert _vault_state(a)["state"] == "new"
    assert a.post("/v1/auth/setup", {"password": OTHER}, mutate=False).status_code == 201


def _break_middle(tmp: Path) -> None:
    """사건 표가 있는 쪽들을 깨뜨린다(첫 쪽은 멀쩡해 잠금은 풀린다)."""
    db = tmp / "vault/cases.db"
    raw = bytearray(db.read_bytes())
    for off in range(4096 * 3, len(raw), 4096):
        raw[off + 100:off + 140] = os.urandom(40)
    db.write_bytes(raw)


def test_damage_found_later_offers_the_way_back(tmp_path):
    first, _ = _vault(tmp_path)
    _break_middle(tmp_path)
    a = make_api(tmp_path)
    r = _login(a)
    if r.status_code == 200:
        r = a.post("/v1/backups", {})
    assert r.json()["error"]["code"] == "VAULT_DAMAGED", r.text
    assert _vault_state(a)["state"] == "damaged"
    _restore(a)  # 깨진 저장소는 안전 백업을 만들 수 없어도 복원된다(그대로 옆에 둔다)
    assert _login(a).status_code == 200 and _cases(a) == {first}


def test_broken_cleanup_list_still_removes_deleted_files(tmp_path):
    """삭제한 사건의 파일 목록이 깨졌으면 저장소에 기록이 없는 파일을 모두 지운다."""
    _vault(tmp_path)
    blobs = tmp_path / "vault/blobs"
    blobs.mkdir(parents=True, exist_ok=True)
    (blobs / "남은파일").write_bytes(b"x")
    (tmp_path / deletion.JOURNAL).write_bytes(b"")
    a = make_api(tmp_path)
    assert _login(a).status_code == 200
    assert not (blobs / "남은파일").exists() and not (tmp_path / deletion.JOURNAL).exists()


def test_interrupted_restore_with_unreadable_record_goes_back(tmp_path):
    """복원이 저장소를 옮긴 뒤 멈췄고 진행 기록도 깨졌으면 옮겨 둔 것을 되돌린다."""
    first, second = _vault(tmp_path)
    (tmp_path / "vault").rename(tmp_path / "vault.old-20270102000000")
    (tmp_path / "restore-journal.json").write_bytes(b"")
    a = make_api(tmp_path)
    assert _login(a).status_code == 200 and _cases(a) == {first, second}


def test_setting_files_are_written_through():
    """작은 상태 파일은 모두 같은 방법으로 쓴다(디스크에 내려간 뒤 이름을 바꿈)."""
    root = Path(__file__).resolve().parents[1] / "app"
    left = [f"{p.relative_to(root)}" for p in root.rglob("*.py") if ".write_text(" in p.read_text("utf-8")]
    assert sorted(left) == ["services/diagnostics.py", "updates/service.py"]  # 사용자가 고른 곳에 쓰는 글, 임시 폴더


def test_wrong_answers_are_still_counted_after_a_restart(tmp_path):
    """껐다 켜면 처음부터 다시 셀 수 있던 것."""
    _vault(tmp_path)
    for i in range(5):
        a = make_api(tmp_path)
        r = a.post("/v1/auth/recover/verify", {"answers": ["틀림1", "틀림2", "틀림3"]}, mutate=False)
        assert r.status_code == 401 and r.json()["error"]["details"]["attempts_left"] == 4 - i
        close_client(a.c)
    a = make_api(tmp_path)
    right = {"answers": [q["answer"] for q in QUESTIONS]}
    assert a.post("/v1/auth/recover/verify", right, mutate=False).status_code == 429
    (tmp_path / "answer-attempts.json").write_text('{"fails": 0, "blocked_until": 1}')  # 기다린 뒤
    assert a.post("/v1/auth/recover/verify", right, mutate=False).status_code == 200
    assert not (tmp_path / "answer-attempts.json").exists()
