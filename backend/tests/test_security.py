"""보호·인증 시험: PRD §5.2, §12, AT-32·AT-35."""
from __future__ import annotations

import json

from app.security import crypto
from tests.conftest import PASSWORD, TOKEN, make_api


def test_process_token_and_host_required(tmp_path):
    a = make_api(tmp_path)
    assert a.c.get("/health").status_code == 401
    assert a.c.get("/health", headers={"X-DA-Token": TOKEN}).status_code == 200
    assert a.c.get("/health", headers={"X-DA-Token": TOKEN, "Host": "evil.example"}).status_code == 400
    assert a.c.get("/health", headers={"X-DA-Token": TOKEN, "Origin": "http://x"}).status_code == 403


def test_setup_unlock_wrong_password_and_lock(tmp_path):
    a = make_api(tmp_path)
    assert a.post("/v1/auth/setup", {"password": "짧음"}, mutate=False).status_code == 422
    r = a.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False)
    rk = r.json()["data"]["recovery_key"]
    crypto.normalize_recovery_key(rk)  # 체크섬 유효
    assert a.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False).status_code == 409
    a.post("/v1/auth/lock", mutate=False)
    assert a.get("/v1/cases").status_code == 401
    bad = a.post("/v1/auth/unlock", {"password": PASSWORD + "x"}, mutate=False)
    assert bad.status_code == 401 and bad.json()["error"]["code"] == "WRONG_PASSWORD"
    ok = a.post("/v1/auth/unlock", {"password": PASSWORD}, mutate=False)
    a.session = ok.json()["data"]["session"]
    assert a.get("/v1/cases").status_code == 200


def test_recovery_key_resets_password_and_rotates(tmp_path):
    a = make_api(tmp_path)
    rk = a.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False).json()["data"]["recovery_key"]
    a.post("/v1/auth/lock", mutate=False)
    assert a.post("/v1/auth/recover", {"recovery_key": rk[:-1] + ("A" if rk[-1] != "A" else "B"), "new_password": "새 비밀번호 문구 9876"},
                  mutate=False).status_code == 401
    r = a.post("/v1/auth/recover", {"recovery_key": rk, "new_password": "새 비밀번호 문구 9876"}, mutate=False)
    assert r.status_code == 200 and r.json()["data"]["recovery_key"] != rk
    a.post("/v1/auth/lock", mutate=False)
    assert a.post("/v1/auth/unlock", {"password": "새 비밀번호 문구 9876"}, mutate=False).status_code == 200


def test_no_plaintext_secrets_or_case_text_on_disk(tmp_path):
    """AT-32: 키 봉투·DB·blob에 비밀번호·복구키·사건 본문 평문이 없다."""
    a = make_api(tmp_path)
    r = a.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False).json()["data"]
    a.session, rk = r["session"], r["recovery_key"]
    c = a.post("/v1/cases").json()["data"]
    a.patch(f"/v1/cases/{c['id']}/facts", {"expected_revision": c["revision"],
                                           "changes": [{"path": "/subject/name", "value": "가상대상자누설검사"}]})
    a.post(f"/v1/cases/{c['id']}/documents", {"type_id": "D01", "expected_revision": c["revision"] + 1})
    header = json.loads((tmp_path / "vault-header.json").read_text("utf-8"))
    assert "password_envelope" in header and "recovery_envelope" in header
    for p in tmp_path.rglob("*"):
        if p.is_file() and "dev-exports" not in p.parts:
            data = p.read_bytes()
            for needle in (PASSWORD, rk, "가상대상자누설검사"):
                assert needle.encode("utf-8") not in data, f"plaintext found in {p}"


def test_db_is_sqlcipher(tmp_path):
    a = make_api(tmp_path)
    a.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False)
    head = (tmp_path / "vault" / "cases.db").read_bytes()[:16]
    assert head != b"SQLite format 3\x00"  # 평문 SQLite 헤더가 아니다
