"""서버에 올릴 업데이트 폴더 만들기(scripts/publish_update.py, 자동 업데이트 작업 7, 2027-01-03). 가상 파일, 시험마다 새 키."""
from __future__ import annotations

import base64
import getpass
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import BestAvailableEncryption, Encoding, PrivateFormat, PublicFormat

from tests.test_content_bundle_0103 import content
from tests.test_release_manifest import _load

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
PU = _load("publish_update")
READ = """import { readFeed, plan } from './packages/bridge/update-feed.mjs'; import fs from 'node:fs';
const [feed, trusted] = process.argv.slice(1).map((f) => fs.readFileSync(f, 'utf8'));
const r = readFeed(feed, JSON.parse(trusted), { sequence: 0, spareUsed: null });
console.log(JSON.stringify({ ...r, plan: r.ok && plan(r.feed, { appVersion: '0.1.1', contentVersion: '2027.1.1', haveModels: new Set(), usesLlm: true }) }));"""


class Site:
    """담당자 PC를 흉내 낸 것: 서버 폴더 사본, 등록된 키 두 개, 가상 릴리스."""

    def __init__(self, tmp: Path, monkeypatch, capsys):
        self.tmp, self.mp, self.capsys = tmp, monkeypatch, capsys
        self.dir, self.trusted, self.models = tmp / "site", tmp / "trusted.json", tmp / "models"
        keys = {}
        for kid in ("main", "spare", "stranger"):
            k = Ed25519PrivateKey.generate()
            (tmp / f"{kid}.key").write_bytes(k.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, BestAvailableEncryption("암호".encode())))
            keys[kid] = base64.b64encode(k.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()
        keys.pop("stranger")
        self.trusted.write_text(json.dumps({"keys": keys, "spare": ["spare"]}), "utf-8")
        monkeypatch.setattr(PU, "TRUSTED", self.trusted)
        monkeypatch.setattr(getpass, "getpass", lambda *_: "암호")
        self.pins = {r: self.model(r, d) for r, d in (("embed", "e5"), ("rerank", "rerank"), ("llm", "ax4"))}
        self.set_content("2027.110.1", "갑")
        self.out = ""

    def model(self, role: str, folder: str, data: bytes | None = None) -> dict:
        d = self.models / folder
        d.mkdir(parents=True, exist_ok=True)
        data = data or role.encode() * 400
        (d / "m.gguf").write_bytes(data)
        pin = {"model_id": role, "sha256": hashlib.sha256(data).hexdigest()}
        (d / "model-manifest.json").write_text(json.dumps({**pin, "file": "m.gguf", "size": len(data)}), "utf-8")
        for f in ("NOTICE", "SOURCE_LICENSE", "SOURCE_README.md"):
            (d / f).write_text(f, "utf-8")
        self.mp.setattr(PU, "pins", lambda: {**getattr(self, "pins", {}), role: pin})
        return pin

    def set_content(self, version: str, text: str) -> None:
        self.mp.setattr(PU.CB, "CONTENT", content(self.tmp / f"content-{version}", version, {"law": {"A": text}}))

    def setup(self, version: str, data: bytes | None = None) -> Path:
        d = self.tmp / f"release-{version}"
        d.mkdir(exist_ok=True)
        exe = d / f"DisciplineAssistant-Setup-v{version}-x64.exe"
        exe.write_bytes(data or f"virtual {version} ".encode() * 300)
        (d / "release-unsigned.json").write_text(json.dumps({"manifest": {"app_version": version, "files": [
            {"name": exe.name, "size": exe.stat().st_size, "sha256": hashlib.sha256(exe.read_bytes()).hexdigest()}]}}), "utf-8")
        return exe

    def run(self, *argv, key: str = "main") -> int:
        self.mp.setattr(PU, "pins", lambda: self.pins)
        try:
            code = PU.main(["--site", str(self.dir), *(["--key", str(self.tmp / f"{key}.key"), "--key-id", key] if "--verify" not in argv else []), *map(str, argv)])
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 1
            if isinstance(e.code, str):
                print(e.code)
        got = self.capsys.readouterr()
        self.out = got.out + got.err
        return code

    def release(self, version: str, *more, key: str = "main", data: bytes | None = None) -> int:
        return self.run("--setup", self.setup(version, data), "--models", self.models, *more, key=key)

    def text(self) -> dict:
        return json.loads((self.dir / "latest.json").read_text("utf-8"))

    def feed(self) -> dict:
        return json.loads(self.text()["payload"])


@pytest.fixture
def site(tmp_path, monkeypatch, capsys):
    return Site(tmp_path, monkeypatch, capsys)


def _bytes(site, file: dict) -> bytes:
    return b"".join((site.dir / p["path"]).read_bytes() for p in file["parts"])


def test_program_accepts_the_published_list(site):
    """Python이 만든 목록을 프로그램(JavaScript)이 그대로 읽는다."""
    assert site.release("0.1.530") == 0, site.out
    r = subprocess.run(["node", "--input-type=module", "-e", READ, str(site.dir / "latest.json"), str(site.trusted)],
                       cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    got = json.loads(r.stdout)
    assert got["ok"], got
    assert got["plan"]["app"]["version"] == "0.1.530" and got["plan"]["content"]["version"] == "2027.110.1"
    assert [m["role"] for m in got["plan"]["models"]] == ["embed", "rerank"]


def test_files_are_whole_and_names_suit_the_web_server(site):
    site.release("0.1.530")
    f = site.feed()
    files = [f["app"]["file"], f["content"]["file"], *(x for m in f["models"].values() for x in m["files"])]
    assert all(len(x["parts"]) == 1 and hashlib.sha256(_bytes(site, x)).hexdigest() == x["sha256"] for x in files)
    # 서버가 모르는 확장자나 실행 파일을 막아도 받을 수 있게 모두 .bin으로 둔다
    assert all(p["path"].endswith(".bin") for x in files for p in x["parts"])
    assert f["app"]["file"]["name"] == "setup.exe" and f["content"]["file"]["name"] == "2027.110.1.daup"
    assert {x["name"] for x in f["models"]["embed"]["files"]} == {"m.gguf", "model-manifest.json", "NOTICE", "SOURCE_LICENSE", "SOURCE_README.md"}
    assert ".bin" in (site.dir / "web.config").read_text("utf-8")
    assert "latest.json" in site.out.strip().splitlines()[-1]  # 맨 마지막에 올리라는 안내
    assert site.run("--verify") == 0


def test_part_size_splits_files(site):
    data = bytes(range(256)) * 10_000
    assert site.release("0.1.530", "--part-size", "1", data=data) == 0, site.out
    file = site.feed()["app"]["file"]
    assert len(file["parts"]) == 3 and all(p["size"] <= 1024 * 1024 for p in file["parts"]) and _bytes(site, file) == data
    assert site.run("--verify") == 0


def test_sequence_always_grows_even_if_the_copy_is_lost(site):
    site.release("0.1.530")
    a = site.feed()["sequence"]
    site.release("0.1.531")
    b = site.feed()["sequence"]
    (site.dir / "latest.json").unlink()
    site.release("0.1.532")
    assert a < b <= site.feed()["sequence"] + 1 and site.feed()["sequence"] > 202_700_000_000


def test_content_only_keeps_program_and_models(site):
    site.release("0.1.530", "--notes", _notes(site, "첫 줄\n\n둘째 줄\n"))
    before = site.feed()
    assert before["app"]["notes"] == ["첫 줄", "둘째 줄"]
    assert site.run("--content-only") == 1 and "2027.110.1" in site.out  # 바뀐 자료 없음
    site.set_content("2027.201.1", "을")
    assert site.run("--content-only") == 0, site.out
    after = site.feed()
    assert after["app"] == before["app"] and after["models"] == before["models"] and after["content"]["version"] == "2027.201.1"


def _notes(site, text: str) -> Path:
    p = site.tmp / "notes.txt"
    p.write_text(text, "utf-8-sig")
    return p


def test_content_changed_without_new_number_is_refused(site):
    site.release("0.1.530")
    (PU.CB.CONTENT / "law/articles.json").write_text("[]", "utf-8")
    assert site.run("--content-only") == 1 and "bump_content" in site.out


def test_withdraw_points_back_to_a_kept_version(site):
    site.release("0.1.529", "--notes", _notes(site, "옛 판"))
    old = site.feed()
    site.pins["embed"] = site.model("embed", "e5", b"new model" * 50)
    site.release("0.1.530")
    assert site.feed()["models"]["embed"] != old["models"]["embed"]
    assert site.run("--withdraw", "0.1.400") == 1 and "0.1.529" in site.out  # 남아 있는 판을 알려 준다
    assert site.run("--withdraw", "0.1.529") == 0, site.out
    now = site.feed()
    assert now["app"] == old["app"] and now["models"] == old["models"] and now["sequence"] > old["sequence"]
    assert site.run("--verify") == 0


def test_same_version_with_another_file_is_refused(site):
    site.release("0.1.530")
    before = (site.dir / "latest.json").read_bytes()
    assert site.release("0.1.530", data=b"another") == 1 and "0.1.530" in site.out
    assert site.release("0.1.529", data=b"older") == 1
    assert (site.dir / "latest.json").read_bytes() == before


def test_setup_file_must_match_the_release_list(site):
    exe = site.setup("0.1.530")
    exe.write_bytes(b"changed")
    assert site.run("--setup", exe, "--models", site.models) == 1 and not (site.dir / "latest.json").exists()
    exe = site.setup("0.1.530")
    assert site.run("--setup", exe, "--models", site.models, "--version", "0.1.531") == 1


@pytest.mark.parametrize("key,kid", [("stranger", "stranger"), ("stranger", "main")])
def test_unregistered_key_is_refused(site, key, kid):
    code = PU_main(site, key, kid)
    assert code == 1 and not (site.dir / "latest.json").exists() and "trusted_keys.json" in site.out


def PU_main(site, key, kid):
    exe = site.setup("0.1.530")
    try:
        code = PU.main(["--site", str(site.dir), "--key", str(site.tmp / f"{key}.key"), "--key-id", kid, "--setup", str(exe), "--models", str(site.models)])
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else 1
        print(e.code)
    got = site.capsys.readouterr()
    site.out = got.out + got.err
    return code


def test_wrong_model_is_refused(site):
    (site.models / "rerank/m.gguf").write_bytes(b"x" * 2400)
    assert site.release("0.1.530") == 1 and "rerank" in site.out and not (site.dir / "latest.json").exists()


def test_ai_model_is_served_only_when_asked(site):
    """AI 모델(4.4GB)은 꼭 나눠 주어야 할 때만 올린다. 찾지 못하면 말없이 빠뜨리지 않는다."""
    assert site.release("0.1.530") == 0, site.out
    assert set(site.feed()["models"]) == {"embed", "rerank"} and site.run("--verify") == 0
    assert site.release("0.1.531", "--with-llm") == 0 and "llm" in site.feed()["models"]
    (site.models / "ax4/m.gguf").unlink()
    site.pins["llm"] = {"model_id": "new", "sha256": "cd" * 32}
    assert site.release("0.1.532", "--with-llm") == 1 and "llm 모델" in site.out


def test_models_already_on_the_server_need_no_local_copy(site):
    site.release("0.1.530")
    assert site.run("--setup", site.setup("0.1.531")) == 0, site.out
    assert set(site.feed()["models"]) == {"embed", "rerank"}


def test_verify_finds_a_changed_or_missing_part(site):
    site.release("0.1.530")
    f = site.dir / site.feed()["app"]["file"]["parts"][0]["path"]
    good = f.read_bytes()
    f.write_bytes(good[:-1] + b"!")
    assert site.run("--verify") == 1 and f.name in site.out
    f.unlink()
    assert site.run("--verify") == 1
    f.write_bytes(good)
    t = site.text()
    (site.dir / "latest.json").write_text(json.dumps({**t, "payload": t["payload"].replace("0.1.530", "0.1.531")}), "utf-8")
    assert site.run("--verify") == 1 and "서명" in site.out


def test_switching_to_the_spare_key_resigns_content(site):
    """예비 키로 바꾸면 자료 묶음도 그 키로 다시 서명한다(새 판은 옛 키를 모른다)."""
    site.release("0.1.530")
    site.release("0.1.531", key="spare")
    assert site.text()["signing_key_id"] == "spare"
    import io
    import zipfile
    m = json.loads(zipfile.ZipFile(io.BytesIO(_bytes(site, site.feed()["content"]["file"]))).read("manifest.json"))
    assert m["signing_key_id"] == "spare" and m["version"] == "2027.110.1"


def test_old_folders_are_cleaned_but_two_versions_stay(site):
    for n in range(526, 531):
        site.release(f"0.1.{n}")
    (site.dir / "내파일.txt").write_text("x", "utf-8")
    site.set_content("2027.201.1", "을")
    site.release("0.1.531")
    assert sorted(p.name for p in (site.dir / "app").iterdir()) == ["0.1.529", "0.1.530", "0.1.531"]
    assert len(list((site.dir / "content").iterdir())) == 1 and (site.dir / "내파일.txt").exists()
    assert site.run("--verify") == 0


def test_verify_explains_an_empty_folder(site):
    site.dir.mkdir()
    assert site.run("--verify") == 1 and "latest.json" in site.out and "Traceback" not in site.out


def test_ai_model_is_not_served_and_a_changed_one_is_refused(site):
    """서버 업데이트는 자료와 기능 개선만(2027-01-02 사용자 결정). AI 모델이 바뀐 판을 말없이 내면 업데이트한 PC의 AI가 꺼진다."""
    assert site.release("0.1.530") == 0, site.out
    assert "llm" not in site.feed()["models"] and site.release("0.1.531") == 0, site.out
    site.pins["llm"] = {"model_id": "new", "sha256": "ab" * 32}
    assert site.release("0.1.532") == 1 and "AI 모델" in site.out and site.feed()["app"]["version"] == "0.1.531"


def test_works_without_pinned_models(site):
    """Windows 업데이트 흐름 시험(tests/smoke/update_site.py)은 모델 없이 발행한다."""
    site.pins.clear()
    assert site.release("0.1.530") == 0, site.out
