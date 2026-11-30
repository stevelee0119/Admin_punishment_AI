"""S05~S10 문서 정의 (PRD §4.6~4.11, §10.1).

- 공개 원본이 있는 서식(국방부 훈령 별지)은 원본에 직접 채운다. 법무 검토 전이므로 작성 완료는 막는다(review_state=under_review).
- 공개 원본이 없는 서식(의결요구서·승인 건의·인사명령 요청·입소 의뢰·결과보고 등)은 개발용 예시 템플릿이다.
- 고지·의결·처분 문서의 사실은 4단계에서 확정한 혐의사실 스냅샷을 그대로 쓴다(임의 재요약 금지, §4.7).
  단계별 표제만 바꾼다: 징계혐의사실(조사) → 징계심의대상사실(요구·심의) → 징계대상사실(처분).
- 입력하지 않은 값은 [미입력: …]으로 표시하고, 미확인 내용(부가금 등)을 자동 기재하지 않는다.
"""
from __future__ import annotations

from .catalog_b2 import Missing, _fmt_date, v


def _dt(s: str | None) -> str | None:
    if not s:
        return None
    d, t = s.split(" ")
    return f"{_fmt_date(d)} {t}"


def _cf(case, k):
    return v(case["case_fields"].get(k))


def _subj(case, m: Missing) -> dict:
    s = case["subject"]
    return {"name": m.need("/subject/name", "성명", v(s.get("name"))),
            "rank": m.need("/subject/rank", "계급", v(s.get("rank"))),
            "unit": m.need("/subject/unit", "소속", v(s.get("unit"))),
            "sn": v(s.get("service_number")) or "[미입력: 군번]"}


def _snapshot_rows(case, m: Missing) -> list[str]:
    """확정한 혐의사실 스냅샷. 확정 전이거나 이후 행위가 바뀌었으면 누락으로 표시한다."""
    snap = case.get("allegation_snapshot")
    if not snap:
        m.items.append({"path": "allegation_snapshot", "label": "혐의사실 확정(4단계)"})
        return ["[확인 필요: 4단계에서 혐의사실을 확정해 주세요]"]
    if not snap["is_current"]:
        m.items.append({"path": "allegation_snapshot", "label": "혐의사실 재확정(확정 뒤 행위가 바뀜)"})
    rows = []
    pos = (case["case_fields"].get("allegation_position") or {})
    content = snap.get("content", [])
    if any(a.get("allegation_text") or a.get("specific") for a in content):  # 기재례 ① 직책 문장(저장한 것, 없으면 사건 정보로)
        from ..services import allegation  # noqa: PLC0415
        rows.append(pos["value"] if pos.get("knowledge_state") == "known" and pos.get("value") else allegation.position_text(case)[0])
    for a in snap.get("content", []):
        if a.get("allegation_text") or a.get("specific"):  # 저장한 문안, 없으면 대화로 모인 사실 요소로 엮은 기재례 문장
            from ..services import allegation  # noqa: PLC0415
            head = f"{a['position']}. {a['charge_category']}" if a.get("charge_category") else f"{a['position']}."
            rows.append(head + "\n" + (a.get("allegation_text") or allegation.compose_act(case, allegation.act_from_snapshot(a))))
            continue
        mode = a.get("date_mode")
        d = {"exact": a.get("date_exact"), "range": f"{a.get('date_start')} ~ {a.get('date_end')}", "free_text": a.get("date_text")}.get(mode) or "일자 미상"
        what = a.get("content") or a.get("title") or "[내용 없음]"
        loc = a.get("location")
        rows.append(f"{a['position']}. {d}{' ' + loc + '에서' if loc else ''} {what}".strip())
    return rows or ["[행위 없음]"]


def _charges(case) -> str | None:
    snap = case.get("allegation_snapshot")
    acts = snap.get("content", []) if snap else []
    names = [a.get("charge_name") or a.get("title") for a in acts] or [v(a["fields"].get("charge_name")) or v(a["fields"].get("title")) for a in case["acts"]]
    names = [n for n in names if n]
    return ", ".join(dict.fromkeys(names)) or None


def _disp(case, key_d="final_disposition", key_p="final_period") -> str | None:
    d = _cf(case, key_d)
    return f"{d} {_cf(case, key_p) or ''}".strip() if d else None


