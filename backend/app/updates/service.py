"""서명된 오프라인 자료(법령·서식 원문) 업데이트 (PRD §13.2).

패키지(.daup, ZIP): manifest.json, manifest.sig(Ed25519 서명, base64), files/<이름>.
manifest: package_id, type('content'), version, min_app_version, schema_from/to, files[{name,size,sha256}], signing_key_id.
- 신뢰 공개키는 앱에 내장한다(packages/content/trusted_keys.json, 설치본에도 들어감). 서명 개인키는 앱·저장소에 넣지 않는다.
  개발 프로필에서만 DA_UPDATE_DEV_PUBKEY(base64)로 개발 시험 키를 추가할 수 있다(배포 키와 구분).
- 경로 탈출·ZIP 폭탄·중복 엔트리·목록에 없는 파일·실행 코드를 거절한다.
- 적용 전 안전 백업(pre_update), staging 검증 후 설치. 같은 ID의 검토 완료 자료를 미검토 자료가 덮어쓰지 못한다.
- 앱 실행파일 업데이트는 Windows 설치 패키지 영역이며 이 모듈 범위가 아니다(Windows 시험 미실시).
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from ..config import env_str
from ..domain.errors import ApiError
from ..repositories.db import Database
from ..resources import content_root
from ..retrieval import knowledge
from ..version import APP_VERSION

ALLOWED_FILES = {"package.json", "articles.json", "attachments.json"}
MAX_TOTAL = 200 * 1024 * 1024
_TOKENS: dict[str, dict] = {}


def _decode_key(v: str) -> bytes | None:
    """32바이트 Ed25519 공개키(base64)만 받는다. 형식이 틀린 키는 신뢰 목록에 넣지 않는다."""
    try:
        raw = base64.b64decode(v.strip(), validate=True)
    except (ValueError, TypeError):
        return None
    return raw if len(raw) == 32 else None


def trusted_keys(development: bool) -> dict[str, bytes]:
    """등록된 공개키. 시험용 키(DA_UPDATE_DEV_PUBKEY)는 개발 실행에서만 더하고 설치본에서는 무시한다."""
    p = content_root() / "trusted_keys.json"
    keys: dict[str, bytes] = {}
    if p.exists():
        for k, v in json.loads(p.read_text("utf-8")).get("keys", {}).items():
            raw = _decode_key(v)
            if raw:
                keys[k] = raw
    dev = env_str("DA_UPDATE_DEV_PUBKEY")
    if development and not getattr(sys, "frozen", False) and dev and _decode_key(dev):
        keys["dev-test"] = _decode_key(dev)
    return keys


def _ver(v: str) -> tuple[int, ...]:
    try:
        return tuple(int(x) for x in v.split("-")[0].split("."))
    except ValueError as exc:
        raise ApiError(422, "UPDATE_BAD_VERSION", "버전 형식이 올바르지 않습니다.") from exc


def _open_package(raw: bytes) -> tuple[zipfile.ZipFile, list[str]]:
    """압축 파일을 열고 파일 목록·경로·크기를 확인한다."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile as exc:
        raise ApiError(422, "UPDATE_FORMAT", "업데이트 패키지 형식이 아닙니다.") from exc
    names = zf.namelist()
    if len(names) != len(set(names)):
        raise ApiError(422, "UPDATE_DUPLICATE_ENTRY", "중복된 파일이 있는 패키지는 사용할 수 없습니다.")
    total = 0
    for n in names:
        info = zf.getinfo(n)
        if n.startswith("/") or "\\" in n or ".." in n.split("/"):
            raise ApiError(422, "UPDATE_PATH", "허용되지 않은 경로가 있습니다.")
        total += info.file_size
        if total > MAX_TOTAL or (info.compress_size and info.file_size / info.compress_size > 200):
            raise ApiError(422, "UPDATE_TOO_LARGE", "압축 해제 크기가 비정상적으로 큽니다.")
    return zf, names


def _signed_manifest(zf: zipfile.ZipFile, names: list[str], development: bool) -> dict:
    """신뢰하는 키로 서명된 manifest."""
    if "manifest.json" not in names or "manifest.sig" not in names:
        raise ApiError(422, "UPDATE_UNSIGNED", "서명된 manifest가 없습니다.")
    mbytes = zf.read("manifest.json")
    try:
        m = json.loads(mbytes)
    except ValueError as exc:
        raise ApiError(422, "UPDATE_FORMAT", "manifest 형식이 올바르지 않습니다.") from exc
    keys = trusted_keys(development)
    pub = keys.get(m.get("signing_key_id", ""))
    if pub is None:
        raise ApiError(422, "UPDATE_UNTRUSTED_KEY", "신뢰하는 서명 키로 서명된 패키지가 아닙니다.")
    try:
        Ed25519PublicKey.from_public_bytes(pub).verify(base64.b64decode(zf.read("manifest.sig")), mbytes)
    except (InvalidSignature, ValueError) as exc:
        raise ApiError(422, "UPDATE_BAD_SIGNATURE", "서명 검증에 실패했습니다. 패키지가 바뀌었거나 다른 발행자의 것입니다.") from exc
    if m.get("type") != "content":
        raise ApiError(422, "UPDATE_TYPE", "이 앱에서 적용할 수 없는 업데이트 종류입니다(앱 실행파일 업데이트는 설치 프로그램으로 합니다).")
    if _ver(APP_VERSION) < _ver(m.get("min_app_version", "0")):
        raise ApiError(422, "UPDATE_APP_TOO_OLD", "이 업데이트에는 더 새로운 앱 버전이 필요합니다.")
    return m


