"""문서 판: 값 채워 만들기, 암호화 저장·읽기, 판 찾기."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

from ..domain.errors import ApiError, not_found
from ..domain.util import loads, new_id
from ..repositories.db import Database
from ..security import crypto
from . import hwpx, numbering, official, part, tablebreak, textsize
from .catalog_forms import REF_ARTICLES
from .templates import TemplateDef, _template_bytes, _template_of


BLOB_FORMAT = b"da-blob-v1"


def _render(t: TemplateDef, values: dict) -> bytes:
    if t.origin == "official_public":
        tpl = textsize.bold_paras(_template_bytes(t), [a.get("para") or a.get("token") for a in t.anchors.values() if a.get("bold")])
        out = textsize.apply(official.render(tpl, values["__ops__"]), t.text_size)
        out = textsize.committee_lines(textsize.page_breaks(out, (t.text_size or {}).get("page_break_before", [])))
        out = part.apply(out, t.part)
        return tablebreak.paginate(numbering.apply(out, tpl))
    tpl = _template_bytes(t)
    return tablebreak.paginate(numbering.apply(hwpx.render(tpl, values), tpl, body_all=True))


# --- 암호화 blob ---
def _store_blob(db: Database, blobs_dir: Path, blob_key: bytes, data: bytes, media_type: str) -> tuple[str, str]:
    bid = new_id()
    digest = hashlib.sha256(data).hexdigest()
    enc = crypto.seal_bytes(blob_key, data, BLOB_FORMAT + b"|" + bid.encode())
    rel = f"{bid}.enc"
    blobs_dir.mkdir(parents=True, exist_ok=True)
    tmp = blobs_dir / (rel + ".tmp")
    with open(tmp, "wb") as fh:
        fh.write(enc)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, blobs_dir / rel)
    db.x("INSERT INTO managed_blobs(id, relative_path, encrypted_size, digest, media_type, key_version) VALUES (?, ?, ?, ?, ?, 1)",
         (bid, rel, len(enc), digest, media_type))
    return bid, digest


def load_blob(db: Database, blobs_dir: Path, blob_key: bytes, blob_id: str) -> bytes:
    row = db.q1("SELECT * FROM managed_blobs WHERE id = ?", (blob_id,))
    if row is None:
        raise not_found("파일")
    data = crypto.open_bytes(blob_key, (blobs_dir / row["relative_path"]).read_bytes(), BLOB_FORMAT + b"|" + blob_id.encode())
    if hashlib.sha256(data).hexdigest() != row["digest"]:
        raise ApiError(500, "BLOB_DIGEST_MISMATCH", "보관 파일의 무결성 확인에 실패했습니다.")
    return data


# --- 설정(최초 등록 때 받은 작성자·징계권자 정보) ---
SETTINGS_KEYS = ("unit.name", "writer.unit", "writer.position", "writer.rank", "writer.name",
                 "authority.title", "authority.rank", "authority.name", "approval.line")


def settings_values(db: Database) -> dict:
    return {r["key"]: loads(r["value_json"]) for r in db.q("SELECT key, value_json FROM settings") if r["key"] in SETTINGS_KEYS}


def with_settings(case: dict, values: dict) -> dict:
    return {**case, "settings": {k: values.get(k) for k in SETTINGS_KEYS if values.get(k)}}


def _with_context(db: Database, case: dict) -> dict:
    """서식 값을 만들 때 쓰는 설정값과 참고 조문 원문(DB에 설치된 자료 패키지 기준, 자료 업데이트를 따름; 2026-12-05 점검)."""
    case = with_settings(case, settings_values(db))
    arts = {}
    for aid in REF_ARTICLES:
        r = db.q1("SELECT title, text FROM source_articles WHERE id = ?", (aid,))
        if r:
            arts[aid] = (r["title"], r["text"])
    return {**case, "articles": arts}


def _version_dto(v) -> dict:
    return {"id": v["id"], "version_no": v["version_no"], "status": v["status"], "case_revision": v["case_revision"],
            "missing": loads(v["missing_json"]), "review_required": bool(v["review_required"]), "created_at": v["created_at"],
            "template_id": v["template_id"], "template_version": v["template_version"]}


def _version_row(db: Database, version_id: str):
    v = db.q1("SELECT dv.*, d.case_id, d.type_id FROM document_versions dv JOIN documents d ON d.id = dv.document_id WHERE dv.id = ?",
              (version_id,))
    if v is None:
        raise not_found("문서 버전")
    return v


def title_of_version(db: Database, version_id: str) -> str:
    return _template_of(_version_row(db, version_id)["type_id"]).title


def preview(db: Database, version_id: str) -> dict:
    """구조화된 항목·누락 목록의 읽기 전용 미리보기. 한글 페이지 배치 미리보기가 아니다."""
    v = _version_row(db, version_id)
    t = _template_of(v["type_id"])
    snap = loads(v["snapshot_json"])
    items = []
    for label, key in t.lines:
        val = snap.get(key)
        items.append({"label": label, "value": val})
    return {**_version_dto(v), "title": t.title, "items": items, "origin": t.origin, "review_state": t.review_state,
            "notice": "구조화된 항목 미리보기입니다. 한글의 페이지 배치 미리보기가 아닙니다."}
