"""문서와 사건 정보가 맞는지 견준다(2027-01-02 근본 검토: 고친 칸·한글 수정본·이미 전달한 문서가 사건 정보와 어긋나도 알지 못하던 결함).

- 직접 고친 칸은 고칠 때의 자동 값(BASIS)을 함께 둔다. 사실 칸은 사건 정보와 다르면, 글 칸은 고친 뒤 사건 정보가 바뀌었으면 알린다.
- 작성 완료 때는 저장된 최종 파일을 다시 읽어 사건 정보의 사실이 그대로 들어 있는지 본다(어느 길로 고쳤든 같은 답이 나온다).
- 전달한 일시를 적은 문서는 그때의 판과 지금 사건 정보를 견준다.
고치지 않고 알리기만 한다: 맞는 쪽은 담당자가 정한다(작성 완료는 확인하고 그대로 할 수 있다, 2026-12-03·2027-01-01 사용자 결정).
"""
from __future__ import annotations

import json
import re

from ..domain.util import loads
from ..repositories.db import Database
from . import hwpimport
from .templates import CATALOG, FIELDS_KEY, KEY_LABELS, ROLES, TemplateDef, doc_overrides, editable_keys, plain
from .versions import HANGUL_MARK, _render, _with_context

BASIS = "__auto__"  # doc_overrides 안의 {문서: {칸: 고칠 때의 자동 값}}
# 설정(부대 정보)에서 오는 사실: 지휘관이 바뀌어도 이미 전달한 문서가 틀린 것은 아니다
SETTING_CELLS = frozenset({"agency", "authority", "authority_title", "authority_rank", "authority_name", "authority_unit", "unit_name",
                           "committee_unit", "record_unit", "record_committee_unit"})
# 사건 정보의 사실을 그대로 적는 칸: 다르게 고치면 다른 문서와 어긋난다
FACT_CELLS = SETTING_CELLS | {
    "unit", "rank", "name", "service_number", "rank_sn", "position", "subject_ref", "charge", "official_number", "case_no", "notice_date",
    "serial", "date", "deadline", "hearing", "when", "place", "record_charge", "record_name", "decision", "conclusion", "kind",
    "disposition", "disposition_date", "committee", "held_at", "referral_date", "decision_date", "action_date", "action", "received_date"}
# 담당자가 다듬는 글: 고친 뒤 사건 정보가 바뀌었을 때만 알린다
PROSE_CELLS = frozenset({
    "duty", "evidence", "mitigation", "suggestion", "criminal", "awards_ref", "conduct", "future", "gap_facts", "gap_review",
    "participation", "statement", "method", "end_mark", "body", "secretary", "note", "writer_unit", "writer_position", "writer_rank",
    "writer_name", "recipient", "title", "address", "content", "basis", "office_agency", "office_dept", "office_person",
    "office_address", "office_phone", "sender"})
# 전달한 일시를 적는 칸 → 그때 전달한 문서(역할)
DELIVERED = {"notice_received_at": ("request_notice", "request_notice_attachment"), "attend_received_at": ("attendance_notice",),
             "delivered_at": ("disposition", "disposition_attachment")}
LABELS = {"rank": "계급", "name": "성명", "unit": "소속", "service_number": "군번", "when": "출석일시", "place": "출석장소",
          "disposition": "징계처분", "decision": "의결 결과", "conclusion": "의결내용 및 결론", "hearing": "위원회 일시·장소", "reason": "징계사유"}


def _n(text: str) -> str:
    return re.sub(r"\s+", "", text).rstrip(".")


def _short(text: str, n: int = 60) -> str:
    t = re.sub(r"\s+", " ", text).strip()
    return t if len(t) <= n else t[:n].rstrip() + "…"


def _label(t: TemplateDef, key: str) -> str:
    return LABELS.get(key) or KEY_LABELS.get(key) or dict(editable_keys(t.anchors or {})).get(key) or key


def _auto(t: TemplateDef, case: dict) -> dict[str, str]:
    """지금 사건 정보로 채운 칸 값(고친 칸을 반영하지 않음)."""
    fill = ROLES.get(t.role)
    return {k: plain(x) for k, x in fill(case)[1].items()} if fill else {}


def _edits(case: dict, type_id: str) -> tuple[dict, dict]:
    """이 문서에서 직접 고친 칸 값과 고칠 때의 자동 값."""
    ov = doc_overrides(case)
    return ov.get(type_id) or {}, (ov.get(BASIS) or {}).get(type_id) or {}


def with_basis(db: Database, case: dict, raw: str | None) -> str | None:
    """저장할 '직접 고친 내용'에 고칠 때의 자동 값을 붙인다. 그대로 둔 칸은 앞서 적은 기준을 지킨다. 고친 칸이 없으면 None."""
    new = doc_overrides({"case_fields": {"doc_overrides": {"value": raw}}})
    ctx, kept, basis = _with_context(db, case), {}, {}
    for type_id, cells in new.items():
        if type_id == BASIS or not isinstance(cells, dict) or not cells:
            continue
        kept[type_id] = cells
        was, seen = _edits(case, type_id)
        auto = _auto(CATALOG[type_id], ctx) if type_id in CATALOG else {}
        basis[type_id] = {k: seen[k] if k in seen and was.get(k) == val else auto.get(k, "") for k, val in cells.items()}
    return json.dumps({**kept, BASIS: basis}, ensure_ascii=False) if kept else None


def _gap(label: str, mine: str, fact: str) -> str:
    return f"‘{label}’ 칸이 사건 정보와 달라요(이 문서 ‘{_short(mine)}’, 사건 정보 ‘{_short(fact)}’)."


