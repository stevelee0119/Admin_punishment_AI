"""5~10단계 채움: 요구 고지서, 출석통지서, 의결서, 처분서와 그 별지, 수령증, 피해자 결과 통보서, 사건기록.

- 고지·의결·처분 문서의 사실은 4단계에서 확정한 혐의사실 스냅샷을 그대로 쓴다(임의 재요약 금지, §4.7).
- 칸 위치·서식 문구는 서식 묶음 선언(formset.json)에만 둔다. 여기서는 역할별로 '쓸 값'만 만든다.
- 입력하지 않은 값은 서식에 아무 표시 없이 비워 두고 빠진 항목 목록으로만 알린다. 미확인 내용(부가금 등)을 자동 기재하지 않는다.
"""
from __future__ import annotations

import re

from .catalog_b2 import Missing, _fmt_date, _join, _set, authority, v


def _dt(s: str | None) -> str | None:
    if not s:
        return None
    d, t = s.split(" ")
    return f"{_fmt_date(d)} {t}"


def _cf(case, k):
    return v(case["case_fields"].get(k))


def _subj(case, m: Missing, sn_required: bool = True) -> dict:
    s = case["subject"]
    sn = v(s.get("service_number"))
    if sn_required and not sn:
        m.items.append({"path": "/subject/service_number", "label": "군번"})
    return {"name": m.need("/subject/name", "성명", v(s.get("name"))),
            "rank": m.need("/subject/rank", "계급", v(s.get("rank"))),
            "unit": m.need("/subject/unit", "소속", v(s.get("unit"))),
            "sn": sn or ""}


# 단계별 주어(사용자 결정 2026-12-02): 사실조사결과 보고까지(1~4단계) '징계혐의자', 의결요구~징계위원회(5~6단계)
# '징계심의대상자', 처분·교부 이후(8단계~) '징계대상자'. 저장한 스냅샷은 바꾸지 않고 서식에 그릴 때만 바꾼다.
TERM_FACT, TERM_HEARING, TERM_DISPOSITION = "징계혐의자", "징계심의대상자", "징계대상자"


def with_term(rows: list[str], term: str) -> list[str]:
    return rows if term == TERM_FACT else [r.replace(TERM_FACT, term) for r in rows]


def _snapshot_rows(case, m: Missing, term: str = TERM_FACT) -> list[str]:
    """확정한 혐의사실 스냅샷. 확정 전이거나 이후 행위가 바뀌었으면 빠진 항목으로 알린다(서식에는 표시하지 않음).
    term: 문장 주어(단계별, with_term 참고)."""
    return with_term(_snapshot_rows_raw(case, m), term)


def _snapshot_rows_raw(case, m: Missing) -> list[str]:
    snap = case.get("allegation_snapshot")
    if not snap:
        m.items.append({"path": "allegation_snapshot", "label": "혐의사실 확정(4단계)"})
        return []
    if not snap["is_current"]:
        m.items.append({"path": "allegation_snapshot", "label": "혐의사실 재확정(확정 뒤 행위가 바뀜)"})
    rows = []
    pos = (case["case_fields"].get("allegation_position") or {})
    content = snap.get("content", [])
    if any(a.get("allegation_text") or a.get("specific") for a in content):  # 기재례 ① 직책 문장(저장한 것, 없으면 사건 정보로)
        from ..services import allegation  # noqa: PLC0415
        rows.append(pos["value"] if pos.get("knowledge_state") == "known" and pos.get("value") else allegation.position_text(case)[0])
    for a in content:
        if a.get("allegation_text") or a.get("specific"):  # 저장한 문안, 없으면 대화로 모인 사실 요소로 엮은 기재례 문장
            from ..services import allegation  # noqa: PLC0415
            head = f"{a['position']}. {a['charge_category']}" if a.get("charge_category") else f"{a['position']}."
            rows.append(head + "\n" + (a.get("allegation_text") or allegation.compose_act(case, allegation.act_from_snapshot(a))))
            continue
        mode = a.get("date_mode")
        d = {"exact": a.get("date_exact"), "range": f"{a.get('date_start')} ~ {a.get('date_end')}", "free_text": a.get("date_text")}.get(mode)
        what = a.get("content") or a.get("title") or ""
        loc = a.get("location")
        rows.append(f"{a['position']}. {_join(d, (loc + '에서') if loc else None, what)}".strip())
    return rows


