"""DocumentService (PRD §3.6, §10).

- 필수값이 빠져도 누락 표기를 넣은 초안은 생성·저장할 수 있다.
- '작성 완료'는 필수값 충족 + 템플릿 검토 상태 + 최신성 + 사용자 확인을 서버에서 검사한다.
- 생성 버전은 불변이며 재생성은 새 버전이다. 내보내기는 기존 파일을 덮어쓰지 않는다.
"""
from __future__ import annotations

import hashlib
import re
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ..domain.errors import ApiError, not_found, revision_conflict
from ..domain.util import dumps, loads, new_id, now_utc
from ..repositories.db import Database
from ..rules.engine import RULESET_VERSION
from ..security import crypto
from . import catalog_b2 as B2
from . import catalog_c as C
from . import catalog_forms as F
from . import devtemplate, hwpx

BLOB_FORMAT = b"da-blob-v1"


@dataclass(frozen=True)
class TemplateDef:
    type_id: str
    title: str
    step: int
    form_kind: str  # official | assistant
    review_state: str  # draft | under_review | reviewed
    origin: str  # official_public(공개 별지 원본) | attachment(공식 서식이 지정한 붙임·별지, 양식 없음)
    version: str
    lines: tuple[tuple[str, str], ...]
    build_values: Callable[[dict], tuple[dict, list[dict]]]
    availability: Callable[[dict], tuple[bool, str | None]] = B2.always
    optional: bool = False
    # 공개 원본 서식 후보(빈 양식 내려받기용). 법무 검토 전이며 자동 채움에 쓰지 않는다.
    public_form: str | None = None
    also_steps: tuple[int, ...] = ()  # 이 단계들에서도 우측에 보여 줌(붙임 「징계혐의사실」은 1단계부터, 사용자 결정 2026-11-30)


def _v(cell):
    return cell.get("value") if cell and cell.get("knowledge_state") == "known" else None


def _act_date_text(a: dict) -> tuple[str | None, str | None]:
    f = a["fields"]
    mode = _v(f.get("date_mode"))
    if mode == "exact" and _v(f.get("date_exact")):
        return _v(f.get("date_exact")) + " (단일일)", None
    if mode == "range" and _v(f.get("date_start")) and _v(f.get("date_end")):
        return f"{_v(f.get('date_start'))} ~ {_v(f.get('date_end'))} (기간)", None
    if mode == "free_text" and _v(f.get("date_text")):
        return f"{_v(f.get('date_text'))} (원문, 계산 불가)", "행위 기간"
    return None, "행위 일자"


def _d01_values(case: dict) -> tuple[dict, list[dict]]:
    missing: list[dict] = []

    def need(path: str, label: str, val):
        if val in (None, ""):
            missing.append({"path": path, "label": label})
            return f"[미입력: {label}]"
        return val

    s = case["subject"]
    values = {
        "internal_number": case["internal_number"],
        "subject_name": need("/subject/name", "성명", _v(s.get("name"))),
        "subject_rank": need("/subject/rank", "계급", _v(s.get("rank"))),
        "subject_unit": need("/subject/unit", "소속", _v(s.get("unit"))),
        "official_number": _v(case["case_fields"].get("official_number")) or "(선택 입력 · 미입력)",
    }
    rows = []
    if not case["acts"]:
        missing.append({"path": "acts", "label": "행위"})
        rows.append("[미입력: 행위]")
    for a in case["acts"]:
        title = _v(a["fields"].get("title")) or _v(a["fields"].get("content"))
        if not title:
            missing.append({"path": f"/acts/{a['id']}/title", "label": f"행위 {a['position']} 행위명"})
            title = "[미입력: 행위명]"
        d, miss = _act_date_text(a)
        if miss:
            missing.append({"path": f"/acts/{a['id']}/date_mode", "label": f"행위 {a['position']} {miss}"})
            d = f"[확인 필요: {miss}]" if miss == "행위 기간" else f"[미입력: {miss}]"
        rows.append(f"{a['position']}. {title} — {d}")
    values["acts_block"] = rows
    return values, missing


