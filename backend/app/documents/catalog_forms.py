"""1~4단계 채움: 확인서(confirmation), 경고장(warning), 징계절차 중지결정서(stop_decision), 붙임 「징계혐의사실」(fact_attachment).

- 칸 위치·서식 문구는 서식 묶음 선언(packages/content/form-sets/<묶음>/formset.json)의 앵커에만 둔다(official.py).
- 작성자·징계권자 정보는 최초 등록 때 받은 설정값(case["settings"])을 쓰고, 사건별 작성자 수정(case/writer_override)이 있으면 그것을 쓴다.
- 비어 있는 값은 서식 칸을 비워 둔다(누락 목록으로 알림). 체크란은 사용자가 확인한 경우에만 표시한다.
"""
from __future__ import annotations

import re

from ..domain.fields import VIOLATION_TYPES
from .catalog_b2 import Missing, _cf, _fmt_date, _set, authority, unit_of, v
from .catalog_c import _snapshot_rows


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
    # 2026-12-12 사용자 요청: 소속·계급란은 현재 값만('(현재)/(혐의 당시)' 두 줄이 아니라 '인사참모부 인사기획과', '중령(03-12345)')
    fields = {"unit": unit, "rank": f"{rank}({sn})" if rank and sn else rank, "name": name}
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
    # 2026-12-05 사용자 요청: 공적·징계 표는 한 칸으로 합쳐 '붙임 「상벌발췌확인서」 참조'만 쓰고, 상벌은 상벌발췌확인서에 적는다
    fields["awards_ref"] = AWARDS_REF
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
              "authority_title": a["title"], "authority_rank": a["rank"], "authority_name": a["name"],
              # 8단계 수여일·일련번호(2026-12-13: 처분사전통지와 의견 확인 뒤 8단계에서 작성, 훈령 제21조③ 수여일 순서)
              "serial": f"제 {_cf(case, 'warning_serial')} 호" if _cf(case, "warning_serial") else None, "date": _fmt_date(_cf(case, "warning_date"))}
    if not _cf(case, "warning_date"):
        m.items.append({"path": "/case/warning_date", "label": "경고장 수여일"})
    return {"subject": " ".join(x for x in (unit, rank, name) if x), "charge": charge}, fields, m.items


def _fact_text(case, m) -> str:
    facts = _snapshot_rows(case, m) if case.get("allegation_snapshot") else [
        v(a["fields"].get("allegation_text")) or v(a["fields"].get("content")) or "" for a in case["acts"]]
    return " ".join(f.replace("\n", " ") for f in facts if f).strip()


_AUTH_LINE = {"not_required": "징계의결불요구",
              "warning": "징계의결불요구(서면경고) — 처분사전통지 뒤 제출 의견을 보고 7단계에서 경고장 수여를 최종 결정",
              "request": "징계의결요구"}


def nonreferral_reason(case):
    """징계의결불요구 사유서(서면경고 경로 5단계, 2026-12-13 사용자 요청). 육군규정 서식을 받기 전까지는 자리와
    4단계에서 말한 불요구 사유·혐의사실만 참고로 보여 준다(공식 서식 아님, 사용자 결정 2026-12-13 '자리만 두기').
    설계(2026-12-14 사용자 결정): 4단계 질문 '징계의결불요구를 건의하는 이유'의 답(/case/not_required_reason)은 이 사유서에만
    쓴다(조사결과 보고 건의란에는 넣지 않음). 서식 파일을 받으면 formset의 D32에 file·anchors를 넣고 사유 칸 앵커에 이 값을,
    징계혐의자·혐의사실 칸에 아래 값을 연결한다(그때 구현)."""
    from .devtemplate import BOLD_MARK  # noqa: PLC0415
    from ..domain import route  # noqa: PLC0415
    m = Missing()
    s = case["subject"]
    who = " ".join(x for x in (v(s.get("unit")), v(s.get("rank")), v(s.get("name"))) if x)
    reason = m.need("/case/not_required_reason", "의결불요구 사유", _cf(case, "not_required_reason"))
    lines = ["", "※ 육군규정 서식 확인 시 반영 예정입니다. 지금은 문서 자리와 참고 내용만 보여 줍니다.", "",
             BOLD_MARK + "징계혐의자", "  " + who, "",
             BOLD_MARK + "징계혐의사실", "  " + _fact_text(case, m), "",
             BOLD_MARK + "징계의결불요구 사유(4단계 건의)", "  " + (reason or ""), "",
             BOLD_MARK + "징계권자 결정", "  " + _AUTH_LINE.get(route.final(case) or "", "징계권자 결정 전")]
    return {"body": lines}, {}, m.items


