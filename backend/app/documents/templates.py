"""문서 종류 목록(서식 묶음 + 역할별 값 만들기)과 고친 칸 적용."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ..domain import route
from ..domain.errors import ApiError
from . import catalog_b2 as B2, catalog_c as C, catalog_forms as F, devtemplate, formsets, official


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


FIELDS_KEY = "__fields__"  # 판 값 묶음에 함께 두는 서식 칸 값(전달한 뒤 달라졌는지 견줄 때 쓴다, agree.py)


def plain(val) -> str:
    """칸 값을 글로(목록은 줄마다). 글이 아닌 값(고른 칸 번호 등)은 빈 글."""
    if isinstance(val, (list, tuple)):
        return "\n".join(str(x) for x in val)
    return val if isinstance(val, str) else ""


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
            preview = {**preview, FIELDS_KEY: {k: plain(x) for k, x in fields.items()}, "__ops__": official.ops_from(anchors or {}, fields)}
        return preview, missing
    return build


def _hearing_doc(cond: Callable) -> Callable:
    def check(case: dict) -> tuple[bool, str | None]:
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


PENDING_BANNER = "육군규정 서식 확인 시 반영 예정 / 공식 서식 아님"


def form_label(t: TemplateDef) -> str:
    """화면 이름표: 공식 서식은 '<묶음 이름> <서식 이름표>', 붙임은 선언의 이름표와 설명."""
    if t.origin in ("attachment", "pending_form"):
        return f"{t.label} — {t.note}" if t.note else t.label
    return f"{t.set_name} {t.label}".strip()


def _template_of(type_id: str) -> TemplateDef:
    t = CATALOG.get(type_id)
    if t is None:  # 공개 별지에 없는 양식을 정리(2026-11-30)하기 전에 만든 초안
        raise ApiError(404, "RETIRED_FORM", "더 이상 제공하지 않는 양식으로 만든 초안입니다. 공식 서식으로 새로 만들어 주세요.")
    return t