def _d02_values(case: dict) -> tuple[dict, list[dict]]:
    missing: list[dict] = []
    rows = []
    if not case["acts"]:
        missing.append({"path": "acts", "label": "행위"})
        rows.append("[미입력: 행위]")
    for a in case["acts"]:
        f = a["fields"]
        content = _v(f.get("content"))
        loc = _v(f.get("location"))
        d, miss = _act_date_text(a)
        if not content:
            missing.append({"path": f"/acts/{a['id']}/content", "label": f"행위 {a['position']} 행위 내용"})
        if not loc:
            missing.append({"path": f"/acts/{a['id']}/location", "label": f"행위 {a['position']} 장소"})
        if miss:
            missing.append({"path": f"/acts/{a['id']}/date_mode", "label": f"행위 {a['position']} {miss}"})
        rows.append(
            f"{a['position']}. 일시: {d or '[미입력: 행위 일자]'} / 장소: {loc or '[미입력: 장소]'} / "
            f"내용: {content or '[미입력: 행위 내용]'}"
        )
    name = _v(case["subject"].get("name")) or "[미입력: 성명]"
    return {"internal_number": case["internal_number"], "subject_name": name, "facts_block": rows}, missing


CATALOG: dict[str, TemplateDef] = {
    "D34": TemplateDef("D34", "징계등 절차 진행 중지 통보서", 1, "official", "under_review", "official_public", "훈령3084-별지5의2",
                       (("인적 사항", "subject"), ("대상 사건", "notice")), B2.official_d34, B2.only_not_proceed,
                       public_form="ADM_3084:별지5의2"),
    "D36": TemplateDef("D36", "징계절차 중지결정서", 1, "official", "under_review", "official_public", "훈령3084-별지5",
                       (("징계혐의자", "subject"), ("중지사유", "reason")), F.official_d36, B2.only_not_proceed,
                       public_form="ADM_3084:별지5"),
    "D09": TemplateDef("D09", "징계혐의 사실조사결과 보고", 4, "official", "under_review", "official_public", "훈령3084-별지1",
                       (("징계혐의자", "subject"), ("징계건명", "charge"), ("징계혐의사실", "facts"), ("증거요지", "evidence"), ("정상자료", "mitigation"),
                        ("건의", "suggestion"), ("조사 의견", "opinion"), ("붙임", "attachment")),
                       B2.official_d09, public_form="ADM_3084:별지1"),
    # 별지 제1호가 '붙임 「징계혐의사실」'로 지정한 문서. 공식 양식이 없어 기재례 형식 본문만 둔다(임의 양식 아님).
    "D09A": TemplateDef("D09A", "붙임 「징계혐의사실」", 4, "official", "under_review", "attachment", "붙임-1",
                        (("", "facts_block"),), F.d09a, also_steps=(1, 2, 3)),
    "D35": TemplateDef("D35", "확인서", 4, "official", "under_review", "official_public", "훈령3084-별지2",
                       (("인적사항", "subject"), ("작성자", "writer")), F.official_d35, F.only_request,
                       public_form="ADM_3084:별지2"),
    "D33": TemplateDef("D33", "경고장", 4, "official", "under_review", "official_public", "훈령3084-별지4",
                       (("대상자", "subject"), ("징계건명", "charge")), F.official_d33, F.only_warning,
                       public_form="ADM_3084:별지4"),
    "D12": TemplateDef("D12", "징계의결등 요구 고지서", 5, "official", "under_review", "official_public", "훈령3084-별지6",
                       (("심의대상자", "subject"), ("징계사유(징계심의대상사실)", "reason"), ("위원회 예정일시", "hearing"),
                        ("징계부가금 부과 대상", "surcharge"), ("안내", "notice")), C.official_d12, public_form="ADM_3084:별지6"),
    "D13": TemplateDef("D13", "출석통지서", 5, "official", "under_review", "official_public", "훈령3084-별지6의2",
                       (("심의대상자", "subject"), ("출석 이유", "reason"), ("출석 일시", "when"), ("출석 장소", "place"),
                        ("찾아오는 방법", "directions")), C.official_d13, public_form="ADM_3084:별지6의2"),
    "D17": TemplateDef("D17", "징계등 의결서", 6, "official", "under_review", "official_public", "훈령3084-별지9",
                       (("심의대상자", "subject"), ("의결주문", "decision"), ("비행건명", "charge"), ("징계등 혐의사실", "facts"),
                        ("심사개요(사용자 입력 기록)", "record"), ("안내", "notice")), C.official_d17, public_form="ADM_3084:별지9"),
    "D21": TemplateDef("D21", "징계처분서", 8, "official", "under_review", "official_public", "훈령3084-별지16",
                       (("대상자", "subject"), ("처분", "disposition"), ("비행건명", "charge"), ("처분이유", "reason"), ("별지", "attachment")),
                       C.official_d21, public_form="ADM_3084:별지16"),
    "D21S": TemplateDef("D21S", "징계대상사실(처분서 별지)", 8, "official", "under_review", "attachment", "붙임-16",
                        (("", "facts_block"),), C.d21s),
    "D22": TemplateDef("D22", "수령증", 8, "official", "under_review", "official_public", "훈령3084-별지16의2",
                       (("수령인", "receiver"), ("수령 서류", "documents"), ("수령 일시", "received_at")), C.official_d22,
                       public_form="ADM_3084:별지16의2"),
    "D23": TemplateDef("D23", "징계처분등 결과 통보서(피해자)", 8, "official", "under_review", "official_public", "훈령3084-별지17",
                       (("대상자", "subject"), ("의결 결과", "decision"), ("처분 결과", "disposition"), ("처분일", "date"), ("안내", "notice")),
                       C.official_d23, C.victim_result, public_form="ADM_3084:별지17"),
}


