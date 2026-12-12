"""공통 도우미와 1·4단계 채움: 사실조사결과 보고(fact_report), 절차 진행 중지 통보서(stop_notice).

채움 함수는 '역할'(서식 묶음 선언의 role)마다 하나이며 (화면 미리보기 값, 서식에 쓸 값, 빠진 항목)을 돌려준다.
서식에 쓸 값의 이름은 선언(formset.json)의 anchors 이름과 같아야 한다. 칸 위치·서식 문구는 선언에만 둔다.
빠진 값은 서식에 표시하지 않는다(빈칸으로 둠, 사용자 결정 2026-12-02). 화면의 '빈 내용' 목록으로만 알린다.
"""
from __future__ import annotations

import re


def v(cell):
    return cell.get("value") if cell and cell.get("knowledge_state") == "known" else None


class Missing:
    def __init__(self):
        self.items: list[dict] = []

    def need(self, path: str, label: str, val):
        """값이 없으면 빠진 항목에 올리고 빈 문자열을 돌려준다(서식에는 아무 표시도 넣지 않는다)."""
        if val in (None, "", []):
            self.items.append({"path": path, "label": label})
            return ""
        return val


def _fmt_date(d: str | None) -> str | None:
    if not d:
        return None
    y, m, dd = d.split("-")
    return f"{y}. {int(m)}. {int(dd)}."


def _join(*parts) -> str:
    return " ".join(p for p in parts if p)


def _cf(case, k):
    return v(case["case_fields"].get(k))


def _set(case, k):
    return case.get("settings", {}).get(k)


def approval_line(case) -> list[str] | None:
    """설정 › 부대 정보의 결재권자 직책(징계간사부터 징계권자 순). 없으면 서식 결재칸 그대로.
    쉼표로만 나눈다: 직책 이름에 '/'·'·'가 들어가는 경우가 있다('징계/행정심판과장', 2026-12-12 사용자 요청)."""
    raw = _set(case, "approval.line") or ""
    parts = [x.strip() for x in re.split(r"[,，]", raw) if x.strip()]
    return parts or None


# 각 군 참모총장 → 그 군 본부(2026-12-06 사용자 요청: '참모총장' → '육군본부'). 군 이름이 없으면 육군.
_CHIEF = re.compile(r"^(육군|해군|공군)?\s*참모총장$")
_STAFF = re.compile(r"(?:차장|(?<!본)부장|과장|실장|처장|국장|참모장|계장|팀장)$")


def unit_of(case) -> str | None:
    """문서 하단·위원회 이름에 쓸 부대 이름(2026-12-06 사용자 결정): 설정 › 부대 정보의 부대명이 기준.
    부대명이 없을 때만 징계권자 직위에서 만든다(command_unit, 지휘관 직위만)."""
    return _set(case, "unit.name") or command_unit(_cf(case, "authority_title") or authority(case)["title"])


def command_unit(title: str | None) -> str | None:
    """징계권자 직위 → 지휘하는 부대 이름(문서 하단 중앙, 2026-12-03·12-06 사용자 요청).
    '본부근무대장' → '본부근무대', '3대대 8중대장' → '3대대 8중대', '참모총장' → '육군본부'('해군참모총장' → '해군본부'),
    '○○사령관' → '○○사령부'. 그 밖의 직위(끝이 '장'·'사령관'이 아닌 것)는 추정하지 않는다."""
    t = re.sub(r"\s+", " ", (title or "").strip())
    if _STAFF.search(t):
        return None  # 지휘관이 아닌 직위('참모차장' → '참모차'가 되던 오류, 2026-12-06): 짐작하지 않고 부대 정보를 쓴다
    m = _CHIEF.match(t)
    if m:
        return (m.group(1) or "육군") + "본부"
    if len(t) > 3 and t.endswith("사령관"):
        return t[:-1] + "부"
    if len(t) < 2 or not t.endswith("장"):
        return None
    return t[:-1].rstrip() or None


def authority(case) -> dict:
    return {k: _set(case, "authority." + k) or "" for k in ("title", "rank", "name")}


def duty_word(case) -> str | None:
    """개요 '000의무 등을 위반한'의 000 자리(예: 품위유지의무위반(기타) → 품위유지). '의무 등'은 서식 고정 문구다."""
    import re  # noqa: PLC0415
    for a in case["acts"]:
        cat = v(a["fields"].get("charge_category")) or ""
        m = re.match(r"^(.+?)의무", cat)
        if m:
            return m.group(1)
    return None


