"""5~10단계 채움: 요구 고지서, 출석통지서, 의결서, 처분서와 그 별지, 수령증, 피해자 결과 통보서, 사건기록.

- 고지·의결·처분 문서의 사실은 4단계에서 확정한 혐의사실 스냅샷을 그대로 쓴다(임의 재요약 금지, §4.7).
- 칸 위치·서식 문구는 서식 묶음 선언(formset.json)에만 둔다. 여기서는 역할별로 '쓸 값'만 만든다.
- 입력하지 않은 값은 서식에 아무 표시 없이 비워 두고 빠진 항목 목록으로만 알린다. 미확인 내용(부가금 등)을 자동 기재하지 않는다.
"""
from __future__ import annotations

import re

from .catalog_b2 import Missing, _cf, _fmt_date, _join, _set, authority, v


def _dt(s: str | None) -> str | None:
    if not s:
        return None
    d, t = s.split(" ")
    return f"{_fmt_date(d)} {t}"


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
    from ..services import allegation  # noqa: PLC0415
    written = [a for a in content if a.get("allegation_text") or a.get("specific")]
    if written and len(written) == len(content) and allegation.grouped(case):
        # 같은 징계건명의 사실은 2단계 마지막 정리 뒤에 한 항으로 묶는다(2026-12-14 사용자 요청, allegation.group_rows)
        return rows + allegation.group_rows([(a.get("charge_category"), a.get("allegation_text")
                                              or allegation.compose_act(case, allegation.act_from_snapshot(a)),
                                              allegation.act_from_snapshot(a)["fields"]) for a in content])
    for a in content:
        if a.get("allegation_text") or a.get("specific"):  # 저장한 문안, 없으면 대화로 모인 사실 요소로 엮은 기재례 문장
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
    return ", ".join(_charge_names(case)) or None


def _charge_names(case) -> list[str]:
    snap = case.get("allegation_snapshot")
    acts = snap.get("content", []) if snap else []
    # 징계건명은 2단계에서 고른 건명(charge_category)이다. 행위 내용(title)을 건명으로 쓰지 않는다(사용자 의견 2026-12-02).
    names = [n for n in (a.get("charge_category") or a.get("charge_name") for a in acts) if n]
    if not names:
        names = [n for n in (v(a["fields"].get("charge_category")) or v(a["fields"].get("charge_name")) for a in case["acts"]) if n]
    # 예전 판에서 말 전체('…으로 해줘')가 건명으로 저장된 값도 건명만 쓴다(2026-12-04 사용자 점검).
    from ..dialogue.charges import said_category  # noqa: PLC0415
    names = [said_category(n) or n for n in names]
    return list(dict.fromkeys(names))


def _disp(case, key_d="final_disposition", key_p="final_period") -> str | None:
    d = _cf(case, key_d)
    return f"{d} {_cf(case, key_p) or ''}".strip() if d else None


def _committee_unit(name: str | None) -> str | None:
    """'가상 제1대대 징계위원회' → '가상 제1대대' (서식에 '징계위원회' 글자가 이미 있다)."""
    if not name:
        return None
    return re.sub(r"\s*징\s*계\s*위\s*원\s*회\s*$", "", name) or None


def _record_unit(case) -> str | None:
    """의결서 '(부대/기관명)' 자리: 설정 › 부대 정보의 부대명, 없으면 말한 위원회 이름에서 '징계위원회'를 뺀 것."""
    return (case.get("settings", {}).get("unit.name") or "").strip() or _committee_unit(_cf(case, "committee_name"))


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
    # 징계사유가 길면 고지서가 한 장을 넘으므로 '별지 참조'로 적고 사유는 붙임(고지서 별지)으로 보낸다(2026-12-04 사용자 요청).
    ref = "별지 참조" if facts else None
    fields = {"unit": s["unit"], "rank": s["rank"], "service_number": s["sn"], "name": s["name"], "facts": ref,
              "surcharge": {"yes": 0, "no": 1}.get(sur or ""), "hearing": when, "authority": auth}
    return {"subject": _join(s["unit"], s["rank"], s["name"]), "reason": ref or "", "hearing": when,
            "surcharge": {"yes": "해당됨", "no": "해당 없음"}.get(sur or "", "확인 전(서식 선택란 비워 둠)"),
            "notice": "징계사유는 4단계에서 확정한 ‘징계심의대상사실’을 고지서 별지 ‘징계사유’(붙임 문서)로 함께 보냅니다."}, fields, m.items