def templates_for_step(step: int, development: bool) -> list[TemplateDef]:
    # 개발용 예시 서식은 development 프로필에서만 활성화한다(PRD §10.2).
    return [t for t in CATALOG.values() if (t.step == step or step in t.also_steps) and (development or t.origin != "development_sample")]


def _template_bytes(t: TemplateDef) -> bytes:
    if t.origin == "official_public":
        doc, label = t.public_form.split(":", 1)
        return (FORMS_DIR / doc / f"{label}.hwpx").read_bytes()
    if t.origin == "attachment":
        return devtemplate.build_template(t.title.split("(")[0].replace("붙임 ", "").strip("「」"), list(t.lines), banner=None)
    return devtemplate.build_template(t.title, list(t.lines))


def _render(t: TemplateDef, values: dict) -> bytes:
    if t.origin == "official_public":
        from . import official  # noqa: PLC0415
        return official.render(_template_bytes(t), values["__ops__"])
    return hwpx.render(_template_bytes(t), values)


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
                 "authority.title", "authority.rank", "authority.name")


def settings_values(db: Database) -> dict:
    return {r["key"]: loads(r["value_json"]) for r in db.q("SELECT key, value_json FROM settings") if r["key"] in SETTINGS_KEYS}


def with_settings(case: dict, values: dict) -> dict:
    return {**case, "settings": {k: values.get(k) for k in SETTINGS_KEYS if values.get(k)}}


def form_label(t: TemplateDef) -> str:
    if t.origin == "attachment":
        return "붙임(공식 서식이 지정한 문서 · 양식 없음, 기재례 형식)"
    doc, label = (t.public_form or ":").split(":", 1)
    m = re.match(r"별지(\d+)(?:의(\d+))?$", label)
    num = f"제{m.group(1)}호" + (f"의{m.group(2)}" if m and m.group(2) else "") if m else label
    name = {"ADM_3084": "국방부 군인·군무원 징계업무처리훈령"}.get(doc, doc)
    return f"{name} 별지 {num}서식"


def layout_for(db: Database, case: dict, type_id: str, development: bool) -> dict:
    """우측 '문서 초안': 현재 사건 정보로 서식을 채운 HWPX의 배치(저장하지 않음)."""
    from . import layout  # noqa: PLC0415
    t = CATALOG.get(type_id)
    if t is None or t not in templates_for_step(t.step, development):
        raise ApiError(404, "TEMPLATE_UNAVAILABLE", "사용할 수 있는 서식이 없습니다.")
    case = with_settings(case, settings_values(db))
    available, why = t.availability(case)
    values, missing = t.build_values(case)
    return {"type_id": type_id, "title": t.title, "available": available, "reason": why, "form_label": form_label(t),
            "layout": layout.extract(_render(t, values)), "missing": missing, "case_revision": case["revision"],
            # 초안에서 바로 고칠 수 있는 칸(작성자란, 대본 §3.2)과 지금 쓰는 작성자 정보
            "editable": ["writer"] if any(k == "writer" for _l, k in t.lines) else [], "writer": F.writer(case)}


# --- 목록·생성·미리보기·완료 ---
def list_for_case(db: Database, case: dict, step: int, development: bool) -> list[dict]:
    case = with_settings(case, settings_values(db))
    out = []
    for t in templates_for_step(step, development):
        available, why = t.availability(case)
        _vals, missing_now = t.build_values(case) if available else ({}, [])
        doc = db.q1("SELECT * FROM documents WHERE case_id = ? AND type_id = ?", (case["id"], t.type_id))
        latest = None
        if doc and doc["latest_version_id"]:
            v = db.q1("SELECT * FROM document_versions WHERE id = ?", (doc["latest_version_id"],))
            latest = _version_dto(v)
        out.append({
            "type_id": t.type_id, "title": t.title, "form_kind": t.form_kind, "review_state": t.review_state,
            "origin": t.origin, "template_version": t.version, "missing_now": missing_now, "latest_version": latest,
            "available": available, "unavailable_reason": why, "optional": t.optional, "public_form": t.public_form,
        })
    return out