def _charges(case) -> str | None:
    snap = case.get("allegation_snapshot")
    acts = snap.get("content", []) if snap else []
    # 징계건명은 2단계에서 고른 건명(charge_category)이다. 행위 내용(title)을 건명으로 쓰지 않는다(사용자 의견 2026-12-02).
    names = [n for n in (a.get("charge_category") or a.get("charge_name") for a in acts) if n]
    if not names:
        names = [n for n in (v(a["fields"].get("charge_category")) or v(a["fields"].get("charge_name")) for a in case["acts"]) if n]
    return ", ".join(dict.fromkeys(names)) or None


def _disp(case, key_d="final_disposition", key_p="final_period") -> str | None:
    d = _cf(case, key_d)
    return f"{d} {_cf(case, key_p) or ''}".strip() if d else None


def _auth_line(case) -> str | None:
    a = authority(case)
    return _join(a["title"], a["rank"], a["name"]) or None


def _committee_unit(name: str | None) -> str | None:
    """'가상 제1대대 징계위원회' → '가상 제1대대' (서식에 '징계위원회' 글자가 이미 있다)."""
    if not name:
        return None
    return re.sub(r"\s*징\s*계\s*위\s*원\s*회\s*$", "", name) or None


# ================= 5단계 =================
def request_notice(case):
    """징계의결등 요구 고지서(훈령 제20조)."""
    m = Missing()
    s = _subj(case, m)
    facts = _snapshot_rows(case, m, TERM_HEARING)
    when = m.need("/case/hearing_datetime", "위원회 개최 예정 일시", _dt(_cf(case, "hearing_datetime")))
    sur = _cf(case, "surcharge_applicable")
    if sur not in ("yes", "no"):
        m.items.append({"path": "/case/surcharge_applicable", "label": "징계부가금 부과 대상 여부"})
    auth = _cf(case, "authority_title")
    fields = {"unit": s["unit"], "rank": s["rank"], "service_number": s["sn"], "name": s["name"], "facts": facts,
              "surcharge": {"yes": 0, "no": 1}.get(sur or ""), "hearing": when, "authority": auth}
    return {"subject": _join(s["unit"], s["rank"], s["name"]), "reason": facts, "hearing": when,
            "surcharge": {"yes": "해당됨", "no": "해당 없음"}.get(sur or "", "확인 전(서식 선택란 비워 둠)"),
            "notice": "징계사유는 4단계에서 확정한 ‘징계심의대상사실’을 그대로 넣었습니다."}, fields, m.items


def attendance_notice(case):
    """출석통지서(징계령 제9조)."""
    m = Missing()
    s = _subj(case, m)
    charge = m.need("acts", "징계 건명", _charges(case))
    when = m.need("/case/hearing_datetime", "출석 일시", _dt(_cf(case, "hearing_datetime")))
    place = m.need("/case/hearing_place", "출석 장소", _cf(case, "hearing_place"))
    reason = f"{charge} 관련 징계등 심의" if charge else None
    fields = {"unit": s["unit"], "rank": s["rank"], "service_number": s["sn"], "name": s["name"], "reason": reason,
              "when": when, "place": place, "committee_unit": _committee_unit(_cf(case, "committee_name"))}
    return {"subject": _join(s["unit"], s["rank"], s["name"]), "reason": reason or "", "when": when, "place": place}, fields, m.items