def request_notice_attachment(case):
    """고지서 별지 ‘징계사유’: 확정한 징계심의대상사실 그대로(처분서 별지와 같은 방식)."""
    from .catalog_forms import attachment_lines  # noqa: PLC0415
    m = Missing()
    return {"facts_block": attachment_lines(_snapshot_rows(case, m, TERM_HEARING))}, {}, m.items


def hearing_place_text(case) -> str | None:
    """출석장소에 찾아오는 방법을 괄호로 덧붙인다(2026-12-05 사용자 요청: '대대 본부 회의실(내비게이션 목적지 : 남성대 교회)').
    출석통지서와 피해자 개최일시 안내에 같이 쓴다. 장소를 모르면 None(방법만으로 장소를 채우지 않음)."""
    place = _cf(case, "hearing_place")
    if not place:
        return None
    how = (_cf(case, "hearing_directions") or "").strip()
    if not how or how in place:
        return place
    return f"{place}({how})"


def attendance_notice(case):
    """출석통지서(징계령 제9조)."""
    m = Missing()
    s = _subj(case, m)
    charge = m.need("acts", "징계 건명", _charges(case))
    when = m.need("/case/hearing_datetime", "출석 일시", _dt(_cf(case, "hearing_datetime")))
    place = m.need("/case/hearing_place", "출석 장소", hearing_place_text(case))
    reason = f"{charge} 관련 징계등 심의" if charge else None
    fields = {"unit": s["unit"], "rank": s["rank"], "service_number": s["sn"], "name": s["name"], "reason": reason,
              "when": when, "place": place, "committee_unit": _committee_unit(_cf(case, "committee_name"))}
    return {"subject": _join(s["unit"], s["rank"], s["name"]), "reason": reason or "", "when": when, "place": place}, fields, m.items


# ================= 6단계 =================
def order_text(case) -> str | None:
    """의결주문(훈령 별표 9 주문란 기재방법): 징계처분은 '근신 10일 처분으로 의결한다.', 불문은 '불문으로 의결한다.'
    별표 9에 기재례가 없는 값('징계하지 않음')은 고치지 않고 그대로 둔다. 징계부가금 금액은 의결 기록에 없어 붙이지 않는다."""
    d = _cf(case, "decision_disposition")
    if not d:
        return None
    if d == "불문":
        return "불문으로 의결한다."
    if d == "징계하지 않음":
        return d
    return f"{_disp(case, 'decision_disposition', 'decision_period')} 처분으로 의결한다."


# 의결서 '3. 심사개요 마. 의결방법' 문구(2026-12-05 사용자 지정, 모든 사건 동일)
VOTE_METHOD = ("위원장은 심의대상자의 최종 진술 후 징계등 심의대상자 및 대리인을 퇴장시키고 혐의사실의 증거관계 및 징계양정기준에 대하여 "
               "간사에게 의견을 진술하도록 하였음. 그리고 위원장 및 위원간의 토의에 의하여 혐의사실의 인정여부 및 양정의 정도를 논의 후 "
               "무기명 투표로 의결하였다.")


def conclusion_text(case) -> str | None:
    """의결서 '바. 의결내용 및 결론'(2026-12-07 사용자 지정): 표결을 불리한 의견부터 적고 최종 의결을 함께 적는다 —
    '정직 1월 2표, 근신 10일 1표로 최종 정직 1월로 의결함.' 표결 기록이 없으면 의결 결과만 적는다(없는 표결을 만들지 않음)."""
    dec = _disp(case, "decision_disposition", "decision_period")
    if not dec:
        return None
    from ..services.committee import ordered_votes  # noqa: PLC0415
    from ..services.allegation import josa  # noqa: PLC0415
    votes = [f"{' '.join(x for x in (r['disposition'], r['period']) if x)} {r['count']}표" for r in ordered_votes(case)]
    if not votes:
        return dec
    return f"{josa(', '.join(votes), '으로/로')} 최종 {josa(dec, '으로/로')} 의결함."


