"""S02~S04 문서 정의 (PRD §4.3~4.5, §10.1).

필수값은 '업무 보조 초안' 기준의 제품 정의다. 공식 서식의 법정 필수값은 원본 검토 후 확정한다.
공식 원본이 검토되지 않았으므로 모두 개발용 예시 템플릿을 쓰고 작성 완료를 막는다.
"""
from __future__ import annotations


def v(cell):
    return cell.get("value") if cell and cell.get("knowledge_state") == "known" else None


class Missing:
    def __init__(self):
        self.items: list[dict] = []

    def need(self, path: str, label: str, val, marker: str = "미입력"):
        if val in (None, "", []):
            self.items.append({"path": path, "label": label})
            return f"[{marker}: {label}]"
        return val


def date_text(a: dict) -> tuple[str | None, str | None]:
    f = a["fields"]
    mode = v(f.get("date_mode"))
    if mode == "exact" and v(f.get("date_exact")):
        return v(f.get("date_exact")), None
    if mode == "range" and v(f.get("date_start")) and v(f.get("date_end")):
        return f"{v(f.get('date_start'))} ~ {v(f.get('date_end'))}", None
    if mode == "free_text" and v(f.get("date_text")):
        return f"{v(f.get('date_text'))} (원문)", None
    return None, "행위 일자"


def subject_lines(case: dict, m: Missing) -> dict:
    s = case["subject"]
    return {
        "internal_number": case["internal_number"],
        "subject_name": m.need("/subject/name", "성명", v(s.get("name"))),
        "subject_rank": m.need("/subject/rank", "계급", v(s.get("rank"))),
        "subject_unit": m.need("/subject/unit", "소속", v(s.get("unit"))),
    }


def act_rows(case: dict, m: Missing, acts: list[dict] | None = None) -> list[str]:
    acts = case["acts"] if acts is None else acts
    if not acts:
        m.items.append({"path": "acts", "label": "행위"})
        return ["[미입력: 행위]"]
    rows = []
    for a in acts:
        f, p, base = a["fields"], a["position"], "/acts/" + a["id"]
        title = m.need(base + "/title", f"행위 {p} 행위명", v(f.get("title")) or v(f.get("content")))
        d, miss = date_text(a)
        d = m.need(base + "/date_mode", f"행위 {p} 일자", None) if miss else d
        loc = m.need(base + "/location", f"행위 {p} 장소", v(f.get("location")))
        content = m.need(base + "/content", f"행위 {p} 행위 내용", v(f.get("content")))
        rows.append(f"{p}. {title} / 일시: {d} / 장소: {loc} / 내용: {content}")
    return rows


def party_rows(case: dict) -> list[str]:
    acts = {a["id"]: a["position"] for a in case["acts"]}
    rows = []
    for p in case["parties"]:
        f = p["fields"]
        linked = ", ".join(f"행위 {acts[i]}" for i in (v(f.get("linked_act_ids")) or []) if i in acts) or "연결 행위 미입력"
        rows.append(f"{v(f.get('alias')) or '관련자 ' + str(p['position'])} ({v(f.get('relation')) or '관계 미입력'}) — {linked}")
    return rows or ["(입력한 관련자 없음)"]


# ---- 문서별 값 조립 ----
def d05(case):
    m = Missing()
    vals = subject_lines(case, m)
    vals["acts_block"] = act_rows(case, m)
    vals["check_block"] = [f"행위 {a['position']}: {v(a['fields'].get('narrative')) or '(확인하려는 내용 미입력)'}" for a in case["acts"]] or ["(행위 없음)"]
    vals["parties_block"] = party_rows(case)
    return vals, m.items


def d07(case):
    m = Missing()
    rows = []
    for x in case["materials"]:
        f, pos = x["fields"], x["position"]
        name = m.need("/materials/" + x["id"] + "/name", f"자료 {pos} 명칭", v(f.get("name")))
        rows.append(f"{pos}. {name} / {v(f.get('kind')) or '종류 미입력'} / {v(f.get('description')) or ''}")
    return {"internal_number": case["internal_number"], "materials_block": rows or ["(입력한 자료 없음)"]}, m.items