DELIV = {"delivered": "교부함", "not_yet": "교부 전", "undeliverable": "교부불능"}


# ================= S05 =================
def d11(case):
    """징계의결요구서 — 공개 원본 미확보(개발용 예시)."""
    m = Missing()
    s = _subj(case, m)
    return {"internal_number": case["internal_number"], "subject": f"{s['unit']} {s['rank']} {s['name']}",
            "committee": m.need("/case/committee_name", "관할 징계위원회", _cf(case, "committee_name")),
            "referral_date": m.need("/case/referral_date", "의결요구일", _fmt_date(_cf(case, "referral_date"))),
            "charge": m.need("acts", "징계 건명", _charges(case)),
            "facts_block": _snapshot_rows(case, m),
            "surcharge": {"yes": "해당됨(금액은 직접 기재)", "no": "해당 없음"}.get(_cf(case, "surcharge_applicable") or "", "[확인 필요: 부가금 부과 대상 여부]"),
            "authority": m.need("/case/authority_title", "징계권자(직위)", _cf(case, "authority_title"))}, m.items


def official_d12(case):
    """별지 제6호서식 징계의결등 요구 고지서(훈령 제20조)."""
    from .official import Ops  # noqa: PLC0415

    m = Missing()
    s = _subj(case, m)
    facts = _snapshot_rows(case, m)
    when = m.need("/case/hearing_datetime", "위원회 개최 예정 일시", _dt(_cf(case, "hearing_datetime")))
    cells = [("소 속", "right", s["unit"]), ("계급(직급)", "right", s["rank"]), ("군번(순번)", "right", s["sn"]),
             ("성 명", "right", s["name"]), ("징계사유", "right", "\n".join(facts)), ("징계위원회 예정일시", "right", when)]
    sur = _cf(case, "surcharge_applicable")
    if sur == "no":  # 미확인이면 서식의 선택란을 비워 둔다(자동 기재 금지).
        cells.append(("징계부가금 부과 대상 여     부", "right!", "[  ] 해당됨(대상금액:     원/     배)   [√] 해당 없음"))
    elif sur == "yes":
        cells.append(("징계부가금 부과 대상 여     부", "right!", "[√] 해당됨(대상금액:     원/     배)   [  ] 해당 없음"))
    auth = _cf(case, "authority_title")
    ops = Ops(cells=cells, replace_para=[("(징계권자)", f"({auth})")] if auth else [])
    return {"subject": f"{s['unit']} {s['rank']} {s['name']}", "reason": facts, "hearing": when,
            "surcharge": {"yes": "해당됨", "no": "해당 없음"}.get(sur or "", "확인 전(서식 선택란 비워 둠)"),
            "notice": "징계사유는 4단계에서 확정한 ‘징계심의대상사실’을 그대로 넣었습니다.", "__ops__": ops}, m.items


def official_d13(case):
    """별지 제6호의2서식 출석통지서(징계령 제9조)."""
    from .official import Ops  # noqa: PLC0415

    m = Missing()
    s = _subj(case, m)
    charge = m.need("acts", "징계 건명", _charges(case))
    when = m.need("/case/hearing_datetime", "출석 일시", _dt(_cf(case, "hearing_datetime")))
    place = m.need("/case/hearing_place", "출석 장소", _cf(case, "hearing_place"))
    direc = _cf(case, "hearing_directions")
    reason = f"{charge} 관련 징계등 심의"
    ops = Ops(cells=[("소 속", "right", s["unit"]), ("계급(직급)", "right", s["rank"]), ("군번(순번)", "right", s["sn"]),
                     ("성명", "right", s["name"]), ("출석 이유", "right", reason), ("출석 일시", "right", when),
                     ("출석 장소", "right", place + (f" (찾아오는 방법: {direc})" if direc else ""))])
    com = _cf(case, "committee_name")
    if com:
        ops.replace_para.append(("(부대/기관명) 징 계 위 원 회", com))
    return {"subject": f"{s['unit']} {s['rank']} {s['name']}", "reason": reason, "when": when, "place": place,
            "directions": direc or "(입력하지 않음)", "__ops__": ops}, m.items