def resolution(case):
    """징계등 의결서(징계령 제14조·제17조). 위원회 기록은 사용자 입력이다."""
    m = Missing()
    s = _subj(case, m)
    charge = m.need("acts", "비행건명", _charges(case))
    facts = _snapshot_rows(case, m, TERM_HEARING)
    dec = m.need("/case/decision_disposition", "의결 결과", _disp(case, "decision_disposition", "decision_period"))
    part = m.need("/case/participation", "당사자 및 본인 참여여부", _cf(case, "participation"))
    admit = m.need("/case/fact_admission", "심의대상사실 인정여부", _cf(case, "fact_admission"))
    # 진술란: 인정 여부(주어 '징계심의대상자는 …함.') → 주요 문답 → 최후 진술 순, 줄마다 기록 문체로(2026-12-05 사용자 점검)
    from ..dialogue.engine import record_sentence  # noqa: PLC0415
    names = tuple(x for x in (v(case["subject"].get("rank")), v(case["subject"].get("name"))) if x)
    statement = [x for x in (record_sentence(admit, TERM_HEARING, names) if admit else None,
                             record_sentence(_cf(case, "main_qa") or ""), record_sentence(_cf(case, "final_statement") or "")) if x]
    evidence = [v(x["fields"].get("name")) for x in case["materials"] if v(x["fields"].get("name"))]
    mitig = _cf(case, "mitigation")
    fields = {"unit": s["unit"], "rank": s["rank"], "service_number": s["sn"], "name": s["name"], "decision": order_text(case),
              "charge": [charge] if charge else [], "facts": facts, "participation": [part] if part else [],
              "statement": statement, "evidence": [evidence_summary(evidence)] if evidence else [], "mitigation": [mitig] if mitig else [],
              "method": [VOTE_METHOD],  # 모든 사건에 같은 문구(2026-12-05 사용자 지정)
              "conclusion": [conclusion_text(case)] if dec else [], "committee_unit": _record_unit(case)}
              # 뒤쪽 '징계등 의결기록'은 5단계 별도 문서(resolution_record, 2026-12-06 사용자 요청)
    return {"subject": _join(s["unit"], s["rank"], s["name"]), "decision": dec, "charge": charge, "facts": facts,
            "record": statement, "notice": "의결서 내용은 사용자가 입력한 위원회 기록이며 프로그램이 증거에서 도출하지 않았습니다."}, fields, m.items


def resolution_record(case):
    """징계등 의결기록(별지 제9호서식 뒤쪽). 의결서보다 먼저 작성하므로 5단계 별도 문서(2026-12-06 사용자 요청).
    위원 표는 5단계에서 받은 위원 수만큼 줄을 만들고, 불참은 위원회 때 위원장이 그 칸에 직접 적는다(사용자 설명)."""
    m = Missing()
    s = _subj(case, m)
    charge = m.need("acts", "비행건명", _charges(case))
    fields = {"record_charge": charge, "record_name": s["name"],
              # 표지 결재란은 징계권자 자필 서명 칸이라 비우고, (부대/기관명)은 설정 › 부대 정보의 부대명(2026-12-05 사용자 점검)
              "authority": None, "record_unit": _record_unit(case), "record_committee_unit": _record_unit(case),
              # '(1) 조치'는 징계권자가 의결기록에 자필로 적는다(2026-12-05 사용자 결정): 앱은 채우지 않는다
              "authority_action": None,
              # 위원 표: 서식은 위원장 1줄 + 위원 2줄(3명). 위원 수가 더 많으면 위원 줄을 그만큼 더한다(2026-12-05 사용자 요청)
              "member_rows": max(0, len(case["members"]) - 3)}
    return {"charge": charge, "name": s["name"],
            "notice": "위원 성명·서명과 불참 표시는 위원회에서 직접 적습니다."}, fields, m.items


# ================= 8단계 =================
DISPOSITION_REASON = "군인사법 제56조(군무원인사법 제37조)에 따라 징계사유 인정됨. 끝"


