"""자료 묶음(법령·참고자료·판례·해석)을 번호 하나로 적용(자동 업데이트 작업 4, 2027-01-03). 가상 자료, 시험마다 새 키."""
from __future__ import annotations

import base64
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.repositories import db as D
from app.repositories.db import Database
from app.retrieval import content_docs, notes, precedents
from app.updates import bundle as B
from tests.conftest import PASSWORD, close_client, make_api
from tests.test_dialogue_engine import _db

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("content_bundle", ROOT / "scripts/content_bundle.py")
CB = importlib.util.module_from_spec(spec)
spec.loader.exec_module(CB)


def _article(i: str, text: str) -> dict:
    return {"id": i, "doc_id": "LAW_T", "document_name": "가상법", "document_kind": "법률", "article_locator": i, "title": "", "chapter": None,
            "text": text, "effective_from": None, "effective_to": None, "source_url": "u", "source_origin": "o", "retrieved_at": "2027-01-01",
            "review_state": "under_review"}


def content(root: Path, version: str, packages: dict[str, dict[str, str]], case_no: str = "가상1", note: str = "해석1", min_app: str = "0.1.0") -> Path:
    """가상 자료 폴더(packages/content와 같은 꼴). packages: {패키지 id: {조문 id: 글}}"""
    for pid, arts in packages.items():
        d = root / pid
        d.mkdir(parents=True)
        (d / "package.json").write_text(json.dumps({"package_id": pid, "version": "0.1.0-dev", "review_state": "under_review"}), "utf-8")
        (d / "articles.json").write_text(json.dumps([_article(k, v) for k, v in arts.items()], ensure_ascii=False), "utf-8")
        (d / "attachments.json").write_text("[]", "utf-8")
    for rel, body in (("precedents/precedents.json", {"notice": "", "precedents": [{"id": "P1", "case_no": case_no, "kind": "대법원", "steps": [1], "keywords": ["시효"]}]}),
                      ("interpretations/notes.json", {"notes": [{"id": "N1", "article_ids": [], "title": "t", "text": note}]})):
        (root / rel).parent.mkdir(parents=True)
        (root / rel).write_text(json.dumps(body, ensure_ascii=False), "utf-8")
    CB.write_info(root, version, min_app)
    return root


@pytest.fixture
def db(tmp_path):
    d = Database(tmp_path / "v.db", b"k" * 32)
    yield d
    d.close()


@pytest.fixture
def world(tmp_path, monkeypatch):
    """own(version, …): 프로그램에 든 자료를 바꿈. got(version, …): 서명해 받아 둔 묶음."""
    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    monkeypatch.setenv("DA_UPDATE_DEV_PUBKEY", base64.b64encode(pub).decode())
    ready = tmp_path / "data/update/content"
    ready.mkdir(parents=True)

    class W:
        n = 0
        dir = ready
        calls: list = []

        def folder(self, version, packages, **kw):
            self.n += 1
            return content(tmp_path / f"c{self.n}", version, packages, **kw)

        def own(self, version, packages, **kw):
            root = self.folder(version, packages, **kw)
            monkeypatch.setattr(B, "content_root", lambda: root)
            monkeypatch.setattr(content_docs, "content_root", lambda: root)

        def got(self, version, packages, key=priv, **kw):
            f = ready / f"{version}.daup"
            f.write_bytes(CB.signed(self.folder(version, packages, **kw), key, "dev-test"))
            return f

        def run(self, db):
            self.calls = []
            return B.apply_best(db, ready, lambda: self.calls.append(1) or {"file_name": "b"}, True)
    return W()


def _texts(db):
    return {r["id"]: r["text"] for r in db.q("SELECT id, text FROM source_articles")}


def _version(db):
    return B.applied_version(db)