def d14(case):
    """고지서·출석통지서 수령 확인서 — 업무 보조 양식(공식 별지 아님)."""
    m = Missing()
    s = _subj(case, m)
    rows = []
    for st, at, label in (("notice_doc_status", "notice_received_at", "징계의결등 요구 고지서"), ("attend_doc_status", "attend_received_at", "출석통지서")):
        status = _cf(case, st)
        got = _dt(_cf(case, at))
        if status == "delivered" and not got:
            m.items.append({"path": "/case/" + at, "label": f"{label} 받은 일시"})
        rows.append(f"{label}: {DELIV.get(status or '', '[미입력: 교부 상태]')} / 받은 일시: {got or '________________'}")
    return {"internal_number": case["internal_number"], "subject": f"{s['unit']} {s['rank']} {s['name']}", "rows": rows,
            "sign": "위 서류를 받았음을 확인합니다.   받은 사람: ____________ (서명)",
            "notice": "업무 보조 양식입니다. 공식 규정 별지가 아닙니다."}, m.items


def d15(case):
    """피해자 개최 안내문 — 피해자 식별정보·연락처는 넣지 않는다."""
    m = Missing()
    s = _subj(case, m)
    return {"internal_number": case["internal_number"], "target": f"심의대상자: {s['rank']} {s['name']}",
            "when": m.need("/case/hearing_datetime", "개최 예정 일시", _dt(_cf(case, "hearing_datetime"))),
            "place": m.need("/case/hearing_place", "개최 장소", _cf(case, "hearing_place")),
            "directions": _cf(case, "hearing_directions") or "[추가 작성 필요: 부대·회의실·방문 경로]",
            "notice": "피해자 이름·연락처는 이 문서에 적지 않습니다. 외부 지도 서비스를 사용하지 않습니다."}, m.items


BALLOT = "무기명 투표용지(병) — 의견 하나에 표시: [ ] 강등  [ ] 군기교육(   일)  [ ] 감봉(   개월)  [ ] 휴가단축(   일)  [ ] 근신(   일)  [ ] 견책  [ ] 불문"


def d16(case):
    """무기명 투표용지 — 실제 샘플 제공 전 시험용 배치."""
    m = Missing()
    n = _cf(case, "ballot_members")
    spare = int(_cf(case, "ballot_spare") or 0)
    if not n:
        m.items.append({"path": "/case/ballot_members", "label": "위원 수"})
    total = (int(n) if n else 0) + spare
    rows = []
    for i in range(max(total, 1)):
        rows += [f"[{i + 1}] " + BALLOT, "- - - - - - - - - - 자르는 선 - - - - - - - - - -"]
    return {"internal_number": case["internal_number"], "count": f"위원 {n or '[미입력]'}명 + 여분 {spare}장 = {total}장",
            "ballots": rows, "notice": "실제 투표용지 샘플이 제공되기 전의 시험용 배치입니다(공식 서식 아님)."}, m.items