# ---- 별지: 징계혐의 사실조사결과 보고 ----
def fact_report(case):
    """사실조사결과 보고(훈령 제20조④). 사실은 본문 '※ 붙임 : 「징계혐의사실」 참조'(서식 고정 문구)대로 붙임에만 둔다(사용자 결정 2026-12-02)."""
    from .catalog_c import _charge_names, _charges, _snapshot_rows  # noqa: PLC0415

    m = Missing()
    s = case["subject"]
    name = m.need("/subject/name", "성명", v(s.get("name")))
    rank = m.need("/subject/rank", "계급", v(s.get("rank")))
    unit = m.need("/subject/unit", "소속", v(s.get("unit")))
    sn = m.need("/subject/service_number", "군번", v(s.get("service_number")))
    position = m.need("/subject/position", "직책", v(s.get("position")))
    charge = m.need("acts", "징계 건명", _charges(case))
    _snapshot_rows(case, m)  # 확정 여부만 점검(사실은 붙임 「징계혐의사실」에)
    duty = duty_word(case)
    if not duty:
        m.items.append({"path": "acts#duty", "label": "위반한 의무(개요)"})  # 건명(acts)과 다른 열쇠(화면 목록 key)
    # 건의(사용자 결정 2026-12-02): 담당자가 고른 '징계의결요구'·'징계의결불요구'·'징계의결불요구(서면경고)'.
    # '징계권자의 조치'란은 건의와 관계없이 비운다(2026-12-03 사용자 결정: 서식의 '요구' 문구도 지움, 징계권자가 출력본에 직접 적음).
    decision = _cf(case, "referral_decision")
    if decision == "request":
        suggestion = "징계의결요구"
    elif decision == "not_required":
        word = "징계의결불요구(서면경고)" if _cf(case, "warning_planned") == "yes" else "징계의결불요구"
        reason = m.need("/case/not_required_reason", "의결불요구 이유", _cf(case, "not_required_reason"))
        suggestion = f"{word} (이유: {reason})" if reason else word  # 훈령 제20조④ 후단: 불요구 이유를 적는다
    else:
        m.items.append({"path": "/case/referral_decision", "label": "건의(징계의결요구·불요구)"})
        suggestion = None
    # 증거요지: '강한솔 소령 진술서(2026. 11. 5.)'처럼 작성일이 있으면 괄호로 붙인다(2026-12-03 사용자 점검).
    unit_name = unit_of(case)
    if not unit_name:
        m.items.append({"path": "settings.authority", "label": "부대명(설정 › 부대 정보, 문서 하단 부대 이름)"})
    materials = [f"{v(x['fields'].get('name'))}({_fmt_date(v(x['fields'].get('made_date')))})" if v(x["fields"].get("made_date"))
                 else v(x["fields"].get("name")) for x in case["materials"] if v(x["fields"].get("name"))]
    if not materials:
        m.items.append({"path": "materials", "label": "증거요지"})
    # 정상자료는 '상벌발췌확인서'로 고정(사용자 결정 2026-12-02). 상벌 내역은 상벌발췌확인서에 있다.
    mitigation = ["상벌발췌확인서"]
    fields = {"official_number": _cf(case, "official_number"), "unit": unit, "position": position,
              "rank_sn": f"{rank}({sn})" if rank and sn else rank, "name": name, "charge": table_charge(_charge_names(case)) if charge else None,
              "duty": duty, "subject_ref": f" {rank} {name}" if rank and name else None,
              "evidence": materials, "mitigation": mitigation, "suggestion": suggestion,
              "authority_action": None, "approval": approval_line(case), "authority_unit": unit_name,
              "overview_indent": "  "}  # 개요 본문 첫 글자를 '개' 아래에 맞춤(앞 빈칸 4→3칸, 2026-12-03 사용자 요청)
    preview = {"subject": _join(unit, rank, name), "charge": charge,
               "summary": f"{duty or '000'}의무 등을 위반한 {rank} {name}에 대한 사실조사 결과보고임.",
               "evidence": materials, "mitigation": mitigation, "suggestion": suggestion or "",
               "attachment": "「징계혐의사실」(붙임) — 서식 본문의 ‘※ 붙임 : 「징계혐의사실」 참조’ 그대로"}
    return preview, fields, m.items


# ---- 별지: 징계등 절차 진행 중지 통보서 ----
def stop_notice(case):
    """징계등 절차 진행 중지 통보서(훈령 제23조④, 징계령 제8조)."""
    m = Missing()
    s = case["subject"]
    unit = m.need("/subject/unit", "소속", v(s.get("unit")))
    rank = m.need("/subject/rank", "계급", v(s.get("rank")))
    name = m.need("/subject/name", "성명", v(s.get("name")))
    agency = m.need("/case/notice_agency", "통보기관", _cf(case, "notice_agency"))
    day = m.need("/case/notice_date", "통보일자", _fmt_date(_cf(case, "notice_date")))
    case_no = m.need("/case/notice_case_no", "사건번호", _cf(case, "notice_case_no"))
    fields = {"unit_name": _set(case, "unit.name"), "unit": unit, "rank": rank, "name": name,
              "agency": agency, "notice_date": day, "case_no": case_no}
    return {"subject": _join(unit, rank, name), "notice": " · ".join(x for x in (agency, day, case_no) if x)}, fields, m.items


# ---- 사용 가능 조건 ----
def always(case):
    return True, None


def only_not_proceed(case):
    ok = _cf(case, "notice_kind") == "수사기관" and _cf(case, "proceed_decision") == "not_proceed"
    return ok, None if ok else "수사 개시 통보를 받고 ‘진행하지 않기로 결정’한 경우에 만듭니다(훈령 제23조④)."


def table_charge(names: list[str]) -> str | None:
    """별지 제1호 표의 '징계 건명' 칸(2026-12-05 사용자 요청): 2건이면 '1. …'·'2. …' 항마다 한 줄,
    3건 이상이면 첫 건명 뒤에 ' 등'. 1건은 그대로."""
    if len(names) <= 1:
        return names[0] if names else None
    if len(names) == 2:
        return "\n".join(f"{i}. {n}" for i, n in enumerate(names, start=1))
    return f"{names[0]} 등"
