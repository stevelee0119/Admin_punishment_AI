"""단계별 절차 안내 (PRD §4.1 공통 흐름: 설명 → 질문 → 확인 → 필요한 서류·처리 방법 안내 → 초안 → 다음 단계).

챗봇이 사용자에게 '이 단계에서 무엇을 해야 하고 무엇을 확인해야 하는지'를 알려 주기 위한 목록이다.
- 할 일(task)은 PRD §4 단계 설계에 적힌 업무 절차를 쉬운 말로 옮긴 것이다. 법적 기한·수치를 새로 만들지 않는다.
- 근거 조문 ID는 이미 유의사항(advice.py)에 연결해 둔 원문만 다시 쓴다(법무 검토 전 원문).
- status: done(사건 정보로 확인됨) | todo(아직) | info(프로그램이 확인할 수 없는 현장 업무 — 안내만)
- why: 질문마다 '이 답이 어디에 쓰이는지'. 사용자가 질문의 목적을 알고 답하게 한다.
"""
from __future__ import annotations

import re

from dataclasses import dataclass, field
from typing import Callable


def _known(cell: dict | None):
    return (cell or {}).get("value") if (cell or {}).get("knowledge_state") == "known" else None


def _cf(c, k):
    return _known(c["case_fields"].get(k))


def _rec(c, k) -> bool:
    return bool(c["case_fields"].get(k))


@dataclass(frozen=True)
class Task:
    id: str
    text: str
    docs: tuple[str, ...] = ()
    source_ids: tuple[str, ...] = ()
    done: Callable[[dict], bool] | None = None  # None이면 프로그램이 확인할 수 없는 현장 업무(안내만)
    when: Callable[[dict], bool] = field(default=lambda c: True)


def _subject_ok(c):
    return all(_known(c["subject"].get(k)) for k in ("name", "rank", "unit"))


def _acts_ok(c):
    return bool(c["acts"]) and all(_known(a["fields"].get("date_mode")) for a in c["acts"])


def _snap_ok(c):
    s = c.get("allegation_snapshot")
    return bool(s and s["is_current"])


