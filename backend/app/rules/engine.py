"""RuleService (PRD §7.1~7.2).

- 법적 규칙은 review_state == 'reviewed'일 때만 자동 평가한다. 그 전에는 needs_confirmation을 반환한다.
- 미검토 규칙의 예상 실패를 fail로 반환하지 않는다.
- 법정 기간 수치(3년·30일 등)를 임의로 넣지 않는다.
- 법적 규칙 8개의 판정 기준은 rules/legal.py에 있다. 2026-12-31 군 법무관 검토 답변을 반영해 legal.REVIEW_STATE가 'reviewed'다.
  검토 전 법적 규칙(새로 더하는 규칙)은 계산한 내용을 글로만 보이고 상태는 needs_confirmation이다(shown).
- 제품 규칙(product)은 앱의 데이터·필수값 점검이며 법적 판단이 아니다.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from ..domain.casefields import case_value
from ..domain import route
from ..domain.util import dumps, fingerprint, loads, new_id, now_utc
from ..repositories.db import Database
from ..retrieval import relies
from ..version import made_by
from . import legal
from .legal import Outcome, _focus

RULESET_VERSION = "1.0.0"


@dataclass
class RuleDef:
    rule_id: str
    version: str
    category: str  # legal | product | development
    review_state: str  # draft | under_review | reviewed | retired
    steps: tuple[int, ...]
    title: str
    failure_severity: str
    exception_allowed: bool
    evaluate: Callable[[dict, dict], Outcome]
    source_ids: tuple[str, ...] = ()
    development_only: bool = False
    relies: tuple[str, ...] = ()  # 기준이 기대는 자리(항·호까지). 비우면 source_ids 전체. 글이 바뀌면 판정하지 않는다


# --- 제품 규칙 ---
def _p_scope(case: dict, ctx: dict) -> Outcome:
    if case["service"] == "army" and case["subject_type"] == "enlisted":
        return Outcome("pass", "육군 병 사건 (지원 범위 안)")
    return Outcome("fail", "지원 범위 밖의 신분입니다.")


def _r04_leave(case: dict, ctx: dict) -> Outcome:
    """집행 여건 확인(2026-12-03 사용자 점검: 확인 필요 표시만 있고 이상 유무를 적을 곳이 없었음).
    사용자가 4단계 대화에서 답한 '집행에 지장이 될 사정' 유무를 보여 준다. 휴가 관련 처분 한도·누적 계산은 법무 검토 전이라 하지 않는다."""
    tail = " (휴가 관련 처분 한도·누적 계산은 법무 검토 전이라 하지 않아요.)"
    chk = _v(case, "execution_check")
    note = " / ".join(x for x in (_v(case, "schedule_note"), _v(case, "leave_note")) if x)
    if chk == "ok":
        return Outcome("pass", "집행에 지장이 될 사정(전역 예정·휴가·파견·교육·입원 등)이 없다고 확인했어요." + tail)
    if chk == "issue":
        return Outcome("needs_confirmation", f"집행할 때 고려할 사정이 있어요: {note or '내용 미기재'}. 처분 집행 일정을 정할 때 확인해 주세요." + tail,
                       [{"action": "focus_field", "target": "/case/schedule_note"}])
    return Outcome("needs_confirmation", "집행 여건을 아직 확인하지 않았어요. 대화창에 전역 예정일·예정된 휴가·파견·교육·입원 등 "
                   "처분 집행에 지장이 될 사정이 있는지 알려 주세요(없으면 ‘집행 여건은 이상 없어요’)." + tail,
                   [{"action": "focus_field", "target": "/case/execution_check"}])


def _v(case: dict, key: str):
    return (case["case_fields"].get(key) or {}).get("value")


def _p04_decision(case: dict, ctx: dict) -> Outcome:
    # 단계를 정하는 것은 징계권자의 최종 결정(2026-12-13 사용자 결정). 징계간사의 건의만으로는 단계를 바꾸지 않는다.
    d = route.final(case)
    if d == "request":
        return Outcome("pass", "의결요구 절차로 진행합니다.")
    if d == "warning":  # 서면경고는 5단계(불요구 사유서·처분사전통지)로 진행
        return Outcome("pass", "징계권자가 징계의결불요구(서면경고)로 결정했습니다. 다음 단계에서 불요구 사유서와 처분사전통지서를 작성합니다.")
    if d == "not_required":
        return Outcome("pass", "징계권자가 징계의결불요구로 결정했습니다. 다음은 10단계 결과 정리(징계사건기록·결과보고)입니다.")
    if route.proposed_nonref(case):
        return Outcome("fail", "징계의결불요구를 건의했습니다. 징계권자의 최종 결정(징계의결요구·징계의결불요구·징계의결불요구(서면경고))을 알려 주세요.",
                       [{"action": "focus_field", "target": "/case/authority_referral"}])
    return Outcome("fail", "건의(징계의결요구 또는 징계의결불요구)를 정해 주세요.",
                   [{"action": "focus_field", "target": "/case/referral_decision"}])


def _p04_snapshot(case: dict, ctx: dict) -> Outcome:
    if not route.requested(case):
        return Outcome("not_applicable", "의결요구로 진행하는 경우에만 확인합니다.")
    snap = case.get("allegation_snapshot")
    if snap and snap["is_current"]:
        return Outcome("pass", f"혐의사실 v{snap['version']}을 확정했습니다. 이후 고지·의결·처분 문서에서 그대로 사용합니다.")
    if case.get("acts"):  # 2026-12-13 사용자 의견: 따로 묻지 않고 '다음 단계로 이동'할 때 지금 혐의사실로 확정한다(workflow/transitions)
        return Outcome("pass", "다음 단계로 이동하면 지금까지 작성한 혐의사실로 확정해 이후 고지·의결·처분 문서에 그대로 씁니다.")
    return Outcome("fail", "확정할 행위가 없습니다. 1단계에서 행위를 하나 이상 입력해 주세요.",
                   [{"action": "focus_field", "target": "allegation_snapshot"}])


# ---- S05~S10 ----
def _p05_delivery(case: dict, ctx: dict) -> Outcome:
    miss = []
    for st, at, label in (("notice_doc_status", "notice_received_at", "징계의결등 요구 고지서"), ("attend_doc_status", "attend_received_at", "출석통지서")):
        s = case_value(case, st)
        if s == "delivered" and not case_value(case, at):
            miss.append(f"{label}의 실제 받은 일시")
        elif s != "delivered":
            miss.append(f"{label} 교부" + (" (교부불능 기록됨 — 도달로 보지 않음)" if s == "undeliverable" else ""))
    if not miss:
        return Outcome("pass", "고지서·출석통지서의 교부와 실제 받은 일시를 입력했습니다(사용자 입력).")
    return Outcome("fail", "확인되지 않은 항목: " + ", ".join(miss) + ". 증빙 파일은 필요하지 않습니다.", _focus("/case/notice_doc_status"))


def _p05_hearing(case: dict, ctx: dict) -> Outcome:
    need = [k for k, lb in (("referral_date", "의결요구일"), ("hearing_datetime", "개최 예정 일시"), ("hearing_place", "개최 장소")) if not case_value(case, k)]
    if not need:
        return Outcome("pass", "의결요구일·개최 일시·장소를 입력했습니다.")
    labels = {"referral_date": "의결요구일", "hearing_datetime": "개최 예정 일시", "hearing_place": "개최 장소"}
    return Outcome("fail", "입력이 필요합니다: " + ", ".join(labels[k] for k in need), _focus("/case/" + need[0]))


def _p06_decision(case: dict, ctx: dict) -> Outcome:
    if case_value(case, "decision_disposition"):
        return Outcome("pass", f"의결 결과를 입력했습니다: {case_value(case, 'decision_disposition')} {case_value(case, 'decision_period') or ''}".strip())
    return Outcome("fail", "위원회 의결 결과를 입력하거나 표결 계산 결과를 의결서 초안에 반영해 주세요.", _focus("/case/decision_disposition"))


def _p06_record(case: dict, ctx: dict) -> Outcome:
    need = [lb for k, lb in (("hearing_held_at", "실제 개최 일시"), ("participation", "당사자 및 본인 참여여부"),
                             ("fact_admission", "심의대상사실 인정여부")) if not (case["case_fields"].get(k))]
    if not need:
        return Outcome("pass", "의결서 기록 항목을 입력했습니다(사용자 입력 위원회 기록).")
    return Outcome("fail", "의결서에 들어갈 항목을 입력해 주세요: " + ", ".join(need), _focus("/case/hearing_held_at"))


def _p07_final(case: dict, ctx: dict) -> Outcome:
    # 7단계 질문은 조치 내용(확인·감경·유예·심사청구)과 일자(2026-12-05 사용자 지정). 최종 처분은 확인이면 의결 결과,
    # 감경이면 감경한 처분이고, 유예·심사청구는 이 단계에서 정할 처분이 없다(2026-12-06 사용자 점검: '확인' 답 뒤 막힘).
    act = case_value(case, "authority_action")
    fin = case_value(case, "final_disposition")
    if fin:
        return Outcome("pass", f"징계권자 최종 조치: {fin} {case_value(case, 'final_period') or ''}".strip())
    if act in ("유예", "심사청구"):
        return Outcome("pass", f"징계권자 조치: {act}")
    if act == "확인" and case_value(case, "decision_disposition"):
        return Outcome("pass", f"징계권자 조치: 확인({case_value(case, 'decision_disposition')} {case_value(case, 'decision_period') or ''})".strip())
    if act == "확인":
        return Outcome("fail", "6단계 의결 결과가 없어 '확인'한 처분을 알 수 없어요. 의결한 처분과 기간을 알려 주세요.", _focus("/case/final_disposition"))
    if act == "감경":
        return Outcome("fail", "감경한 처분과 기간을 알려 주세요.", _focus("/case/final_disposition"))
    return Outcome("fail", "징계권자의 조치 내용('확인'·'감경'·'유예'·'심사청구')을 알려 주세요.", _focus("/case/authority_action"))


def _p07_approval(case: dict, ctx: dict) -> Outcome:
    need = case_value(case, "approval_needed")
    if need != "yes":
        return Outcome("not_applicable" if need == "no" else "needs_confirmation",
                       "승인 필요 여부: 해당 없음" if need == "no" else "강등 등 승인이 필요한 처분인지 확인해 주세요(검토된 기준 없음).")
    if case_value(case, "approval_reply"):
        return Outcome("pass", "승인권자 회신 내용을 입력했습니다(사용자 입력).")
    return Outcome("fail", "승인 회신 내용을 입력하지 않았습니다. 앱은 승인을 받았다는 상태를 만들지 않습니다.", _focus("/case/approval_reply"))


def _p08_delivery(case: dict, ctx: dict) -> Outcome:
    st = case_value(case, "delivery_status")
    if st == "delivered" and case_value(case, "delivered_at"):
        return Outcome("pass", "처분서 교부 일시를 입력했습니다(사용자 입력).")
    if st == "undeliverable" and case_value(case, "undeliverable_reason"):
        return Outcome("fail", "교부불능 사유를 기록했습니다. 사유 기록만으로 도달이 확인된 것으로 보지 않습니다.", _focus("/case/delivery_status"))
    return Outcome("fail", "처분서 교부 여부와 실제 교부 일시(또는 교부불능 사유)를 입력해 주세요.", _focus("/case/delivery_status"))


def _dev_demo_block(case: dict, ctx: dict) -> Outcome:
    if ctx.get("dev_demo_block_step") == case["current_step"]:
        return Outcome("fail", "개발용 시연 차단 항목입니다. 예외 진행 흐름을 시험할 때만 사용합니다.")
    return Outcome("not_applicable", "개발용 시연 차단이 꺼져 있습니다.")


# ---- 징계의결불요구(서면경고) 경로(2026-12-13 사용자 요청, domain/route.py) ----
def _hearing_only(fn: Callable) -> Callable:
    """위원회 절차(5~9단계 의결요구·심의·처분서·집행) 규칙: 서면경고 경로에서는 적용하지 않는다."""
    def run(case: dict, ctx: dict) -> Outcome:
        if route.warning_path(case):
            return Outcome("not_applicable", "징계의결불요구(서면경고) 사건이라 위원회 절차 항목은 적용하지 않습니다.")
        return fn(case, ctx)
    return run


def _w05_prenotice(case: dict, ctx: dict) -> Outcome:
    if not route.warning_path(case):
        return Outcome("not_applicable", "서면경고 사건에서만 확인합니다.")
    need = [lb for k, lb in (("prenotice_date", "처분사전통지일"), ("opinion_deadline", "의견제출기한")) if not case_value(case, k)]
    if not need:
        return Outcome("pass", "처분사전통지일과 의견제출기한을 입력했습니다(훈령 제21조제4항, 행정절차법 제21조).")
    return Outcome("fail", "입력이 필요합니다: " + ", ".join(need), _focus("/case/prenotice_date" if "처분사전통지일" in need else "/case/opinion_deadline"))


def _w07_decision(case: dict, ctx: dict) -> Outcome:
    if not route.warning_path(case):
        return Outcome("not_applicable", "서면경고 사건에서만 확인합니다.")
    d = case_value(case, "warning_decision")
    if d == "keep":
        return Outcome("pass", "징계권자가 서면경고를 유지했습니다. 다음 단계에서 경고장을 작성합니다.")
    if d == "withdraw":
        return Outcome("pass", "서면경고를 철회했습니다. 경고장을 만들지 않으므로 다음은 10단계 결과 정리입니다.")
    return Outcome("fail", "제출 의견을 고려해 서면경고를 유지할지 철회할지 알려 주세요.", _focus("/case/warning_decision"))


def _w08_warning(case: dict, ctx: dict) -> Outcome:
    if not route.warning_path(case):
        return Outcome("not_applicable", "서면경고 사건에서만 확인합니다.")
    if case_value(case, "warning_date"):
        return Outcome("pass", "경고장 수여일을 입력했습니다. 다음은 10단계 결과 정리입니다.")
    return Outcome("fail", "경고장 수여일을 입력해 주세요.", _focus("/case/warning_date"))


REGISTRY: list[RuleDef] = [
    RuleDef("P00_SCOPE", "1.0.0", "product", "reviewed", tuple(range(1, 11)), "지원 범위",
            "block_transition", False, _p_scope),
    # source_ids는 자료 패키지의 조문 ID다.
    RuleDef("R01_LIMITATION", "1.0.0", "legal", legal.REVIEW_STATE, (1, 4), "행위별 시효",
            "block_transition", True, legal.limitation, source_ids=("LAW_MPA:제60조의3", "ADM_3084:제22조"), relies=("LAW_MPA:제60조의3", "LAW_MPA:제56조의2①")),
    RuleDef("R01_JURISDICTION", "1.0.0", "legal", legal.REVIEW_STATE, (1, 6, 7), "징계권자",
            "block_transition", True, legal.jurisdiction, source_ids=("LAW_MPA:제58조", "ADM_3084:제16조"),
            relies=("LAW_MPA:제58조①", "LAW_MPA:제57조①", "ADM_3084:제16조②")),
    RuleDef("R02_SURCHARGE", "1.0.0", "legal", legal.REVIEW_STATE, (2,), "징계부가금 적용",
            "block_transition", True, legal.surcharge, source_ids=("LAW_MPA:제56조의2", "DEC_MDD:제13조의2"), relies=("LAW_MPA:제56조의2①", "LAW_MPA:제56조의2②")),
    RuleDef("R04_LEAVE", "0.2.0", "product", "reviewed", (4,), "집행 여건(휴가 관련)",
            "warning", True, _r04_leave, source_ids=("LAW_MPA:제57조",)),
    # 업무 흐름 선택(데이터 조건)이므로 예외 사유로 넘어갈 수 없다(§2.2).
    RuleDef("P04_DECISION", "1.0.0", "product", "reviewed", (4,), "징계의결요구 검토",
            "block_transition", False, _p04_decision),
    RuleDef("P04_SNAPSHOT", "1.0.0", "product", "reviewed", (4,), "혐의사실 확정",
            "block_transition", False, _p04_snapshot),
    # S05
    RuleDef("P05_HEARING", "1.0.0", "product", "reviewed", (5,), "개최 일시·장소", "block_transition", True, _hearing_only(_p05_hearing)),
    RuleDef("P05_DELIVERY", "1.0.0", "product", "reviewed", (5,), "고지·통지 교부", "block_transition", True, _hearing_only(_p05_delivery)),
    RuleDef("R05_NOTICE_PERIOD", "1.0.0", "legal", legal.REVIEW_STATE, (5,), "통지 시점", "warning", True, _hearing_only(legal.notice_period),
            source_ids=("DEC_MDD:제9조", "ADM_3084:제25조"), relies=("DEC_MDD:제9조①", "DEC_MDD:제9조②", "DEC_MDD:제9조⑥", "ADM_3084:제25조①")),
    # S06
    RuleDef("R06_QUORUM", "1.0.0", "legal", legal.REVIEW_STATE, (6,), "위원회 구성·정족수", "warning", True, _hearing_only(legal.quorum),
            source_ids=("DEC_MDD:제14조", "DEC_MDD:제5조", "LAW_MPA:제58조의2", "LAW_MPA:제58조의3"),
            relies=("DEC_MDD:제14조①", "DEC_MDD:제14조②", "DEC_MDD:제5조", "DEC_MDD:제6조②", "LAW_MPA:제58조의2②", "LAW_MPA:제58조의3")),
    RuleDef("P06_RECORD", "1.0.0", "product", "reviewed", (6,), "의결서 기록", "block_transition", True, _hearing_only(_p06_record)),
    RuleDef("P06_DECISION", "1.0.0", "product", "reviewed", (6,), "의결 결과", "block_transition", False, _hearing_only(_p06_decision)),
    # S07
    RuleDef("R07_LEGALITY", "1.0.0", "legal", legal.REVIEW_STATE, (7,), "적법성심사", "warning", True, _hearing_only(legal.legality),
            source_ids=("LAW_MPA:제59조의2", "DEC_MDD:제18조", "ADM_3084:제42조"), relies=("LAW_MPA:제59조의2", "DEC_MDD:제18조", "ADM_3084:제42조①")),
    RuleDef("P07_FINAL", "1.0.0", "product", "reviewed", (7,), "최종 조치", "block_transition", False, _hearing_only(_p07_final)),
    RuleDef("P07_APPROVAL", "1.0.0", "product", "reviewed", (7,), "승인 회신", "block_transition", True, _hearing_only(_p07_approval)),
    # S08
    RuleDef("P08_DELIVERY", "1.0.0", "product", "reviewed", (8,), "처분서 교부", "block_transition", True, _hearing_only(_p08_delivery)),
    # 서면경고 경로(2026-12-13)
    RuleDef("W05_PRENOTICE", "1.0.0", "product", "reviewed", (5,), "처분사전통지", "block_transition", True, _w05_prenotice,
            source_ids=("ADM_3084:제21조", "LAW_APA:제21조")),
    RuleDef("R05W_PERIOD", "1.0.0", "legal", legal.REVIEW_STATE, (5,), "의견제출 기간", "warning", True, legal.opinion_period,
            source_ids=("LAW_APA:제21조",), relies=("LAW_APA:제21조③", "LAW_APA:제15조①")),
    RuleDef("W07_DECISION", "1.0.0", "product", "reviewed", (7,), "서면경고 유지·철회", "block_transition", False, _w07_decision,
            source_ids=("LAW_APA:제27조의2",)),
    RuleDef("W08_WARNING", "1.0.0", "product", "reviewed", (8,), "경고장 수여", "block_transition", True, _w08_warning,
            source_ids=("ADM_3084:제21조",)),
    # S09
    RuleDef("R09_EXECUTION", "1.0.0", "legal", legal.REVIEW_STATE, (6, 7, 9), "처분 종류·기간", "warning", True, _hearing_only(legal.execution),
            source_ids=("LAW_MPA:제57조", "LAW_MPA:제58조", "DEC_MDD:제24조", "ADM_3084:제44조")),
    RuleDef("DEV_X01_DEMO_BLOCK", "0.0.1", "development", "draft", tuple(range(1, 11)), "개발용 시연 차단",
            "block_transition", True, _dev_demo_block, development_only=True),
]


def settings_ctx(db: Database, ctx: dict | None = None) -> dict:
    """규칙이 보는 것: 징계권자 직위 설정(징계권자 규칙이 사건에 직위가 없을 때 쓴다)과 기대는 조문의 글이 바뀐 규칙(lapsed)."""
    r = db.q1("SELECT value_json FROM settings WHERE key = 'authority.title'")
    title = loads(r["value_json"]) if r else None
    lapsed = {r.rule_id: relies.names(db, gone) for r in REGISTRY if (gone := relies.lapsed(db, r.relies or r.source_ids))}
    return {**(ctx or {}), **({"authority_title": title} if title else {}), "lapsed": lapsed}


def open_items(case: dict, step: int, ctx: dict | None = None) -> list[str]:
    """그 단계에 남은 '다음 단계 전에 확인할 항목'(차단 규칙 미충족) 제목. 저장하지 않는다(상단 단계 표시용, 2026-12-03 사용자 요청)."""
    out = []
    for r in REGISTRY:
        if step not in r.steps or r.development_only or r.failure_severity != "block_transition":
            continue
        try:
            st = r.evaluate(case, ctx or {}).status
        except Exception:  # noqa: BLE001
            continue
        if r.category == "legal" and r.review_state != "reviewed":
            continue  # 검토 전 법적 규칙은 미충족(fail)으로 표시하지 않는다
        if r.rule_id in (ctx or {}).get("lapsed", {}):
            continue  # 기대는 조문이 바뀐 규칙은 판정하지 않는다
        if st == "fail":
            out.append(r.title)
    return out


UNREVIEWED_NOTE = "법무 검토 전 계산(참고): "
LAPSED_NOTE = ("이 확인의 근거 조문이 바뀌었습니다({laws}). 이 프로그램의 기준은 바뀌기 전 글에 맞춘 것이라 판정하지 않습니다. "
               "‘근거’의 지금 조문을 보고 확인해 주세요. 프로그램이 업데이트되면 새 기준으로 다시 판정합니다.")


def shown(r: RuleDef, out: Outcome, ctx: dict | None = None) -> tuple[str, str]:
    """화면에 낼 (상태, 글). 기대는 조문의 글이 바뀐 규칙은 판정과 옛 기준으로 쓴 글을 내지 않는다. 검토 전 법적 규칙은 판정(pass·fail·법에 따른 해당 없음)을 내지 않고, 계산한 내용은 참고라고 밝혀 글로만 보인다."""
    laws = (ctx or {}).get("lapsed", {}).get(r.rule_id)
    if laws and not (out.status == "not_applicable" and not getattr(out, "by_law", False)):  # 절차 갈래가 달라 해당 없는 것은 그대로
        return "needs_confirmation", LAPSED_NOTE.format(laws=", ".join(laws))
    judged = out.status in ("fail", "pass") or (out.status == "not_applicable" and getattr(out, "by_law", False))
    if r.category == "legal" and r.review_state != "reviewed" and judged:
        return "needs_confirmation", UNREVIEWED_NOTE + out.message
    return out.status, out.message


def evaluate(db: Database, case: dict, step: int, purpose: str, *, development: bool, ctx: dict | None = None,
             registry: list[RuleDef] | None = None) -> dict:
    ctx = settings_ctx(db, ctx)
    rules = [r for r in (registry or REGISTRY) if step in r.steps and (development or not r.development_only)]
    inputs = {"revision": case["revision"], "subject": case["subject"], "acts": case["acts"],
              "parties": case.get("parties"), "members": case.get("members"), "votes": case.get("votes"),
              "case_fields": case["case_fields"], "step": step, "ctx": ctx, "made_by": (maker := made_by(db))}  # 업데이트 뒤에는 새 기준으로 다시 확인한다
    fp = fingerprint(inputs)
    eid = new_id()
    results = []
    for r in rules:
        try:
            out = r.evaluate(case, ctx)
        except Exception:  # noqa: BLE001 — 평가 오류를 pass로 대체하지 않는다(§7.2-7)
            out = Outcome("needs_confirmation", "계산 중 오류가 발생해 결과를 확정하지 않았습니다.")
        status, message = shown(r, out, ctx)
        severity = r.failure_severity if status == "fail" else ("warning" if status == "needs_confirmation" else "info")
        results.append({
            "id": new_id(), "rule_id": r.rule_id, "rule_version": r.version, "category": r.category,
            "review_state": r.review_state, "status": status, "severity": severity, "title": r.title,
            "message": message, "remediation": out.remediation, "source_ids": list(r.source_ids),
            "exception_allowed": r.exception_allowed,
        })
    with db.tx():
        db.x("INSERT INTO rule_evaluations(id, case_id, case_revision, step, purpose, ruleset_version, input_fingerprint, evaluated_at, made_by) "
             "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
             (eid, case["id"], case["revision"], step, purpose, RULESET_VERSION, fp, now_utc(), maker))
        for res in results:
            db.x("INSERT INTO rule_results(id, evaluation_id, rule_id, rule_version, category, review_state, status, severity, "
                 "input_fingerprint, source_ids_json, title, message, remediation_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 (res["id"], eid, res["rule_id"], res["rule_version"], res["category"], res["review_state"], res["status"],
                  res["severity"], fp, dumps(res["source_ids"]), res["title"], res["message"], dumps(res["remediation"])))
        db.x("UPDATE case_step_states SET last_evaluation_id = ? WHERE case_id = ? AND step = ?", (eid, case["id"], step))
    blockers = [r for r in results if r["status"] == "fail" and r["severity"] == "block_transition"]
    return {
        "evaluation_id": eid, "case_revision": case["revision"], "step": step, "purpose": purpose,
        "ruleset_version": RULESET_VERSION, "input_fingerprint": fp, "results": results,
        "blockers": [b["id"] for b in blockers],
        "unexceptionable_blockers": [b["id"] for b in blockers if not b["exception_allowed"]],
        "can_proceed": not blockers,
        "needs_confirmation": sum(1 for r in results if r["status"] == "needs_confirmation"),
    }