# ================= S06 =================
def official_d17(case):
    """별지 제9호서식 징계등 의결서(징계령 제14조·제17조). 위원회 기록은 사용자 입력이다."""
    from .official import Ops  # noqa: PLC0415

    m = Missing()
    s = _subj(case, m)
    charge = m.need("acts", "비행건명", _charges(case))
    facts = _snapshot_rows(case, m)
    dec = m.need("/case/decision_disposition", "의결 결과", _disp(case, "decision_disposition", "decision_period"))
    part = m.need("/case/participation", "당사자 및 본인 참여여부", _cf(case, "participation"))
    admit = m.need("/case/fact_admission", "심의대상사실 인정여부", _cf(case, "fact_admission"))
    qa = _cf(case, "main_qa") or "[추가 작성 필요]"
    final = _cf(case, "final_statement") or "[추가 작성 필요]"
    evidence = ", ".join(v(x["fields"].get("name")) or f"자료 {x['position']}" for x in case["materials"]) or "[추가 작성 필요]"
    awards = {"none": "상벌 없음(확인함)", "exists": "상벌 있음(내역은 상벌발췌확인서 참조)"}.get(_cf(case, "award_status") or "", "[추가 작성 필요]")
    method = "출석위원 무기명 투표(표결 집계는 사용자가 입력·채택한 값)"
    held = m.need("/case/hearing_held_at", "실제 개최 일시", _dt(_cf(case, "hearing_held_at")))
    ops = Ops(
        cells=[("소속", "below", s["unit"]), ("계급/직급", "below", s["rank"]), ("군번/순번", "below", s["sn"]), ("성명", "below", s["name"]),
               ("의결주문", "right!", dec)],
        replace_para=[("1. 비행건명", f"1. 비행건명: {charge}"),
                      ("2. 징계등 혐의사실", "2. 징계등 혐의사실: " + "\n".join(facts)),
                      ("3. 심사개요", f"3. 심사개요 (개최: {held})"),
                      ("가. 징계등 심의대상자 및 증인의 출석 여부", f" 가. 징계등 심의대상자 및 증인의 출석 여부: {part}"),
                      ("나. 징계등 심의대상자의 진술", f" 나. 징계등 심의대상자의 진술: {admit} / 주요 문답: {qa} / 최후 진술: {final}"),
                      ("다. 증거의 요지", f" 다. 증거의 요지: {evidence}"),
                      ("라. 정상참작의 경우 그 인정 요지", f" 라. 정상참작의 경우 그 인정 요지: {awards}"),
                      ("마. 의결방법", f" 마. 의결방법: {method}"),
                      ("바. 의결내용 및 결론", f" 바. 의결내용 및 결론: {dec}"),
                      ("비   행   건   명 :", f"비   행   건   명 : {charge}"),
                      ("징계 등 심의대상자 성명 :", f"징계 등 심의대상자 성명 : {s['name']}")],
    )
    com = _cf(case, "committee_name")
    if com:
        ops.replace_para.append(("(부대/기관명)징계위원회", com))
    return {"subject": f"{s['unit']} {s['rank']} {s['name']}", "decision": dec, "charge": charge, "facts": facts,
            "record": [f"개최: {held}", f"참여여부: {part}", f"인정여부: {admit}", f"주요 문답: {qa}", f"최후 진술: {final}"],
            "notice": "의결서 내용은 사용자가 입력한 위원회 기록이며 프로그램이 증거에서 도출하지 않았습니다.", "__ops__": ops}, m.items


# ================= S07 =================
def d19(case):
    """강등 등 승인 건의 공문 — 실무 샘플 대기(개발용 예시)."""
    m = Missing()
    s = _subj(case, m)
    return {"internal_number": case["internal_number"],
            "recipient": m.need("/case/recipient_approval", "승인 건의 수신처", _cf(case, "recipient_approval"), "수신처 확인 필요"),
            "subject": f"{s['unit']} {s['rank']} {s['name']}",
            "decision": m.need("/case/decision_disposition", "위원회 의결 결과", _disp(case, "decision_disposition", "decision_period")),
            "proposal": m.need("/case/final_disposition", "징계권자 조치(안)", _disp(case)),
            "guidance": ["송부할 기록: 징계등 의결서 사본, 사실조사결과 보고, 관련 기록 사본(원본 송부 여부는 수신처 안내에 따름)",
                         "회신 방식: 승인권자 회신을 받으면 7단계에서 회신 내용을 입력합니다. 앱은 승인 상태를 만들지 않습니다."]}, m.items


# ================= S08 =================
def official_d21(case):
    """별지 제16호서식 징계처분서(징계령 제22조). 본문 1쪽 + 징계대상사실 별지(D21S)."""
    from .official import Ops  # noqa: PLC0415

    m = Missing()
    s = _subj(case, m)
    disp = m.need("/case/final_disposition", "최종 조치", _disp(case))
    charge = m.need("acts", "비행건명", _charges(case))
    _snapshot_rows(case, m)  # 확정 여부만 점검(사실은 별지로)
    dec = _disp(case, "decision_disposition", "decision_period")
    red = _cf(case, "reduction") == "reduced"
    reason = f"징계위원회 의결({dec or '[미입력: 의결 결과]'})" + (f"에 따라 감경(사유: {_cf(case, 'reduction_reason') or '[미입력: 감경 사유]'})" if red else "에 따름")
    ops = Ops(replace_para=[("소    속 :", f"소    속 : {s['unit']}"),
                            ("계    급(직   급) :", f"계    급(직   급) : {s['rank']}          군    번(순    번) : {s['sn']}"),
                            ("성    명 :", f"성    명 : {s['name']}"),
                            ("상기자를", f"상기자를 {disp}에 처함."),
                            ("1. 비행건명 :", f"  1. 비행건명 : {charge}"),
                            ("2. 비행사실 :", "  2. 비행사실 : 별지 ‘징계대상사실’과 같음"),
                            ("3. 처분이유 :", f"  3. 처분이유 : {reason}")])
    return {"subject": f"{s['unit']} {s['rank']} {s['name']}", "disposition": disp, "charge": charge, "reason": reason,
            "attachment": "비행사실은 별지(D21S 징계대상사실)로 붙입니다. 본문을 늘리지 않습니다.", "__ops__": ops}, m.items


