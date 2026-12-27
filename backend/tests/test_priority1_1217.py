"""1순위 점검 항목(2026-12-17): 한글 사본 정리, 응답 기록·이전 자료 삭제, 제어 문자, 한글 반영 실패 처리.

한글이 파일을 열어 둔 상태는 Windows에서 삭제 공유 없이 연 파일로 흉내 낸다(한글 2024(HOffice140)가 연 파일은 삭제가 오류 32로
거부되는 것을 같은 날 실측). 다른 운영체제에서는 _unlink를 바꿔 흉내 낸다.
"""
from __future__ import annotations

import io
import json
import os
import time
import zipfile
from pathlib import Path

import pytest
from defusedxml import ElementTree as DET

from app.backup import service as backup
from app.documents import opencopies
from app.domain.util import clean_chars, clean_text
from app.documents import package
from tests.conftest import PASSWORD, new_case
from tests.flow24 import flow  # noqa: F401
from tests.test_hangul_import_1212 import _open, _rewrite, _sync


def _db(x):
    return x.c.app.state.da._open.db  # noqa: SLF001


def _ok(r):
    assert r.status_code < 300, r.text
    return r.json()["data"]


def _doc(api, name="김가상"):
    c = new_case(api)
    r = _ok(api.patch(f"/v1/cases/{c['id']}/facts", {"expected_revision": c["revision"], "changes": [
        {"path": "/subject/name", "value": name, "knowledge_state": "known"}]}))
    c = _ok(api.get(f"/v1/cases/{c['id']}"))
    lay = None
    for tid in ("D09", "D09A", "D01", "D02", "D03"):
        lay = api.post(f"/v1/cases/{c['id']}/documents", {"type_id": tid, "expected_revision": c["revision"]})
        if lay.status_code == 201:
            return c, {**lay.json()["data"], "type_id": tid}, r
    raise AssertionError(lay.text)


def _open_copy(api, vid) -> Path:
    return Path(_ok(api.post(f"/v1/document-versions/{vid}/open-copy", {}))["path"])


def _delete(api, cid):
    p = _ok(api.post(f"/v1/cases/{cid}/deletion-preview", {}))
    assert any("한글에서 수정" in n for n in p["notices"])
    rev = _ok(api.get(f"/v1/cases/{cid}"))["revision"]
    return _ok(api.post(f"/v1/cases/{cid}/delete", {"preview_token": p["preview_token"], "expected_revision": rev, "confirm_text": p["confirm_text"]}))


def _relock(api):
    api.post("/v1/auth/lock", {}, mutate=False)
    api.session = _ok(api.post("/v1/auth/unlock", {"password": PASSWORD}, mutate=False))["session"]


# --- 1. 한글 사본 ---
def test_delete_removes_only_that_cases_copies(api):
    a, va, _ = _doc(api, "김가상")
    b, vb, _ = _doc(api, "이가상")
    pa, pb = _open_copy(api, va["id"]), _open_copy(api, vb["id"])
    mine = pa.with_name("내가 따로 저장한 문서.hwpx")  # 한글에서 '다른 이름으로 저장'
    mine.write_bytes(pa.read_bytes())
    r = _delete(api, a["id"])
    assert r["open_copies"] == {"removed": 1, "pending": 0}
    assert not pa.exists() and pb.exists() and mine.exists()


def test_copy_open_in_hangul_is_removed_later(api, monkeypatch):
    a, va, _ = _doc(api)
    p = _open_copy(api, va["id"])
    real = opencopies._unlink
    fh = None
    if os.name == "nt":
        fh = open(p, "rb")  # Python이 연 파일도 삭제 공유가 없어 지울 수 없다
    else:
        monkeypatch.setattr(opencopies, "_unlink", lambda _p: False)
    r = _delete(api, a["id"])
    assert r["open_copies"] == {"removed": 0, "pending": 1} and "한글을 닫은 뒤" in r["notice"]
    assert p.exists()
    if fh:
        fh.close()
    monkeypatch.setattr(opencopies, "_unlink", real)
    api.post("/v1/auth/lock", {}, mutate=False)
    assert not p.exists()
    assert not (p.parent.parent / opencopies.JOURNAL).exists()