PROCEDURE: dict[int, dict] = {
    1: {"purpose": "누구의 어떤 행위인지 정리하고, 징계 절차를 시작해도 되는지(관할·시효·수사 통보) 확인합니다.",
        "tasks": [
            Task("t01_subject", "대상자 인적사항(성명·계급·소속)을 확인합니다.", (), ("ADM_3084:제16조",), _subject_ok),
            Task("t01_acts", "징계혐의사실을 행위별로 일시·장소·내용으로 나누어 정리합니다. 일자가 정확하지 않으면 그대로 적어 둡니다.",
                 (), ("ADM_3084:제22조",), _acts_ok),
            Task("t01_notice", "수사기관·감사원의 통보가 있었는지 확인합니다. 통보가 있으면 징계 절차를 진행할지 결정합니다.",
                 ("D34",), ("DEC_MDD:제8조", "ADM_3084:제23조"), lambda c: _rec(c, "notice_kind") or _rec(c, "investigation_notice")),
            Task("t01_number", "공식 징계번호는 번호 부여기관에서 받습니다. 아직 없으면 ‘아직 없음’으로 두고 다음 단계로 진행할 수 있습니다.", (), (),
                 lambda c: _known(c["case_fields"].get("official_number"))),
        ]},
    # 2단계는 행위마다 의무 조항 → 징계건명(2026-12-05 사용자 요청). 조사할 점·목격자 질문은 삭제(2026-12-06 감사로 할 일 문구 정리)
    2: {"purpose": "행위마다 위반한 의무 조항과 징계건명을 정합니다.",
        "tasks": [
            Task("t02_duty", "행위마다 위반한 의무 조항을 정합니다(추천 조항은 참고이며 결정은 담당자가 합니다).", (), (),
                 lambda c: bool(c["acts"]) and all(_known(a["fields"].get("duty_basis")) for a in c["acts"])),
            Task("t02_charge", "행위마다 징계건명을 정합니다(훈령 별표 7·8의 비행 유형). 같은 행위로 이미 처분받은 적이 있는지도 확인합니다.",
                 (), ("DEC_MDD:제3조",),
                 lambda c: bool(c["acts"]) and all(_known(a["fields"].get("charge_category")) for a in c["acts"])),
            Task("t02_surcharge", "징계부가금 대상 여부는 혐의사실·건명 낱말로 자동 표시합니다. 금품·공금 관련 행위라면 맞는지 확인합니다.", (), ("LAW_MPA:제56조의2",)),
        ]},
    3: {"purpose": "관련자를 조사하고 필요한 자료를 모읍니다. 조사 내용을 프로그램에 다시 입력하거나 판정하지는 않습니다.",
        "tasks": [
            Task("t03_interview", "징계혐의자·참고인을 조사합니다. 조사시간·휴식 기준을 지킵니다.",
                 (), ("ADM_3084:제20조", "ADM_3084:제20조의2")),
            Task("t03_statement", "관련자에게 진술서를 받습니다(진술서 공식 양식은 원본을 받으면 추가합니다)."),
            Task("t03_award", "대상자의 상벌 유무를 확인합니다(확인서에 적습니다)."),
            Task("t03_victim", "피해자가 있으면 진술 의사·위원회 일정 안내·결과 통보 희망 여부를 확인합니다.", (), (),
                 lambda c: all(_known(p["fields"].get("result_notice")) for p in c["parties"]
                               if _known(p["fields"].get("relation")) == "피해자"),
                 when=lambda c: any(_known(p["fields"].get("relation")) == "피해자" for p in c["parties"])),
            Task("t03_materials", "확보한 자료가 있으면 명칭만 목록으로 남깁니다(파일은 넣지 않습니다).", ()),
        ]},
    4: {"purpose": "조사 결과를 보고하고, 징계의결요구 여부를 결정합니다(담당자는 건의, 결정은 징계권자).",
        "tasks": [
            Task("t04_facts", "조사 후 바뀐 혐의사실이 있으면 고치고, 혐의사실 문안을 정리합니다.", (), (),
                 lambda c: _rec(c, "allegation_change")),
            Task("t04_report", "징계혐의 사실조사결과 보고서를 작성해 징계권자에게 보고합니다.", ("D09",), ("ADM_3084:제20조",),
                 lambda c: bool(_cf(c, "referral_decision"))),
            Task("t04_decide", "보고서 ‘건의’란에 담당자 의견(징계의결요구·징계의결불요구·징계의결불요구(서면경고))을 적습니다. 징계권자는 출력한 보고서를 보고 ‘징계권자의 조치’란에 직접 결정을 적습니다. 다음 단계로 이동하면 그때까지의 혐의사실로 확정합니다.",
                 (), ("ADM_3084:제21조",),
                 lambda c: (_cf(c, "referral_decision") == "request")
                 or (_cf(c, "referral_decision") == "not_required" and bool(_cf(c, "not_required_reason")))),
            # 불요구를 건의했을 때만: 단계는 징계권자의 최종 결정이 있을 때만 바뀐다(2026-12-13 사용자 결정)
            Task("t04_nonref", "징계의결불요구를 건의했으면 불요구 사유서를 작성하고, 징계권자의 최종 결정(징계의결요구·징계의결불요구·징계의결불요구(서면경고))을 기록합니다. 불요구면 10단계 결과 정리로, 서면경고면 위원회 없이 처분사전통지·경고장 순서로 진행한 뒤 10단계 결과 정리를 합니다.",
                 ("D32",), ("ADM_3084:제21조",), lambda c: bool(_cf(c, "authority_referral")),
                 when=lambda c: _cf(c, "referral_decision") == "not_required"),
        ]},
    5: {"purpose": "징계위원회에 의결을 요구하고, 대상자에게 고지서·출석통지서를 교부합니다.",
        "tasks": [
            Task("t05_request", "징계의결요구서를 작성해 관할 징계위원회에 의결을 요구합니다.", (), (),
                 lambda c: bool(_cf(c, "referral_date") and _cf(c, "hearing_datetime"))),
            Task("t05_notice", "대상자에게 징계의결등 요구 고지서(별지 ‘징계사유’ 포함)와 출석통지서를 교부하고, 실제로 받은 일시를 기록합니다.",
                 ("D12", "D12S", "D13"), ("DEC_MDD:제9조",),
                 lambda c: _cf(c, "notice_doc_status") == "delivered" and _cf(c, "attend_doc_status") == "delivered"),
            Task("t05_victim", "피해자가 일정 안내를 원했다면 개최 안내문을 보냅니다.", (), ("ADM_3084:제27조",),
                 when=lambda c: any(_known(p["fields"].get("schedule_notice")) == "yes" for p in c["parties"])),
            Task("t05_ballot", "위원회에서 쓸 무기명 투표용지를 준비합니다.", (), ()),  # 묻는 질문이 없어 완료 조건 대신 안내로(2026-12-06 감사)
            # 의결기록은 의결서보다 먼저 작성(2026-12-06 사용자 요청): 위원 수만큼 위원 표를 만들고, 불참은 위원회 때 위원장이 직접 적는다
            Task("t06_members", "징계위원회 위원 수와 제척·기피·회피 해당 여부를 확인하고 징계등 의결기록을 준비합니다(구성 인원 기준 확인).",
                 ("D17R",), ("DEC_MDD:제5조",), lambda c: bool(c.get("members"))),
        ]},
    6: {"purpose": "위원회 심의 내용과 표결 결과를 기록하고 의결서를 작성합니다. 결과는 위원회가 정합니다.",
        "tasks": [
            Task("t06_record", "심의 기록(당사자 참여, 심의대상사실 인정 여부, 주요 문답)을 남깁니다.", ("D17",), (),
                 lambda c: _rec(c, "hearing_held_at") and _rec(c, "participation") and _rec(c, "fact_admission")),
            Task("t06_vote", "표결 결과를 입력하고 집계 결과를 확인해 의결서에 반영합니다.", ("D17",), ("DEC_MDD:제14조",),
                 lambda c: bool(_cf(c, "decision_disposition"))),
            Task("t06_send", "의결서를 징계권자에게 송부합니다.", (), ("DEC_MDD:제17조",)),
        ]},
    7: {"purpose": "징계권자가 의결 결과에 따라 최종 조치를 정합니다(적법성심사·감경·승인 확인).",
        "tasks": [
            Task("t07_legality", "군기교육으로 의결했으면 조치 전에 국방부 군인권지키미 사이트에서 인권담당 군법무관에게 적법성심사를 요청하고, 의견을 회신받은 뒤 그 의견에 따라 확인·감경·유예 등 조치를 합니다.", (), ("DEC_MDD:제18조", "LAW_MPA:제59조의2", "ADM_3084:제42조"),
                 lambda c: _rec(c, "legality_review"), when=lambda c: _final_kind(c) == "군기교육"),
            Task("t07_final", "징계권자가 조치(확인·감경·유예·심사청구)와 조치 일자를 정합니다. 의결기록 ‘(1) 조치’란은 징계권자가 직접 적습니다.", (), ("DEC_MDD:제19조", "DEC_MDD:제20조", "DEC_MDD:제21조"),
                 lambda c: _s07_final_done(c)),
            Task("t07_deferral", "유예했으면 징계유예 통지서(별지 제14호)를 교부합니다. 유예기간(6개월) 중 다시 징계사유에 해당하는 행위를 하면 유예를 취소하고 징계유예 취소 결정서(별지 제15호)를 통보합니다.",
                 ("D19Y", "D19C"), ("DEC_MDD:제21조",),
                 lambda c: _rec(c, "deferral_reason"), when=lambda c: _cf(c, "authority_action") == "유예"),
            Task("t07_approval", "강등이면 승인을 건의합니다(병: 연대장, 함정장 및 전대장 — 대령급 지휘관). 건의 공문은 프로그램이 만들지 않으며, 건의일·수신처·회신만 기록합니다.", (), ("LAW_MPA:제58조",),
                 lambda c: _rec(c, "approval_needed") and (_cf(c, "approval_needed") != "yes" or _rec(c, "approval_reply")), when=lambda c: _final_kind(c) == "강등"),
        ]},
    8: {"purpose": "처분서를 대상자에게 교부하고, 요청한 피해자에게 결과를 통보합니다.",
        "tasks": [
            Task("t08_deliver", "징계처분서(별지 포함)를 교부하고 수령증을 받습니다. 교부 일시를 기록합니다.", ("D21", "D21S", "D22"),
                 ("DEC_MDD:제22조",), lambda c: _cf(c, "delivery_status") == "delivered"),
            Task("t08_appeal", "처분서에 적힌 항고 안내를 대상자에게 설명합니다.", (), ("LAW_MPA:제60조",)),
            Task("t08_victim", "피해자가 결과 통보를 요청했다면 결과 통보서를 보냅니다.", ("D23",), ("DEC_MDD:제22조의3",),
                 when=lambda c: any(_known(p["fields"].get("result_notice")) == "yes" for p in c["parties"])),
        ]},
    9: {"purpose": "처분에 맞게 인사명령 통보·입소 의뢰 등 집행 관련 연락을 합니다. 관련 공문은 프로그램이 만들지 않고 수신처·예정 값만 기록합니다(집행 결과는 추적하지 않습니다).",
        "tasks": [
            Task("t09_order", "인사 담당 부서에 인사명령을 요청(통보)합니다. 수신처와 메모를 기록해 둡니다.", (), (), lambda c: _rec(c, "recipient_order")),
            Task("t09_edu", "군기교육 처분이면 교육기관에 입소를 의뢰합니다. 입소 예정일·기관·수신처를 기록해 둡니다.", (), ("LAW_MPA:제57조",), lambda c: _rec(c, "recipient_edu")),
            Task("t09_guide", "집행 연기·중지 등은 근거 조문을 확인해 처리합니다.", (), ("DEC_MDD:제23조",)),
        ]},
    10: {"purpose": "결과를 정리해 보고하고 사건을 정리(종결·보관)합니다. 결과보고 문서는 프로그램이 만들지 않고 요약·남은 절차·수신처만 기록합니다.",
         "tasks": [
             Task("t10_report", "결과를 보고합니다. 보고에 넣을 요약과 수신처를 기록해 둡니다.", (), ("LAW_MPA:제60조",), lambda c: _rec(c, "result_summary")),
             Task("t10_close", "필요하면 ‘문서 전체 내려받기(zip)’로 문서를 저장한 뒤 ‘사건 종결’ 버튼으로 종결합니다. 종결하면 이 사건 자료는 프로그램에서 삭제됩니다.", ("D38",), (),
                  lambda c: c.get("lifecycle") == "closed"),
         ]},
}

