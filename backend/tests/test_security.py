"""보호·인증 시험: PRD §5.2, §12, AT-32·AT-35."""
from __future__ import annotations

import base64
import hashlib
import json
import secrets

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
    assert r.status_code == 201 and "recovery_key" not in r.json()["data"]  # 복구키를 만들지 않는다(2026-12-05)
    assert a.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False).status_code == 409
    a.post("/v1/auth/lock", mutate=False)
    assert a.get("/v1/cases").status_code == 401
    bad = a.post("/v1/auth/unlock", {"password": PASSWORD + "x"}, mutate=False)
    assert bad.status_code == 401 and bad.json()["error"]["code"] == "WRONG_PASSWORD"
    ok = a.post("/v1/auth/unlock", {"password": PASSWORD}, mutate=False)
    a.session = ok.json()["data"]["session"]
    assert a.get("/v1/cases").status_code == 200


QA = [{"question": "처음 근무한 부대 이름은?", "answer": "가상 제1대대"},
      {"question": "어릴 적 살던 동네는?", "answer": "가상동"},
      {"question": "기억에 남는 선생님 성함은?", "answer": "가상선생"}]
NEW_PW = "새 비밀번호 문구 9876"


def _answers(*xs):
    return {"answers": list(xs)}


def test_setup_requires_valid_questions(tmp_path):
    a = make_api(tmp_path)
    for bad in (QA[:2], [QA[0], QA[0], QA[1]], [QA[0], QA[1], {"question": "다른 질문", "answer": "가"}],
                [QA[0], QA[1], {"question": "다른 질문", "answer": "가상 제1 대대"}]):  # 개수·같은 질문·짧은 답·같은 답
        r = a.post("/v1/auth/setup", {"password": PASSWORD, "questions": bad}, mutate=False)
        assert r.status_code == 422, r.json()
    assert not (tmp_path / "vault-header.json").exists()
    r = a.post("/v1/auth/setup", {"password": PASSWORD, "questions": QA}, mutate=False)
    assert r.status_code == 201
    assert a.get("/v1/auth/status").json()["data"]["recovery_method"] == "questions"


def test_security_questions_reset_password(tmp_path):
    a = make_api(tmp_path)
    a.post("/v1/auth/setup", {"password": PASSWORD, "questions": QA}, mutate=False)
    a.post("/v1/auth/lock", mutate=False)
    qs = a.get("/v1/auth/recover/questions").json()["data"]["questions"]
    assert qs == [x["question"] for x in QA]
    bad = a.post("/v1/auth/recover/verify", _answers("가상 제1대대", "가상동", "틀린답"), mutate=False)
    assert bad.status_code == 401 and bad.json()["error"]["code"] == "WRONG_ANSWERS"
    assert bad.json()["error"]["details"]["attempts_left"] == 4
    # 띄어쓰기·대소문자·전각 차이는 같은 답
    ok = a.post("/v1/auth/recover/verify", _answers("가상제1대대", " 가상 동 ", "가상선생"), mutate=False)
    assert ok.status_code == 200
    tok = ok.json()["data"]["reset_token"]
    assert a.get("/v1/cases").status_code == 401  # 답만 맞혀서는 아직 열리지 않는다
    assert a.post("/v1/auth/recover/reset", {"reset_token": tok, "new_password": "짧음"}, mutate=False).status_code == 422
    r = a.post("/v1/auth/recover/reset", {"reset_token": tok, "new_password": NEW_PW}, mutate=False)
    assert r.status_code == 200
    a.session = r.json()["data"]["session"]
    assert a.get("/v1/cases").status_code == 200
    assert a.post("/v1/auth/recover/reset", {"reset_token": tok, "new_password": NEW_PW}, mutate=False).status_code == 409  # 한 번만
    a.post("/v1/auth/lock", mutate=False)
    assert a.post("/v1/auth/unlock", {"password": PASSWORD}, mutate=False).status_code == 401
    assert a.post("/v1/auth/unlock", {"password": NEW_PW}, mutate=False).status_code == 200


def test_security_questions_attempt_limit(tmp_path):
    a = make_api(tmp_path)
    a.post("/v1/auth/setup", {"password": PASSWORD, "questions": QA}, mutate=False)
    a.post("/v1/auth/lock", mutate=False)
    for _ in range(5):
        r = a.post("/v1/auth/recover/verify", _answers("x1", "x2", "x3"), mutate=False)
    assert r.status_code == 401 and r.json()["error"]["details"]["attempts_left"] == 0
    r = a.post("/v1/auth/recover/verify", _answers("가상 제1대대", "가상동", "가상선생"), mutate=False)
    assert r.status_code == 429 and r.json()["error"]["code"] == "TOO_MANY_ATTEMPTS"  # 맞는 답도 기다려야 한다


def test_change_questions_needs_password_and_drops_legacy_recovery(tmp_path):
    from app.security.vault import VaultHeader  # noqa: PLC0415
    a = make_api(tmp_path)
    a.session = a.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False).json()["data"]["session"]
    assert a.get("/v1/auth/status").json()["data"]["recovery_method"] == "none"
    # 예전 저장소처럼 복구키 봉투를 붙인다
    h = VaultHeader(tmp_path / "vault-header.json", {"memory_kib": 8 * 1024, "time_cost": 1})
    data = json.loads(h.path.read_text("utf-8"))
    dek = h.unlock(PASSWORD)
    rk = _legacy_recovery_key()
    data["recovery_envelope"] = h._wrap(crypto.normalize_recovery_key(rk), dek, b"da-vault-v1|recovery")  # noqa: SLF001
    h._write_atomic(data)  # noqa: SLF001
    assert a.post("/v1/auth/questions", {"current_password": PASSWORD + "x", "questions": QA}).status_code == 401
    assert a.post("/v1/auth/questions", {"current_password": PASSWORD, "questions": QA}).status_code == 200
    q = a.get("/v1/auth/questions").json()["data"]
    assert q["recovery_method"] == "questions" and q["questions"][0] == QA[0]["question"]
    assert "recovery_envelope" not in json.loads(h.path.read_text("utf-8"))


