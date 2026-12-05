"""1~4단계 채움: 확인서(confirmation), 경고장(warning), 징계절차 중지결정서(stop_decision), 붙임 「징계혐의사실」(fact_attachment).

- 칸 위치·서식 문구는 서식 묶음 선언(packages/content/form-sets/<묶음>/formset.json)의 앵커에만 둔다(official.py).
- 작성자·징계권자 정보는 최초 등록 때 받은 설정값(case["settings"])을 쓰고, 사건별 작성자 수정(case/writer_override)이 있으면 그것을 쓴다.
- 비어 있는 값은 서식 칸을 비워 둔다(누락 목록으로 알림). 체크란은 사용자가 확인한 경우에만 표시한다.
"""
from __future__ import annotations

import re

from ..domain.fields import VIOLATION_TYPES
from .catalog_b2 import Missing, _fmt_date, authority, v
from .catalog_c import _snapshot_rows


def _cf(case, k):
    return v(case["case_fields"].get(k))


def _set(case, k):
    return case.get("settings", {}).get(k)


def writer(case) -> dict:
    ov = _cf(case, "writer_override")
    if ov and ov.count("|") == 3:
        u, p, r, n = (x.strip() for x in ov.split("|"))
        return {"unit": u, "position": p, "rank": r, "name": n}
    return {k: _set(case, "writer." + k) or "" for k in ("unit", "position", "rank", "name")}


def confirmation(case):
    """확인서(훈령 제20조: 징계의결등 요구 시 관할 징계위원회에 제출). 체크란은 사용자가 확인한 경우에만 표시한다."""
    m = Missing()
    s = case["subject"]
    unit = m.need("/subject/unit", "소속", v(s.get("unit")))
    rank = m.need("/subject/rank", "계급", v(s.get("rank")))
    name = m.need("/subject/name", "성명", v(s.get("name")))
    sn = m.need("/subject/service_number", "군번", v(s.get("service_number")))
    unit_at = v(s.get("unit_at_act")) or unit
    rank_at = v(s.get("rank_at_act")) or rank
    fields = {"unit": [unit, unit_at], "rank": [f"{rank}({sn})" if rank and sn else rank, rank_at], "name": name}
    vt = case["case_fields"].get("violation_types") or {}
    if vt.get("knowledge_state") == "known":
        chosen = set(vt.get("value") or [])
        for i, code in enumerate(VIOLATION_TYPES):
            fields[f"vt_{i + 1}"] = 0 if code in chosen else 1
    else:
        m.items.append({"path": "/case/violation_types", "label": "비위유형 해당 여부"})
    sur = _cf(case, "surcharge_applicable")
    fields["surcharge"] = {"yes": 0, "no": 1}.get(sur or "")
    fields["criminal"] = _cf(case, "criminal_status")
    if _cf(case, "award_status") == "exists":
        awards, puns = _awards(case)
        if awards_overflow(case):
            # 2026-12-03 사용자 요청: 칸(값 행 한 줄)에 다 들어가지 않으면 본문에는 '별지 참조'만 쓰고 별지 「상벌 현황」에 적는다
            fields["award_dates"], fields["award_kinds"] = (["별지 참조"], [""]) if awards else ([], [])
            fields["pun_dates"], fields["pun_kinds"] = (["별지 참조"], [""]) if puns else ([], [])
        else:
            fields["award_dates"] = [d for d, _ in awards]
            fields["award_kinds"] = [k for _, k in awards]
            fields["pun_dates"] = [d for d, _ in puns]
            fields["pun_kinds"] = [k for _, k in puns]
    fields["conduct"] = _cf(case, "conduct")  # 대화에서 묻지 않는다(2026-12-05): 확인서에서 직접 적는다(빈칸이면 화면에서만 알림)
    fields["mitigation"] = _cf(case, "mitigation")
    w = writer(case)
    if not all(w.values()):
        m.items.append({"path": "settings.writer", "label": "작성자(소속·직책·계급·성명)"})
    fields.update({"writer_unit": w["unit"], "writer_position": w["position"], "writer_rank": w["rank"], "writer_name": w["name"]})
    preview = {"subject": " ".join(x for x in (unit, rank, name) if x), "writer": " ".join(x for x in w.values() if x)}
    return preview, fields, m.items


