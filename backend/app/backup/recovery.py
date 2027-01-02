"""저장소가 없거나 깨졌을 때 로그인 전에 되살리는 일(2027-01-02 근본 검토).

예전에는 백업에서 복원하려면 먼저 로그인해야 했다. 저장소가 깨지면 로그인이 되지 않으므로 백업이 있어도 쓸 수 없었다.
- condition: 데이터 폴더만 보고 아는 이상(여는 파일·저장소 본체가 없거나 못 읽음). 열어 봐야 아는 이상은 AppState가 기억한다.
- reopen: 여는 파일만 깨졌으면 백업에 든 봉투로 저장소를 다시 연다(자료를 잃지 않는다).
- start_over: 백업도 없을 때 남은 파일을 옆으로 옮기고 처음부터 시작한다. 지우지 않는다.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

from cryptography.exceptions import InvalidTag

from ..domain.errors import ApiError
from ..repositories.db import Database
from ..security.vault import VaultHeader, derive_subkeys
from . import container
from .service import _unwrap_any

KEPT_PREFIX = "vault.damaged-"  # 사용자가 지울 때까지 둔다(하나뿐인 자료일 수 있다)


def damaged(message: str = "저장소 파일이 없거나 깨져 열 수 없어요. 백업에서 되살릴 수 있어요.") -> ApiError:
    return ApiError(409, "VAULT_DAMAGED", message)


def condition(header: VaultHeader, db_path: Path, backups_dir: Path) -> str | None:
    """이상이 없으면 None(처음 쓰는 PC 포함)."""
    has_db = db_path.exists() and db_path.stat().st_size > 0
    if header.exists():
        return None if has_db else "db_missing"
    if header.path.exists() or header.copy_path.exists():
        return "header_damaged"
    return "header_missing" if has_db or any(backups_dir.glob("*.dabk")) else None


def backups(backups_dir: Path) -> list[dict]:
    """머리글을 읽을 수 있는 이 PC의 백업(새것부터). 저장소를 열지 않고 파일만 본다."""
    out = []
    for p in backups_dir.glob("*.dabk"):
        try:
            h = container.read_header(p).info
            out.append({"id": h["backup_id"], "created_at": h["created_at"], "kind": h["kind"], "app_version": h["app_version"],
                        "file_name": p.name, "questions": list(h["envelopes"].get("questions") or [])})
        except (ApiError, OSError, KeyError, TypeError, AttributeError):
            continue
    return sorted(out, key=lambda b: b["created_at"], reverse=True)


def path_of(backups_dir: Path, backup_id: str) -> Path:
    for b in backups(backups_dir):
        if b["id"] == backup_id:
            return backups_dir / b["file_name"]
    raise ApiError(404, "BACKUP_FILE_MISSING", "백업 파일이 없습니다.")


def reopen(header: VaultHeader, db_path: Path, backups_dir: Path, password: str) -> bytes:
    """백업에 든 봉투 가운데 지금 저장소를 여는 것을 찾아 여는 파일을 되살리고 열쇠를 준다. 저장소가 실제로 열리는지 본 뒤에만 쓴다."""
    matched, tried = False, set()
    for b in backups(backups_dir):
        env = container.read_header(backups_dir / b["file_name"]).info["envelopes"]
        mark = str(env.get("password_envelope"))
        if mark in tried:
            continue
        tried.add(mark)
        try:
            dek = _unwrap_any({"envelopes": env}, password, None)
        except (InvalidTag, ValueError, KeyError, TypeError):
            continue
        matched = True
        if Database.opens(db_path, derive_subkeys(dek)["db"]):
            header.install(env)
            return dek
    if matched:
        raise damaged("비밀번호는 맞지만 저장소를 열 수 없어요. 아래에서 백업을 골라 복원해 주세요.")
    raise ApiError(401, "WRONG_PASSWORD", "이 PC의 백업을 만들 때 쓰던 비밀번호와 맞지 않아요." if tried else "이 PC에 읽을 수 있는 백업이 없어요.")


def start_over(data_dir: Path) -> str:
    """남은 저장소·여는 파일·백업을 한 폴더로 옮긴다. 옮긴 폴더 이름을 준다."""
    kept = data_dir / (KEPT_PREFIX + time.strftime("%Y%m%d%H%M%S"))
    kept.mkdir()
    for name in ("vault", "backups", "vault-header.copy.json", "vault-header.json"):  # 여는 파일은 마지막에(도중에 꺼져도 처음 상태로 보이지 않게)
        if (data_dir / name).exists():
            os.replace(data_dir / name, kept / name)
    return kept.name