def test_unlock_removes_unchanged_copy_and_keeps_unsaved_edit(api):
    _a, va, _ = _doc(api, "김가상")
    _b, vb, _ = _doc(api, "이가상")
    same, edited = _open_copy(api, va["id"]), _open_copy(api, vb["id"])
    _rewrite(str(edited), "이가상", "박가상")
    _relock(api)
    assert not same.exists() and edited.exists()


def test_edit_saved_while_app_was_closed_is_applied(tmp_path):
    from tests.conftest import make_api
    api = make_api(tmp_path)
    api.session = _ok(api.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False))["session"]
    c, v, _ = _doc(api, "이가상")
    p = _open_copy(api, v["id"])
    api.post("/v1/auth/lock", {}, mutate=False)
    _rewrite(str(p), "이가상", "박가상")
    again = make_api(tmp_path)  # 프로그램을 다시 켬
    again.session = _ok(again.post("/v1/auth/unlock", {"password": PASSWORD}, mutate=False))["session"]
    r = _ok(again.post(f"/v1/cases/{c['id']}/hangul-sync", {"step": 1}))
    assert r["applied"] and r["watching"] == 1
    _relock(again)
    assert not p.exists()  # 반영해 암호화 저장소에 들어갔으므로 정리한다


def test_stale_edit_does_not_overwrite_newer_case(tmp_path):
    from tests.conftest import make_api
    api = make_api(tmp_path)
    api.session = _ok(api.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False))["session"]
    c, v, _ = _doc(api, "이가상")
    p = _open_copy(api, v["id"])
    _rewrite(str(p), "이가상", "박가상")
    _ok(api.patch(f"/v1/cases/{c['id']}/facts", {"expected_revision": c["revision"], "changes": [
        {"path": "/subject/name", "value": "최가상", "knowledge_state": "known"}]}))
    again = make_api(tmp_path)
    api.post("/v1/auth/lock", {}, mutate=False)
    again.session = _ok(again.post("/v1/auth/unlock", {"password": PASSWORD}, mutate=False))["session"]
    r = _ok(again.post(f"/v1/cases/{c['id']}/hangul-sync", {"step": 1}))
    assert r["applied"] == [] and p.exists()
    assert _ok(again.get(f"/v1/cases/{c['id']}"))["subject"]["name"]["value"] == "최가상"


def test_close_removes_reflected_copy_and_keeps_unapplied_edit(api):
    c, v, _ = _doc(api, "이가상")
    cid = c["id"]
    same, edited = _open_copy(api, v["id"]), _open_copy(api, v["id"])
    _rewrite(str(edited), "이가상", "박가상")
    _db(api).x("UPDATE cases SET current_step = 10 WHERE id = ?", (cid,))  # 종결할 수 있는 단계
    _ok(api.post(f"/v1/cases/{cid}/lifecycle", {"action": "close", "reason": "가상 종결", "expected_revision": c["revision"]}))
    assert not same.exists() and edited.exists()
    sync = lambda: _ok(api.post(f"/v1/cases/{cid}/hangul-sync", {"step": 1}))  # noqa: E731
    got = [sync() for _ in range(7)]  # 종결한 사건에는 반영하지 않고 한 번만 알린다
    assert all(r["applied"] == [] for r in got) and sum(len(r["failed"]) for r in got) == 1


def test_cleanup_failure_does_not_block_unlock_or_delete(api, monkeypatch):
    a, va, _ = _doc(api)
    p = _open_copy(api, va["id"])

    def boom(*_a, **_k):
        raise OSError("가상 디스크 오류")
    monkeypatch.setattr(opencopies, "finish_delete", boom)
    _relock(api)
    p.write_bytes(b"x") if not p.exists() else None  # 잠금 해제 때 같은 내용이면 이미 정리됨
    r = _delete(api, a["id"])
    assert r["deleted"] is True and r["open_copies"]["pending"] == 1
    monkeypatch.undo()
    _relock(api)
    assert not p.exists()