def _s07_final_done(c) -> bool:
    from .guide import _s07_final_done as done  # noqa: PLC0415  (대화 안내와 같은 기준: 조치 일자 + 규칙 P07_FINAL)
    return done(c)


def _final_kind(c) -> str | None:
    return _cf(c, "final_disposition") or _cf(c, "decision_disposition")


# 질문별 '이 답이 어디에 쓰이는지'
WHY: dict[str, str] = {
    "s01_subject": "사건 등록 정리표와 이후 모든 문서의 인적사항에 쓰여요.",
    "s01_acts": "행위별로 시효·관할을 확인하고, 혐의사실 문안과 고지서·의결서·처분서의 사실에 그대로 쓰여요.",
    "s01_notice": "수사·감사 통보가 있으면 징계 절차를 진행할지 먼저 결정해야 해요.",
    "s02_narrative": "행위별로 조사할 때 확인할 점을 메모해 두는 곳이에요.",
    "s02_parties": "누구를 조사할지, 피해자 의사를 확인해야 하는지 정하는 데 쓰여요.",
    "s03_questions": "관련자를 조사할 때 쓸 질문 목록이에요. 조사 결과를 프로그램에 다시 입력하지는 않아요.",
    "s03_prefs": "피해자에게 위원회 일정 안내·결과 통보를 해야 하는지 이후 단계에서 다시 묻지 않고 사용해요.",
    "s03_materials": "조사결과보고의 증거요지에 자료 명칭으로 들어가요.",
    "s03_awards": "상벌발췌확인서와 확인서의 포상 및 처벌 내역 확인에 쓰여요(조사결과보고의 정상자료는 ‘상벌발췌확인서’로 적어요).",
    "s03_notes": "아직 확인하지 못한 점을 메모로 남겨 두는 곳이에요(선택).",
    "s04_change": "조사로 사실이 바뀌었으면 고지서 등에 쓸 사실을 바로잡아야 해요.",
    "s04_opinion": "징계혐의 사실조사결과 보고서의 조사 의견란에 들어가요.",
    "s04_schedule": "집행 여건 정리표(선택)에만 쓰이며 처분 종류를 정하는 근거로 쓰지 않아요.",
    "s04_allegation": "기재례 형식의 혐의사실 문안으로, 다음 단계로 이동할 때 확정되어 고지서·의결서·처분서에 그대로 들어가요.",
    "s04_decision": "조사결과 보고의 ‘건의’란에 들어가요. ‘징계권자의 조치’란은 징계권자가 출력본에 직접 적어요.",
    "s05_hearing": "의결요구서·고지서·출석통지서의 일시·장소에 들어가요.",
    "s05_surcharge": "고지서의 징계부가금 부과 대상 여부란에 들어가요. 확인하지 않았으면 비워 둬요.",
    "s05_delivery": "실제로 받은 일시가 있어야 출석통지 기간을 확인할 수 있어요.",
    "s05_special": "통지 기간에 문제가 있을 때 그 사정을 기록으로 남겨요.",
    "s05_ballot": "투표용지를 몇 장 준비할지 정해요.",
    "s06_members": "위원 수만큼 징계등 의결기록의 위원 표를 만들어요. 불참 위원은 위원회 때 위원장이 직접 적어요.",
    "s06_gender": "위원 성별은 의결서에 적지 않고 구성 확인에만 써요(선택).",
    "s06_record": "의결서의 심의 기록란에 들어가요.",
    "s06_qa": "의결서의 주요 문답·최후 진술란에 들어가요(선택).",
    "s06_vote": "표결 결과를 집계해 의결서의 의결 주문에 들어가요.",
    "s07_legality": "적법성심사 대상이면 요청·회신 내용을 기록해 둬요.",
    "s07_final": "징계사건 기록상 징계권자 조치 내용 및 일자 내용에 들어가요.",
    "s07_approval": "승인이 필요한 처분이면 건의일·수신처·회신을 기록해 둬요. 건의 공문은 프로그램이 만들지 않아요.",
    "s08_delivery": "처분서·수령증의 처분일·교부 일시에 들어가요.",
    "s08_victim": "피해자 결과 통보서(별지 제17호)를 준비할지 정해요.",
    "s09_order": "인사명령을 어디로 통보했는지 기록해 둬요. 요청 공문은 프로그램이 만들지 않아요.",
    "s09_edu": "군기교육 입소 예정일·기관·의뢰 수신처를 기록해 둬요. 의뢰 공문은 프로그램이 만들지 않아요.",
    "s10_result": "결과보고에 쓸 요약과 남은 절차를 기록해 둬요. 결과보고 문서는 프로그램이 만들지 않아요.",
}


