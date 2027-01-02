"""서명된 업데이트 파일(.daup) 열기와 검사 (PRD §13.2). 자료 하나짜리(content)와 자료 묶음(bundle)이 함께 쓴다.

- 신뢰 공개키는 앱에 내장한다(packages/content/trusted_keys.json, 설치본에도 들어감). 서명 개인키는 앱·저장소에 넣지 않는다.
- 압축 경로 벗어남·중복 이름·비정상 크기·목록에 없는 파일을 거부한다.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import sys
import zipfile

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from ..config import env_str
from ..domain.errors import ApiError
from ..repositories.db import Database
from ..resources import content_root

MAX_TOTAL = 200 * 1024 * 1024
REVIEW_STATES = ("draft", "under_review", "reviewed")
_ARTICLE_FIELDS = ("id", "doc_id", "document_name", "document_kind", "article_locator", "text", "source_url", "source_origin", "retrieved_at", "review_state")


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


def open_package(raw: bytes) -> tuple[zipfile.ZipFile, list[str]]:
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


def signed_manifest(zf: zipfile.ZipFile, names: list[str], development: bool) -> dict:
    """신뢰하는 키로 서명된 manifest."""
    if "manifest.json" not in names or "manifest.sig" not in names:
        raise ApiError(422, "UPDATE_UNSIGNED", "서명된 manifest가 없습니다.")
    mbytes = zf.read("manifest.json")
    try:
        m = json.loads(mbytes)
    except ValueError as exc:
        raise ApiError(422, "UPDATE_FORMAT", "manifest 형식이 올바르지 않습니다.") from exc
    pub = trusted_keys(development).get(m.get("signing_key_id", ""))
    if pub is None:
        raise ApiError(422, "UPDATE_UNTRUSTED_KEY", "신뢰하는 서명 키로 서명된 패키지가 아닙니다.")
    try:
        Ed25519PublicKey.from_public_bytes(pub).verify(base64.b64decode(zf.read("manifest.sig")), mbytes)
    except (InvalidSignature, ValueError) as exc:
        raise ApiError(422, "UPDATE_BAD_SIGNATURE", "서명 검증에 실패했습니다. 패키지가 바뀌었거나 다른 발행자의 것입니다.") from exc
    return m


def check_files(zf: zipfile.ZipFile, names: list[str], m: dict, allowed) -> set[str]:
    """manifest의 파일 목록·크기·확인값이 실제 파일과 같은지. allowed(이름)이 참인 파일만 받는다. 돌려줌: 든 파일 이름."""
    listed = {f["name"]: f for f in m.get("files", [])}
    payload = {n[len("files/"):] for n in names if n.startswith("files/")}
    if set(listed) != payload or not all(allowed(n) for n in payload) or (set(names) - {"manifest.json", "manifest.sig"} - {"files/" + p for p in payload}):
        raise ApiError(422, "UPDATE_FILE_LIST", "manifest의 파일 목록과 실제 파일이 다르거나 허용되지 않은 파일이 있습니다.")
    for name, f in listed.items():
        data = zf.read("files/" + name)
        if len(data) != f.get("size") or hashlib.sha256(data).hexdigest() != f.get("sha256"):
            raise ApiError(422, "UPDATE_HASH", f"{name} 파일 확인에 실패했습니다.")
    return payload


def check_content(pkg: dict, articles) -> list[dict]:
    """조문 자료의 필수 항목과 검토 상태."""
    if not isinstance(articles, list) or any(not isinstance(a, dict) or any(not isinstance(a.get(k), str) or not a.get(k) for k in _ARTICLE_FIELDS) for a in articles):
        raise ApiError(422, "UPDATE_CONTENT_INVALID", "조문 자료 형식이 올바르지 않습니다(필수 항목 누락).")
    if pkg.get("review_state") not in REVIEW_STATES:
        raise ApiError(422, "UPDATE_CONTENT_INVALID", "자료 검토 상태가 올바르지 않습니다.")
    return articles


def check_downgrade(cur, pkg: dict) -> None:
    if cur and cur["review_state"] == "reviewed" and pkg.get("review_state") != "reviewed":
        raise ApiError(422, "UPDATE_REVIEW_DOWNGRADE", "검토를 마친 자료를 검토 전 자료로 덮어쓸 수 없습니다.")


def diff(db: Database, package_id: str, articles: list[dict]) -> dict:
    """추가·삭제·수정 수. 글로 견준다 — 교재처럼 순서 번호가 id인 자료는 한 절을 넣거나 빼면 뒤 id가 모두 밀려,
    id만 견주면 그대로인 대목까지 '수정'으로 센다. 같은 id에서 옛 글·새 글이 모두 다른 판에 없을 때만 수정."""
    old = {r["id"]: r["text"] for r in db.q("SELECT id, text FROM source_articles WHERE package_id = ?", (package_id,))}
    new = {a["id"]: a.get("text") for a in articles}
    old_texts, new_texts = set(old.values()), set(new.values())
    gone, came = old_texts - new_texts, new_texts - old_texts
    changed = sum(1 for k in set(new) & set(old) if old[k] in gone and new[k] in came)
    return {"added": len(came) - changed, "removed": len(gone) - changed, "changed": changed}