PRENOTICE_TITLE = "서면경고(경고장 수여)"
PRENOTICE_CONTENT = ("징계의결을 요구하지 아니하고 「국방부 군인·군무원 징계업무처리 훈령」 별지 제4호서식에 따른 경고장을 수여함"
                     "(징계의결불요구 및 서면경고)")
PRENOTICE_BASIS = ("「국방부 군인·군무원 징계업무처리 훈령」 제21조(징계의결 불요구 및 경고) 제3항: 제1항에 따라 징계의결을 요구하지 아니하는 경우 "
                   "징계권자는 징계혐의자에 대하여 별지 제4호서식의 경고장을 수여할 수 있다. 같은 조 제4항: 제3항에 따라 경고장을 수여하는 경우 "
                   "「행정절차법」 제21조 및 제27조에 따라 징계혐의자에게 사전 통지를 하고 의견제출 기회를 주어야 한다.")


def prenotice(case):
    """처분사전통지서(의견제출통지) — 행정절차법 시행규칙 별지 제8호서식(행정절차법 제21조제1항, 훈령 제21조④; 2026-12-13 사용자 요청).
    처분의 제목·내용·법적 근거는 이 경로에서 정해진 문구, 원인이 되는 사실은 혐의사실, 제출처 기관·담당자는 설정값을 쓴다.
    당사자 주소는 묻지 않는다(빈칸 — '내용 고치기'로 적음)."""
    m = Missing()
    s = case["subject"]
    rank, name = v(s.get("rank")), v(s.get("name"))
    m.need("/subject/name", "성명", name)
    who = " ".join(x for x in (v(s.get("unit")), rank, name) if x)
    facts = _fact_text(case, m)
    a = authority(case)
    w = writer(case)
    unit = unit_of(case)
    deadline = _cf(case, "opinion_deadline")
    m.need("/case/opinion_deadline", "의견제출기한", deadline)
    m.need("/case/opinion_office", "의견제출처(부서·연락처)", _cf(case, "opinion_office"))
    office = _cf(case, "opinion_office") or ""
    import re as _re  # noqa: PLC0415
    phone = _re.search(r"\d{2,4}\)?[-\s.]?\d{3,4}[-\s.]\d{4}", office)
    dept = _re.sub(r"[,，]?\s*(?:전화(?:번호)?|연락처|tel)?\s*[:：]?\s*$", "", office[:phone.start()] if phone else office).strip(" ,") or None
    fields = {"agency": unit, "recipient": f"수신자  {who}" if who else None,
              "title": PRENOTICE_TITLE, "name": " ".join(x for x in (rank, name) if x) or None, "address": None,
              "facts": facts or None, "content": PRENOTICE_CONTENT, "basis": PRENOTICE_BASIS,
              "office_agency": unit, "office_dept": dept, "office_person": " ".join(x for x in (w["rank"], w["name"]) if x) or None,
              "office_address": None, "office_phone": phone.group(0) if phone else None,
              "deadline": (_fmt_date(deadline) + "까지") if deadline else None,
              "sender": " ".join(x for x in (a["title"],) if x) or None}
    if not a["title"]:
        m.items.append({"path": "settings.authority", "label": "징계권자 직위(발신명의)"})
    m.items.append({"path": "prenotice#address", "label": "당사자 주소"})
    return {"subject": who, "deadline": _fmt_date(deadline) if deadline else ""}, fields, m.items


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
    # 같은 징계건명의 사실은 2단계 마지막 정리 뒤에 한 항으로 묶는다(2026-12-14 사용자 요청, allegation.group_rows)
    rows += allegation.group_rows([(v(a["fields"].get("charge_category")), v(a["fields"].get("allegation_text")) or allegation.compose_act(case, a),
                                    a["fields"]) for a in case["acts"]], merge=allegation.grouped(case))
    return rows