# 징계의결불요구(서면경고) 경로(2026-12-13 사용자 요청): 위원회를 열지 않으므로 5·7·8단계 할 일이 다르다(6·9단계 없음).
WARNING_PROCEDURE: dict[int, dict] = {
    5: {"purpose": "위원회를 열지 않으므로 불요구 사유서를 작성하고, 경고장을 주기 전에 처분사전통지서로 의견제출 기회를 줍니다.",
        "tasks": [
            Task("w05_reason", "징계의결불요구 사유서를 작성합니다(육군규정 서식을 받으면 반영, 지금은 자리만).", ("D32",), ("ADM_3084:제21조",)),
            Task("w05_prenotice", "처분사전통지서(행정절차법 시행규칙 별지 제8호서식)를 징계혐의자에게 보내고, 보낸 날짜·의견제출기한·제출처를 기록합니다.",
                 ("D32P",), ("ADM_3084:제21조", "LAW_APA:제21조", "LAW_APA:제27조"),
                 lambda c: bool(_cf(c, "prenotice_date") and _cf(c, "opinion_deadline"))),
        ]},
    7: {"purpose": "징계권자가 제출 의견을 고려해 서면경고를 유지할지 철회할지 정합니다.",
        "tasks": [
            Task("w07_opinion", "징계혐의자가 낸 의견(또는 기한까지 의견 없음)을 기록합니다.", (), ("LAW_APA:제27조",), lambda c: _rec(c, "opinion_summary")),
            Task("w07_decision", "의견에 상당한 이유가 있으면 반영해 서면경고를 철회할 수 있습니다. 유지·철회와 결정일을 기록하고, 철회하면 경고장 없이 10단계 결과 정리로 갑니다.",
                 (), ("LAW_APA:제27조의2", "ADM_3084:제21조"), lambda c: bool(_cf(c, "warning_decision"))),
        ]},
    8: {"purpose": "징계권자가 경고장(훈령 별지 제4호서식)을 수여합니다. 다음은 10단계 결과 정리입니다.",
        "tasks": [
            Task("w08_warning", "경고장을 작성해 수여하고 수여일과 일련번호를 기록합니다.", ("D33",), ("ADM_3084:제21조",), lambda c: bool(_cf(c, "warning_date"))),
            Task("w08_close", "경고장 수여 뒤 10단계에서 징계사건기록·결과보고를 정리합니다(9단계 없음)."),
        ]},
}