def disposition(case):
    """징계처분서(징계령 제22조). 비행사실은 '별지 ‘징계대상사실’과 같음'으로 적고 사실은 붙임 문서에 둔다(사용자 결정 2026-12-02)."""
    m = Missing()
    s = _subj(case, m)
    disp = m.need("/case/final_disposition", "최종 조치", _disp(case))
    charge = m.need("acts", "비행건명", _charges(case))
    _snapshot_rows(case, m)  # 확정 여부만 점검(사실은 별지로)
    # 처분이유는 모든 사건 같은 문구, '끝'은 처분이유 끝에 둔다(2026-12-05 사용자 지정). 군무원 사건에도 쓰도록
    # 군무원 징계 사유 조문을 괄호로 함께 적는다(부동문자). 서식 아래쪽의 따로 떨어진 '끝.' 줄은 지운다(end_mark).
    reason = DISPOSITION_REASON
    a = authority(case)
    fields = {"unit_name": _set(case, "unit.name"), "unit": s["unit"], "rank": s["rank"], "service_number": s["sn"], "name": s["name"],
              "disposition": disp, "charge": charge, "facts_ref": "별지 ‘징계대상사실’과 같음", "reason": reason, "end_mark": "",
              "disposition_date": _fmt_date(_cf(case, "disposition_date")),  # 우측 상단 날짜란 = 8단계 처분일(2026-12-06 사용자 요청)
              "authority_title": a["title"], "authority_rank": a["rank"], "authority_name": a["name"]}
    return {"subject": _join(s["unit"], s["rank"], s["name"]), "disposition": disp, "charge": charge, "reason": reason,
            "attachment": "비행사실은 별지 ‘징계대상사실’(붙임 문서)로 붙입니다."}, fields, m.items


def disposition_attachment(case):
    """처분서 별지 ‘징계대상사실’: 제목 아래 세 줄, 직책 문장 뒤 한 줄(2026-12-04 사용자 요청), 건명 굵게(붙임 징계혐의사실과 같은 방식)."""
    from .catalog_forms import attachment_lines  # noqa: PLC0415
    m = Missing()
    return {"facts_block": attachment_lines(_snapshot_rows(case, m, TERM_DISPOSITION), lead=3)}, {}, m.items


# ================= 7단계: 징계유예(2026-12-06 사용자 요청) =================
# 훈령 제46조① 유예하면 별지 제14호 징계유예통지서를 교부하고, ② 유예기간 중 다시 징계사유에 해당하는 행위를 하면
# 유예를 취소하고 별지 제15호 징계유예취소결정서를 통보한다. 징계의 종류는 징계위원회가 의결한 처분(유예한 처분)이다.
def deferred(case):
    ok = _cf(case, "authority_action") == "유예"
    return ok, None if ok else "징계권자가 ‘유예’를 조치한 경우에 만듭니다(훈령 제46조, 군인 징계령 제21조)."


def _number_token(case) -> str | None:
    no = _cf(case, "official_number")
    return f"제 {no} 호" if no else None


def _deferral_common(case, m: Missing) -> tuple[dict, dict]:
    s = _subj(case, m)
    a = authority(case)
    kind = m.need("/case/decision_disposition", "징계의 종류(의결 결과)", _disp(case, "decision_disposition", "decision_period"))
    charge = m.need("acts", "비행건명", _charges(case))
    fields = {"unit_name": _set(case, "unit.name"), "official_number": _number_token(case),
              "unit": s["unit"], "rank": s["rank"], "service_number": s["sn"], "name": s["name"], "charge": charge, "kind": kind,
              "authority_title": a["title"], "authority_rank": a["rank"], "authority_name": a["name"]}
    return s, fields


def deferral_notice(case):
    """별지 제14호 징계유예 통지서. 비행사실은 처분서처럼 '별지 ‘징계대상사실’과 같음' + 붙임(사실은 확정한 혐의사실 그대로)."""
    m = Missing()
    s, fields = _deferral_common(case, m)
    _snapshot_rows(case, m)  # 확정 여부만 점검(사실은 별지로)
    reason = m.need("/case/deferral_reason", "유예사유", _cf(case, "deferral_reason"))
    fields.update({"facts_ref": "별지 ‘징계대상사실’과 같음", "reason": reason})
    return {"subject": _join(s["unit"], s["rank"], s["name"]), "kind": fields["kind"], "charge": fields["charge"], "reason": reason,
            "attachment": "비행사실은 별지 ‘징계대상사실’(붙임 문서)로 붙입니다."}, fields, m.items


