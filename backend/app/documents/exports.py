"""파일로 내보내기: 파일 이름·폴더, 한 문서·공개 서식·문서 전체(zip)."""
from __future__ import annotations

import logging
import os
import re
import zipfile
from datetime import date
from pathlib import Path

from .. import logs
from ..domain.errors import ApiError, not_found
from ..domain.util import new_id, now_utc
from ..repositories.db import Database
from . import package
from .templates import CATALOG, _template_of, templates_for_step
from .versions import _render, _version_row, _with_context, load_blob


_BAD_NAME = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def _safe(s: str) -> str:
    """Windows 파일 이름에 쓸 수 없는 글자를 뺀다(한글·괄호·「」는 그대로)."""
    return _BAD_NAME.sub("", s).strip().rstrip(".")


def case_folder_name(case: dict) -> str:
    """사건별 저장 폴더 이름: 사건명(예: '홍길동 병 징계사건'). 이름이 없으면 내부 번호."""
    return _safe(case.get("title") or "") or _safe(case.get("internal_number") or "") or "사건"


def export_base_name(case: dict, type_id: str, today: date | None = None) -> str:
    """내보낼 파일의 기본 이름(확장자 제외): 'YYMMDD 문서명(계급 성명)'. 예: '261202 징계혐의사실조사결과보고(상병 이창민)'.

    문서명은 서식 이름에서 띄어쓰기를 뺀 것, 계급·성명은 대상자 정보(둘 다 없으면 사건 내부번호). 날짜는 이 PC의 오늘 날짜.
    (2026-12-02 사용자 요청)
    """
    t = _template_of(type_id)
    subj = case.get("subject") or {}
    who = " ".join(str(subj.get(k, {}).get("value") or "").strip() for k in ("rank", "name")).strip()
    day = (today or date.today()).strftime("%y%m%d")
    title = _safe(t.title.replace(" ", ""))
    suffix = "_개발용예시" if t.origin == "development_sample" else ""
    return f"{day} {title}({_safe(who) or case['internal_number']}){suffix}"


def _free_name(dest_dir: Path, base: str) -> str:
    name, i = base + ".hwpx", 2
    while (dest_dir / name).exists():  # 기존 파일(한글에서 편집했거나 열려 있을 수 있음)을 덮어쓰지 않는다.
        name = f"{base}({i}).hwpx"
        i += 1
    return name


def export(db: Database, blobs_dir: Path, blob_key: bytes, version_id: str, case: dict, dest_dir: Path,
           capability_id: str, file_name: str | None = None) -> dict:
    """초안을 HWPX 파일로 내보낸다. file_name이 있으면(사용자가 저장 대화상자에서 고른 이름, 덮어쓰기 확인은 OS 대화상자가 함)
    그 이름으로, 없으면 기본 이름에 (2)·(3)을 붙여 기존 파일을 덮어쓰지 않는다."""
    v = _version_row(db, version_id)
    if case["id"] != v["case_id"]:
        raise not_found("문서 버전")
    data = load_blob(db, blobs_dir, blob_key, v["blob_id"])
    dest_dir.mkdir(parents=True, exist_ok=True)
    name = file_name or _free_name(dest_dir, export_base_name(case, v["type_id"]))
    final = dest_dir / name
    tmp = dest_dir / (name + ".partial")
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, final)
    except PermissionError as e:  # Windows: 같은 이름 파일이 한글에서 열려 있으면 바꿀 수 없다
        try:
            tmp.unlink(missing_ok=True)
        except OSError as exc:
            logs.once("저장 임시 파일 지우기 실패", exc, logging.INFO)
        raise ApiError(409, "FILE_LOCKED", "같은 이름의 파일이 다른 프로그램(한글 등)에서 열려 있어 저장하지 못했습니다. "
                       "한글에서 그 파일을 닫거나 다른 이름으로 저장해 주세요.") from e
    eid = new_id()
    db.x("INSERT INTO document_exports(id, version_id, export_capability_id, file_name, exported_at) VALUES (?, ?, ?, ?, ?)",
         (eid, version_id, capability_id, name, now_utc()))
    return {"export_id": eid, "file_name": name, "path": str(final),
            "notice": "내보낸 파일은 앱 암호화·자동 백업 범위 밖입니다. 허용된 위치에 보관해 주세요."}