# ================= 6단계 =================
def resolution(case):
    """징계등 의결서(징계령 제14조·제17조). 위원회 기록은 사용자 입력이다."""
    m = Missing()
    s = _subj(case, m)
    charge = m.need("acts", "비행건명", _charges(case))
    facts = _snapshot_rows(case, m, TERM_HEARING)
    dec = m.need("/case/decision_disposition", "의결 결과", _disp(case, "decision_disposition", "decision_period"))
    part = m.need("/case/participation", "당사자 및 본인 참여여부", _cf(case, "participation"))
    admit = m.need("/case/fact_admission", "심의대상사실 인정여부", _cf(case, "fact_admission"))
    statement = [x for x in (admit, _cf(case, "main_qa"), _cf(case, "final_statement")) if x]
    evidence = [v(x["fields"].get("name")) for x in case["materials"] if v(x["fields"].get("name"))]
    mitig = _cf(case, "mitigation")
    fields = {"unit": s["unit"], "rank": s["rank"], "service_number": s["sn"], "name": s["name"], "decision": dec,
              "charge": [charge] if charge else [], "facts": facts, "participation": [part] if part else [],
              "statement": statement, "evidence": [", ".join(evidence)] if evidence else [], "mitigation": [mitig] if mitig else [],
              "conclusion": [dec] if dec else [], "committee_unit": _committee_unit(_cf(case, "committee_name")),
              "record_charge": charge, "record_name": s["name"], "authority": _auth_line(case),
              # 이면 '2. 징계권자 조치 (1) 조치': 확인·감경·심사청구 중 하나(7단계에서 정한 값, 없으면 빈칸)
              "authority_action": f"  (1) 조    치  {_cf(case, 'authority_action')}" if _cf(case, "authority_action") else None}
    return {"subject": _join(s["unit"], s["rank"], s["name"]), "decision": dec, "charge": charge, "facts": facts,
            "record": statement, "notice": "의결서 내용은 사용자가 입력한 위원회 기록이며 프로그램이 증거에서 도출하지 않았습니다."}, fields, m.items


# ================= 8단계 =================
def disposition(case):
    """징계처분서(징계령 제22조). 비행사실은 '별지 ‘징계대상사실’과 같음'으로 적고 사실은 붙임 문서에 둔다(사용자 결정 2026-12-02)."""
    m = Missing()
    s = _subj(case, m)
    disp = m.need("/case/final_disposition", "최종 조치", _disp(case))
    charge = m.need("acts", "비행건명", _charges(case))
    _snapshot_rows(case, m)  # 확정 여부만 점검(사실은 별지로)
    dec = _disp(case, "decision_disposition", "decision_period")
    reason = None
    if dec:
        reason = f"징계위원회 의결({dec})에 따름"
        if _cf(case, "reduction") == "reduced":
            rr = m.need("/case/reduction_reason", "감경 사유", _cf(case, "reduction_reason"))
            reason = f"징계위원회 의결({dec})에 따라 감경" + (f"(사유: {rr})" if rr else "")
    else:
        m.items.append({"path": "/case/decision_disposition", "label": "의결 결과(처분이유)"})
    a = authority(case)
    fields = {"unit_name": _set(case, "unit.name"), "unit": s["unit"], "rank": s["rank"], "service_number": s["sn"], "name": s["name"],
              "disposition": disp, "charge": charge, "facts_ref": "별지 ‘징계대상사실’과 같음", "reason": reason,
              "authority_title": a["title"], "authority_rank": a["rank"], "authority_name": a["name"]}
    return {"subject": _join(s["unit"], s["rank"], s["name"]), "disposition": disp, "charge": charge, "reason": reason or "",
            "attachment": "비행사실은 별지 ‘징계대상사실’(붙임 문서)로 붙입니다."}, fields, m.items


def disposition_attachment(case):
    m = Missing()
    return {"facts_block": _snapshot_rows(case, m, TERM_DISPOSITION)}, {}, m.items