def d30(case):
    # 진술인이 직접 작성하는 빈 양식. 조사 답변을 앱에 입력하지 않는다(§4.4).
    return {"internal_number": case["internal_number"], "parties_block": party_rows(case),
            "blank": ["진술인 표기: ____________________", "진술 일시: ____________________", "진술 내용:", "", "", "", "서명 또는 날인: (직접 작성)"]}, []


AWARD_LABEL = {"unknown": "미확인", "none": "없음", "exists": "있음"}


def d31(case):
    m = Missing()
    vals = subject_lines(case, m)
    st = v(case["case_fields"].get("award_status"))
    if st in (None, "unknown"):
        m.items.append({"path": "/case/award_status", "label": "상벌유무 확인"})
    vals["award_status"] = AWARD_LABEL.get(st or "unknown", "미확인")
    rows = []
    if st == "exists":
        for a in case["awards"]:
            f, base = a["fields"], "/awards/" + a["id"]
            day = m.need(base + "/award_date", "상벌 일자", v(f.get("award_date")))
            content = m.need(base + "/content", "상벌 내용", v(f.get("content")))
            rows.append(f"{v(f.get('award_type')) or '[미입력: 구분]'} / {day} / {content}")
        if not rows:
            m.items.append({"path": "awards", "label": "상벌 내역"})
    vals["awards_block"] = rows or ["(해당 없음)" if st == "none" else "(확인 전)"]
    return vals, m.items


def d09(case):
    m = Missing()
    vals = subject_lines(case, m)
    snap = case.get("allegation_snapshot")
    if snap and snap["is_current"]:
        vals["snapshot"] = f"혐의사실 v{snap['version']} (확정 {snap['confirmed_at'][:10]})"
    else:
        m.items.append({"path": "allegation_snapshot", "label": "혐의사실 확정"})
        vals["snapshot"] = "[확인 필요: 혐의사실 확정 전]"
    vals["acts_block"] = act_rows(case, m)
    vals["parties_block"] = party_rows(case)
    vals["materials_block"] = [v(x["fields"].get("name")) or f"자료 {x['position']}" for x in case["materials"]] or ["(입력한 자료 없음)"]
    vals["opinion"] = m.need("/case/investigation_opinion", "조사 의견", v(case["case_fields"].get("investigation_opinion")))
    vals["final_notes"] = v(case["case_fields"].get("final_notes")) or "(없음)"
    return vals, m.items


def d10(case):
    cf = case["case_fields"]
    return {"internal_number": case["internal_number"],
            "schedule": v(cf.get("schedule_note")) or "(입력하지 않음)", "leave": v(cf.get("leave_note")) or "(입력하지 않음)",
            "notice": "이 정리표는 처분 종류를 정하는 근거로 사용하지 않습니다."}, []


def d32(case):
    m = Missing()
    vals = subject_lines(case, m)
    vals["acts_block"] = act_rows(case, m)
    vals["reason"] = m.need("/case/not_required_reason", "의결불요구 사유", v(case["case_fields"].get("not_required_reason")))
    return vals, m.items


# ---- 사용 가능 조건 ----
def always(case):
    return True, None


def only_not_required(case):
    ok = v(case["case_fields"].get("referral_decision")) == "not_required"
    return ok, None if ok else "‘징계의결 불필요 검토’를 선택한 경우에 만듭니다."


def pending_review(reason: str):
    def f(case):
        return False, reason
    return f


# ---- 공식 서식(국방부 훈령 별지) 채움 ----
def _fmt_date(d: str | None) -> str | None:
    if not d:
        return None
    y, m, dd = d.split("-")
    return f"{y}. {int(m)}. {int(dd)}."