def export_public_form(db: Database, form_id: str, dest_dir: Path, internal_number: str) -> dict:
    """공개 원본 서식(빈 양식) 사본을 내보낸다. 내용을 채우지 않고 원본 그대로 복사한다(검토 전 원본)."""
    t = next((t for t in CATALOG.values() if t.public_form and t.public_form == form_id), None)
    if t is None:
        raise not_found("공개 서식")
    if t.origin == "pending_form":
        # 육군규정 서식을 받기 전(2026-12-05 사용자 요청): 화면의 빈 문서(제목·'공식 서식 아님'·참고 조문)를 그대로 저장한다.
        values, _ = t.build_values(_with_context(db, {}))  # 참고 조문은 DB(설치된 자료 패키지)에서
        data, suffix, kind = _render(t, values), ".hwpx", "빈서식"
        notice = "육군규정 서식을 받기 전의 빈 문서입니다(공식 서식 아님). 서식을 받으면 그 서식으로 바뀝니다."
    else:
        data, suffix, kind, notice = None, None, "원본서식", "공개된 원본 서식의 빈 양식입니다. 법무 검토 전이며 앱이 내용을 채우지 않았습니다."
    if data is not None:
        return _write_blank(dest_dir, f"{internal_number}_{kind}_{t.title.replace(' ', '')}", suffix, data, notice)
    src = t.file
    if src is None or not src.exists():
        raise ApiError(404, "FORM_FILE_MISSING", "원본 서식 파일이 자료 패키지에 없습니다.")
    data = src.read_bytes()
    if src.suffix == ".hwpx":
        package.read_package(data)  # 안전 검사
    return _write_blank(dest_dir, f"{internal_number}_{kind}_{t.label.replace(' ', '')}", src.suffix, data, notice)


def _write_blank(dest_dir: Path, base: str, suffix: str, data: bytes, notice: str) -> dict:
    dest_dir.mkdir(parents=True, exist_ok=True)
    name, i = base + suffix, 2
    while (dest_dir / name).exists():
        name = f"{base}({i}){suffix}"
        i += 1
    tmp = dest_dir / (name + ".partial")
    tmp.write_bytes(data)
    os.replace(tmp, dest_dir / name)
    return {"file_name": name, "path": str(dest_dir / name), "notice": notice}


# --- 사건 종결 전 문서 일괄 내려받기(2026-12-12 사용자 요청: 종결하면 사건 자료를 지우므로 그 전에 문서 전체를 zip 하나로) ---
def zip_base_name(case: dict, today: date | None = None) -> str:
    """일괄 내려받기 zip 기본 이름: 'YYMMDD 사건명 문서 전체'."""
    return f"{(today or date.today()).strftime('%y%m%d')} {case_folder_name(case)} 문서 전체"


def export_all(db: Database, blobs_dir: Path, blob_key: bytes, case: dict, dest: Path, development: bool) -> dict:
    """이 사건에서 만들 수 있는 문서 전체를 단계별 폴더('01단계/…hwpx')로 묶은 zip 하나를 쓴다.

    지금 사건 정보와 같은 판(작성 완료본·한글 수정본 포함)이 있으면 그 파일을, 없으면 지금 사건 정보로 채운 초안을 넣는다
    (판을 새로 저장하지 않는다). 육군규정 서식을 받기 전의 빈 문서(pending_form)는 넣지 않는다."""
    ctx = _with_context(db, case)
    seen: set[str] = set()
    entries: list[tuple[str, bytes]] = []
    skipped: list[str] = []
    for step in range(1, 11):
        for t in templates_for_step(step, development):
            if t.type_id in seen or t.origin == "pending_form":
                continue
            available, _why = t.availability(ctx)
            if not available:
                continue
            seen.add(t.type_id)
            row = db.q1("SELECT dv.* FROM documents d JOIN document_versions dv ON dv.id = d.latest_version_id "
                        "WHERE d.case_id = ? AND d.type_id = ?", (case["id"], t.type_id))
            try:
                if row is not None and row["case_revision"] == case["revision"] and not row["review_required"]:
                    data = load_blob(db, blobs_dir, blob_key, row["blob_id"])
                else:
                    data = _render(t, t.build_values(ctx)[0])
            except Exception:  # noqa: BLE001 — 한 문서가 안 돼도 나머지는 담고 빠진 문서를 알린다
                skipped.append(t.title)
                continue
            entries.append((f"{step:02d}단계/{export_base_name(case, t.type_id)}.hwpx", data))  # 처음 보이는 단계 폴더
    if not entries:
        raise ApiError(422, "NO_DOCUMENTS", "내려받을 문서가 없습니다.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".partial")
    names: set[str] = set()
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in entries:
                base, n = name, 2
                while name in names:  # 같은 이름(같은 날 같은 서식)이 겹치지 않게
                    name = base[:-5] + f"({n}).hwpx"
                    n += 1
                names.add(name)
                z.writestr(name, data)
        os.replace(tmp, dest)
    except PermissionError as e:
        tmp.unlink(missing_ok=True)
        raise ApiError(409, "FILE_LOCKED", "같은 이름의 파일이 다른 프로그램에서 열려 있어 저장하지 못했습니다. 다른 이름으로 저장해 주세요.") from e
    return {"file_name": dest.name, "path": str(dest), "count": len(entries), "skipped": skipped,
            "notice": "내려받은 파일은 앱 암호화·자동 백업 범위 밖입니다. 허용된 위치에 보관해 주세요."}
