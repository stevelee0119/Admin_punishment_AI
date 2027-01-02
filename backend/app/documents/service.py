"""DocumentService (PRD §3.6, §10).

- 필수값이 빠져도 초안은 생성·저장할 수 있다. 빠진 값은 서식에 표시 없이 빈칸으로 두고 화면 목록으로만 알린다(사용자 결정 2026-12-02).
- '작성 완료'는 필수값 충족 + 템플릿 검토 상태 + 최신성 + 사용자 확인을 서버에서 검사한다.
- 생성 버전은 불변이며 재생성은 새 버전이다. 내보내기는 기존 파일을 덮어쓰지 않는다.
"""
from __future__ import annotations

from pathlib import Path

from ..dialogue import polish as PL
from ..domain.errors import ApiError, not_found, revision_conflict
from ..domain.util import dumps, loads
from ..repositories.db import Database
from ..retrieval import knowledge
from ..services import allegation as AL, consistency
from . import agree, aimark, catalog_forms as F, layout, package
from .hangul import hangul_version
from .templates import CATALOG, ROLES, TemplateDef, _template_of, doc_overrides, editable_keys, form_label, templates_for_step
from .versions import HANGUL_MARK, _render, _version_dto, _version_row, _with_context, load_blob, store_version


def _usable(type_id: str, development: bool):
    """이 실행 방식에서 쓸 수 있는 문서 종류. 없으면 오류."""
    t = CATALOG.get(type_id)
    if t is None or t not in templates_for_step(t.step, development):
        raise ApiError(404, "TEMPLATE_UNAVAILABLE", "사용할 수 있는 서식이 없습니다.")
    return t


def layout_for(db: Database, case: dict, type_id: str, development: bool,
               blobs_dir: Path | None = None, blob_key: bytes | None = None) -> dict:
    """우측 '문서 초안': 현재 사건 정보로 서식을 채운 HWPX의 배치(저장하지 않음).
    한글에서 저장한 파일로 만든 판이 지금 사건 정보와 같은 때의 것이면 그 파일을 보인다(2026-12-12 사용자 요청)."""
    t = _usable(type_id, development)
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
            "disagree": agree.disagree(case, t),  # 직접 고친 칸이 지금 사건 정보와 어긋나면 초안 위에 알린다(2027-01-02)
            # 초안에서 바로 고칠 수 있는 칸(작성자란, 대본 §3.2)과 지금 쓰는 작성자 정보
            "editable": ["writer"] if any(k == "writer" for _l, k in t.lines) else [], "writer": F.writer(case),
            # 직접 고칠 수 있는 칸: 칸 키·이름표·지금 값(자동으로 채운 값 또는 사용자가 고친 값)·고쳤는지
            "edit_fields": _edit_fields(t, case) if t.origin == "official_public" else []}


def _mark_polished(lay: dict, case: dict) -> bool:
    """지금 쓰이는 AI 다듬은 문장(규칙 문장이 다듬을 때와 같은 행위)만 표시한다(2026-12-11 사용자 요청)."""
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
    arts = []
    for i in v.get("articles", []):  # 조문 전문(원문 그대로, 줄이지 않음)
        r = db.q1("SELECT * FROM source_articles WHERE id = ?", (knowledge.current_id(db, i),))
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


def generate(db: Database, blobs_dir: Path, blob_key: bytes, case: dict, type_id: str, expected_revision: int,
             development: bool) -> dict:
    t = _usable(type_id, development)
    if case["revision"] != expected_revision:
        raise revision_conflict()
    case = _with_context(db, case)
    available, why = t.availability(case)
    if not available:
        raise ApiError(422, "TEMPLATE_NOT_AVAILABLE", why or "지금은 만들 수 없는 문서입니다.")
    values, missing = t.build_values(case)
    data = _render(t, values)
    package.check_xml(data)
    values = {k: val for k, val in values.items() if k != "__ops__"}
    with db.tx():
        cur = db.q1("SELECT revision FROM cases WHERE id = ?", (case["id"],))["revision"]
        if cur != expected_revision:
            raise revision_conflict()
        return store_version(db, blobs_dir, blob_key, case["id"], t, cur, data, values, missing)


def _stop_on_mismatch(db: Database, case: dict, v, confirms_allegation: bool, data: bytes) -> None:
    """직접 고친 글과 사건 정보의 남은 불일치·지금 계급에 없는 건명은 반드시 알린다(2027-01-01 사용자 결정).
    담당자가 확인하고 '그대로 작성 완료'를 누르면 완료한다(2026-12-03 '작성 완료를 막지 않는다'와 함께 지킴)."""
    blob = v["snapshot_json"] or ""
    from_hangul = HANGUL_MARK in blob
    if from_hangul:  # 한글에서 저장한 판은 값 묶음이 없어 지금 값으로 본다
        blob = dumps({k: x for k, x in _template_of(v["type_id"]).build_values(_with_context(db, case))[0].items() if k != "__ops__"})
    texts = [m["text"] for m in consistency.in_document(case, None if confirms_allegation else blob)]
    texts += agree.before_completion(db, case, _template_of(v["type_id"]), data, from_hangul)
    if texts:
        raise ApiError(422, "MISMATCH_UNRESOLVED", " ".join(texts) + " 대화나 한글에서 고치거나, 확인한 내용이면 ‘그대로 작성 완료’를 눌러 주세요.",
                       details={"mismatches": texts})


def complete(db: Database, blobs_dir: Path, blob_key: bytes, version_id: str, case: dict, body: dict, confirms_allegation: bool = False) -> dict:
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
        _stop_on_mismatch(db, case, v, confirms_allegation, load_blob(db, blobs_dir, blob_key, v["blob_id"]))
    db.x("UPDATE document_versions SET status = 'completed' WHERE id = ?", (version_id,))
    return _version_dto(db.q1("SELECT * FROM document_versions WHERE id = ?", (version_id,)))
