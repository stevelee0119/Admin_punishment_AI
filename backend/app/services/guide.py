"""단계별 대화 안내 순서 (PRD §3.3 StepIntro/GuidedQuestion, §4.1 공통 흐름).

화면 중앙은 챗봇 대화다. 서버가 단계마다 '한 번에 하나의 주 질문'을 정하고, 확정된 사건 데이터로
질문별 완료 여부를 계산한다(대화 내용을 재해석하지 않음). 보조 질문은 건너뛸 수 있다.
- status: done(답 있음) | skipped(건너뜀) | current(지금 묻는 질문) | pending(아직) | not_applicable
- widget: 질문 말풍선 안에 붙는 입력 카드 종류(InlineForm). 채팅 문장으로 답해도 된다.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from ..domain.steps import STEPS


def _cell(d: dict, k: str):
    return d.get(k) or {}


def _known(d: dict, k: str):
    c = _cell(d, k)
    return c.get("value") if c.get("knowledge_state") == "known" else None


def _recorded(d: dict, k: str) -> bool:
    return bool(_cell(d, k))  # known·없음·해당 없음·모름 중 하나라도 기록됨


@dataclass(frozen=True)
class Item:
    id: str
    text: str
    widget: str
    done: Callable[[dict], bool]
    summary: Callable[[dict], str | None]
    optional: bool = False
    hint: str | None = None
    applicable: Callable[[dict], bool] = lambda c: True
    multi: bool = False  # 여러 개를 입력할 수 있는 질문: 사용자가 '모두 입력했어요'를 눌러야 다음 질문으로 넘어간다
    fields: tuple[str, ...] = ()  # widget == 'fields'일 때 입력 카드에 보일 /case/<key> 필드
    collection: str | None = None  # widget == 'table'일 때 반복 항목 컬렉션


# ---- S01 ----
def _subject_done(c):
    s = c["subject"]
    return all(_known(s, k) for k in ("name", "rank", "unit"))


def _subject_summary(c):
    s = c["subject"]
    parts = [_known(s, "unit"), _known(s, "rank"), _known(s, "name")]
    return " ".join(p for p in parts if p) or None


def _acts_done(c):
    return bool(c["acts"]) and all((_known(a["fields"], "title") or _known(a["fields"], "content")) and _recorded(a["fields"], "date_mode")
                                   for a in c["acts"])


def _act_line(a):
    f = a["fields"]
    mode = _known(f, "date_mode")
    d = {"exact": _known(f, "date_exact"), "range": f"{_known(f, 'date_start')}~{_known(f, 'date_end')}",
         "free_text": _known(f, "date_text"), "unknown": "일자 모름"}.get(mode or "", "일자 미입력")
    what = _known(f, "title") or _known(f, "content") or "행위 미입력"
    loc = _known(f, "location")
    return f"행위 {a['position']}: {d}{' · ' + loc if loc else ''} · {what}"


def _acts_summary(c):
    return "\n".join(_act_line(a) for a in c["acts"]) or None


def _notice_done(c):
    cf = c["case_fields"]
    cell = _cell(cf, "investigation_notice")
    if cell.get("knowledge_state") == "explicitly_none":
        return True
    kind = _known(cf, "notice_kind")
    if kind == "수사기관":
        return bool(_known(cf, "notice_agency") and _recorded(cf, "proceed_decision"))
    return bool(kind and _known(cf, "notice_agency"))


DECISION = {"proceed": "징계 절차 진행", "not_proceed": "수사 종료 통보까지 진행하지 않기로 결정"}


def _notice_summary(c):
    cf = c["case_fields"]
    if _cell(cf, "investigation_notice").get("knowledge_state") == "explicitly_none":
        return "현재 확인된 통보 없음"
    parts = [_known(cf, "notice_kind"), _known(cf, "notice_agency"), _known(cf, "notice_date"), _known(cf, "notice_case_no")]
    d = DECISION.get(_known(cf, "proceed_decision") or "")
    return " · ".join(p for p in parts if p) + (f"\n{d}" if d else "") or None


# ---- S02 ----
def _narr_done(c):
    return bool(c["acts"]) and all(_recorded(a["fields"], "narrative") for a in c["acts"])


def _narr_summary(c):
    return "\n".join(f"행위 {a['position']}: {_known(a['fields'], 'narrative') or '미입력'}" for a in c["acts"]) or None


def _parties_done(c):
    return bool(c["parties"]) and all(_known(p["fields"], "relation") and _known(p["fields"], "alias") for p in c["parties"])


def _parties_summary(c):
    return ", ".join(f"{_known(p['fields'], 'alias') or '관련자'}({_known(p['fields'], 'relation') or '관계 미입력'})" for p in c["parties"]) or None


# ---- S03 ----
def _related(c):
    return [p for p in c["parties"] if _known(p["fields"], "relation")]


def _victims(c):
    return [p for p in c["parties"] if _known(p["fields"], "relation") == "피해자"]


def _questions_done(c):
    return all(_known(p["fields"], "questions") for p in _related(c))


def _questions_summary(c):
    out = []
    for p in _related(c):
        qs = _known(p["fields"], "questions") or []
        out.append(f"{_known(p['fields'], 'alias') or '관련자'}: 질문 {sum(1 for q in qs if q['adopted'])}개 선택")
    return "\n".join(out) or None


YN = {"yes": "예", "no": "아니오", "unknown": "미확인"}


def _prefs_done(c):
    return all(all(_recorded(p["fields"], k) for k in ("statement_intent", "schedule_notice", "result_notice")) for p in _victims(c))


def _prefs_summary(c):
    return "\n".join(
        f"{_known(p['fields'], 'alias') or '피해자'}: 진술 의사 {YN.get(_known(p['fields'], 'statement_intent') or 'unknown')}, "
        f"일정 안내 {YN.get(_known(p['fields'], 'schedule_notice') or 'unknown')}, 결과 통보 {YN.get(_known(p['fields'], 'result_notice') or 'unknown')}"
        for p in _victims(c)) or None


def _materials_summary(c):
    return ", ".join(_known(m["fields"], "name") or f"자료 {m['position']}" for m in c["materials"]) or None


AWARD = {"unknown": "미확인", "none": "없음", "exists": "있음"}


def _award_summary(c):
    st = _known(c["case_fields"], "award_status")
    if not st:
        return None
    return f"상벌유무: {AWARD[st]}" + (f" ({len(c['awards'])}건)" if st == "exists" else "")


# ---- S04 ----
def _decision_done(c):
    d = _known(c["case_fields"], "referral_decision")
    if d == "request":
        snap = c.get("allegation_snapshot")
        return bool(snap and snap["is_current"])
    if d == "not_required":
        return bool(_known(c["case_fields"], "not_required_reason"))
    return False


def _allegation_done(c):
    return bool(c["acts"]) and all(_known(a["fields"], "allegation_text") for a in c["acts"])


def _allegation_summary(c):
    n = sum(1 for a in c["acts"] if _known(a["fields"], "allegation_text"))
    if not n:
        return None
    cats = [(_known(a["fields"], "charge_category") or "유형 미입력") for a in c["acts"] if _known(a["fields"], "allegation_text")]
    return f"문안 저장 {n}/{len(c['acts'])}건 · " + ", ".join(cats)


def _decision_summary(c):
    d = _known(c["case_fields"], "referral_decision")
    if d == "request":
        snap = c.get("allegation_snapshot")
        return "의결요구 절차로 진행" + (f" · 혐의사실 v{snap['version']} 확정" if snap and snap["is_current"] else " · 혐의사실 확정 전")
    if d == "not_required":
        return "징계의결 불필요 검토 · " + (_known(c["case_fields"], "not_required_reason") or "사유 미입력")
    return None


def _text_summary(key):
    return lambda c: _known(c["case_fields"], key)


GUIDE: dict[int, dict] = {
    1: {"intro": "지금은 ① 사건 등록·기초검토 단계예요. 대상자와 행위를 정리하고, 필요한 확인 사항과 초안을 안내할게요. 공식 징계번호는 나중에 입력해도 됩니다.",
        "items": [
            Item("s01_subject", "대상자의 성명·계급·소속을 알려주세요.", "subject", _subject_done, _subject_summary,
                 hint="예: 제3보병대대 병장 홍길동입니다."),
            Item("s01_acts", "징계혐의사실을 행위별로 입력해 주세요.", "acts", _acts_done, _acts_summary,
                 hint="언제, 어디서, 무엇을 했는지 적어 주세요. 여러 행위는 따로 정리합니다.", multi=True),
            Item("s01_notice", "현재 확인된 수사·감사 관련 통보가 있나요?", "notice", _notice_done, _notice_summary,
                 hint="감사원 조사나 수사 개시 통보가 있으면 통보기관·일자·사건번호를 알려 주세요."),
        ]},
    2: {"intro": "지금은 ② 조사할 사실 정리 단계예요. 행위별로 확인하려는 내용과 관련된 사람을 정리하면, 다음 단계에서 관련자별 질문을 추천해 드려요.",
        "items": [
            Item("s02_narrative", "각 행위에 관해 확인하려는 내용을 알려주세요.", "narrative", _narr_done, _narr_summary),
            Item("s02_parties", "당시 현장에 있었던 사람 또는 목격자가 있었나요?", "parties", _parties_done, _parties_summary, optional=True,
                 hint="이름·연락처 대신 ‘피해자 A’, ‘목격자 B’처럼 적어 주세요.", multi=True),
        ]},
    3: {"intro": "지금은 ③ 조사와 자료 수집 단계예요. 앞에서 입력한 관련자별로 확인해 볼 질문과 필요한 서식을 안내할게요. 조사하지 않은 항목을 위반으로 표시하지 않습니다.",
        "items": [
            Item("s03_questions", "관련자별로 확인해 볼 질문을 정리했어요. 필요한 질문을 선택해 주세요.", "questions", _questions_done, _questions_summary,
                 applicable=lambda c: bool(_related(c))),
            Item("s03_prefs", "피해자의 의사를 확인했나요? 실제로 확인한 내용만 저장해 주세요.", "prefs", _prefs_done, _prefs_summary,
                 applicable=lambda c: bool(_victims(c))),
            Item("s03_materials", "확보한 자료가 있으면 명칭만 적어 주세요.", "materials", lambda c: bool(c["materials"]), _materials_summary,
                 optional=True, multi=True),
            Item("s03_awards", "대상자의 상벌유무를 확인했나요?", "awards", lambda c: _recorded(c["case_fields"], "award_status"), _award_summary),
            Item("s03_notes", "마지막으로 미확인·추가 확인할 내용이 있나요?", "notes",
                 lambda c: _recorded(c["case_fields"], "final_notes"), _text_summary("final_notes"), optional=True),
        ]},
    4: {"intro": "지금은 ④ 조사결과보고·의결요구 검토 단계예요. 조사 후 바뀐 사실을 반영하고, 의결요구로 진행할지 검토해요.",
        "items": [
            Item("s04_change", "조사 후 처음 입력한 징계혐의사실에 추가·제외·건명 또는 내용 변경이 있나요?", "change",
                 lambda c: _recorded(c["case_fields"], "allegation_change"),
                 lambda c: {"none": "변경 없음", "changed": "변경 있음"}.get(_known(c["case_fields"], "allegation_change") or "")),
            Item("s04_opinion", "조사결과보고에 넣을 조사 의견을 적어 주세요.", "opinion",
                 lambda c: _recorded(c["case_fields"], "investigation_opinion"), _text_summary("investigation_opinion")),
            Item("s04_schedule", "일정·휴가 현황을 적어 둘까요? 입력하지 않아도 진행할 수 있어요.", "schedule",
                 lambda c: _recorded(c["case_fields"], "schedule_note") or _recorded(c["case_fields"], "leave_note"),
                 lambda c: " / ".join(x for x in (_known(c["case_fields"], "schedule_note"), _known(c["case_fields"], "leave_note")) if x) or None,
                 optional=True),
            Item("s04_allegation", "징계혐의사실 문안을 정리할까요? 행위마다 비위 유형과 의무 근거를 적으면 기재례 형식으로 초안을 만들어 드려요.",
                 "allegation", _allegation_done, _allegation_summary, optional=True,
                 hint="의무 근거(관련 법령·조문)는 직접 적어 주세요. AI가 조문을 만들지 않습니다.",
                 applicable=lambda c: bool(c["acts"])),
            Item("s04_decision", "징계의결요구를 어떻게 진행할까요?", "decision", _decision_done, _decision_summary),
        ]},
}


# ---- S05~S10: 일반 필드 질문 ----
from ..domain import fields as F  # noqa: E402
from ..domain.fields import DISPOSITIONS  # noqa: E402,F401

DELIV = {"delivered": "교부함", "not_yet": "아직", "undeliverable": "교부불능"}
ENUM_LABELS = {
    "surcharge_applicable": {"yes": "해당됨", "no": "해당 없음", "unknown": "미확인"},
    "notice_doc_status": DELIV, "attend_doc_status": DELIV, "delivery_status": DELIV,
    "legality_review": {"applicable": "적용", "not_applicable": "적용 안 됨", "unknown": "미확인"},
    "reduction": {"none": "감경 없음", "reduced": "감경함"},
    "approval_needed": {"yes": "필요", "no": "필요 없음", "unknown": "미확인"},
}


def _show(c, key):
    v = _known(c["case_fields"], key)
    if v is None:
        st = _cell(c["case_fields"], key).get("knowledge_state")
        return {"explicitly_none": "없음", "not_applicable": "해당 없음", "unknown": "모름"}.get(st)
    return ENUM_LABELS.get(key, {}).get(v, v)


def _why(item_id: str) -> str | None:
    from .procedure import WHY  # noqa: PLC0415
    return WHY.get(item_id)


def _chat_items() -> set[str]:
    from ..inference.extract import SPECS  # noqa: PLC0415 — 순환 참조 방지
    return set(SPECS)


def _fields_summary(keys):
    def f(c):
        parts = []
        for k in keys:
            v = _show(c, k)
            if v:
                parts.append(f"{F.FIELDS['case/' + k].label}: {v}")
        return "\n".join(parts) or None
    return f


def _all_known(*keys):
    return lambda c: all(_known(c["case_fields"], k) for k in keys)


def _all_recorded(*keys):
    return lambda c: all(_recorded(c["case_fields"], k) for k in keys)


def _any_recorded(*keys):
    return lambda c: any(_recorded(c["case_fields"], k) for k in keys)


def FI(id, text, keys, done=None, required=None, **kw):  # noqa: N802
    req = required or keys
    return Item(id, text, "fields", done or _all_known(*req), _fields_summary(keys), fields=tuple(keys), **kw)


def _delivery_done(c):
    cf = c["case_fields"]
    for st, at in (("notice_doc_status", "notice_received_at"), ("attend_doc_status", "attend_received_at")):
        s = _known(cf, st)
        if not s or (s == "delivered" and not _known(cf, at)):
            return False
    return True


def _members_done(c):
    return bool(c.get("members")) and all(_known(m["fields"], "role") and _known(m["fields"], "attendance") for m in c["members"])


def _members_summary(c):
    ms = c.get("members", [])
    att = sum(1 for m in ms if _known(m["fields"], "attendance") == "출석")
    lines = [f"{_known(m['fields'], 'role') or '역할 미입력'} {_known(m['fields'], 'rank') or ''} ({_known(m['fields'], 'member_type') or '신분 미입력'}, "
             f"{_known(m['fields'], 'attendance') or '출석 미입력'})" for m in ms]
    return (f"위원 {len(ms)}명 · 출석 {att}명\n" + "\n".join(lines)) if ms else None


def _vote_summary(c):
    d = _known(c["case_fields"], "decision_disposition")
    if not d:
        return None
    return f"의결 결과: {d} {_known(c['case_fields'], 'decision_period') or ''}".strip()


def _s07_final_done(c):
    """조치 내용·일자(2026-12-05 사용자 지정)와 최종 처분 규칙(P07_FINAL)이 모두 채워지면 끝(2026-12-06: '확인' 뒤 막힘 수정)."""
    from app.rules.engine import _p07_final
    return _recorded(c["case_fields"], "action_date") and _p07_final(c, {}).status == "pass"


def _approval_done(c):
    cf = c["case_fields"]
    n = _known(cf, "approval_needed")
    if n == "yes":
        return bool(_known(cf, "recipient_approval") and _recorded(cf, "approval_request_date"))
    return _recorded(cf, "approval_needed")


def _s08_delivery_done(c):
    cf = c["case_fields"]
    st = _known(cf, "delivery_status")
    if not (_known(cf, "disposition_date") and st):
        return False
    return {"delivered": bool(_known(cf, "delivered_at")), "undeliverable": bool(_known(cf, "undeliverable_reason")), "not_yet": False}[st]


def _victim_result_done(c):
    return all(_recorded(p["fields"], "result_notice") for p in _victims(c))


def _victim_result_summary(c):
    return "\n".join(f"{_known(p['fields'], 'alias') or '피해자'}: 결과 통보 요청 {YN.get(_known(p['fields'], 'result_notice') or 'unknown')}"
                     for p in _victims(c)) or None


GUIDE.update({
    5: {"intro": "지금은 ⑤ 의결요구·통지 단계예요. 의결요구서·요구 고지서·출석통지서와 징계등 의결기록을 준비하고, 문서별 실제 받은 일시를 기록해요. 증빙 파일은 필요 없어요.",
        "items": [
            FI("s05_hearing", "의결요구일과 위원회 개최 예정 일시·장소를 알려주세요.",
               ("committee_name", "authority_title", "referral_date", "hearing_datetime", "hearing_place", "hearing_directions"),
               required=("referral_date", "hearing_datetime", "hearing_place"),
               hint="예: 12월 1일에 요구했고, 12월 10일 14시에 대대 본부 회의실에서 열려요."),
            FI("s05_surcharge", "징계부가금 부과 대상인지 확인했나요?", ("surcharge_applicable",),
               done=_all_recorded("surcharge_applicable"), hint="확인하지 않았다면 ‘미확인’으로 두세요. 미확인 내용은 고지서에 자동 기재하지 않아요."),
            FI("s05_delivery", "고지서와 출석통지서를 교부했나요? 실제 받은 일시를 알려주세요.",
               ("notice_doc_status", "notice_received_at", "attend_doc_status", "attend_received_at"), done=_delivery_done,
               hint="예: 둘 다 12월 3일 10시에 직접 교부했어요."),
            # 위원 수·제척은 5단계 '징계등 의결기록' 작성에 쓴다(2026-12-06 사용자 요청). 불참은 위원회 때 위원장이 직접 적는다.
            Item("s06_members", "징계위원회 위원은 위원장을 포함해 몇 명인가요?", "table", _members_done, _members_summary, multi=True,
                 collection="members", hint="이름 대신 직위·계급·신분을 적어요. 불참은 위원회 때 의결기록에 직접 적어요."),
            FI("s05_special", "통지 기간에 문제가 있거나 특별한 사정이 있나요?", ("notice_special",),
               done=_all_recorded("notice_special"), optional=True),
            FI("s05_ballot", "투표용지를 준비할까요? 위원 수와 여분을 알려주세요.", ("ballot_members", "ballot_spare"),
               required=("ballot_members",), optional=True),
        ]},
    6: {"intro": "지금은 ⑥ 위원회 심의 단계예요. 위원회가 실제로 진행한 기록과 표결을 입력하면 의결서 초안을 만들어요. 표결 계산은 위원회 의결을 대신하지 않아요.",
        "items": [
            FI("s06_record", "심의 기록을 알려주세요. 실제 개최 일시, 당사자 참여여부, 심의대상사실 인정여부를 적어 주세요.",
               ("hearing_held_at", "participation", "fact_admission"), done=_all_recorded("hearing_held_at", "participation", "fact_admission")),
            FI("s06_qa", "주요 문답·최후 진술·위원회 논의를 적어 둘까요?", ("main_qa", "final_statement", "deliberation"),
               done=_any_recorded("main_qa", "final_statement", "deliberation"), optional=True),
            Item("s06_vote", "표결 결과를 입력해 주세요. 의견별 처분 종류·기간·표 수를 입력하면 집계해 드려요.", "vote",
                 lambda c: bool(_known(c["case_fields"], "decision_disposition")), _vote_summary, collection="votes"),
        ]},
    7: {"intro": "지금은 ⑦ 징계권자 조치 단계예요. 적법성심사·감경·승인 여부를 확인하고 징계권자의 최종 조치를 기록해요. 외부 시스템에 접속하거나 자동 전송하지 않아요.",
        "items": [
            FI("s07_legality", "적법성심사 대상인가요? 대상이면 군인권지키미 요청일과 회신 내용을 적어 주세요.",
               ("legality_review", "legality_requested_date", "legality_reply"), done=_all_recorded("legality_review")),
            FI("s07_final", "징계권자의 조치 내용과 일자를 알려주세요. 조치는 '확인', '감경', '유예', '심사청구' 중 하나입니다.",
               ("authority_action", "action_date", "final_disposition", "final_period", "reduction", "reduction_reason"), done=_s07_final_done),
            FI("s07_approval", "강등 등 승인이 필요한 처분인가요?",
               ("approval_needed", "recipient_approval", "approval_request_date", "approval_reply"), done=_approval_done,
               hint="필요하면 승인 건의 수신처를 확인해 주세요. 검증된 부대 매핑이 없으면 직접 입력해요."),
        ]},
    8: {"intro": "지금은 ⑧ 처분서 교부 단계예요. 처분서·수령증을 만들고 실제 교부 일시나 교부불능 사유를 기록해요.",
        "items": [
            FI("s08_delivery", "처분서를 교부했나요? 처분일과 실제 교부 일시를 알려주세요.",
               ("disposition_date", "delivery_status", "delivered_at", "undeliverable_reason"), done=_s08_delivery_done,
               hint="교부하지 못했다면 사유를 적어 주세요. 사유 기록만으로 도달된 것으로 보지 않아요."),
            Item("s08_victim", "피해자가 결과 통보를 요청했나요? 3단계에서 확인한 내용을 다시 확인해 주세요.", "prefs",
                 _victim_result_done, _victim_result_summary, applicable=lambda c: bool(_victims(c))),
        ]},
    9: {"intro": "지금은 ⑨ 집행 관련 문서 단계예요. 처분에 맞는 인사명령 요청 자료와 입소 의뢰 공문 초안을 만들고 처리 방법을 안내해요. 실제 집행 결과는 추적하지 않아요.",
        "items": [
            FI("s09_order", "인사명령 요청 자료의 수신처를 확인해 주세요.", ("recipient_order", "order_request_note"),
               required=("recipient_order",)),
            FI("s09_edu", "군기교육 입소 의뢰 공문에 넣을 예정 일정과 수신처를 알려주세요.", ("recipient_edu", "edu_planned_date", "edu_place"),
               required=("recipient_edu",), applicable=lambda c: _known(c["case_fields"], "final_disposition") == "군기교육",
               hint="공문용 예정 값이에요. 실제 입소일 등록이나 종료 확인이 아니에요."),
        ]},
    10: {"intro": "지금은 ⑩ 결과 정리 단계예요. 결과보고 초안과 기록 정리 목록을 만들고, 필요하면 사건을 종결(보관)해요. 앱이 실제 집행·불복 절차가 끝났다고 보증하지는 않아요.",
         "items": [
             FI("s10_result", "결과보고에 넣을 요약과 남은 절차를 정리해 주세요.", ("result_summary", "remaining_procedures", "recipient_report"),
                required=("result_summary",), hint="예: 항고 기간이 남아 있음. 피해자 연락처·위원별 표결은 넣지 않아요."),
         ]},
})


def _field_meta(key: str) -> dict:
    sp = F.FIELDS["case/" + key]
    return {"path": "/case/" + key, "key": key, "label": sp.label, "type": sp.type, "choices": list(sp.choices),
            "choice_labels": ENUM_LABELS.get(key, {}), "max_length": sp.max_length}


def build(case: dict, step: int, skipped: list[str], confirmed: list[str] | None = None) -> dict | None:
    confirmed = confirmed or []
    g = GUIDE.get(step)
    if g is None:
        return None
    out = []
    current_found = False
    for i, it in enumerate(g["items"], 1):
        if not it.applicable(case):
            status = "not_applicable"
        elif it.done(case) and (not it.multi or it.id in confirmed):
            status = "done"
        elif it.optional and it.id in skipped:
            status = "skipped"
        elif not current_found:
            status, current_found = "current", True
        else:
            status = "pending"
        out.append({"id": it.id, "no": i, "text": it.text, "hint": it.hint, "widget": it.widget, "optional": it.optional,
                    "chat": it.id in _chat_items(),
                    "why": _why(it.id),  # 채팅 문장으로 답할 수 있는 질문(입력 카드는 요청할 때만)
                    "multi": it.multi, "ready": bool(it.multi and it.applicable(case) and it.done(case)),
                    "fields": [_field_meta(k) for k in it.fields], "collection": it.collection,
                    "status": status, "summary": it.summary(case) if status == "done" else None})
    return {"code": STEPS[step]["code"], "intro": g["intro"], "items": out, "complete": not current_found}