def _check_files(zf: zipfile.ZipFile, names: list[str], m: dict) -> set[str]:
    """manifest의 파일 목록·크기·확인값이 실제 파일과 같은지. 돌려줌: 든 파일 이름."""
    listed = {f["name"]: f for f in m.get("files", [])}
    payload = {n[len("files/"):] for n in names if n.startswith("files/")}
    if set(listed) != payload or not payload <= ALLOWED_FILES or (set(names) - {"manifest.json", "manifest.sig"} - {"files/" + p for p in payload}):
        raise ApiError(422, "UPDATE_FILE_LIST", "manifest의 파일 목록과 실제 파일이 다르거나 허용되지 않은 파일이 있습니다.")
    for name, f in listed.items():
        data = zf.read("files/" + name)
        if len(data) != f.get("size") or hashlib.sha256(data).hexdigest() != f.get("sha256"):
            raise ApiError(422, "UPDATE_HASH", f"{name} 파일 확인에 실패했습니다.")
    return payload


def _check_version(cur, m: dict, pkg: dict) -> None:
    """설치된 자료보다 새 판이고, 검토를 마친 자료를 검토 전 자료로 덮지 않는지."""
    if pkg.get("package_id") != m.get("package_id") or pkg.get("version") != m.get("version"):
        raise ApiError(422, "UPDATE_MISMATCH", "패키지 정보가 manifest와 다릅니다.")
    if cur and _ver(cur["version"]) >= _ver(m["version"]):
        raise ApiError(422, "UPDATE_NOT_NEWER", f"이미 같은 버전 이상({cur['version']})이 설치되어 있습니다.")
    if cur and cur["review_state"] == "reviewed" and pkg.get("review_state") != "reviewed":
        raise ApiError(422, "UPDATE_REVIEW_DOWNGRADE", "검토를 마친 자료를 검토 전 자료로 덮어쓸 수 없습니다.")


def _package_articles(zf: zipfile.ZipFile, payload: set[str], pkg: dict) -> list[dict]:
    articles = json.loads(zf.read("files/articles.json")) if "articles.json" in payload else []
    req = ("id", "doc_id", "document_name", "document_kind", "article_locator", "text", "source_url", "source_origin", "retrieved_at", "review_state")
    if not isinstance(articles, list) or any(not isinstance(a, dict) or any(not isinstance(a.get(k), str) or not a.get(k) for k in req) for a in articles):
        raise ApiError(422, "UPDATE_CONTENT_INVALID", "조문 자료 형식이 올바르지 않습니다(필수 항목 누락).")
    if pkg.get("review_state") not in ("draft", "under_review", "reviewed"):
        raise ApiError(422, "UPDATE_CONTENT_INVALID", "자료 검토 상태가 올바르지 않습니다.")
    return articles


def inspect(db: Database, path: Path, development: bool) -> dict:
    raw = path.read_bytes()
    zf, names = _open_package(raw)
    m = _signed_manifest(zf, names, development)
    payload = _check_files(zf, names, m)
    pkg = json.loads(zf.read("files/package.json"))
    cur = db.q1("SELECT version, review_state FROM content_packages WHERE id = ?", (m.get("package_id"),))
    _check_version(cur, m, pkg)
    articles = _package_articles(zf, payload, pkg)
    token = os.urandom(16).hex()
    _TOKENS[token] = {"raw": raw, "manifest": m, "expires": time.time() + 900}
    return {"inspect_token": token, "package_id": m["package_id"], "version": m["version"], "previous_version": cur["version"] if cur else None,
            "signing_key_id": m["signing_key_id"], "review_state": pkg.get("review_state"), "article_count": len(articles),
            "changes": _diff(db, m["package_id"], articles),
            "notice": "적용 전에 현재 자료를 자동으로 안전 백업합니다. 이미 만든 문서와 사건별 수신처는 바뀌지 않습니다."}


def _diff(db: Database, package_id: str, articles: list[dict]) -> dict:
    """추가·삭제·수정 수. 글로 견준다 — 교재처럼 순서 번호가 id인 자료는 한 절을 넣거나 빼면 뒤 id가 모두 밀려,
    id만 견주면 그대로인 대목까지 '수정'으로 센다. 같은 id에서 옛 글·새 글이 모두 다른 판에 없을 때만 수정."""
    old = {r["id"]: r["text"] for r in db.q("SELECT id, text FROM source_articles WHERE package_id = ?", (package_id,))}
    new = {a["id"]: a.get("text") for a in articles}
    old_texts, new_texts = set(old.values()), set(new.values())
    gone, came = old_texts - new_texts, new_texts - old_texts
    changed = sum(1 for k in set(new) & set(old) if old[k] in gone and new[k] in came)
    return {"added": len(came) - changed, "removed": len(gone) - changed, "changed": changed}


def commit(db: Database, token: str, before_install) -> dict:
    t = _TOKENS.pop(token, None)
    if not t or t["expires"] < time.time():
        raise ApiError(409, "UPDATE_TOKEN_EXPIRED", "업데이트 검사를 다시 해 주세요.")
    safety = before_install()  # 안전 백업
    with tempfile.TemporaryDirectory() as td:
        zf = zipfile.ZipFile(io.BytesIO(t["raw"]))
        for f in t["manifest"]["files"]:
            (Path(td) / f["name"]).write_bytes(zf.read("files/" + f["name"]))
        if not (Path(td) / "attachments.json").exists():
            (Path(td) / "attachments.json").write_text("[]", "utf-8")
        res = knowledge.install_package(db, Path(td), issuer=t["manifest"]["signing_key_id"])
    return {**res, "safety_backup": safety.get("file_name"), "version": t["manifest"]["version"]}