def warning(case):
    """경고장(훈령 제21조: 의결 불요구 후 경고장 수여). 서식의 작성요령 ①~⑩을 따른다."""
    m = Missing()
    s = case["subject"]
    unit = m.need("/subject/unit", "소속", v(s.get("unit")))
    rank = m.need("/subject/rank", "계급", v(s.get("rank")))
    name = m.need("/subject/name", "성명", v(s.get("name")))
    unit_at = v(s.get("unit_at_act"))
    unit_txt = unit + (f"({unit_at})" if unit and unit_at and unit_at != unit else "")  # ② 전 소속은 괄호
    charges = [v(a["fields"].get("charge_category")) or v(a["fields"].get("charge_name")) for a in case["acts"]]  # 행위 내용은 건명이 아님
    charge = ", ".join(dict.fromkeys(c for c in charges if c))
    duty = m.need("/case/subject_duty", "징계혐의자의 임무", _cf(case, "subject_duty"))
    facts = _snapshot_rows(case, m) if case.get("allegation_snapshot") else [
        v(a["fields"].get("allegation_text")) or v(a["fields"].get("content")) or "" for a in case["acts"]]
    fact_txt = " ".join(f.replace("\n", " ") for f in facts if f).rstrip(". ")
    reason = m.need("/case/not_required_reason", "경고에 그치는 참작사항", _cf(case, "not_required_reason"))
    a = authority(case)
    if not any(a.values()):
        m.items.append({"path": "settings.authority", "label": "징계권자 직위·계급·성명"})
    fields = {"unit": unit_txt, "rank": rank, "name": name, "service_number": v(s.get("service_number")),
              "position": v(s.get("position")), "charge": charge, "duty": duty,
              "facts": f"{fact_txt} 엄중 문책하여야 할 것이나" if fact_txt else None,  # ④ 말미 문구(작성요령)
              "reason": reason, "future": _cf(case, "future_attitude"),
              "authority_title": a["title"], "authority_rank": a["rank"], "authority_name": a["name"]}
    return {"subject": " ".join(x for x in (unit, rank, name) if x), "charge": charge}, fields, m.items


def stop_decision(case):
    """징계절차 중지결정서(훈령 제23조: 절차를 중지한 경우 기록에 첨부)."""
    m = Missing()
    s = case["subject"]
    unit = m.need("/subject/unit", "소속", v(s.get("unit")))
    rank = m.need("/subject/rank", "계급", v(s.get("rank")))
    name = m.need("/subject/name", "성명", v(s.get("name")))
    charges = [v(a["fields"].get("charge_category")) or v(a["fields"].get("charge_name")) for a in case["acts"]]  # 건명 칸은 고른 건명만(행위 내용 아님)
    facts = [v(a["fields"].get("allegation_text")) or v(a["fields"].get("content")) or "" for a in case["acts"]]
    reason = m.need("/case/stop_reason", "중지사유", _cf(case, "stop_reason"))
    a = authority(case)
    fields = {"official_number": _cf(case, "official_number"), "authority": " ".join(x for x in a.values() if x) or None,
              "unit": unit, "rank": rank, "service_number": v(s.get("service_number")), "name": name,
              "charge": ", ".join(c for c in charges if c), "facts": "\n".join(f"{i + 1}. {f}" for i, f in enumerate(facts) if f),
              "reason": reason, "unit_name": _set(case, "unit.name")}
    return {"subject": " ".join(x for x in (unit, rank, name) if x), "reason": reason}, fields, m.items


def fact_attachment(case):
    """붙임 「징계혐의사실」(사실조사결과 보고 서식이 ‘붙임’으로 지정). 공식 양식이 없어 기재례 형식의 본문만 둔다."""
    m = Missing()
    rows = _snapshot_rows(case, m) if case.get("allegation_snapshot") else _draft_rows(case)
    return {"facts_block": attachment_lines(rows)}, {}, m.items


