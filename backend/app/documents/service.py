"""DocumentService (PRD §3.6, §10).

- 필수값이 빠져도 초안은 생성·저장할 수 있다. 빠진 값은 서식에 표시 없이 빈칸으로 두고 화면 목록으로만 알린다(사용자 결정 2026-12-02).
- '작성 완료'는 필수값 충족 + 템플릿 검토 상태 + 최신성 + 사용자 확인을 서버에서 검사한다.
- 생성 버전은 불변이며 재생성은 새 버전이다. 내보내기는 기존 파일을 덮어쓰지 않는다.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from datetime import date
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
from . import devtemplate, formsets, hwpx

BLOB_FORMAT = b"da-blob-v1"


@dataclass(frozen=True)
class TemplateDef:
    type_id: str
    title: str
    step: int
    form_kind: str  # official
    review_state: str  # draft | under_review | reviewed
    origin: str  # official_public(공개 서식 원본) | attachment(서식이 가리키는 붙임 문서, 양식 없음) | pending_form(육군규정 서식 대기)
    version: str
    lines: tuple[tuple[str, str], ...]
    build_values: Callable[[dict], tuple[dict, list[dict]]]
    availability: Callable[[dict], tuple[bool, str | None]] = B2.always
    optional: bool = False
    # 빈 원본 서식 내려받기용 식별자(예: 'ADM_3084:별지1'). 붙임 문서는 None.
    public_form: str | None = None
    also_steps: tuple[int, ...] = ()  # 이 단계들에서도 우측에 보여 줌(붙임 「징계혐의사실」은 1단계부터, 사용자 결정 2026-11-30)
    role: str = ""
    label: str = ""  # 서식 묶음 선언의 이름표(예: '별지 제1호서식', 붙임은 붙임 이름)
    note: str = ""  # 붙임 문서 설명(서식 지정 여부)
    file: Path | None = None
    set_id: str = ""
    set_name: str = ""
    anchors: dict | None = None
    # 단계별 보기(2026-12-05 사용자 요청: 7단계는 별지 제9호 중 의결기록 결재란 쪽만, 조치 기재 위치 음영 + 감경·유예 조문)
    views: dict | None = None
    # 글자 크기 통일(서식 묶음 선언 text_size, 예: 표 안 14pt, documents/textsize.py)
    text_size: dict | None = None
    # 한 서식 파일을 나눈 문서(서식 묶음 선언 part: from/until 문구, documents/part.py — 별지 제9호 의결서·의결기록, 2026-12-06)
    part: dict | None = None


# 역할(role) → 채움 함수. 채움 함수는 (미리보기 값, 서식에 쓸 값, 빠진 항목)을 돌려준다. 칸 위치는 서식 묶음 선언에 있다.
ROLES: dict[str, Callable] = {
    "stop_notice": B2.stop_notice, "stop_decision": F.stop_decision, "fact_report": B2.fact_report,
    "fact_attachment": F.fact_attachment, "confirmation": F.confirmation, "warning": F.warning,
    "award_extract": F.award_extract, "statement_form": F.statement_form,
    "request_notice": C.request_notice, "request_notice_attachment": C.request_notice_attachment, "attendance_notice": C.attendance_notice, "resolution": C.resolution, "resolution_record": C.resolution_record,
    "disposition": C.disposition, "disposition_attachment": C.disposition_attachment, "receipt": C.receipt,
    "result_notice": C.result_notice, "victim_schedule_notice": C.victim_schedule_notice,
    "victim_rights_notice": C.victim_rights_notice, "case_record": C.case_record,
    "deferral_notice": C.deferral_notice, "deferral_cancel": C.deferral_cancel, "ballot": C.ballot,
    "nonreferral_reason": F.nonreferral_reason, "prenotice": F.prenotice,  # 서면경고 경로(2026-12-13)
}
# 선언의 condition 키 → 사용 가능 조건
CONDITIONS: dict[str, Callable] = {"always": B2.always, "not_proceed": B2.only_not_proceed, "request": F.only_request,
                                   "warning": F.only_warning, "warning_given": F.warning_given, "nonref_proposed": F.nonref_proposed, "victim_result": C.victim_result,
                                   "victim_schedule": C.victim_schedule, "victim_rights": C.victim_rights_case,
                                   "deferral": C.deferred}


# ---- 문서 초안 직접 고치기(2026-12-03 사용자 요청) ----
# 공식 서식에 채우는 칸 중 글자 칸만 사용자가 문서별로 고칠 수 있다. 다음은 고칠 수 없다:
# - 혐의사실 본문(사실은 확정한 혐의사실을 그대로 씀: facts·reason·facts_ref), 선택란(box), 결재칸(approval·설정에서),
#   '징계권자의 조치'(징계권자가 직접 적는 빈칸, authority_action), 서식 모양 조정용(overview_indent).
NOT_EDITABLE = {"facts", "reason", "facts_ref", "approval", "authority_action", "overview_indent", "member_rows"}
KEY_LABELS = {"official_number": "문서 번호", "subject_ref": "개요의 계급·성명", "duty": "개요의 위반 의무", "authority_unit": "하단 부대 이름",
              "suggestion": "건의", "evidence": "증거요지", "mitigation": "정상자료·정상 참작 사유", "charge": "징계 건명",
              "writer_unit": "작성자 소속", "writer_position": "작성자 직책", "writer_rank": "작성자 계급", "writer_name": "작성자 성명",
              "unit_ref": "소속(본문)", "name_ref": "성명(본문)", "unit_name": "부대 이름", "authority": "징계권자",
              "kind": "징계의 종류", "disposition_date": "처분일"}
# 직접 채운 칸과 같은 '빈 내용' 항목(경로) — 이름표가 서로 다른 경우
KEY_MISSING_PATHS = {"authority_unit": {"settings.authority"}, "evidence": {"materials"}, "duty": {"acts#duty"},
                     "suggestion": {"/case/referral_decision", "/case/warning_planned"}, "charge": {"acts"}}


def doc_overrides(case: dict) -> dict:
    raw = (case.get("case_fields", {}).get("doc_overrides") or {}).get("value")
    try:
        d = json.loads(raw) if raw else {}
    except (ValueError, TypeError):
        return {}
    return d if isinstance(d, dict) else {}


def editable_keys(anchors: dict) -> list[tuple[str, str]]:
    out = []
    for k, a in (anchors or {}).items():
        if k in NOT_EDITABLE or "box" in a or "approval" in a:
            continue
        label = KEY_LABELS.get(k) or a.get("cell") or a.get("after") or k
        out.append((k, str(label).strip()))
    return out


def _apply_overrides(fields: dict, ov: dict, anchors: dict) -> dict:
    allowed = {k for k, _ in editable_keys(anchors)}
    out = dict(fields)
    for k, val in (ov or {}).items():
        if k not in allowed or not isinstance(val, str):
            continue
        out[k] = [x for x in val.split("\n")] if isinstance(fields.get(k), list) or (anchors.get(k) or {}).get("guide_lines") or "lines_after" in (anchors.get(k) or {}) else val
    return out


def _builder(fill: Callable, anchors: dict | None, official_form: bool, type_id: str = "") -> Callable:
    def build(case: dict) -> tuple[dict, list[dict]]:
        preview, fields, missing = fill(case)
        if official_form and type_id:
            ov = doc_overrides(case).get(type_id)
            if ov:
                fields = _apply_overrides(fields, ov, anchors or {})
                fixed = {k for k, val in ov.items() if isinstance(val, str) and val.strip()}
                # 사용자가 직접 채운 칸은 빈 내용 목록에서 뺀다(같은 칸 이름표로 맞춤)
                labels = {lab for k, lab in editable_keys(anchors or {}) if k in fixed}
                paths = set().union(*(KEY_MISSING_PATHS.get(k, set()) for k in fixed)) if fixed else set()
                missing = [m for m in missing if m.get("label") not in labels and m.get("path") not in paths]
        if official_form:
            from . import official  # noqa: PLC0415
            preview = {**preview, "__ops__": official.ops_from(anchors or {}, fields)}
        return preview, missing
    return build


def _hearing_doc(cond: Callable) -> Callable:
    def check(case: dict) -> tuple[bool, str | None]:
        from ..domain import route  # noqa: PLC0415
        if route.warning_path(case):
            return False, "징계의결불요구(서면경고) 사건이라 징계위원회 절차 문서는 만들지 않습니다."
        return cond(case)
    return check


def build_catalog(data: dict) -> dict[str, TemplateDef]:
    """서식 묶음 선언 → 문서 목록. 선언에 없는 역할은 목록에 넣지 않는다(다른 묶음으로 대신하지 않음)."""
    out: dict[str, TemplateDef] = {}
    for f in data["forms"]:
        fill = ROLES.get(f["role"])
        cond = CONDITIONS.get(f["condition"])
        if fill is None or cond is None:
            raise formsets.FormSetError(f"{f['doc']}: 이 프로그램이 모르는 역할·조건입니다({f['role']}, {f['condition']}).")
        official_form = f["kind"] == "official_public"
        path = formsets.form_path(data, f) if official_form else None
        steps = list(f["steps"])
        # 10단계 징계사건기록(D38)은 불요구·서면경고 사건도 만든다(2026-12-14 사용자 결정: 모든 경로가 10단계 결과 정리를 거침)
        if min(steps) >= 5 and f["condition"] not in ("warning", "warning_given", "nonref_proposed") and f["role"] != "case_record":
            cond = _hearing_doc(cond)  # 위원회 절차 문서는 서면경고 사건에서 만들지 않는다(2026-12-13)
        out[f["doc"]] = TemplateDef(
            f["doc"], f["title"], steps[0], "official", data.get("review_state", "under_review"), f["kind"],
            f"{data['set_id']}:{f['label']}", tuple((x[0], x[1]) for x in f.get("preview", [])),
            _builder(fill, f.get("anchors"), official_form, f["doc"]), cond, bool(f.get("optional")),
            f"{path.parent.name}:{path.stem}" if path else (f"PENDING:{f['doc']}" if f["kind"] == "pending_form" else None),
            tuple(steps[1:]) + tuple(f.get("also_steps", [])),
            f["role"], f["label"], f.get("note", ""), path, data["set_id"], data.get("name", ""), f.get("anchors") or {},
            f.get("step_views") or {}, f.get("text_size"), f.get("part"))
    return out


CATALOG: dict[str, TemplateDef] = build_catalog(formsets.load())


def use_set(set_id: str | None = None, base: Path | None = None) -> dict:
    """다른 서식 묶음으로 바꾼다(시험·설정용). CATALOG를 그 자리에서 바꿔 끼운다."""
    data = formsets.load(set_id, base)
    CATALOG.clear()
    CATALOG.update(build_catalog(data))
    return data


def templates_for_step(step: int, development: bool) -> list[TemplateDef]:
    # 개발용 예시 서식은 development 프로필에서만 활성화한다(PRD §10.2).
    return [t for t in CATALOG.values() if (t.step == step or step in t.also_steps) and (development or t.origin != "development_sample")]


def _template_bytes(t: TemplateDef) -> bytes:
    if t.origin == "official_public":
        return t.file.read_bytes()
    if t.origin == "attachment":
        return devtemplate.build_template(t.title.split("(")[0].replace("붙임 ", "").strip("「」"), list(t.lines), banner=None)
    if t.origin == "pending_form":  # 육군규정 서식을 받기 전(2026-12-05): 배치만, '공식 서식 아님' 표시
        return devtemplate.build_template(t.title, list(t.lines), banner=PENDING_BANNER)
    return devtemplate.build_template(t.title, list(t.lines))


def _render(t: TemplateDef, values: dict) -> bytes:
    from . import numbering, tablebreak  # noqa: PLC0415 — 항 간격·들여쓰기 통일, 표 쪽 나눔(모든 문서 공통, 2026-12-05)
    if t.origin == "official_public":
        from . import official  # noqa: PLC0415
        from . import textsize  # noqa: PLC0415
        tpl = textsize.bold_paras(_template_bytes(t), [a.get("para") or a.get("token") for a in t.anchors.values() if a.get("bold")])
        out = textsize.apply(official.render(tpl, values["__ops__"]), t.text_size)
        out = textsize.committee_lines(textsize.page_breaks(out, (t.text_size or {}).get("page_break_before", [])))
        from . import part  # noqa: PLC0415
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
    from .catalog_forms import REF_ARTICLES  # noqa: PLC0415
    case = with_settings(case, settings_values(db))
    arts = {}
    for aid in REF_ARTICLES:
        r = db.q1("SELECT title, text FROM source_articles WHERE id = ?", (aid,))
        if r:
            arts[aid] = (r["title"], r["text"])
    return {**case, "articles": arts}


PENDING_BANNER = "육군규정 서식 확인 시 반영 예정 / 공식 서식 아님"


def form_label(t: TemplateDef) -> str:
    """화면 이름표: 공식 서식은 '<묶음 이름> <서식 이름표>', 붙임은 선언의 이름표와 설명."""
    if t.origin in ("attachment", "pending_form"):
        return f"{t.label} — {t.note}" if t.note else t.label
    return f"{t.set_name} {t.label}".strip()


def layout_for(db: Database, case: dict, type_id: str, development: bool,
               blobs_dir: Path | None = None, blob_key: bytes | None = None) -> dict:
    """우측 '문서 초안': 현재 사건 정보로 서식을 채운 HWPX의 배치(저장하지 않음).
    한글에서 저장한 파일로 만든 판이 지금 사건 정보와 같은 때의 것이면 그 파일을 보인다(2026-12-12 사용자 요청)."""
    from . import layout  # noqa: PLC0415
    t = CATALOG.get(type_id)
    if t is None or t not in templates_for_step(t.step, development):
        raise ApiError(404, "TEMPLATE_UNAVAILABLE", "사용할 수 있는 서식이 없습니다.")
    case = _with_context(db, case)
    available, why = t.availability(case)
    values, missing = t.build_values(case)
    hv = hangul_version(db, case, type_id) if blobs_dir is not None and blob_key is not None else None
    hangul = None
    if hv is not None and hv["case_revision"] == case["revision"]:
        lay = layout.extract(load_blob(db, blobs_dir, blob_key, hv["blob_id"]))
        hangul = {"version_id": hv["id"], "current": True}
        values = {k: v for k, v in values.items() if k != "__ops__"}  # 빈 칸 강조는 프로그램이 만든 초안에서만
    else:
        lay = layout.extract(_render(t, values))
        if hv is not None:
            hangul = {"version_id": hv["id"], "current": False}
    if "__ops__" in values:  # 비워 둔 값 칸을 화면에서만 강조한다(서식 파일에는 표시하지 않음, 사용자 결정 2026-12-02)
        blanks = set(values["__ops__"].blank_cells)
        tables = [b for b in layout.walk(lay) if b["type"] == "table"]
        for ti, tbl in enumerate(tables):
            for c in tbl["cells"]:
                if (ti, c["col"], c["row"]) in blanks:
                    c["blank"] = True
    # 1단계부터 보이는 문서(붙임 「징계혐의사실」): AI가 정리한 부분 노란 표시(화면만, 2026-12-11)
    ai_marked = 1 in (t.step, *t.also_steps) and _mark_polished(lay, case)
    return {"type_id": type_id, "title": t.title, "available": available, "reason": why, "form_label": form_label(t),
            "layout": lay, "missing": missing, "case_revision": case["revision"], "ai_marked": ai_marked, "hangul": hangul,
            # 초안에서 바로 고칠 수 있는 칸(작성자란, 대본 §3.2)과 지금 쓰는 작성자 정보
            "editable": ["writer"] if any(k == "writer" for _l, k in t.lines) else [], "writer": F.writer(case),
            # 직접 고칠 수 있는 칸: 칸 키·이름표·지금 값(자동으로 채운 값 또는 사용자가 고친 값)·고쳤는지
            "edit_fields": _edit_fields(t, case) if t.origin == "official_public" else []}


def _mark_polished(lay: dict, case: dict) -> bool:
    """지금 쓰이는 AI 다듬은 문장(규칙 문장이 다듬을 때와 같은 행위)만 표시한다(2026-12-11 사용자 요청)."""
    from ..dialogue import polish as PL  # noqa: PLC0415
    from ..services import allegation as AL  # noqa: PLC0415
    from . import aimark  # noqa: PLC0415
    pairs = []
    for a in case.get("acts", []):
        f = a["fields"]
        pol, src = (f.get("polished") or {}).get("value"), (f.get("polished_from") or {}).get("value")
        if pol and src and AL.rule_sentence(case, a) == src:
            pairs.append((pol, PL.changed_spans(src, pol)))
    return bool(pairs) and aimark.mark(lay, pairs)


def _edit_fields(t: TemplateDef, case: dict) -> list[dict]:
    fill = ROLES.get(t.role)
    if fill is None:
        return []
    _pv, auto, _m = fill(case)
    ov = doc_overrides(case).get(t.type_id) or {}
    out = []
    for k, label in editable_keys(t.anchors or {}):
        val = auto.get(k)
        auto_text = "\n".join(str(x) for x in val) if isinstance(val, list) else ("" if val is None else str(val))
        if not isinstance(val, (str, list, type(None))):
            continue
        out.append({"key": k, "label": label, "value": ov.get(k, auto_text), "auto": auto_text, "edited": k in ov})
    return out


def _view(db: Database, t: TemplateDef, step: int) -> dict | None:
    """이 단계에서 서식 일부만 보여 줄 때의 보기: from(이 글자가 있는 쪽부터), mark(음영 표시할 글자), 관련 조문 원문."""
    v = (t.views or {}).get(str(step))
    if not v:
        return None
    from ..retrieval import knowledge  # noqa: PLC0415
    arts = []
    for i in v.get("articles", []):  # 조문 전문(원문 그대로, 줄이지 않음)
        r = db.q1("SELECT * FROM source_articles WHERE id = ?", (knowledge.in_force(db, i),))
        if r:
            arts.append(knowledge._article_dto(r))
    return {"from": v.get("from"), "mark": list(v.get("mark", [])), "caption": v.get("caption", ""),
            "articles_title": v.get("articles_title", ""), "articles": arts, "edit": bool(v.get("edit", False)),
            "guide_only": bool(v.get("guide_only", False))}


# --- 목록·생성·미리보기·완료 ---
def list_for_case(db: Database, case: dict, step: int, development: bool) -> list[dict]:
    case = _with_context(db, case)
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
            "form_label": form_label(t), "role": t.role, "view": _view(db, t, step),
        })
    return out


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
    case = _with_context(db, case)
    available, why = t.availability(case)
    if not available:
        raise ApiError(422, "TEMPLATE_NOT_AVAILABLE", why or "지금은 만들 수 없는 문서입니다.")
    values, missing = t.build_values(case)
    data = _render(t, values)
    hwpx.check_xml(data)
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


def complete(db: Database, version_id: str, case: dict, body: dict, confirms_allegation: bool = False) -> dict:
    """confirms_allegation: 이 완료로 혐의사실을 확정하는 경우(별지 제1호·붙임, app.doc_complete) '혐의사실 확정' 빈 항목은 막지 않는다."""
    v = _version_row(db, version_id)
    if case["id"] != v["case_id"]:
        raise not_found("문서 버전")
    if body.get("expected_revision") != case["revision"]:
        raise revision_conflict()
    if body.get("acknowledged") is not True:
        raise ApiError(422, "ACK_REQUIRED", "초안 내용을 확인했다는 표시가 필요합니다.")
    _template_of(v["type_id"])  # 폐지된 서식 버전은 RETIRED_FORM(404)
    # 2026-12-03 사용자 요청: 작성 완료가 막히면 무엇이 빠졌는지·무엇을 해야 하는지 함께 알린다.
    # 서식의 법무 검토 상태(review_state)는 더 이상 작성 완료를 막지 않는다(사용자가 내용을 확인하고 완료하면 다음 단계로 진행).
    # 검토 상태는 문서 카드·미리보기에 그대로 표시한다.
    reasons = []
    stale = bool(v["review_required"] or v["case_revision"] != case["revision"])
    if stale:
        reasons.append("초안을 만든 뒤 사건 정보가 바뀌었어요. ‘작성 완료’를 다시 누르면 최신 내용으로 초안을 새로 만들어 확인해요.")
    missing = [m.get("label") or m.get("path") for m in loads(v["missing_json"]) or []
               if not (confirms_allegation and m.get("path") == "allegation_snapshot")]
    if missing and not stale:
        shown = ", ".join(missing[:6]) + (f" 외 {len(missing) - 6}개" if len(missing) > 6 else "")
        reasons.append(f"빈 내용이 있어 작성 완료할 수 없어요: {shown}. 대화창에 그 내용을 알려 주거나(예: ‘성명은 홍길동이에요’) "
                       "문서 카드의 빈 내용 항목을 눌러 입력한 뒤 ‘작성 완료’를 다시 눌러 주세요(최신 내용으로 초안을 새로 만들어 확인해요)."
                       + (" 징계권자 직위는 설정 › 부대 정보에서 입력할 수 있어요." if any("징계권자" in str(x) for x in missing) else ""))
    if reasons:
        raise ApiError(422, "COMPLETION_BLOCKED", " ".join(reasons), details={"reasons": reasons, "missing": missing})
    if body.get("accept_mismatch") is not True:
        # 직접 고친 글과 사건 정보의 남은 불일치·지금 계급에 없는 건명은 반드시 알린다(2027-01-01 사용자 결정).
        # 담당자가 확인하고 '그대로 작성 완료'를 누르면 완료한다(2026-12-03 '작성 완료를 막지 않는다'와 함께 지킴).
        from ..services import consistency  # noqa: PLC0415
        blob = v["snapshot_json"] or ""
        if HANGUL_MARK in blob:  # 한글에서 저장한 판은 값 묶음이 없어 지금 값으로 본다
            blob = dumps({k: x for k, x in _template_of(v["type_id"]).build_values(_with_context(db, case))[0].items() if k != "__ops__"})
        left = consistency.in_document(case, None if confirms_allegation else blob)
        if left:
            texts = [m["text"] for m in left]
            raise ApiError(422, "MISMATCH_UNRESOLVED", " ".join(texts) + " 대화나 한글에서 고치거나, 확인한 내용이면 ‘그대로 작성 완료’를 눌러 주세요.",
                           details={"mismatches": texts})
    db.x("UPDATE document_versions SET status = 'completed' WHERE id = ?", (version_id,))
    return _version_dto(db.q1("SELECT * FROM document_versions WHERE id = ?", (version_id,)))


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
        except OSError:
            pass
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
        hwpx.read_package(data)  # 안전 검사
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


# --- 한글에서 고쳐 저장한 파일 되가져오기(2026-12-12 사용자 요청) ---
# 사용자 결정: ① 혐의사실 문장을 고치면 혐의사실 자체를 고친다(이후 모든 문서에 반영) ② 여러 문서에 쓰이는 값(징계혐의자 계급·성명·
# 소속·직책·군번)은 사건 정보를 고친다 ③ 그 밖의 칸은 그 문서에만(문서 초안 직접 고치기와 같은 doc_overrides)
# ④ 서식 칸 밖의 수정(문구·줄·글자 모양)은 저장한 파일을 그 문서로 쓴다(사건 정보가 바뀌면 새 초안, 화면에서 되살릴 수 있음).
HANGUL_MARK = "__hangul__"  # 판(version) 값 묶음에 이 표지가 있으면 한글에서 저장한 파일로 만든 판
SUBJECT_KEYS = {"rank": "rank", "name": "name", "unit": "unit", "position": "position", "service_number": "service_number"}


def _subject_parts(shown: str, typed: str, subj: dict) -> dict[str, str] | None:
    """인적사항이 둘 이상 합쳐진 칸('상등병(25-71234567)', '상등병 김가상')을 고친 글에서 바뀐 항목만(2027-01-01, 2026-12-12 결정
    '여러 문서에 쓰이는 징계혐의자 정보는 사건 정보를 고친다'). 칸 이름이 아니라 보이던 글이 사건 정보 값들과 기호로만 이루어졌는지로 본다.
    고친 글이 같은 꼴이 아니거나 계급·군번으로 읽히지 않으면 None(이 문서에만)."""
    from ..domain import ranks  # noqa: PLC0415
    spans: list[tuple[int, int, str]] = []
    for k in sorted(SUBJECT_KEYS, key=lambda k: -len(str((subj.get(k) or {}).get("value") or ""))):
        val = str((subj.get(k) or {}).get("value") or "")
        i = shown.find(val) if val else -1
        if i >= 0 and not any(i < e and s < i + len(val) for s, e, _k in spans):
            spans.append((i, i + len(val), k))
    spans.sort()
    gaps = [shown[a:b] for a, b in zip([0] + [e for _s, e, _k in spans], [s for s, _e, _k in spans] + [len(shown)])]
    if len(spans) < 2 or any(re.search(r"[0-9A-Za-z가-힣]", g) for g in gaps) or not all(g for g in gaps[1:-1]):
        return None
    lit = [r"\s*".join(map(re.escape, g.split())) or r"\s+" for g in gaps[1:-1]]
    rx = r"\s*".join(map(re.escape, gaps[0].split())) + "".join(
        rf"\s*(?P<{k}>\S.*?)\s*" + (lit[n] if n < len(lit) else "") for n, (_s, _e, k) in enumerate(spans)) + r"\s*".join(map(re.escape, gaps[-1].split()))
    m = re.fullmatch(rx, typed.strip())
    if not m or ("rank" in m.groupdict() and not ranks.is_rank(m["rank"])) or ("service_number" in m.groupdict() and not re.fullmatch(r"[\d-]{4,20}", m["service_number"])):
        return None
    return {k: v for k, v in m.groupdict().items() if _stored(k, v) != str(subj[k]["value"])}


def _stored(key: str, v: str) -> str:
    """사건 정보에 저장되는 꼴('상병'은 '상등병'으로 저장되어 바뀐 것이 아니다)."""
    from ..domain import ranks  # noqa: PLC0415
    return ranks.canonical(v) if key == "rank" else v


def _fields_of(t: TemplateDef, case: dict) -> dict:
    fill = ROLES.get(t.role)
    if fill is None:
        return {}
    _pv, fields, _m = fill(case)
    ov = doc_overrides(case).get(t.type_id)
    return _apply_overrides(fields, ov, t.anchors or {}) if ov else fields


def _marked(t: TemplateDef, fields: dict) -> bytes | None:
    """고칠 수 있는 칸마다 표지 글자를 넣어 한 번 더 만든 파일(칸 자리 찾기용, 저장하지 않음)."""
    from . import hwpimport, official  # noqa: PLC0415
    if t.origin != "official_public":
        return None
    f = dict(fields)
    for k, _label in editable_keys(t.anchors or {}):
        if isinstance(f.get(k), str) or f.get(k) is None:
            f[k] = hwpimport.MARK_L + k + hwpimport.MARK_R
    try:
        return _render(t, {"__ops__": official.ops_from(t.anchors or {}, f)})
    except Exception:  # noqa: BLE001 — 표지 글자로 채울 수 없는 서식이면 자리 찾기 없이 견준다
        return None


def _act_lines(case: dict) -> list[tuple[str, str, str, str]]:
    """문서에 보일 수 있는 혐의사실 줄: (행위 id, 'sentence'|'duty', 줄, 문서 용어). 지금 행위와 확정한 스냅샷 모두."""
    from ..services import allegation as AL  # noqa: PLC0415
    acts = list(case.get("acts", []))
    snap = case.get("allegation_snapshot") or {}
    acts += [AL.act_from_snapshot(r) for r in snap.get("content", []) if r.get("act_id")]
    out = []
    for a in acts:
        duty = (a["fields"].get("duty_basis") or {}).get("value")
        for line in AL.compose_act(case, a).split("\n"):
            kind = "duty" if duty and line == duty else "sentence" if "징계혐의자는 " in line else None
            if kind:
                # 같은 건명으로 묶인 항(allegation.group_rows)은 사실 문장 앞의 '그럼에도 불구하고'를 묶음 머리로 올리므로 그 꼴도 둔다
                forms = [line] + ([line.removeprefix(AL.SOFT_LEAD)] if kind == "sentence" and line.startswith(AL.SOFT_LEAD) else [])
                for term in (C.TERM_FACT, C.TERM_HEARING, C.TERM_DISPOSITION):
                    for form in forms:
                        out.append((a["id"], kind, form.replace(C.TERM_FACT, term), term))
    return out


def import_hangul(db: Database, blobs_dir: Path, blob_key: bytes, case: dict, version_id: str, edited: bytes) -> dict:
    """한글에서 저장한 파일을 읽어 바뀐 내용을 사건 정보·혐의사실·이 문서의 칸에 넣을 항목과 새 판(저장한 파일)으로 돌려준다.
    사건 정보에 넣는 일(반영 알림·되돌리기)은 부르는 쪽(dialogue 반영)이 한다. 돌려주는 값:
    {"items": [...], "labels": [...], "free": [...], "changed": bool}"""
    from . import hwpimport  # noqa: PLC0415
    v = _version_row(db, version_id)
    if case["id"] != v["case_id"]:
        raise not_found("문서 버전")
    t = _template_of(v["type_id"])
    orig = load_blob(db, blobs_dir, blob_key, v["blob_id"])
    ctx = _with_context(db, case)
    fields = _fields_of(t, ctx) if t.origin == "official_public" else {}
    keys = dict(editable_keys(t.anchors or {})) if t.origin == "official_public" else {}
    vals = {k: ("\n".join(str(x) for x in fields[k]) if isinstance(fields.get(k), list) else str(fields.get(k) or ""))
            for k in keys}
    rb = hwpimport.read_back(orig, edited, vals, _marked(t, fields) if keys else None, _act_lines(case))
    items, labels = [], []
    acts = {a["id"]: a for a in case.get("acts", [])}
    for aid, text in rb.sentences.items():
        if aid in acts:
            items.append({"path": f"/acts/{aid}/act_sentence", "value": text})
            labels.append(f"{acts[aid]['position']}항 혐의사실 문장")
    for aid, text in rb.duties.items():
        if aid in acts:
            items.append({"path": f"/acts/{aid}/duty_basis", "value": text})
            labels.append(f"{acts[aid]['position']}항 의무 조항 문장")
    ov = dict(doc_overrides(case))
    mine = dict(ov.get(t.type_id) or {})
    subj = case.get("subject") or {}
    for k, new in rb.values.items():
        cur = (subj.get(SUBJECT_KEYS[k]) or {}).get("value") if k in SUBJECT_KEYS else None
        if k in SUBJECT_KEYS and cur is not None and str(cur) == vals.get(k) and _stored(SUBJECT_KEYS[k], new) != str(cur):
            items.append({"path": f"/subject/{SUBJECT_KEYS[k]}", "value": new})  # 사건 정보 값 그대로 채운 칸 → 사건 정보를 고침
            labels.append(keys.get(k) or k)
        elif parts := _subject_parts(vals.get(k) or "", new, subj):
            items += [{"path": f"/subject/{x}", "value": v_} for x, v_ in parts.items()]
            labels.append(keys.get(k) or k)
        else:
            mine[k] = new
            labels.append(f"{keys.get(k) or k}(이 문서에만)")
    if mine != (ov.get(t.type_id) or {}):
        ov[t.type_id] = mine
        items.append({"path": "/case/doc_overrides", "value": json.dumps(ov, ensure_ascii=False)})
    return {"items": items, "labels": labels, "free": rb.free, "changed": rb.changed, "type_id": t.type_id, "title": t.title}


def store_hangul_version(db: Database, blobs_dir: Path, blob_key: bytes, case_id: str, type_id: str, data: bytes) -> dict:
    """한글에서 저장한 파일을 이 문서의 새 판으로 둔다(지금 사건 정보 판 번호와 함께 — 사건 정보가 바뀌면 화면은 새 초안을 보인다)."""
    t = _template_of(type_id)
    with db.tx():
        rev = db.q1("SELECT revision FROM cases WHERE id = ?", (case_id,))["revision"]
        doc = db.q1("SELECT * FROM documents WHERE case_id = ? AND type_id = ?", (case_id, type_id))
        if doc is None:
            did = new_id()
            db.x("INSERT INTO documents(id, case_id, step, type_id) VALUES (?, ?, ?, ?)", (did, case_id, t.step, type_id))
        else:
            did = doc["id"]
        n = db.q1("SELECT coalesce(max(version_no), 0) AS n FROM document_versions WHERE document_id = ?", (did,))["n"] + 1
        blob_id, digest = _store_blob(db, blobs_dir, blob_key, data, "application/hwp+zip")
        vid = new_id()
        db.x("INSERT INTO document_versions(id, document_id, version_no, case_revision, snapshot_json, template_id, template_version, "
             "ruleset_version, status, missing_json, review_required, blob_id, digest, created_at) "
             "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, 0, ?, ?, ?)",
             (vid, did, n, rev, dumps({HANGUL_MARK: True}), t.type_id, t.version, RULESET_VERSION, dumps([]), blob_id, digest, now_utc()))
        db.x("UPDATE documents SET latest_version_id = ? WHERE id = ?", (vid, did))
    return _version_dto(db.q1("SELECT * FROM document_versions WHERE id = ?", (vid,)))


def hangul_version(db: Database, case: dict, type_id: str):
    """이 문서의 최신 판이 한글에서 저장한 파일이면 그 판(아니면 None)."""
    row = db.q1("SELECT dv.* FROM documents d JOIN document_versions dv ON dv.id = d.latest_version_id "
                "WHERE d.case_id = ? AND d.type_id = ?", (case["id"], type_id))
    if row is None or not (loads(row["snapshot_json"]) or {}).get(HANGUL_MARK):
        return None
    return row


def adopt_hangul(db: Database, blobs_dir: Path, blob_key: bytes, case: dict, version_id: str) -> dict:
    """사건 정보가 바뀐 뒤에도 한글에서 저장한 파일을 계속 쓴다(지금 사건 판 번호로 새 판)."""
    v = _version_row(db, version_id)
    if case["id"] != v["case_id"] or not (loads(v["snapshot_json"]) or {}).get(HANGUL_MARK):
        raise not_found("한글 수정본")
    return store_hangul_version(db, blobs_dir, blob_key, case["id"], v["type_id"], load_blob(db, blobs_dir, blob_key, v["blob_id"]))


# --- 사건 종결 전 문서 일괄 내려받기(2026-12-12 사용자 요청: 종결하면 사건 자료를 지우므로 그 전에 문서 전체를 zip 하나로) ---
def zip_base_name(case: dict, today: date | None = None) -> str:
    """일괄 내려받기 zip 기본 이름: 'YYMMDD 사건명 문서 전체'."""
    return f"{(today or date.today()).strftime('%y%m%d')} {case_folder_name(case)} 문서 전체"


def export_all(db: Database, blobs_dir: Path, blob_key: bytes, case: dict, dest: Path, development: bool) -> dict:
    """이 사건에서 만들 수 있는 문서 전체를 단계별 폴더('01단계/…hwpx')로 묶은 zip 하나를 쓴다.

    지금 사건 정보와 같은 판(작성 완료본·한글 수정본 포함)이 있으면 그 파일을, 없으면 지금 사건 정보로 채운 초안을 넣는다
    (판을 새로 저장하지 않는다). 육군규정 서식을 받기 전의 빈 문서(pending_form)는 넣지 않는다."""
    import zipfile  # noqa: PLC0415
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