def briefing(case: dict, step: int) -> dict:
    from ..domain import route  # noqa: PLC0415
    p = WARNING_PROCEDURE[step] if step in WARNING_PROCEDURE and route.warning_path(case) else PROCEDURE[step]
    tasks = []
    from ..documents.service import CATALOG  # noqa: PLC0415 — 공식 서식 목록에 있는 문서만 안내한다(임의 양식 금지)
    for t in p["tasks"]:
        if not t.when(case):
            continue
        status = "info" if t.done is None else ("done" if t.done(case) else "todo")
        tasks.append({"id": t.id, "text": t.text, "docs": [d for d in t.docs if d in CATALOG], "source_ids": list(t.source_ids), "status": status})
    return {"purpose": _decided_purpose(case, step) or p["purpose"], "tasks": tasks}


# 서면경고 경로 7단계: 징계권자가 유지·철회를 정한 뒤에는 '유지할지 철회할지 정합니다'가 아니라 정한 결과를 말한다
# (2026-12-14 사용자 지적: 철회로 정했는데 7단계 정리 메시지가 아직 정하는 것처럼 안내함).
_WARNING_DECIDED = {"withdraw": "징계권자가 제출 의견을 고려해 서면경고를 철회하기로 결정하였습니다.",
                    "keep": "징계권자가 제출 의견을 고려해 서면경고를 유지하기로 결정하였습니다."}