def official_d09(case):
    """별지 제1호서식 징계혐의 사실조사결과 보고(훈령 제20조④)."""
    from .official import Ops  # noqa: PLC0415

    m = Missing()
    s, cf = case["subject"], case["case_fields"]
    name = m.need("/subject/name", "성명", v(s.get("name")))
    rank = m.need("/subject/rank", "계급", v(s.get("rank")))
    unit = m.need("/subject/unit", "소속", v(s.get("unit")))
    sn = v(s.get("service_number"))
    charges = [v(a["fields"].get("charge_name")) or v(a["fields"].get("title")) for a in case["acts"]]
    charge = m.need("acts", "징계 건명", ", ".join(c for c in charges if c) or None)
    snap = case.get("allegation_snapshot")
    if snap and snap["is_current"]:
        from .catalog_c import _snapshot_rows  # noqa: PLC0415
        facts = _snapshot_rows(case, Missing())
    else:
        # 확정 전이면 현재 입력한 행위로 초안을 만들고, 확정이 필요하다고 표시한다.
        m.items.append({"path": "allegation_snapshot", "label": "혐의사실 확정"})
        facts = act_rows(case, Missing())
    decision = v(cf.get("referral_decision"))
    if decision == "request":
        suggestion = " 건    의 : 요구"
    elif decision == "not_required":
        reason = m.need("/case/not_required_reason", "의결불요구 이유", v(cf.get("not_required_reason")))
        suggestion = f" 건    의 : 불요구 (이유: {reason})"  # 훈령 제20조④ 후단
    else:
        m.items.append({"path": "/case/referral_decision", "label": "의결요구 건의"})
        suggestion = " 건    의 : [미입력: 요구 또는 불요구]"
    opinion = m.need("/case/investigation_opinion", "조사 의견", v(cf.get("investigation_opinion")))
    materials = [v(x["fields"].get("name")) or f"자료 {x['position']}" for x in case["materials"]] or ["[추가 작성 필요]"]
    awards = []
    st = v(cf.get("award_status"))
    if st == "exists":
        awards = [f"{v(a['fields'].get('award_type')) or ''} {v(a['fields'].get('award_date')) or ''} {v(a['fields'].get('content')) or ''}".strip() for a in case["awards"]]
    elif st == "none":
        awards = ["상벌 없음(확인함)"]
    ops = Ops(
        cells=[("징계번호", "below", v(cf.get("official_number")) or "(부여 전)"), ("소 속", "below", unit),
               ("직 책", "below", v(s.get("position")) or "[미입력: 직책]"),
               ("계 급(군번)", "below", f"{rank}({sn})" if sn else f"{rank}([미입력: 군번])"),
               ("성 명", "below", name), ("징 계 건 명", "below", charge)],
        paras=[(" 개   요", [f"{charge} 관련 {rank} {name}에 대한 사실조사 결과보고임.", "○ 징계혐의사실", *facts]),
               (" 증거요지", materials),
               (" 정상자료", awards or ["[추가 작성 필요]"])],
        replace_para=[(" 건", suggestion + f"  (조사 의견: {opinion})"),
                      (" 징계권자의 조치", " 징계권자의 조치 : (징계권자가 직접 기재)")],
    )
    preview = {"subject": f"{unit} {rank} {name}", "charge": charge, "facts": facts, "evidence": materials, "mitigation": awards or ["[추가 작성 필요]"],
               "suggestion": suggestion.replace(" ", ""), "opinion": opinion,
               "attachment": "필요하면 조사 자료를 붙임으로 첨부합니다.", "__ops__": ops}
    return preview, m.items


def official_d34(case):
    """별지 제5호의2서식 징계등 절차 진행 중지 통보서(훈령 제23조④, 징계령 제8조)."""
    from .official import Ops  # noqa: PLC0415

    m = Missing()
    s, cf = case["subject"], case["case_fields"]
    unit = m.need("/subject/unit", "소속", v(s.get("unit")))
    rank = m.need("/subject/rank", "계급", v(s.get("rank")))
    name = m.need("/subject/name", "성명", v(s.get("name")))
    agency = m.need("/case/notice_agency", "통보기관", v(cf.get("notice_agency")))
    day = m.need("/case/notice_date", "통보일자", _fmt_date(v(cf.get("notice_date"))))
    case_no = m.need("/case/notice_case_no", "사건번호", v(cf.get("notice_case_no")))
    ops = Ops(cells=[("소속", "below", unit), ("계급", "below", rank), ("성명", "below", name),
                     ("통보기관", "right", agency), ("통보일자", "right", day), ("사건번호", "right", case_no)])
    return {"subject": f"{unit} {rank} {name}", "notice": f"{agency} · {day} · {case_no}", "__ops__": ops}, m.items


def only_not_proceed(case):
    cf = case["case_fields"]
    ok = v(cf.get("notice_kind")) == "수사기관" and v(cf.get("proceed_decision")) == "not_proceed"
    return ok, None if ok else "수사 개시 통보를 받고 ‘진행하지 않기로 결정’한 경우에 만듭니다(훈령 제23조④)."