def test_failed_delete_keeps_copy(api, monkeypatch):
    a, va, _ = _doc(api)
    p = _open_copy(api, va["id"])
    db = _db(api)
    opencopies.plan_delete(db, p.parent.parent, p.parent, [a["id"]])  # 목록만 쓰고 삭제가 취소된 경우
    assert opencopies.finish_delete(db, p.parent.parent, p.parent) == {"removed": 0, "pending": 0}
    assert p.exists()


# --- 2. 응답 기록·이전 자료 ---
def test_delete_removes_stored_responses(api):
    a, va, _ = _doc(api, "기록시험가상")
    b, _vb, _ = _doc(api, "이가상")
    _ok(api.post(f"/v1/cases/{a['id']}/dialogue/start", {"step": 1}))
    _open_copy(api, va["id"])
    db = _db(api)
    n = lambda cid: db.q1("SELECT count(*) AS n FROM idempotency_keys WHERE case_id = ?", (cid,))["n"]  # noqa: E731
    assert n(a["id"]) >= 4 and n(b["id"]) >= 3  # 만들기·고치기·문서·대화·사본
    _delete(api, a["id"])
    assert n(a["id"]) == 0 and n(b["id"]) >= 3
    left = " ".join(r["response_json"] for r in db.q("SELECT response_json FROM idempotency_keys"))
    assert "기록시험가상" not in left
    wal = Path(str(db.path) + "-wal")
    assert db.q1("PRAGMA secure_delete")[0] == 1 and (not wal.exists() or wal.stat().st_size < 200_000)


def test_old_vault_kept_30_days(tmp_path):
    now = time.time()
    stamp = lambda days: time.strftime("%Y%m%d%H%M%S", time.localtime(now - days * 86400))  # noqa: E731
    for d in (31, 29):
        (tmp_path / f"vault.old-{stamp(d)}" / "blobs").mkdir(parents=True)
        (tmp_path / f"vault.old-{stamp(d)}" / "cases.db").write_bytes(b"x")
        (tmp_path / f"vault-header.old-{stamp(d)}.json").write_text("{}")
    (tmp_path / "vault.old-기타").mkdir()
    (tmp_path / backup.JOURNAL).write_text("{}")
    assert backup.prune_old_vaults(tmp_path, now) == 0  # 복원이 끝나지 않았으면 지우지 않는다
    (tmp_path / backup.JOURNAL).unlink()
    assert backup.prune_old_vaults(tmp_path, now) == 1
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(
        [f"vault.old-{stamp(29)}", f"vault-header.old-{stamp(29)}.json", "vault.old-기타"])


def test_abandoned_restore_staging_is_cleared(api, tmp_path):
    new_case(api)
    b = _ok(api.post("/v1/backups", {}))
    root = tmp_path / backup.STAGING
    (root / "버려진-검사").mkdir(parents=True)
    r = _ok(api.post("/v1/restores/inspect", {"file_name": b["file_name"], "password": PASSWORD}))
    assert [p.name for p in root.iterdir()] == [r["inspect_token"]]
    from tests.conftest import make_api
    make_api(tmp_path)  # 다시 켜면 남은 것도 지운다
    assert list(root.iterdir()) == []


# --- 7. 제어 문자 ---
def test_clean_text():
    assert clean_chars("가\x00나\x01\x1f다\ud800\ufffe") == "가나다"
    assert clean_chars("첫 줄\x0b둘째 줄\x0c셋째\t줄\n") == "첫 줄\n둘째 줄\n셋째\t줄\n"
    assert clean_text({"a": ["\x01가", {"b": "나\x02"}], "n": 1}) == {"a": ["가", {"b": "나"}], "n": 1}