def _awards(case) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """(날짜, 종류) 목록: 공적(상)과 징계(벌, 경고 포함)."""
    def rows(kind):
        return [(_fmt_date(v(a["fields"].get("award_date"))) or "", v(a["fields"].get("content")) or "")
                for a in case.get("awards", []) if v(a["fields"].get("award_type")) == kind]
    return rows("상"), rows("벌")


AWARDS_REF = "붙임 「상벌발췌확인서」 참조"


def award_extract(case):
    """상벌발췌확인서(2026-12-05 사용자 요청). 육군규정 서식이라 서식 파일을 받기 전까지는 배치만 보여 준다(공식 서식 아님).
    대화에서 들은 공적·징계 사항이 있으면 같은 항목(공적 사항 / 징계 사항[경고 포함])으로 적어 둔다."""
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


def only_request(case):
    from ..domain import route  # noqa: PLC0415
    ok = route.requested(case)  # 건의가 의결요구이거나 징계권자가 의결요구로 결정(2026-12-13)
    return ok, None if ok else "‘의결요구 절차로 진행’을 정한 경우에 만듭니다(징계위원회 제출용)."


def only_warning(case):
    from ..domain import route  # noqa: PLC0415
    ok = route.warning_path(case)  # 징계권자의 최종 결정이 징계의결불요구(서면경고)일 때만(건의만으로는 아님, 2026-12-13)
    return ok, None if ok else "징계권자가 징계의결불요구(서면경고)로 결정한 경우에 만듭니다(훈령 제21조)."


def nonref_proposed(case):
    """불요구 사유서 양식: 징계간사가 불요구를 건의했고 징계권자가 의결요구로 결정하지 않았을 때(2026-12-13 사용자 결정 '양식만 추가')."""
    from ..domain import route  # noqa: PLC0415
    ok = route.proposed_nonref(case) and not route.requested(case)
    return ok, None if ok else "징계의결불요구를 건의한 경우에 만듭니다(훈령 제21조)."


def warning_given(case):
    """경고장(8단계): 서면경고 경로이고 7단계에서 철회하지 않았을 때(2026-12-13 사용자 결정 '철회하면 경고 없이 종결')."""
    ok, why = only_warning(case)
    if ok and _cf(case, "warning_decision") == "withdraw":
        return False, "7단계에서 서면경고를 철회해 경고장을 만들지 않습니다(행정절차법 제27조의2, 훈령 제21조③)."
    return ok, why


STATEMENT_RULE = "ADM_3084:제20조의2"
REF_ARTICLES = (STATEMENT_RULE,)  # 서식에 참고로 싣는 조문(문서 서비스가 DB에서 읽어 case["articles"]로 넘김)


def _article_text(case: dict, article_id: str) -> tuple[str, str]:
    """설치된 자료 패키지(DB)의 조문 원문(제목, 본문). 원문을 바꿔 쓰지 않는다. 자료 업데이트를 따른다(2026-12-05 점검)."""
    return (case.get("articles") or {}).get(article_id) or ("", "")


def statement_form(case):
    """진술서·진술조서(2026-12-05 사용자 요청). 육군규정 서식이라 서식 파일을 받기 전까지는 배치만 보여 주고,
    징계조사 때 지킬 사항(징계업무처리 훈령 제20조의2) 원문을 참고로 함께 둔다(공식 서식 아님)."""
    from .devtemplate import BOLD_MARK  # noqa: PLC0415
    title, text = _article_text(case, STATEMENT_RULE)
    lines = ["", "※ 육군규정 서식 확인 시 반영 예정입니다. 지금은 문서 자리만 만들어 두었습니다.", ""]
    if text:
        lines += [BOLD_MARK + f"징계조사 시 준수사항 — 국방부 군인·군무원 징계업무처리 훈령 제20조의2({title})", ""]
        lines += [x for x in text.split("\n") if x.strip()]
    return {"body": lines}, {}, []
