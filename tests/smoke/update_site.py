"""시험용 업데이트 서버 폴더 만들기(tests/smoke/update_windows.mjs가 부른다). 실제 발행 명령(scripts/publish_update.py)을 시험 키로 그대로 쓴다.

사용: python -I tests/smoke/update_site.py keys <작업 폴더>
      python -I tests/smoke/update_site.py app <작업 폴더> <설치 파일> <버전>
      python -I tests/smoke/update_site.py content <작업 폴더> <자료 번호>
작업 폴더에 test.key(암호 없음, 시험용), trusted_keys.json, site/가 생긴다. 모델은 올리지 않는다(모델 받기는 단위 시험).
"""
import base64
import hashlib
import json
import shutil
import sys
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat, load_pem_private_key

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import publish_update as PU  # noqa: E402


def keys(work: Path) -> None:
    k = Ed25519PrivateKey.generate()
    (work / "test.key").write_bytes(k.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    pub = base64.b64encode(k.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()
    (work / "trusted_keys.json").write_text(json.dumps({"keys": {"test": pub}, "spare": []}), "utf-8")


def publish(work: Path, *argv: str) -> int:
    PU.TRUSTED = work / "trusted_keys.json"
    PU.load_private = lambda p: load_pem_private_key(p.read_bytes(), None)
    PU.pins = dict
    return PU.main(["--site", str(work / "site"), "--key", str(work / "test.key"), "--key-id", "test", *argv])


def app(work: Path, setup: Path, version: str) -> int:
    listed = {"app_version": version, "files": [{"name": setup.name, "sha256": hashlib.sha256(setup.read_bytes()).hexdigest()}]}
    (setup.parent / "release-unsigned.json").write_text(json.dumps({"manifest": listed}), "utf-8")
    (work / "notes.txt").write_text(f"{version} 시험 판\n", "utf-8")
    return publish(work, "--setup", str(setup), "--notes", str(work / "notes.txt"))


def content(work: Path, version: str) -> int:
    root = work / "content"
    if root.exists():
        shutil.rmtree(root)
    shutil.copytree(PU.CB.CONTENT, root, ignore=shutil.ignore_patterns("raw", "semantic-index"))
    info = json.loads((root / "bundle.json").read_text("utf-8"))
    (root / "bundle.json").write_text(json.dumps({**info, "version": version}, ensure_ascii=False), "utf-8")
    PU.CB.CONTENT = root
    return publish(work, "--content-only")


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    what, work, *rest = sys.argv[1:]
    w = Path(work)
    w.mkdir(parents=True, exist_ok=True)
    sys.exit({"keys": keys, "app": lambda w, s, v: app(w, Path(s), v), "content": content}[what](w, *rest) or 0)