def disagree(ctx: dict, t: TemplateDef, only: list[str] | None = None) -> list[str]:
    """직접 고친 칸 가운데 지금 사건 정보와 어긋나는 것. ctx: 설정이 붙은 사건(versions._with_context). only: 이 칸들만."""
    mine, basis = _edits(ctx, t.type_id)
    if not mine:
        return []
    auto, out = _auto(t, ctx), []
    for key, label in editable_keys(t.anchors or {}):
        val, now = mine.get(key), auto.get(key, "")
        if not isinstance(val, str) or _n(val) == _n(now) or (only is not None and key not in only):
            continue
        if key in FACT_CELLS:
            if now:
                out.append(_gap(LABELS.get(key, label), val, now))
        elif key not in basis or _n(basis[key]) != _n(now):
            out.append(f"‘{LABELS.get(key, label)}’ 칸을 직접 고친 뒤 사건 정보가 바뀌었어요(지금 사건 정보로 만든 글: ‘{_short(now) or '빈칸'}’).")
    return out


def file_gaps(ctx: dict, t: TemplateDef, data: bytes) -> list[str]:
    """최종 파일(한글에서 저장한 것 포함)에 사건 정보의 사실이 그대로 있는지. 고친 칸 값으로 이미 알린 칸은 빼고 본다."""
    facts = {**ctx, "case_fields": {k: x for k, x in ctx["case_fields"].items() if k != "doc_overrides"}}
    fill = ROLES.get(t.role)
    if fill is None:
        return []
    values, _missing = t.build_values(facts)
    want = "\n".join(_n(x) for x in hwpimport.lines(_render(t, values)))
    have = "\n".join(_n(x) for x in hwpimport.lines(data))
    mine, _basis = _edits(ctx, t.type_id)
    preview, fields, _m = fill(facts)
    out = []
    for key in [k for k in fields if k in FACT_CELLS and k not in mine]:
        val = plain(fields[key])
        if len(_n(val)) > 1 and have.count(_n(val)) < want.count(_n(val)):
            out.append(f"최종 파일에 사건 정보의 {_label(t, key)} ‘{_short(val)}’이(가) 빠졌거나 다르게 적혀 있어요.")
    body = plain(fields.get("facts") or preview.get("facts_block"))
    out += [f"최종 파일에 확정한 혐의사실의 글 ‘{_short(x)}’이(가) 그대로 들어 있지 않아요."
            for x in body.split("\n") if len(_n(x)) > 10 and _n(x) in want and _n(x) not in have]
    return out


def before_completion(db: Database, case: dict, t: TemplateDef, data: bytes, from_hangul: bool) -> list[str]:
    """작성 완료 전에 알릴 것. 프로그램이 채운 그대로인 판은 견줄 것이 없다."""
    ctx = _with_context(db, case)
    if not from_hangul and not _edits(case, t.type_id)[0]:
        return []
    out = disagree(ctx, t) + file_gaps(ctx, t, data)
    if from_hangul and (left := [m.get("label") or m.get("path") for m in t.build_values(ctx)[1]]):
        out.append(f"사건 정보에 비어 있는 내용이 있어요: {', '.join(left[:6])}. 한글에서 직접 적었는지 확인해 주세요.")
    return out


def _delivered_version(db: Database, case_id: str, type_id: str, field: str):
    """전달 일시를 적을 때 가장 새 판(그 판을 전달한 것으로 본다). 한글 수정본이면 그 앞의 프로그램 판으로 사실을 견준다."""
    rows = db.q("SELECT dv.* FROM document_versions dv JOIN documents d ON d.id = dv.document_id "
                "WHERE d.case_id = ? AND d.type_id = ? AND dv.created_at <= (SELECT confirmed_at FROM case_facts "
                "WHERE case_id = ? AND scope = 'case' AND field_key = ?) ORDER BY dv.version_no DESC", (case_id, type_id, case_id, field))
    return next(((v, s) for v in rows if not (s := loads(v["snapshot_json"]) or {}).get(HANGUL_MARK)), None)


def _changed_labels(t: TemplateDef, ctx: dict, version, snap: dict) -> list[str]:
    values, missing = t.build_values(ctx)
    was, now = snap.get(FIELDS_KEY) or {}, values.get(FIELDS_KEY) or {}
    out = [_label(t, k) for k in now if k in (FACT_CELLS - SETTING_CELLS) | {"reason"} and k in was and _n(was[k]) != _n(now[k])]
    stale = [m["path"] for m in missing].count("allegation_snapshot") > [m["path"] for m in loads(version["missing_json"]) or []].count("allegation_snapshot")
    if stale or _n(plain(snap.get("facts_block"))) != _n(plain(values.get("facts_block"))):
        out.append("혐의사실")
    return list(dict.fromkeys(out))


def delivered_changed(db: Database, case: dict) -> list[dict]:
    """전달한 뒤 내용이 달라진 문서. 다시 전달하고 전달 일시를 새로 적으면 사라진다."""
    cells, out, ctx = case["case_fields"], [], None
    for field, roles in DELIVERED.items():
        if not (cells.get(field) or {}).get("value"):
            continue
        ctx = ctx or _with_context(db, case)
        for t in (x for x in CATALOG.values() if x.role in roles):
            got = _delivered_version(db, case["id"], t.type_id, field)
            if got and (names := _changed_labels(t, ctx, *got)):
                out.append({"type_id": t.type_id, "text": f"이미 전달한 「{t.title}」의 내용이 달라졌어요({', '.join(names)}). "
                            "다시 만들어 전달해야 하는지 확인해 주세요. 다시 전달했으면 전달 일시를 새로 알려 주세요."})
    return out
