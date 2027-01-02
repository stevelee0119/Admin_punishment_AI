"""서명된 자료 업데이트 파일(.daup)을 골라 적용하기 (PRD §13.2).

패키지(ZIP): manifest.json, manifest.sig(Ed25519 서명, base64), files/<이름>.
manifest: type('content' 자료 하나 | 'bundle' 자료 묶음), version, min_app_version, files[{name,size,sha256}], signing_key_id.
- 서명·경로·크기·파일 목록 검사는 package.py, 자료 묶음의 적용은 bundle.py(서버에서 받은 묶음은 잠금을 풀 때 스스로 적용).
- 적용 전 안전 백업(pre_update). 같은 ID의 검토 완료 자료를 미검토 자료가 덮어쓰지 못한다.
- 프로그램 업데이트는 데스크톱 본체가 맡는다(apps/desktop/main/updater.mjs).
"""
from __future__ import annotations

import json
import os
import tempfile
import time
import zipfile
from pathlib import Path

from . import bundle, package as P
from ..domain.errors import ApiError
from ..repositories.db import Database
from ..retrieval import knowledge
from ..version import APP_VERSION

ALLOWED_FILES = {"package.json", "articles.json", "attachments.json"}
NOTICE = "적용 전에 현재 자료를 자동으로 안전 백업합니다. 이미 만든 문서와 사건별 수신처는 바뀌지 않습니다."
_TOKENS: dict[str, dict] = {}


def _ver(v: str) -> tuple[int, ...]:
    try:
        return tuple(int(x) for x in v.split("-")[0].split("."))
    except ValueError as exc:
        raise ApiError(422, "UPDATE_BAD_VERSION", "버전 형식이 올바르지 않습니다.") from exc


def _check_newer(cur: str | None, new: str) -> None:
    if cur and _ver(cur) >= _ver(new):
        raise ApiError(422, "UPDATE_NOT_NEWER", f"이미 같은 버전 이상({cur})이 설치되어 있습니다.")


def _token(run, version: str) -> str:
    token = os.urandom(16).hex()
    _TOKENS[token] = {"run": run, "version": version, "expires": time.time() + 900}
    return token


def _inspect_one(db: Database, zf: zipfile.ZipFile, names: list[str], m: dict) -> dict:
    """자료 하나(법령 또는 교재)."""
    payload = P.check_files(zf, names, m, ALLOWED_FILES.__contains__)
    pkg = json.loads(zf.read("files/package.json"))
    cur = db.q1("SELECT version, review_state FROM content_packages WHERE id = ?", (m.get("package_id"),))
    if pkg.get("package_id") != m.get("package_id") or pkg.get("version") != m.get("version"):
        raise ApiError(422, "UPDATE_MISMATCH", "패키지 정보가 manifest와 다릅니다.")
    _check_newer(cur["version"] if cur else None, m["version"])
    P.check_downgrade(cur, pkg)
    articles = P.check_content(pkg, json.loads(zf.read("files/articles.json")) if "articles.json" in payload else [])

    def run() -> dict:
        with tempfile.TemporaryDirectory() as td:
            for name in payload:
                (Path(td) / name).write_bytes(zf.read("files/" + name))
            if "attachments.json" not in payload:
                (Path(td) / "attachments.json").write_text("[]", "utf-8")
            return knowledge.install_package(db, Path(td), issuer=m["signing_key_id"])
    return {"inspect_token": _token(run, m["version"]), "package_id": m["package_id"], "version": m["version"],
            "previous_version": cur["version"] if cur else None, "signing_key_id": m["signing_key_id"], "review_state": pkg.get("review_state"),
            "article_count": len(articles), "changes": P.diff(db, m["package_id"], articles), "notice": NOTICE}


def _inspect_bundle(db: Database, zf: zipfile.ZipFile, names: list[str], m: dict) -> dict:
    """자료 묶음. 서버를 쓸 수 없을 때 같은 파일을 직접 골라 적용한다."""
    b = bundle.from_package(zf, names, m)
    cur = bundle.applied_version(db)
    _check_newer(cur, b.version)
    changes = bundle.preview(db, b)
    count = changes.pop("article_count")
    return {"inspect_token": _token(lambda: {**bundle.apply(db, b), "installed": True}, b.version), "package_id": "bundle", "version": b.version,
            "previous_version": cur, "signing_key_id": m["signing_key_id"], "review_state": None, "article_count": count, "changes": changes, "notice": NOTICE}


def inspect(db: Database, path: Path, development: bool) -> dict:
    zf, names = P.open_package(path.read_bytes())
    m = P.signed_manifest(zf, names, development)
    kind = {"content": _inspect_one, "bundle": _inspect_bundle}.get(m.get("type"))
    if not kind:
        raise ApiError(422, "UPDATE_TYPE", "이 앱에서 적용할 수 없는 업데이트 종류입니다(앱 실행파일 업데이트는 설치 프로그램으로 합니다).")
    if _ver(APP_VERSION) < _ver(m.get("min_app_version", "0")):
        raise ApiError(422, "UPDATE_APP_TOO_OLD", "이 업데이트에는 더 새로운 앱 버전이 필요합니다.")
    return kind(db, zf, names, m)


def commit(db: Database, token: str, before_install) -> dict:
    t = _TOKENS.pop(token, None)
    if not t or t["expires"] < time.time():
        raise ApiError(409, "UPDATE_TOKEN_EXPIRED", "업데이트 검사를 다시 해 주세요.")
    safety = before_install()  # 안전 백업
    return {**t["run"](), "safety_backup": safety.get("file_name"), "version": t["version"]}