# 그 결정에 따른 조치의 근거(정리 메시지에서 눌러 원문을 봄): 제출 의견의 반영(행정절차법 제27조의2)·경고 수여와 불요구(훈령 제21조)
_WARNING_DECIDED_REFS = {"withdraw": ("LAW_APA:제27조의2", "ADM_3084:제21조"),
                         "keep": ("LAW_APA:제27조의2", "ADM_3084:제21조")}


def _decided_purpose(case: dict, step: int) -> str | None:
    from ..domain import route  # noqa: PLC0415
    if step == 7 and route.warning_path(case):
        return _WARNING_DECIDED.get(_cf(case, "warning_decision") or "")
    return None


def done_refs(case: dict, step: int) -> tuple[str, ...]:
    """단계 정리 메시지에 붙일 근거 조문(누르면 원문). 정한 결과가 있는 단계만."""
    from ..domain import route  # noqa: PLC0415
    if step == 7 and route.warning_path(case):
        return _WARNING_DECIDED_REFS.get(_cf(case, "warning_decision") or "", ())
    return ()


_PROC_Q = ("뭘 해야", "뭐 해야", "무엇을 해야", "뭘 하", "어떻게 해야", "할 일", "다음에", "다음 단계", "필요한 서류", "무슨 서류",
           "어떤 서류", "서류가 필요", "문서가 필요", "절차", "준비할", "뭐 준비")


def is_procedure_question(text: str) -> bool:
    t = text.replace(" ", "")
    return any(k.replace(" ", "") in t for k in _PROC_Q)


def _cue_words() -> set[str]:
    """절차를 묻는 말 자체에 든 낱말('단계'·'서류'·'절차' 등, _PROC_Q에서 뽑는다). 이 낱말들은 질문의 주제가 아니다."""
    from ..retrieval.answer import keywords  # noqa: PLC0415
    return {k for phrase in _PROC_Q for k in keywords(phrase)}


def is_overview_question(db, text: str) -> bool:
    """지금 단계에서 할 일만 묻는 말인가(2026-12-06 수정).

    전에는 '어떻게 해야'·'절차'·'무슨 서류' 같은 말만 있으면 법령·실무 질문('출석을 거부하면 어떻게 해야 하나요')도
    근거 검색 없이 단계 할 일 목록으로 답했다. 절차를 묻는 꼴이어도 **법령 자료에 나오는 주제 낱말**이 있으면 근거를 찾는다.
    주제 낱말: 절차 단서 낱말·'N단계'가 아니고, 법령 조문에 나오되 조문 절반 넘게 두루 나오는 낱말('징계')은 아닌 것.
    """
    if not is_procedure_question(text):
        return False
    from ..retrieval import answer  # noqa: PLC0415
    rows = answer.legal_rows(db)
    cue = _cue_words()
    for kw in answer.keywords(text):
        if kw in cue or re.fullmatch(r"\d+단계", kw):
            continue
        df = sum(1 for r in rows if kw in r["title"] or kw in r["text"])
        if 0 < df <= len(rows) * 0.5:
            return False
    return True