def d21s(case):
    m = Missing()
    s = _subj(case, m)
    return {"subject": f"{s['unit']} {s['rank']} {s['name']}", "title": "징계대상사실", "facts_block": _snapshot_rows(case, m)}, m.items


def official_d22(case):
    """별지 제16호의2서식 수령증."""
    from .official import Ops  # noqa: PLC0415

    m = Missing()
    s = _subj(case, m)
    charge = m.need("acts", "비행건명", _charges(case))
    no = _cf(case, "official_number") or "   "
    ops = Ops(cells=[("소속", "inline", f"소속  {s['unit']}"), ("계급(직급)", "inline", f"계급(직급)  {s['rank']}"),
                     ("군번(순번)", "inline", f"군번(순번)  {s['sn']}"), ("성명", "inline", f"성명  {s['name']}")],
              replace_para=[("○○부대   징제", f"     {s['unit']}   징계 {no} 호(징계번호) 징계심의대상자"),
                            ("○ ○ ○에 대한", f"     {s['name']}에 대한 {charge} 사건의,")])
    got = _dt(_cf(case, "delivered_at"))
    if got:
        ops.replace_para.append(("위 서류를", f"     위 서류를 {got} 에 정히 수령하였음."))
    auth = _cf(case, "authority_title")
    if auth:
        ops.replace_para.append(("○○부대 군인(군무원) 징계권자", f"{auth} 귀하"))
    return {"receiver": f"{s['unit']} {s['rank']} {s['name']}", "documents": ["징계처분서 1부", "징계대상사실(별지) 1부"],
            "received_at": got or "(수령인이 직접 기재)", "__ops__": ops}, m.items


def official_d23(case):
    """별지 제17호서식 징계처분등 결과 통보서(피해자, 군인사법 제59조⑧·징계령 제22조의3)."""
    from .official import Ops  # noqa: PLC0415

    m = Missing()
    s = _subj(case, m)
    held = _cf(case, "hearing_held_at")
    disp = m.need("/case/final_disposition", "징계처분 결과", _disp(case))
    dec = m.need("/case/decision_disposition", "의결 결과", _disp(case, "decision_disposition", "decision_period"))
    when = m.need("/case/disposition_date", "처분일", _fmt_date(_cf(case, "disposition_date")))
    ops = Ops(cells=[("성명", "inline", f"성명  {s['name']}"), ("소속", "inline", f"소속  {s['unit']}"),
                     ("군번", "inline", f"군번  {s['sn']}"), ("계급/직급", "inline", f"계급/직급  {s['rank']}"),
                     ("관할 징계위원회", "right", m.need("/case/committee_name", "관할 징계위원회", _cf(case, "committee_name"))),
                     ("위원회 개최 일시", "right", m.need("/case/hearing_held_at", "위원회 개최 일시", _dt(held))),
                     ("징계등의결결과", "below", dec), ("징계권자", "right", m.need("/case/authority_title", "징계권자", _cf(case, "authority_title"))),
                     ("징계등처분일시", "right", when), ("징계처분등결과", "right", disp)])
    return {"subject": f"{s['unit']} {s['rank']} {s['name']}", "decision": dec, "disposition": disp, "date": when,
            "notice": "피해자 이름·연락처는 앱에 저장하지 않습니다. 서식의 공개 금지 유의사항을 그대로 둡니다.", "__ops__": ops}, m.items


# ================= S09 =================
def d24(case):
    m = Missing()
    s = _subj(case, m)
    return {"internal_number": case["internal_number"],
            "recipient": m.need("/case/recipient_order", "인사명령 통보 수신처", _cf(case, "recipient_order"), "수신처 확인 필요"),
            "subject": f"{s['unit']} {s['rank']} {s['name']} (군번 {s['sn']})",
            "disposition": m.need("/case/final_disposition", "처분", _disp(case)),
            "date": m.need("/case/disposition_date", "처분일", _fmt_date(_cf(case, "disposition_date"))),
            "note": _cf(case, "order_request_note") or "(없음)"}, m.items