def live_preview(db: Database, case: dict, type_id: str, development: bool) -> dict:
    """현재 사건 정보로 만든 초안 미리보기(저장하지 않음). 대화 중 입력이 바뀔 때마다 다시 계산한다."""
    t = CATALOG.get(type_id)
    if t is None or t not in templates_for_step(t.step, development):
        raise ApiError(404, "TEMPLATE_UNAVAILABLE", "사용할 수 있는 서식이 없습니다.")
    case = with_settings(case, settings_values(db))
    available, why = t.availability(case)
    if not available:
        return {"type_id": type_id, "title": t.title, "available": False, "reason": why, "items": [], "missing": []}
    values, missing = t.build_values(case)
    return {"type_id": type_id, "title": t.title, "available": True, "case_revision": case["revision"], "origin": t.origin,
            "items": [{"label": label, "value": values.get(key)} for label, key in t.lines], "missing": missing}


def _version_dto(v) -> dict:
    return {"id": v["id"], "version_no": v["version_no"], "status": v["status"], "case_revision": v["case_revision"],
            "missing": loads(v["missing_json"]), "review_required": bool(v["review_required"]), "created_at": v["created_at"],
            "template_id": v["template_id"], "template_version": v["template_version"]}


def generate(db: Database, blobs_dir: Path, blob_key: bytes, case: dict, type_id: str, expected_revision: int,
             development: bool) -> dict:
    t = CATALOG.get(type_id)
    if t is None or t not in templates_for_step(t.step, development):
        raise ApiError(404, "TEMPLATE_UNAVAILABLE", "사용할 수 있는 서식이 없습니다.")
    if case["revision"] != expected_revision:
        raise revision_conflict()
    case = with_settings(case, settings_values(db))
    available, why = t.availability(case)
    if not available:
        raise ApiError(422, "TEMPLATE_NOT_AVAILABLE", why or "지금은 만들 수 없는 문서입니다.")
    values, missing = t.build_values(case)
    data = _render(t, values)
    values = {k: val for k, val in values.items() if k != "__ops__"}
    with db.tx():
        cur = db.q1("SELECT revision FROM cases WHERE id = ?", (case["id"],))["revision"]
        if cur != expected_revision:
            raise revision_conflict()
        doc = db.q1("SELECT * FROM documents WHERE case_id = ? AND type_id = ?", (case["id"], type_id))
        if doc is None:
            did = new_id()
            db.x("INSERT INTO documents(id, case_id, step, type_id) VALUES (?, ?, ?, ?)", (did, case["id"], t.step, type_id))
        else:
            did = doc["id"]
        n = db.q1("SELECT coalesce(max(version_no), 0) AS n FROM document_versions WHERE document_id = ?", (did,))["n"] + 1
        blob_id, digest = _store_blob(db, blobs_dir, blob_key, data, "application/hwp+zip")
        vid = new_id()
        db.x("INSERT INTO document_versions(id, document_id, version_no, case_revision, snapshot_json, template_id, template_version, "
             "ruleset_version, status, missing_json, review_required, blob_id, digest, created_at) "
             "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, 0, ?, ?, ?)",
             (vid, did, n, cur, dumps(values), t.type_id, t.version, RULESET_VERSION, dumps(missing), blob_id, digest, now_utc()))
        db.x("UPDATE documents SET latest_version_id = ? WHERE id = ?", (vid, did))
    return _version_dto(db.q1("SELECT * FROM document_versions WHERE id = ?", (vid,)))


def _template_of(type_id: str) -> TemplateDef:
    t = CATALOG.get(type_id)
    if t is None:  # 공개 별지에 없는 양식을 정리(2026-11-30)하기 전에 만든 초안
        raise ApiError(404, "RETIRED_FORM", "더 이상 제공하지 않는 양식으로 만든 초안입니다. 공식 서식으로 새로 만들어 주세요.")
    return t