def deferral_cancel(case):
    """별지 제15호 징계유예 취소 결정서. 취소 사유는 유예기간 중 다시 징계사유에 해당하는 행위를 했을 때 적는다."""
    m = Missing()
    s, fields = _deferral_common(case, m)
    reason = m.need("/case/deferral_cancel_reason", "징계유예취소 사유", _cf(case, "deferral_cancel_reason"))
    fields["reason"] = reason
    return {"subject": _join(s["unit"], s["rank"], s["name"]), "kind": fields["kind"], "charge": fields["charge"], "reason": reason,
            "notice": "유예기간(6개월) 중 다시 징계사유에 해당하는 행위를 한 경우에 작성합니다(훈령 제46조제2항)."}, fields, m.items


def receipt(case):
    """수령증."""
    m = Missing()
    s = _subj(case, m)
    charge = m.need("acts", "비행건명", _charges(case))
    no = _cf(case, "official_number")
    got = _dt(_cf(case, "delivered_at"))
    # 본문은 한 문장으로(2026-12-04 사용자 요청): 보내는 서류는 징계처분서뿐이라 번호 목록을 두지 않고,
    # 수령 일시는 수령인이 직접 쓰도록 빈칸으로 둔다('20  . 00. 00. 00:00'처럼 숫자를 넣지 않음).
    body = (f"     {s['unit'] or '○○부대'}   징제 {no or '  '} 호(징계번호) 징계심의대상자(항고인) {s['name'] or '○ ○ ○'}에 대한 "
            f"{(charge + ' ') if charge else ''}사건의 징계처분서 1부를  20  .   .   .      :   에 정히 수령하였음.")
    fields = {"unit": s["unit"], "rank": s["rank"], "service_number": s["sn"], "name": s["name"], "body": body,
              "authority": _cf(case, "authority_title")}
    return {"receiver": _join(s["unit"], s["rank"], s["name"]), "documents": ["징계처분서 1부"],
            "received_at": "(수령인이 직접 기재)", "recorded_delivery": got or ""}, fields, m.items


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
              # 조치 일자는 7단계에서 조치 내용과 함께 받은 일자(2026-12-05 사용자 지정)
              "action_date": _fmt_date(_cf(case, "action_date")), "action": _cf(case, "authority_action"),
              "received_date": _fmt_date(got.split(" ")[0]) if got else None,
              # '간사' 칸: 징계간사는 보통 징계업무담당자가 맡으므로 설정의 징계업무담당자 계급·성명(2026-12-05 사용자 결정). 없으면 빈칸.
              "secretary": " ".join(x for x in (_set(case, "writer.rank"), _set(case, "writer.name")) if x) or None,
              # 원심 쪽 '비고': 10단계에서 받은 결과 요약(2026-12-05 사용자 요청). 없으면 빈칸(빠진 값으로 알리지 않음).
              "note": _cf(case, "result_summary")}
    from ..domain import route  # noqa: PLC0415
    if not route.requested(case) and route.final(case):
        # 불요구·서면경고 사건(2026-12-14 사용자 결정: 10단계 결과 정리를 거침): 의결요구·의결이 없으므로 그 칸은 비워 두고(빠진 값 아님),
        # 징계권자 결정은 '비고' 앞에, 서면경고 유지·철회는 '조치 일자·결과' 칸에 적는다.
        dec = _cf(case, "warning_decision")
        if route.warning_path(case) and dec:
            fields["action"] = {"withdraw": "서면경고 철회", "keep": "서면경고"}.get(dec)
            fields["action_date"] = _fmt_date(_cf(case, "warning_decision_date"))
        fields["note"] = " ".join(x for x in (route.label(case), fields["note"]) if x)
        return {"subject": _join(s["unit"], s["rank"], s["name"]), "charge": charge, "original": route.label(case)}, fields, m.items
    # '조치 결과'(확인·감경·심사청구)는 의결기록에 자필로 적은 것을 옮겨 적으므로 빈 내용으로 알리지 않는다(2026-12-05)
    for k, label in (("referral_date", "의결요구일"), ("decision", "의결 결과"), ("action_date", "징계권자 조치 일자")):
        if not fields[k]:
            m.items.append({"path": "/case/" + {"referral_date": "referral_date", "decision": "decision_disposition",
                                                "action": "authority_action", "action_date": "action_date"}[k], "label": label})
    return {"subject": _join(s["unit"], s["rank"], s["name"]), "charge": charge,
            "original": " / ".join(x for x in (fields["decision"], fields["action"]) if x)}, fields, m.items