def test_first_install_uses_built_in_content_without_notice(db, world):
    world.own("2027.110.1", {"law": {"A": "갑"}})
    res = world.run(db)
    assert res["version"] == "2027.110.1" and _texts(db) == {"A": "갑"} and _version(db) == "2027.110.1"
    assert precedents.for_step(db, 1)[0]["case_no"] == "가상1" and notes.package_notes(db)[0]["text"] == "해석1"
    assert world.calls == [] and not db.q("SELECT 1 FROM settings WHERE key = 'updates.last_applied'")  # 새 저장소는 바뀐 것이 아니다
    assert world.run(db) is None  # 다시 열면 할 일이 없다


def test_skipped_versions_go_straight_to_latest(db, world):
    world.own("2027.110.1", {"law": {"A": "갑", "B": "을", "C": "병"}})
    world.run(db)
    world.got("2027.201.1", {"law": {"A": "갑"}})
    world.got("2027.930.1", {"law": {"A": "갑", "B": "을 개정", "D": "정"}}, case_no="가상9", note="해석9")
    res = world.run(db)
    assert res == {"version": "2027.930.1", "previous": "2027.110.1", "added": 1, "changed": 1, "removed": 1}
    assert _texts(db) == {"A": "갑", "B": "을 개정", "D": "정"}
    assert precedents.for_question(db, "시효는?")[0]["case_no"] == "가상9" and notes.package_notes(db)[0]["text"] == "해석9"
    assert world.calls == [1] and list(world.dir.iterdir()) == []  # 안전 백업 한 번, 쓴 파일과 옛 파일은 지운다
    saved = json.loads(db.q1("SELECT value_json FROM settings WHERE key = 'updates.last_applied'")["value_json"])
    assert saved["version"] == "2027.930.1" and saved["added"] == 1 and saved["at"]


def test_built_in_wins_when_newer(db, world):
    world.got("2027.110.1", {"law": {"A": "받은 것"}})
    world.own("2027.201.1", {"law": {"A": "든 것"}})
    world.run(db)
    assert _texts(db) == {"A": "든 것"} and list(world.dir.iterdir()) == []


def test_number_is_compared_as_numbers(db, world):
    world.own("2027.110.9", {"law": {"A": "아홉"}})
    world.got("2027.110.10", {"law": {"A": "열"}})
    world.run(db)
    assert _texts(db) == {"A": "열"}


def test_older_program_content_does_not_undo_received_content(db, world):
    world.own("2027.110.1", {"law": {"A": "옛"}})
    world.got("2027.201.1", {"law": {"A": "새"}})
    world.run(db)
    assert world.run(db) is None and _texts(db) == {"A": "새"}


def test_database_from_before_bundles_is_updated(db, world):
    """번호가 없던 저장소(pilot.524까지): 프로그램이 넣은 패키지는 새 묶음에 없으면 지우고, 파일로 직접 넣은 패키지는 남긴다."""
    from app.retrieval import knowledge
    old = world.folder("2027.101.1", {"law": {"A": "옛"}, "manual": {"M": "편람"}, "mine": {"X": "직접 넣은 것"}})
    for pid in ("law", "manual"):
        knowledge.install_package(db, old / pid)
    knowledge.install_package(db, old / "mine", issuer="prod-2027")
    world.own("2027.110.1", {"law": {"A": "새"}})
    res = world.run(db)
    assert _texts(db) == {"A": "새", "X": "직접 넣은 것"} and res["previous"] is None and res["removed"] == 1


def test_failure_midway_keeps_previous_content(db, world, monkeypatch):
    world.own("2027.110.1", {"p1": {"A": "갑"}, "p2": {"B": "을"}, "p3": {"C": "병"}})
    world.run(db)
    f = world.got("2027.201.1", {"p1": {"A": "갑2"}, "p2": {"B": "을2"}, "p3": {"A": "겹치는 번호"}}, case_no="가상2")
    assert world.run(db) is None
    assert _texts(db) == {"A": "갑", "B": "을", "C": "병"} and _version(db) == "2027.110.1"
    assert precedents.for_step(db, 1)[0]["case_no"] == "가상1" and f.exists()
    world.own("2027.120.1", {"p1": {"A": "갑3"}})  # 받은 것이 안 되면 프로그램에 든 더 새 자료라도 쓴다
    world.run(db)
    assert _texts(db) == {"A": "갑3"}