def _version_row(db: Database, version_id: str):
    v = db.q1("SELECT dv.*, d.case_id, d.type_id FROM document_versions dv JOIN documents d ON d.id = dv.document_id WHERE dv.id = ?",
              (version_id,))
    if v is None:
        raise not_found("문서 버전")
    return v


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


def complete(db: Database, version_id: str, case: dict, body: dict) -> dict:
    v = _version_row(db, version_id)
    if case["id"] != v["case_id"]:
        raise not_found("문서 버전")
    if body.get("expected_revision") != case["revision"]:
        raise revision_conflict()
    if body.get("acknowledged") is not True:
        raise ApiError(422, "ACK_REQUIRED", "초안 내용을 확인했다는 표시가 필요합니다.")
    t = _template_of(v["type_id"])
    reasons = []
    if loads(v["missing_json"]):
        reasons.append("필수 입력값이 빠져 있습니다.")
    if t.review_state != "reviewed":
        reasons.append("검토되지 않은 서식은 업무 보조 초안으로만 저장할 수 있습니다.")
    if v["review_required"] or v["case_revision"] != case["revision"]:
        reasons.append("현재 사건정보와 달라 재검토가 필요합니다. 새 버전을 만들어 주세요.")
    if reasons:
        raise ApiError(422, "COMPLETION_BLOCKED", " ".join(reasons), details={"reasons": reasons})
    db.x("UPDATE document_versions SET status = 'completed' WHERE id = ?", (version_id,))
    return _version_dto(db.q1("SELECT * FROM document_versions WHERE id = ?", (version_id,)))


def export(db: Database, blobs_dir: Path, blob_key: bytes, version_id: str, case: dict, dest_dir: Path,
           capability_id: str) -> dict:
    v = _version_row(db, version_id)
    if case["id"] != v["case_id"]:
        raise not_found("문서 버전")
    data = load_blob(db, blobs_dir, blob_key, v["blob_id"])
    t = _template_of(v["type_id"])
    suffix = "_개발용예시" if t.origin == "development_sample" else ""
    base = f"{case['internal_number']}_{t.title.replace(' ', '')}_v{v['version_no']:03d}{suffix}"
    dest_dir.mkdir(parents=True, exist_ok=True)
    name = base + ".hwpx"
    i = 2
    while (dest_dir / name).exists():  # 기존 파일(한글에서 편집했을 수 있음)을 덮어쓰지 않는다.
        name = f"{base}({i}).hwpx"
        i += 1
    final = dest_dir / name
    tmp = dest_dir / (name + ".partial")
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, final)
    eid = new_id()
    db.x("INSERT INTO document_exports(id, version_id, export_capability_id, file_name, exported_at) VALUES (?, ?, ?, ?, ?)",
         (eid, version_id, capability_id, name, now_utc()))
    return {"export_id": eid, "file_name": name, "path": str(final),
            "notice": "내보낸 파일은 앱 암호화·자동 백업 범위 밖입니다. 허용된 위치에 보관해 주세요."}


from ..resources import content_root  # noqa: E402

FORMS_DIR = content_root() / "raw/forms"


def export_public_form(db: Database, form_id: str, dest_dir: Path, internal_number: str) -> dict:
    """공개 원본 서식(빈 양식) 사본을 내보낸다. 내용을 채우지 않고 원본 그대로 복사한다(검토 전 원본)."""
    allowed = {t.public_form for t in CATALOG.values() if t.public_form}
    if form_id not in allowed:
        raise not_found("공개 서식")
    doc, label = form_id.split(":", 1)
    src = None
    for ext in ("hwpx", "hwp"):
        p = FORMS_DIR / doc / f"{label}.{ext}"
        if p.exists():
            src = p
            break
    if src is None:
        raise ApiError(404, "FORM_FILE_MISSING", "원본 서식 파일이 자료 패키지에 없습니다.")
    data = src.read_bytes()
    if src.suffix == ".hwpx":
        hwpx.read_package(data)  # 안전 검사
    dest_dir.mkdir(parents=True, exist_ok=True)
    base = f"{internal_number}_원본서식_{doc}_{label}"
    name, i = base + src.suffix, 2
    while (dest_dir / name).exists():
        name = f"{base}({i}){src.suffix}"
        i += 1
    tmp = dest_dir / (name + ".partial")
    tmp.write_bytes(data)
    os.replace(tmp, dest_dir / name)
    return {"file_name": name, "path": str(dest_dir / name),
            "notice": "공개된 원본 서식의 빈 양식입니다. 법무 검토 전이며 앱이 내용을 채우지 않았습니다."}