def receipt(case):
    """수령증."""
    m = Missing()
    s = _subj(case, m)
    charge = m.need("acts", "비행건명", _charges(case))
    no = _cf(case, "official_number")
    got = _dt(_cf(case, "delivered_at"))
    fields = {"unit": s["unit"], "rank": s["rank"], "service_number": s["sn"], "name": s["name"], "unit_ref": s["unit"] or None,
              "official_number": f"징제 {no} 호" if no else None, "name_ref": s["name"] or None, "charge": charge,
              "received_at": got, "authority": _cf(case, "authority_title")}
    return {"receiver": _join(s["unit"], s["rank"], s["name"]), "documents": ["징계처분서 1부"],
            "received_at": got or "(수령인이 직접 기재)"}, fields, m.items


def result_notice(case):
    """징계처분등 결과 통보서(피해자, 군인사법 제59조⑧·징계령 제22조의3)."""
    m = Missing()
    s = _subj(case, m)
    disp = m.need("/case/final_disposition", "징계처분 결과", _disp(case))
    dec = m.need("/case/decision_disposition", "의결 결과", _disp(case, "decision_disposition", "decision_period"))
    when = m.need("/case/disposition_date", "처분일", _fmt_date(_cf(case, "disposition_date")))
    fields = {"name": s["name"], "unit": s["unit"], "service_number": s["sn"], "rank": s["rank"],
              "committee": m.need("/case/committee_name", "관할 징계위원회", _cf(case, "committee_name")),
              "held_at": m.need("/case/hearing_held_at", "위원회 개최 일시", _dt(_cf(case, "hearing_held_at"))),
              "decision": dec, "authority": m.need("/case/authority_title", "징계권자", _cf(case, "authority_title")),
              "disposition_date": when, "disposition": disp}
    return {"subject": _join(s["unit"], s["rank"], s["name"]), "decision": dec, "disposition": disp, "date": when,
            "notice": "피해자 이름·연락처는 앱에 저장하지 않습니다. 서식의 공개 금지 유의사항을 그대로 둡니다."}, fields, m.items


# ================= 10단계 =================
def case_record(case):
    """징계(원심)사건기록. 기록된 값만 채우고 항고심·승인 칸은 비워 둔다(대화에서 받지 않는 값)."""
    m = Missing()
    s = _subj(case, m)
    charge = m.need("acts", "징계건명", _charges(case))
    held = _cf(case, "hearing_held_at")
    got = _cf(case, "delivered_at")
    fields = {"official_number": _cf(case, "official_number"), "unit": s["unit"], "rank": s["rank"], "service_number": s["sn"],
              "name": s["name"], "charge": charge, "referral_date": _fmt_date(_cf(case, "referral_date")),
              "decision_date": _fmt_date(held.split(" ")[0]) if held else None,
              "decision": _disp(case, "decision_disposition", "decision_period"),
              # '조치 결과'에는 처분이 아니라 징계권자 조치 '확인·감경·심사청구' 중 하나를 적는다(2026-12-02 사용자 확인)
              "action_date": _fmt_date(_cf(case, "disposition_date")), "action": _cf(case, "authority_action"),
              "received_date": _fmt_date(got.split(" ")[0]) if got else None}
    for k, label in (("referral_date", "의결요구일"), ("decision", "의결 결과"), ("action", "징계권자 조치"), ("action_date", "처분일")):
        if not fields[k]:
            m.items.append({"path": "/case/" + {"referral_date": "referral_date", "decision": "decision_disposition",
                                                "action": "authority_action", "action_date": "disposition_date"}[k], "label": label})
    return {"subject": _join(s["unit"], s["rank"], s["name"]), "charge": charge,
            "original": " / ".join(x for x in (fields["decision"], fields["action"]) if x)}, fields, m.items


# ---- 사용 가능 조건 ----
def _victims(case):
    return [p for p in case["parties"] if v(p["fields"].get("relation")) == "피해자"]


def victim_result(case):
    ok = any(v(p["fields"].get("result_notice")) == "yes" for p in _victims(case))
    return ok, None if ok else "피해자가 결과 통보를 요청한 경우에 만듭니다(3단계·8단계)."