def test_bundle_needing_newer_app_waits(db, world):
    world.own("2027.110.1", {"law": {"A": "갑"}})
    f = world.got("2027.201.1", {"law": {"A": "을"}}, min_app="9.0.0")
    world.run(db)
    assert _texts(db) == {"A": "갑"} and f.exists()


def test_bad_signature_is_deleted_and_not_applied(db, world):
    world.own("2027.110.1", {"law": {"A": "갑"}})
    f = world.got("2027.201.1", {"law": {"A": "을"}}, key=Ed25519PrivateKey.generate())
    world.run(db)
    assert _texts(db) == {"A": "갑"} and not f.exists()


def test_reviewed_content_is_not_replaced_by_unreviewed(db, world):
    world.own("2027.110.1", {"law": {"A": "갑"}})
    world.run(db)
    db.x("UPDATE content_packages SET review_state = 'reviewed'")
    world.got("2027.201.1", {"law": {"A": "을"}})
    world.run(db)
    assert _texts(db) == {"A": "갑"}


def test_no_backup_no_update(db, world):
    world.own("2027.110.1", {"law": {"A": "갑"}})
    world.run(db)
    world.got("2027.201.1", {"law": {"A": "을"}})

    def fail():
        raise OSError(28, "No space left on device")
    assert B.apply_best(db, world.dir, fail, True) is None and _texts(db) == {"A": "갑"}


def test_user_notes_survive(db, world):
    world.own("2027.110.1", {"law": {"A": "갑"}})
    world.run(db)
    notes.add(db, ["A"], "내 메모", "내 해석", "사용자")
    world.got("2027.201.1", {"law": {"A": "을"}}, note="해석2")
    world.run(db)
    assert [n["text"] for n in notes.all_notes(db)] == ["내 해석", "해석2"]


def test_first_release_database_opens_to_latest(tmp_path, monkeypatch, world):
    """첫 구조(0001)로 만든 저장소 → 한 번 열어 최신 구조와 최신 자료. 구조를 바꾸기 전 백업을 자료의 안전 백업으로 함께 쓴다."""
    old = tmp_path / "old-migrations"
    old.mkdir()
    shutil.copy(next(D.MIGRATIONS_DIR.glob("0001_*.sql")), old)
    data = tmp_path / "data"
    with monkeypatch.context() as m:
        m.setattr(D, "MIGRATIONS_DIR", old)
        a = make_api(data)
        a.c.app.state.da.setup(PASSWORD)
        close_client(a.c)
    world.own("2027.110.1", {"law": {"A": "갑"}})
    world.got("2027.930.1", {"law": {"A": "최신"}})
    a = make_api(data)
    r = a.post("/v1/auth/unlock", {"password": PASSWORD}, mutate=False)
    a.session = r.json()["data"]["session"]
    d = _db(a)
    assert _texts(d) == {"A": "최신"} and _version(d) == "2027.930.1"
    assert [(b["kind"], b["schema_version"]) for b in d.q("SELECT kind, schema_version FROM backup_history")] == [("pre_update", 1)]
    assert json.loads((data / "update/content.json").read_text("utf-8")) == {"version": "2027.930.1"}


def test_bundle_file_can_be_applied_by_hand(api, tmp_path, world):
    """서버를 쓸 수 없을 때: 같은 묶음 파일을 설정 화면에서 골라 적용한다."""
    before = B.applied_version(_db(api))
    upd = tmp_path / "updates"
    upd.mkdir(exist_ok=True)
    (upd / "b.daup").write_bytes(CB.signed(world.folder("2099.110.1", {"law": {"A": "손으로"}}), _key_of(world), "dev-test"))
    ins = api.post("/v1/updates/inspect", {"file_name": "b.daup"}, mutate=False).json()["data"]
    assert ins["version"] == "2099.110.1" and ins["previous_version"] == before and ins["article_count"] == 1
    res = api.post("/v1/updates/commit", {"inspect_token": ins["inspect_token"]}).json()["data"]
    assert res["version"] == "2099.110.1" and res["safety_backup"] and _texts(_db(api)) == {"A": "손으로"}
    again = api.post("/v1/updates/inspect", {"file_name": "b.daup"}, mutate=False).json()["error"]
    assert again["code"] == "UPDATE_NOT_NEWER"


