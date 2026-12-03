"""E(보호·복구·업데이트) 시험: 사건 삭제, 자동·수동 백업, 내보내기, 복원 적용·되돌리기, 서명 업데이트, PC 점검 (PRD §12~13)."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import zipfile
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from app.backup import service as backup_svc
from tests.conftest import PASSWORD, make_api, new_case
from tests.test_b2 import _patch


def _doc_case(api):
    c = new_case(api)
    c = _patch(api, c, [{"path": "/subject/name", "value": "삭제대상"}, {"path": "/subject/rank", "value": "일병"}, {"path": "/subject/unit", "value": "제2대대"}])
    r = api.post(f"/v1/cases/{c['id']}/documents", {"type_id": "D09", "expected_revision": c["revision"]})
    assert r.status_code == 201
    return api.get(f"/v1/cases/{c['id']}").json()["data"]


def test_case_deletion_requires_preview_and_confirm_text(api, tmp_path):
    keep = new_case(api)
    c = _doc_case(api)
    blobs_before = set((tmp_path / "vault/blobs").iterdir())
    pv = api.post(f"/v1/cases/{c['id']}/deletion-preview", {}, mutate=False).json()["data"]
    assert pv["counts"]["documents"] == 1 and any("백업" in n for n in pv["notices"])
    bad = api.post(f"/v1/cases/{c['id']}/delete", {"preview_token": pv["preview_token"], "expected_revision": c["revision"], "confirm_text": "삭제"})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "CONFIRM_TEXT_MISMATCH"
    r = api.post(f"/v1/cases/{c['id']}/delete", {"preview_token": pv["preview_token"], "expected_revision": c["revision"],
                                                 "confirm_text": pv["confirm_text"]})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["blob_files_removed"] == 1
    assert api.get(f"/v1/cases/{c['id']}").status_code == 404
    assert api.get(f"/v1/cases/{keep['id']}").status_code == 200  # 다른 사건 유지
    assert len(set((tmp_path / "vault/blobs").iterdir())) == len(blobs_before) - 1
    # 미리보기 없이 삭제 불가
    r = api.post(f"/v1/cases/{keep['id']}/delete", {"preview_token": "x", "expected_revision": keep["revision"], "confirm_text": "x"})
    assert r.status_code == 409


def test_daily_backup_on_first_unlock_and_rotation(api, tmp_path):
    hist = api.get("/v1/settings").json()["data"]["backups"]
    assert [b["kind"] for b in hist].count("daily") == 1  # 최초 설정 후 첫 잠금 해제
    api.post("/v1/auth/lock", {}, mutate=False)
    r = api.post("/v1/auth/unlock", {"password": PASSWORD}, mutate=False)
    api.session = r.json()["data"]["session"]
    assert [b["kind"] for b in api.get("/v1/settings").json()["data"]["backups"]].count("daily") == 1  # 같은 날 재백업 없음
    # 순환: 오늘 백업이 성공한 뒤에만 오래된 일상 백업을 지우고 최근 7개를 남긴다.
    st = api.c.app.state.da
    ov = st.require(api.session)
    first = ov.db.q1("SELECT id, created_at FROM backup_history WHERE kind = 'daily'")
    (tmp_path / "backups" / backup_svc.file_name_for(first["created_at"], first["id"])).rename(
        tmp_path / "backups" / backup_svc.file_name_for("2026-01-01T00:00:00Z", first["id"]))
    ov.db.x("UPDATE backup_history SET created_at = '2026-01-01T00:00:00Z' WHERE kind = 'daily'")
    for i in range(8):
        bid = f"00000000-0000-4000-8000-0000000000{i:02d}"
        at = f"2026-01-{2 + i:02d}T00:00:00Z"
        ov.db.x("INSERT INTO backup_history(id, created_at, kind, format_version, app_version, schema_version, digest, verified_state) "
                "VALUES (?, ?, 'daily', 1, 'x', 1, 'x', 'unverified')", (bid, at))
        (tmp_path / "backups" / backup_svc.file_name_for(at, bid)).write_bytes(b"old")
    manual = api.post("/v1/backups", {}).json()["data"]
    res = backup_svc.daily_backup_if_needed(ov.db, st.header, ov.keys, tmp_path / "vault/blobs", tmp_path / "backups")
    assert res["ok"]
    assert ov.db.q1("SELECT count(*) AS n FROM backup_history WHERE kind = 'daily'")["n"] == 7
    assert (tmp_path / "backups" / manual["file_name"]).exists()  # 수동 백업은 순환 대상 아님
    assert len(list((tmp_path / "backups").glob("*.dabk"))) == 8


def test_backup_export_verifies_and_never_overwrites(api, tmp_path):
    b = api.post("/v1/backups", {}).json()["data"]
    r1 = api.post(f"/v1/backups/{b['backup_id']}/export", {}).json()["data"]
    r2 = api.post(f"/v1/backups/{b['backup_id']}/export", {}).json()["data"]
    assert r1["file_name"] != r2["file_name"]
    assert hashlib.sha256(Path(r1["path"]).read_bytes()).hexdigest() == b["digest"]


def test_restore_commit_replaces_vault_and_requires_backup_password(tmp_path):
    src = make_api(tmp_path / "pc1")
    src.session = src.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False).json()["data"]["session"]
    c = new_case(src)
    _patch(src, c, [{"path": "/subject/name", "value": "복원대상"}])
    bk = src.post("/v1/backups", {}).json()["data"]
    # 다른 설치(PC2)에 복원: 다른 비밀번호로 설정된 새 설치
    dst = make_api(tmp_path / "pc2")
    other = "다른 PC 공용 비밀번호 2026"
    dst.session = dst.post("/v1/auth/setup", {"password": other}, mutate=False).json()["data"]["session"]
    new_case(dst)
    (tmp_path / "pc2/backups").mkdir(exist_ok=True)
    (tmp_path / "pc2/backups" / bk["file_name"]).write_bytes(Path(bk["path"]).read_bytes())
    bad = dst.post("/v1/restores/inspect", {"file_name": bk["file_name"], "password": other}, mutate=False)
    assert bad.status_code == 401  # 백업 당시 비밀번호 필요
    ins = dst.post("/v1/restores/inspect", {"file_name": bk["file_name"], "password": PASSWORD}, mutate=False).json()["data"]
    assert ins["case_count"] == 1 and ins["commit_available"]
    r = dst.post("/v1/restores/commit", {"inspect_token": ins["inspect_token"], "replace_ack": False}, mutate=False)
    assert r.status_code == 422  # '현재 자료 대체' 확인 필요
    r = dst.post("/v1/restores/commit", {"inspect_token": ins["inspect_token"], "replace_ack": True}, mutate=False)
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["locked"] and d["safety_backup"]
    assert not (tmp_path / "pc2/restore-journal.json").exists()
    # 이제 백업 당시 비밀번호로 열리고 사건이 보인다
    assert dst.post("/v1/auth/unlock", {"password": other}, mutate=False).status_code == 401
    dst.session = dst.post("/v1/auth/unlock", {"password": PASSWORD}, mutate=False).json()["data"]["session"]
    names = [x["title"] for x in dst.get("/v1/cases").json()["data"]]
    assert any("복원대상" in n for n in names) and len(names) == 1
    assert list((tmp_path / "pc2").glob("vault.old-*"))  # 이전 vault 보관


def test_interrupted_restore_rolls_back(tmp_path):
    a = make_api(tmp_path)
    a.session = a.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False).json()["data"]["session"]
    new_case(a)
    a.post("/v1/auth/lock", {}, mutate=False)
    # old_saved 상태에서 중단된 것처럼 꾸민다
    (tmp_path / "vault").rename(tmp_path / "vault.old-1")
    (tmp_path / "vault-header.json").rename(tmp_path / "vault-header.old-1.json")
    (tmp_path / "vault").mkdir()
    (tmp_path / "restore-journal.json").write_text(json.dumps({"state": "old_saved", "old_vault": "vault.old-1", "old_header": "vault-header.old-1.json"}))
    b = make_api(tmp_path)  # 시작 시 되돌리기
    assert not (tmp_path / "restore-journal.json").exists()
    b.session = b.post("/v1/auth/unlock", {"password": PASSWORD}, mutate=False).json()["data"]["session"]
    assert len(b.get("/v1/cases").json()["data"]) == 1


def _package(priv, version="9.0.0", package_id="TEST_PKG", tamper=False, extra=None, key_id="dev-test", review="under_review"):
    pkg = {"package_id": package_id, "version": version, "review_state": review, "title": "시험 패키지"}
    arts = [{"id": f"{package_id}:제1조", "doc_id": package_id, "document_name": "시험 규정", "document_kind": "test", "article_locator": "제1조",
             "title": "목적", "chapter": None, "text": "가상 시험 조문입니다.", "effective_from": None, "effective_to": None,
             "source_url": "https://example.invalid/test", "source_origin": "test", "retrieved_at": "2026-11-29", "review_state": review}]
    files = {"package.json": json.dumps(pkg).encode(), "articles.json": json.dumps(arts, ensure_ascii=False).encode()}
    m = {"package_id": package_id, "type": "content", "version": version, "min_app_version": "0.1.0", "signing_key_id": key_id,
         "files": [{"name": n, "size": len(d), "sha256": hashlib.sha256(d).hexdigest()} for n, d in files.items()]}
    mb = json.dumps(m).encode()
    sig = base64.b64encode(priv.sign(mb))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("manifest.json", mb + (b" " if tamper else b""))
        zf.writestr("manifest.sig", sig)
        for n, d in files.items():
            zf.writestr("files/" + n, d)
        for n, d in (extra or {}).items():
            zf.writestr(n, d)
    return buf.getvalue()


def test_signed_content_update(api, tmp_path, monkeypatch):
    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    upd = tmp_path / "updates"
    upd.mkdir()
    (upd / "bad-unsigned.daup").write_bytes(_package(priv))
    r = api.post("/v1/updates/inspect", {"file_name": "bad-unsigned.daup"}, mutate=False)
    assert r.status_code == 422 and r.json()["error"]["code"] == "UPDATE_UNTRUSTED_KEY"  # 신뢰 키 없음
    monkeypatch.setenv("DA_UPDATE_DEV_PUBKEY", base64.b64encode(pub).decode())
    (upd / "tampered.daup").write_bytes(_package(priv, tamper=True))
    assert api.post("/v1/updates/inspect", {"file_name": "tampered.daup"}, mutate=False).json()["error"]["code"] == "UPDATE_BAD_SIGNATURE"
    (upd / "evil.daup").write_bytes(_package(priv, extra={"files/../../x.py": b"print(1)"}))
    assert api.post("/v1/updates/inspect", {"file_name": "evil.daup"}, mutate=False).json()["error"]["code"] == "UPDATE_PATH"
    other = Ed25519PrivateKey.generate()
    (upd / "otherkey.daup").write_bytes(_package(other))
    assert api.post("/v1/updates/inspect", {"file_name": "otherkey.daup"}, mutate=False).json()["error"]["code"] == "UPDATE_BAD_SIGNATURE"
    (upd / "good.daup").write_bytes(_package(priv))
    ins = api.post("/v1/updates/inspect", {"file_name": "good.daup"}, mutate=False).json()["data"]
    assert ins["changes"]["added"] == 1 and ins["version"] == "9.0.0"
    r = api.post("/v1/updates/commit", {"inspect_token": ins["inspect_token"]})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["installed"] and r.json()["data"]["safety_backup"]
    art = api.get("/v1/knowledge/articles/TEST_PKG:제1조").json()["data"]
    assert "가상 시험 조문" in art["text"]
    # 같은/낮은 버전 거절
    (upd / "old.daup").write_bytes(_package(priv, version="8.0.0"))
    assert api.post("/v1/updates/inspect", {"file_name": "old.daup"}, mutate=False).json()["error"]["code"] == "UPDATE_NOT_NEWER"


def test_system_check_reports_recommended_spec(api):
    d = api.get("/v1/system/check").json()["data"]
    keys = {i["key"] for i in d["items"]}
    assert {"cpu_cores", "ram_gb", "avx2", "free_disk_gb"} <= keys
    assert d["recommended"]["ram_gb"] == 16 and "Windows 11" in d["recommended"]["os"]
    assert {m["key"] for m in d["models"]} == {"explain", "semantic"}  # 모델 묶음이 없는 시험 환경에서는 사용 불가로 표시


def test_malformed_dev_key_is_ignored_not_500(api, tmp_path, monkeypatch):
    """형식이 틀린 신뢰 키는 무시하고 '신뢰하지 않는 키'로 거절한다(서버 오류가 아님)."""
    priv = Ed25519PrivateKey.generate()
    monkeypatch.setenv("DA_UPDATE_DEV_PUBKEY", "not-base64!!")
    upd = tmp_path / "updates"
    upd.mkdir(exist_ok=True)
    (upd / "x.daup").write_bytes(_package(priv))
    r = api.post("/v1/updates/inspect", {"file_name": "x.daup"}, mutate=False)
    assert r.status_code == 422 and r.json()["error"]["code"] == "UPDATE_UNTRUSTED_KEY"


def test_kanana_stays_on_without_avx2_in_compat_mode():
    """AVX2가 없는 PC에서도 LLM을 끄지 않는다(사용자 결정). 호환 엔진으로 실행하고 느릴 수 있음을 안내한다."""
    import os
    from pathlib import Path as _P
    from unittest import mock

    import pytest as _pt

    import app.services.system as S
    from app.inference.kanana import KananaAdapter
    man = _P(os.environ.get("DA_MODEL_MANIFEST", "/home/user/discipline-ai/models/kanana/model-manifest.json"))
    if not man.exists():
        _pt.skip("모델 파일이 없는 환경")
    with mock.patch.object(S, "_avx2", return_value=False), mock.patch.object(S, "_avx", return_value=True):
        st = KananaAdapter(man).status()
    assert st.available and "호환" in (st.reason or "") and "[AVX(호환 모드)]" in st.build_id


def test_system_minimum_and_recommended_grading(tmp_path):
    """최소 사양(AVX·4스레드·16GB, 2026-12-01 A.X 4.0 Light 도입)과 권장 사양(AVX2·4코어·16GB) 판정. 최소 미달이어도 AI는 끄지 않고 안내만 한다."""
    from unittest import mock

    import shutil

    import app.services.system as S

    disk = shutil.disk_usage(tmp_path)._replace(free=100 * 1024**3)

    def run(avx2, avx, threads, ram):
        with mock.patch.object(S, "_avx2", return_value=avx2), mock.patch.object(S, "_avx", return_value=avx), \
                mock.patch.object(S, "_ram_gb", return_value=ram), mock.patch.object(S.os, "cpu_count", return_value=threads), \
                mock.patch.object(S.shutil, "disk_usage", return_value=disk):  # 시험 PC(CI 러너)의 실제 여유 공간에 좌우되지 않게 고정
            return S.check(tmp_path, {"available": True})
    d = run(True, True, 8, 16.0)
    assert d["meets_minimum"] and d["meets_recommended"]
    d = run(False, True, 4, 16.0)  # Intel 2~3세대급
    assert d["meets_minimum"] and not d["meets_recommended"]
    d = run(True, True, 8, 8.0)  # 메모리 8GB: 최소 미달(AI 설명 모델 7.6GB)
    assert not d["meets_minimum"]
    d = run(False, False, 4, 16.0)  # AVX 없음
    assert not d["meets_minimum"] and "최소 사양 미달" in d["message"]
    d = run(True, True, 2, 16.0)  # 2스레드
    assert not d["meets_minimum"]
    assert "AVX" in d["minimum"]["text"] and "AVX2" in d["recommended"]["text"]