def attachment_lines(rows: list[str], lead: int = 2) -> list[str]:
    """붙임 「징계혐의사실」 줄 배치(2026-12-03 사용자 요청): 제목 아래 두 줄, 직책 설명과 사실 사이 한 줄,
    '1. 품위유지의무위반(기타)' 같은 건명 줄은 굵게, 항목마다 끝에 두 줄을 띄운다."""
    from .devtemplate import BOLD_MARK  # noqa: PLC0415
    out = [""] * lead  # 처분서 별지 ‘징계대상사실’은 제목 아래 세 줄(2026-12-04 사용자 요청)
    for i, row in enumerate(r for r in rows if r):
        lines = str(row).split("\n")
        if i == 0 and not re.match(r"^\d+\.", lines[0]):
            out += lines + [""]
            continue
        if re.match(r"^\d+\.\s*\S", lines[0]):
            lines[0] = BOLD_MARK + lines[0]
        out += lines + ["", ""]
    return out


def _draft_rows(case) -> list[str]:
    """혐의사실 확정 전: 저장한 문안이 있으면 그것을, 없으면 대화로 모인 사실 요소로 엮은 기재례 문장을 보여 준다(1단계부터)."""
    from ..services import allegation  # noqa: PLC0415
    rows = [_cf(case, "allegation_position") or allegation.position_text(case)[0]]
    for a in case["acts"]:
        f = a["fields"]
        head = f"{a['position']}. {v(f.get('charge_category'))}" if v(f.get("charge_category")) else f"{a['position']}."
        rows.append(head + "\n" + (v(f.get("allegation_text")) or allegation.compose_act(case, a)))
    return rows


AWARD_ROWS_MAX = 2  # 확인서 공적·징계 칸에 바로 적는 최대 건수(넘으면 별지 「상벌 현황」)


def _awards(case) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """(날짜, 종류) 목록: 공적(상)과 징계(벌, 경고 포함)."""
    def rows(kind):
        return [(_fmt_date(v(a["fields"].get("award_date"))) or "", v(a["fields"].get("content")) or "")
                for a in case.get("awards", []) if v(a["fields"].get("award_type")) == kind]
    return rows("상"), rows("벌")


def awards_overflow(case) -> bool:
    if _cf(case, "award_status") != "exists":
        return False
    awards, puns = _awards(case)
    return len(awards) > AWARD_ROWS_MAX or len(puns) > AWARD_ROWS_MAX


def award_attachment(case):
    """확인서 별지 「상벌 현황」(2026-12-03 사용자 요청). 서식이 정하지 않은 붙임 문서로, 확인서의 '감경 대상 공적 유무 및
    처벌전력'에 다 적을 수 없을 때 만든다. 확인서 칸과 같은 항목(공적 사항: 포상일·포상 종류 / 징계 사항[경고 포함]: 날짜·종류)."""
    m = Missing()
    s = case["subject"]
    who = " ".join(x for x in (v(s.get("unit")), v(s.get("rank")), v(s.get("name"))) if x)
    awards, puns = _awards(case)
    lines = ["", "", f"징계혐의자: {who}" if who else "징계혐의자:", ""]
    from .devtemplate import BOLD_MARK  # noqa: PLC0415
    for head, rows in (("1. 공적 사항", awards), ("2. 징계 사항[경고 포함]", puns)):
        lines.append(BOLD_MARK + head)
        if rows:
            lines += [f"  {n}) {d}  {k}".rstrip() for n, (d, k) in enumerate(rows, 1)]
        else:
            lines.append("  없음")
        lines.append("")
    return {"awards_block": lines}, {}, m.items


def only_awards_overflow(case):
    ok = _cf(case, "referral_decision") == "request" and awards_overflow(case)
    return ok, None if ok else f"확인서의 공적·징계 사항이 {AWARD_ROWS_MAX}건을 넘으면 만듭니다(확인서에는 ‘별지 참조’로 적음)."


def only_request(case):
    ok = _cf(case, "referral_decision") == "request"
    return ok, None if ok else "‘의결요구 절차로 진행’을 정한 경우에 만듭니다(징계위원회 제출용)."


def only_warning(case):
    ok = _cf(case, "referral_decision") == "not_required" and _cf(case, "warning_planned") == "yes"
    return ok, None if ok else "의결을 요구하지 않고 경고장을 주기로 한 경우에 만듭니다(훈령 제21조)."