def _key_of(world):
    return world.got.__func__.__defaults__[0]


def test_repository_content_number_matches_its_content(tmp_path):
    run = lambda *a: subprocess.run([sys.executable, "-I", str(ROOT / "scripts/bump_content.py"), *a], capture_output=True, text=True, encoding="utf-8")  # noqa: E731
    assert run("--check").returncode == 0, run("--check").stderr
    root = content(tmp_path / "c", "2027.110.1", {"law": {"A": "갑"}})
    assert run("--check", "--root", str(root)).returncode == 0
    (root / "law/articles.json").write_text("[]", "utf-8")
    assert run("--check", "--root", str(root)).returncode == 1  # 내용이 바뀌었는데 번호를 올리지 않음
    assert run("--root", str(root), "--date", "2027-01-10").returncode == 0
    info = json.loads((root / "bundle.json").read_text("utf-8"))
    assert info["version"] == "2027.110.2" and run("--check", "--root", str(root)).returncode == 0
    (root / "law/articles.json").write_text("[1]", "utf-8")
    run("--root", str(root), "--date", "2027-02-01")
    assert json.loads((root / "bundle.json").read_text("utf-8"))["version"] == "2027.201.1"


def test_line_endings_do_not_change_the_number(tmp_path):
    """Windows에서 받은 저장소는 줄바꿈이 다를 수 있다."""
    root = content(tmp_path / "c", "2027.110.1", {"law": {"A": "갑"}})
    before = CB.digest(root)
    f = root / "law/package.json"
    f.write_bytes(f.read_bytes() + b"\n")
    lf = CB.digest(root)
    f.write_bytes(f.read_bytes().replace(b"\n", b"\r\n"))
    assert CB.digest(root) == lf != before


def test_seen_notice_is_remembered(api):
    """'법령·자료가 새 판으로 바뀌었어요' 알림은 확인한 번호를 저장소에 남겨 한 번만 보인다(화면 UpdateNotice)."""
    assert api.patch("/v1/settings", {"values": {"notice.content_ack": "2027.201.1"}}).status_code == 200
    assert api.get("/v1/settings").json()["data"]["values"]["notice.content_ack"] == "2027.201.1"


def test_broken_download_never_blocks_unlock(tmp_path, world, monkeypatch):
    """받아 둔 묶음이 깨졌거나 읽을 수 없어도 사건 자료는 열린다(2027-01-03 검토)."""
    world.own("2027.110.1", {"law": {"A": "갑"}})
    api = make_api(tmp_path / "data")
    assert api.post("/v1/auth/setup", {"password": PASSWORD}).status_code == 201
    f = world.got("2027.201.1", {"law": {"A": "을" * 500}})
    raw = bytearray(f.read_bytes())
    at = raw.find(b"law/articles.json", raw.find(b"files/")) + len("law/articles.json") + 5
    raw[at] ^= 0xFF
    f.write_bytes(raw)
    def reopen():
        api.post("/v1/auth/lock", {})
        return api.post("/v1/auth/unlock", {"password": PASSWORD})

    assert reopen().status_code == 200 and not f.exists()
    f = world.got("2027.202.1", {"law": {"A": "병"}})
    real = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda p: (_ for _ in ()).throw(PermissionError(13, "잠김")) if p == f else real(p))
    assert reopen().status_code == 200 and f.exists()  # 잠시 잡혀 있는 파일은 남겨 다음에 쓴다
    monkeypatch.setattr(B, "apply_best", lambda *a, **k: (_ for _ in ()).throw(OSError(28, "가득 참")))
    assert reopen().status_code == 200