def d26(case):
    disp = _cf(case, "final_disposition") or "(처분 미입력)"
    lines = [f"처분: {_disp(case) or disp}",
             "처리 안내(읽기 전용): 처분서 교부 후 처분에 맞는 인사명령 요청·입소 의뢰 등 필요한 문서를 수신처 안내에 따라 보냅니다.",
             "집행 연기·중지 사유(질병·구속 등)가 생기면 징계권자가 결정합니다(군인징계령 제23조).",
             "이 안내는 집행 결과 입력·완료 체크 기능이 아닙니다. 실제 입소·종료 등은 앱에서 추적하지 않습니다."]
    return {"internal_number": case["internal_number"], "guide": lines}, []


def d27(case):
    m = Missing()
    s = _subj(case, m)
    return {"internal_number": case["internal_number"],
            "recipient": m.need("/case/recipient_edu", "입소 의뢰 수신처", _cf(case, "recipient_edu"), "수신처 확인 필요"),
            "subject": f"{s['unit']} {s['rank']} {s['name']} (군번 {s['sn']})",
            "disposition": m.need("/case/final_period", "군기교육 기간", _disp(case)),
            "planned": (_fmt_date(_cf(case, "edu_planned_date")) or "[미입력: 입소 예정일]") + " (예정)",
            "place": _cf(case, "edu_place") or "[미입력: 입소 기관]",
            "notice": "공문용 예정 일정입니다. 실제 입소·종료 기록이 아닙니다."}, m.items


# ================= S10 =================
def d28(case):
    m = Missing()
    s = _subj(case, m)
    return {"internal_number": case["internal_number"],
            "recipient": m.need("/case/recipient_report", "결과보고 수신처", _cf(case, "recipient_report"), "수신처 확인 필요"),
            "subject": f"{s['unit']} {s['rank']} {s['name']}",
            "charge": m.need("acts", "비행건명", _charges(case)),
            "decision": _disp(case, "decision_disposition", "decision_period") or "[미입력: 의결 결과]",
            "disposition": m.need("/case/final_disposition", "처분", _disp(case)),
            "date": _fmt_date(_cf(case, "disposition_date")) or "[미입력: 처분일]",
            "delivery": DELIV.get(_cf(case, "delivery_status") or "", "[미입력: 교부 상태]") + (f" ({_dt(_cf(case, 'delivered_at'))})" if _cf(case, "delivered_at") else ""),
            "summary": m.need("/case/result_summary", "결과 요약", _cf(case, "result_summary")),
            "remaining": _cf(case, "remaining_procedures") or "(입력하지 않음)",
            "notice": "피해자 연락처·위원별 표결은 넣지 않았습니다. 첨부 서류를 자동 검사한 결과가 아닙니다."}, m.items


def d29(case):
    docs = ["사건 등록 정리표", "혐의사실 정리", "징계혐의 사실조사결과 보고", "징계의결등 요구 고지서", "출석통지서", "징계등 의결서",
            "징계처분서·징계대상사실", "수령증", "결과보고"]
    return {"internal_number": case["internal_number"], "items": [f"[ ] {d}" for d in docs],
            "notice": "편철 확인용 선택 목록입니다. 완료 여부를 앱이 확인하지 않습니다."}, []


# ---- 사용 가능 조건 ----
def _victims(case):
    return [p for p in case["parties"] if v(p["fields"].get("relation")) == "피해자"]


def victim_schedule(case):
    ok = any(v(p["fields"].get("schedule_notice")) == "yes" for p in _victims(case))
    return ok, None if ok else "피해자가 위원회 일정 안내를 원한다고 확인한 경우에 만듭니다(3단계)."


def victim_result(case):
    ok = any(v(p["fields"].get("result_notice")) == "yes" for p in _victims(case))
    return ok, None if ok else "피해자가 결과 통보를 요청한 경우에 만듭니다(3단계·8단계)."


def needs_approval(case):
    ok = _cf(case, "approval_needed") == "yes"
    return ok, None if ok else "승인이 필요한 처분이라고 입력한 경우에 만듭니다."


def edu_only(case):
    ok = _cf(case, "final_disposition") == "군기교육"
    return ok, None if ok else "최종 조치가 군기교육인 경우에 만듭니다."