def _legacy_recovery_key() -> str:
    """2026-12-05 전 판이 만들던 복구키 꼴: 256비트 난수 + 체크섬 2바이트, base32 네 글자 묶음."""
    raw = secrets.token_bytes(32)
    text = base64.b32encode(raw + hashlib.sha256(raw).digest()[:2]).decode("ascii").rstrip("=")
    return "-".join(text[i:i + 4] for i in range(0, len(text), 4))


def test_legacy_recovery_key_still_resets_without_rotation(tmp_path):
    from app.security.vault import VaultHeader  # noqa: PLC0415
    a = make_api(tmp_path)
    a.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False)
    h = VaultHeader(tmp_path / "vault-header.json", {"memory_kib": 8 * 1024, "time_cost": 1})
    data = json.loads(h.path.read_text("utf-8"))
    rk = _legacy_recovery_key()
    data["recovery_envelope"] = h._wrap(crypto.normalize_recovery_key(rk), h.unlock(PASSWORD), b"da-vault-v1|recovery")  # noqa: SLF001
    h._write_atomic(data)  # noqa: SLF001
    a.post("/v1/auth/lock", mutate=False)
    r = a.post("/v1/auth/recover", {"recovery_key": rk, "new_password": NEW_PW}, mutate=False)
    assert r.status_code == 200 and "recovery_key" not in r.json()["data"] and r.json()["data"]["need_questions"] is True
    a.post("/v1/auth/lock", mutate=False)
    assert a.post("/v1/auth/unlock", {"password": NEW_PW}, mutate=False).status_code == 200


def test_no_plaintext_secrets_or_case_text_on_disk(tmp_path):
    """AT-32: 키 봉투·DB·blob에 비밀번호·복구키·사건 본문 평문이 없다."""
    a = make_api(tmp_path)
    r = a.post("/v1/auth/setup", {"password": PASSWORD, "questions": QA}, mutate=False).json()["data"]
    a.session = r["session"]
    c = a.post("/v1/cases").json()["data"]
    a.patch(f"/v1/cases/{c['id']}/facts", {"expected_revision": c["revision"],
                                           "changes": [{"path": "/subject/name", "value": "가상대상자누설검사"}]})
    a.post(f"/v1/cases/{c['id']}/documents", {"type_id": "D01", "expected_revision": c["revision"] + 1})
    header = json.loads((tmp_path / "vault-header.json").read_text("utf-8"))
    assert "password_envelope" in header and "questions_envelope" in header and "recovery_envelope" not in header
    for p in tmp_path.rglob("*"):
        if p.is_file() and "dev-exports" not in p.parts:
            data = p.read_bytes()
            for needle in (PASSWORD, "가상대상자누설검사", "가상제1대대", "가상 제1대대", "가상선생"):  # 답은 어떤 꼴로도 저장하지 않는다
                assert needle.encode("utf-8") not in data, f"plaintext found in {p}"


def test_db_is_sqlcipher(tmp_path):
    a = make_api(tmp_path)
    a.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False)
    head = (tmp_path / "vault" / "cases.db").read_bytes()[:16]
    assert head != b"SQLite format 3\x00"  # 평문 SQLite 헤더가 아니다


def test_restore_with_backup_time_answers(tmp_path):
    """백업 당시 본인 확인 답으로 복원 검사. 틀리면 백업 당시 질문을 함께 돌려준다. 복원 뒤 그 질문으로 비밀번호 초기화."""
    a = make_api(tmp_path)
    a.session = a.post("/v1/auth/setup", {"password": PASSWORD, "questions": QA}, mutate=False).json()["data"]["session"]
    bk = a.post("/v1/backups", {}).json()["data"]
    other = [dict(x, answer=x["answer"] + "바뀜") for x in QA]
    assert a.post("/v1/auth/questions", {"current_password": PASSWORD, "questions": other}).status_code == 200
    bad = a.post("/v1/restores/inspect", {"backup_id": bk["backup_id"], "answers": ["가상제1대대바뀜", "가상동바뀜", "가상선생바뀜"]}, mutate=False)
    assert bad.status_code == 401 and bad.json()["error"]["details"]["questions"] == [x["question"] for x in QA]
    ins = a.post("/v1/restores/inspect", {"backup_id": bk["backup_id"], "answers": [x["answer"] for x in QA]}, mutate=False)
    assert ins.status_code == 200, ins.text
    r = a.post("/v1/restores/commit", {"inspect_token": ins.json()["data"]["inspect_token"], "replace_ack": True}, mutate=False)
    assert r.status_code == 200
    tok = a.post("/v1/auth/recover/verify", _answers(*[x["answer"] for x in QA]), mutate=False).json()["data"]["reset_token"]
    assert a.post("/v1/auth/recover/reset", {"reset_token": tok, "new_password": NEW_PW}, mutate=False).status_code == 200