# ---- 사용 가능 조건 ----
def _victims(case):
    return [p for p in case["parties"] if v(p["fields"].get("relation")) == "피해자"]


def _schedule_victims(case):
    return [p for p in _victims(case) if v(p["fields"].get("schedule_notice")) == "yes"]


def victim_schedule(case):
    ok = bool(_schedule_victims(case))
    return ok, None if ok else "피해자가 개최일시 안내를 신청한 경우에 만듭니다(훈령 제27조제1항, 3단계에서 기록)."


def victim_schedule_notice(case):
    """피해자 징계 일정 안내서(2026-12-05 사용자 확인: 육군규정 서식). 서식 파일을 받기 전까지는 배치만 보여 주고(공식 서식 아님),
    대화에서 들은 개최 일시·장소(찾아오는 방법 포함)와 안내 기한(개최일 3일 전, 훈령 제27조①)만 참고로 적는다.
    피해자는 별칭으로만 적고 이름·연락처는 넣지 않는다."""
    from .devtemplate import BOLD_MARK  # noqa: PLC0415
    from .catalog_b2 import _fmt_date  # noqa: PLC0415
    lines = ["", "※ 육군규정 서식 확인 시 반영 예정입니다. 지금은 문서 자리만 만들어 두었습니다.", ""]
    when = _dt(_cf(case, "hearing_datetime"))
    place = hearing_place_text(case)
    lines += [BOLD_MARK + "안내할 내용(대화에서 확인한 값)",
              f"  개최 일시: {when or ''}", f"  개최 장소: {place or ''}",
              "  안내 기한: 개최일 3일 전까지(부득이한 경우 단축 가능, 훈령 제27조제1항)", ""]
    rows = []
    for p in _schedule_victims(case):
        f = p["fields"]
        alias = v(f.get("alias")) or "피해자"
        d = _fmt_date(v(f.get("schedule_request_date"))) or ""
        how = v(f.get("schedule_request_method")) or ""
        rows.append(f"  {alias}: 신청일 {d}  신청 방법 {how}".rstrip())
    if rows:
        lines += [BOLD_MARK + "안내 신청(3단계 기록)"] + rows
    return {"body": lines}, {}, []


_CIVILIAN = re.compile(r"군무원|주무관|사무관|서기관|[1-9]\s*급")


def evidence_summary(names: list[str]) -> str:
    """의결서 '증거의 요지': 핵심 증거만 적었다는 뜻으로 끝에 '등'(2026-12-11 사용자 점검). 이미 '등'으로 끝나면 그대로."""
    text = ", ".join(names)
    return text if re.search(r"(?:^|\s)등$", text) else f"{text} 등"


def subject_class(rank: str | None) -> str | None:
    """투표용지 견본을 고르는 대상 구분: 'enlisted'(병) · 'officer'(장교·준사관·부사관) · 'civilian'(군무원) · None(모름).
    징계의 종류가 대상마다 다르다(군인사법 제57조제1항·제2항, 군무원은 군무원인사법). 계급을 짐작하지 않는다."""
    from ..domain import ranks as _ranks  # noqa: PLC0415
    r = (rank or "").strip()
    if not r:
        return None
    if _CIVILIAN.search(r):
        return "civilian"
    if _ranks.is_enlisted(r):
        return "enlisted"
    return "officer" if _ranks.base(r) else None


# 대상 구분 → (투표용지 견본 이름, 징계의 종류 안내). 군인은 군인사법 제57조 원문의 종류, 군무원은 자료에 원문이 없어 종류를 적지 않는다.
BALLOT = {
    "enlisted": ("병 투표용지", "강등, 군기교육, 감봉, 휴가단축, 근신, 견책(군인사법 제57조제2항)"),
    "officer": ("장교·준사관·부사관 투표용지", "파면, 해임, 강등, 정직, 감봉, 근신, 견책(군인사법 제57조제1항)"),
    "civilian": ("군무원 투표용지", "군무원인사법에 따른 징계의 종류(원문은 이 프로그램 자료에 없어 적지 않음)"),
}