def _sections(data: bytes):
    z = zipfile.ZipFile(io.BytesIO(data))
    return [z.read(n) for n in z.namelist() if n.startswith("Contents/section")]


def test_pasted_control_characters_do_not_break_document(api):
    _c, v, _ = _doc(api, "김\x01가\x1f상")
    assert _ok(api.get(f"/v1/cases/{_c['id']}"))["subject"]["name"]["value"] == "김가상"
    for x in _sections(_open_copy(api, v["id"]).read_bytes()):
        DET.fromstring(x)


def test_value_stored_before_fix_still_makes_readable_document(api):
    c, _v, _ = _doc(api, "김가상")
    db = _db(api)
    db.x("UPDATE case_facts SET value_json = ? WHERE case_id = ? AND field_key = 'name'", (json.dumps("김\x01가상"), c["id"]))
    _c2 = _ok(api.get(f"/v1/cases/{c['id']}"))
    v = _ok(api.post(f"/v1/cases/{c['id']}/documents", {"type_id": _v["type_id"], "expected_revision": _c2["revision"]}))
    xml = b"".join(_sections(_open_copy(api, v["id"]).read_bytes()))
    for x in _sections(_open_copy(api, v["id"]).read_bytes()):
        DET.fromstring(x)
    assert "김가상".encode() in xml


def test_check_xml_rejects_broken_package(api):
    _c, v, _ = _doc(api)
    entries = package.read_package(_open_copy(api, v["id"]).read_bytes())
    entries["Contents/section0.xml"] += b"\x01"
    with pytest.raises(package.HwpxError):
        package.check_xml(package.write_package(entries))


def test_password_is_not_changed_by_cleaning(tmp_path):
    from tests.conftest import make_api
    a = make_api(tmp_path)
    pw = "가상 비밀번호\x0b 시험용 123"
    _ok(a.post("/v1/auth/setup", {"password": pw}, mutate=False))
    assert a.post("/v1/auth/unlock", {"password": pw.replace("\x0b", "\n")}, mutate=False).status_code == 401
    assert a.post("/v1/auth/unlock", {"password": pw}, mutate=False).status_code == 200


# --- 8. 한글 반영 실패 ---
def _texts(flow, cid):  # noqa: F811
    return [m["payload"].get("text", "") for m in flow.api.get(f"/v1/cases/{cid}/messages?step=4")]


def test_failed_apply_leaves_nothing_then_retries(flow, monkeypatch):  # noqa: F811
    from app.documents import service as doc_svc
    cid, _q = flow.at("base", 4, "change")
    name = flow.case(cid)["subject"]["name"]["value"]
    o = _open(flow, cid, "D09")
    _rewrite(o["path"], f">{name}<", ">김바뀜<")
    real, before = doc_svc.store_hangul_version, flow.case(cid)["revision"]

    def boom(*_a, **_k):
        raise RuntimeError("가상 저장 실패")
    monkeypatch.setattr(doc_svc, "store_hangul_version", boom)
    r = _sync(flow, cid)
    assert r["applied"] == [] and r["failed"] == []  # 잠깐의 실패일 수 있어 먼저 다시 해 본다
    assert flow.case(cid)["revision"] == before and flow.case(cid)["subject"]["name"]["value"] == name
    assert not any("반영했어요" in t and "성명" in t for t in _texts(flow, cid))
    monkeypatch.setattr(doc_svc, "store_hangul_version", real)
    assert _sync(flow, cid)["applied"]
    assert flow.case(cid)["subject"]["name"]["value"] == "김바뀜"