def ballot(case):
    """투표용지(육군규정 서식, 2026-12-11 사용자 요청: 5단계 '징계등 의결기록' 옆). 견본은 대상(병/장교·준사관·부사관/군무원)마다
    징계의 종류가 달라 따로 있고, 징계심의대상자 계급으로 고른다. 서식 파일을 받기 전까지는 배치와 고른 견본 이름만 보여 준다(공식 서식 아님)."""
    from .devtemplate import BOLD_MARK  # noqa: PLC0415
    lines = ["", "※ 육군규정 서식 확인 시 반영 예정입니다. 지금은 문서 자리만 만들어 두었습니다.", ""]
    cls = subject_class(v(case["subject"].get("rank")))
    if cls:
        name, kinds = BALLOT[cls]
        lines += [BOLD_MARK + f"쓸 견본: {name}", f"  징계의 종류: {kinds}"]
    else:
        lines += [BOLD_MARK + "쓸 견본: 계급 확인 필요",
                  "  징계심의대상자 계급을 입력하면 대상(병 / 장교·준사관·부사관 / 군무원)에 맞는 견본을 보여 줍니다."]
    return {"body": lines}, {}, []


def victim_result(case):
    """별지 제17호 결과 통보서: 성폭력·성희롱, 지위·관계의 우위를 이용한 행위(징계령 제22조의3, 2027-01-01 확대)이거나 피해자가 결과 통보를 요청한 경우."""
    from ..services.advice import victim_rights  # noqa: PLC0415
    ok = victim_rights(case)["result"] or any(v(p["fields"].get("result_notice")) == "yes" for p in _victims(case))
    return ok, None if ok else "성폭력·성희롱·갑질·직장 내 괴롭힘 사건이거나 피해자가 결과 통보를 요청한 경우에 만듭니다(군인사법 제59조제8항, 군인 징계령 제22조의3)."


def victim_rights_case(case):
    """피해자 권리 안내 대상 사건(성폭력·성희롱·영내 폭행·가혹행위 2026-12-06, 지위·관계의 우위를 이용한 행위 2027-01-01)."""
    from ..services.advice import victim_rights  # noqa: PLC0415
    ok = any(victim_rights(case).values())
    return ok, None if ok else "성폭력·성희롱·갑질·직장 내 괴롭힘·영내 폭행·가혹행위 사건에서 만듭니다(징계령 제22조의3, 훈령 제27조)."


def victim_rights_notice(case):
    """피해자 권리 안내서(육군규정 서식, 2026-12-06 사용자 요청). 서식 파일을 받기 전까지는 자리와 안내할 권리·근거만 보여 준다
    (공식 서식 아님). 피해자는 별칭으로만 적는다."""
    from .devtemplate import BOLD_MARK  # noqa: PLC0415
    from ..services.advice import victim_power_check, victim_rights  # noqa: PLC0415
    r = victim_rights(case)
    lines = ["", "※ 육군규정 서식 확인 시 반영 예정입니다. 지금은 문서 자리만 만들어 두었습니다.", ""]
    lines.append(BOLD_MARK + "안내할 권리(이 사건의 징계건명·행위 기준)")
    if r["schedule"]:
        lines += ["  ○ 징계위원회 개최일시 안내 신청과 출석·진술(훈령 제27조)",
                  "    신청하면 징계위원회 개최일 3일 전에 개최일시를 안내받고(부득이하면 단축 가능), 징계위원회에 출석해 진술할 수 있음",
                  "    대상: 성폭력·성희롱·영내 폭행·가혹행위 사건(훈령 제2장 주요사건)"]
    if r["result"]:
        lines += ["  ○ 징계처분등 결과 통보 요청(군인 징계령 제22조의3제2항, 군인사법 제59조제8항)",
                  "    징계처분등의 결과를 통보해 달라고 요청할 수 있음(징계권자가 이 사실을 안내해야 함)",
                  "    대상: 성폭력범죄, 성희롱, 지위나 관계의 우위를 이용한 행위(군인사법 제59조제8항 각 호, 군인 징계령 제22조의3제1항)"]
    elif victim_power_check(case):
        lines += ["  ○ 확인할 것: 지위나 관계의 우위를 이용한 행위이면 징계처분등 결과 통보 요청권도 안내(군인사법 제59조제8항제3호, 군인 징계령 제22조의3제1항)"]
    names = [v(p["fields"].get("alias")) or "피해자" for p in _victims(case)]
    lines += ["", BOLD_MARK + "안내 대상 피해자", "  " + (", ".join(names) if names else "")]
    return {"body": lines}, {}, []