def test_repeated_failure_is_told_once_and_retried_on_next_save(flow, monkeypatch):  # noqa: F811
    from app.documents import service as doc_svc
    cid, _q = flow.at("base", 4, "change")
    name = flow.case(cid)["subject"]["name"]["value"]
    o = _open(flow, cid, "D09")
    _rewrite(o["path"], f">{name}<", ">김바뀜<")
    real = doc_svc.import_hangul

    def boom(*_a, **_k):
        raise RuntimeError("가상 읽기 실패")
    monkeypatch.setattr(doc_svc, "import_hangul", boom)
    got = [_sync(flow, cid) for _ in range(8)]
    assert sum(len(r["failed"]) for r in got) == 1
    assert sum("반영하지 못했어요" in t for t in _texts(flow, cid)) == 1
    monkeypatch.setattr(doc_svc, "import_hangul", real)
    _rewrite(o["path"], "김바뀜", "이바뀜")
    assert _sync(flow, cid)["applied"]
    assert flow.case(cid)["subject"]["name"]["value"] == "이바뀜"


def test_bad_step_is_400(api):
    c = new_case(api)
    assert api.post(f"/v1/cases/{c['id']}/hangul-sync", {"step": "가"}).status_code == 400


# --- 5. 오류 기록·진단 정보 ---
def test_exception_log_has_place_but_no_message(tmp_path):
    import logging

    from app import logs
    lg = logging.getLogger(logs.LOGGER)
    old = list(lg.handlers)
    path = logs.setup(tmp_path)
    try:
        try:
            try:
                raise KeyError("김가상 상병")
            except KeyError as e:
                raise ValueError("schema failure: 폭행 혐의 가상 문장") from e
        except ValueError:
            lg.exception("요청 처리 오류 GET /v1/cases")
        text = path.read_text("utf-8")
        assert "ValueError" in text and "KeyError" in text and "test_priority1_1217.py" in text
        assert "가상" not in text and "폭행" not in text
    finally:
        for h in [h for h in lg.handlers if h not in old]:
            lg.removeHandler(h)
            h.close()


def test_client_error_accepts_only_safe_shape(api):
    good = {"source": "render", "name": "TypeError", "where": ["index-Ab1.js:10:2345"], "screen": "cases"}
    assert api.post("/v1/system/client-error", good).status_code == 200
    for bad in ({**good, "name": "김가상 오류"}, {**good, "where": ["김가상:1:2"]}, {**good, "message": "사건 내용"},
                {**good, "screen": "cases/1"}, {"source": "render"}):
        assert api.post("/v1/system/client-error", bad).status_code == 400, bad


def test_diagnostics_preview_is_what_gets_saved_and_has_no_case_data(api, tmp_path):
    _c, _v, _ = _doc(api, "김가상")
    d = tmp_path / "logs"
    d.mkdir(exist_ok=True)
    (d / "backend.log").write_text("2026-12-17 10:00:00,000 ERROR T 요청 처리 오류 GET /v1/x\nTraceback (most recent call last):\n"
                                   '  File "C:\\Users\\hong\\app.py", line 3, in f\n    x = "김가상"\nValueError: 김가상 상병이 폭행\n둘째 줄 김가상\n', "utf-8")
    r = _ok(api.get("/v1/system/diagnostics"))
    t = r["text"]
    assert "ValueError" in t and "line 3" in t and "SQLCipher" in t and "메모리" in t
    assert "김가상" not in t and "폭행" not in t and "hong" not in t and Path.home().name not in t.replace("(사용자)", "")
    s = _ok(api.post("/v1/system/diagnostics", {"diagnostic_id": r["diagnostic_id"]}))
    saved = (tmp_path / "dev-exports" / s["file_name"]).read_text("utf-8-sig")
    assert saved == t
    assert api.post("/v1/system/diagnostics", {"diagnostic_id": "없음"}).status_code == 409


def test_crash_log_records_native_crash(tmp_path):
    import subprocess
    import sys
    code = ("from pathlib import Path; from app import logs; logs.watch_crash(Path(__import__('sys').argv[1])); "
            "import faulthandler; faulthandler._sigsegv()")
    p = subprocess.run([sys.executable, "-c", code, str(tmp_path)], cwd=Path(__file__).parents[1], capture_output=True, timeout=60)
    assert p.returncode != 0
    from app import logs
    assert any("fatal" in x.lower() for x in logs.tail(tmp_path / "logs" / logs.CRASH_LOG, 50))
