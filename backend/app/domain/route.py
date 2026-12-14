"""사건이 가는 절차 갈래(2026-12-13 사용자 요청·결정).

기본은 표준 10단계(의결요구 → 5단계 의결요구·통지 → 6단계 위원회 → … → 10단계). 단계를 바꾸는 것은
**징계권자의 최종 결정**(`authority_referral`)뿐이다 — 징계간사의 4단계 건의(`referral_decision`)가 '불요구'여도
그것만으로는 단계를 바꾸지 않고 불요구 사유서 양식만 더한다(사용자 결정 2026-12-13).

- 징계권자 결정 '징계의결불요구(서면경고)'(warning): 위원회를 열지 않으므로 5·6단계를 합쳐 '불요구 사유서·처분사전통지'
  (5단계에서 하고 6단계는 건너뜀) → 7단계 징계권자 조치(제출 의견을 보고 서면경고 유지·철회) → 8단계 경고장 수여 → 10단계 결과 정리.
  철회하면 8단계도 건너뛰고 7단계 다음이 10단계. 근거: 훈령 제21조①③④(불요구·경고장·사전통지와 의견제출 기회), 행정절차법 제21조·제27조·제27조의2.
- 징계권자 결정 '징계의결불요구'(not_required): 4단계 다음이 10단계 결과 정리(5~9단계 해당 없음).
- 불요구 경로도 징계절차가 진행되었으므로 10단계(징계사건기록 표지·상급부대 결과보고)를 거친다(2026-12-14 사용자 결정).
  4·7·8단계의 종결(보관)은 예전처럼 쓸 수 있다.
- 징계권자 결정 '징계의결요구'(request) 또는 건의가 '징계의결요구'(징계권자 결정을 따로 묻지 않음): 표준 경로.
"""
from __future__ import annotations


def _val(case: dict, key: str):
    c = (case.get("case_fields") or {}).get(key) or {}
    return c.get("value") if c.get("knowledge_state", "known") == "known" else None


def proposed_nonref(case: dict) -> bool:
    """징계간사가 4단계에서 징계의결불요구를 건의했다(단계는 바꾸지 않음)."""
    return _val(case, "referral_decision") == "not_required"


def final(case: dict) -> str | None:
    """징계권자의 최종 결정: 'request' | 'not_required' | 'warning' | None(불요구 건의 뒤 아직 결정 전).
    건의가 '징계의결요구'이면 징계권자 결정을 따로 묻지 않으므로 'request'로 본다(결정을 적었으면 그 값)."""
    d = _val(case, "authority_referral")
    if d:
        return d
    return "request" if _val(case, "referral_decision") == "request" else None


def requested(case: dict) -> bool:
    return final(case) == "request"


def awaiting_authority(case: dict) -> bool:
    """불요구를 건의했고 징계권자의 최종 결정을 아직 적지 않았다."""
    return proposed_nonref(case) and not _val(case, "authority_referral")


def nonref_final(case: dict) -> bool:
    """징계권자가 징계의결불요구(서면경고 없음)로 최종 결정했다 → 4단계 종결."""
    return final(case) == "not_required"


def warning_path(case: dict) -> bool:
    """징계권자가 징계의결불요구(서면경고)로 최종 결정했다 → 서면경고 경로."""
    return final(case) == "warning"


def withdrawn(case: dict) -> bool:
    """7단계에서 징계권자가 서면경고를 철회했다(경고장을 만들지 않고 종결)."""
    return warning_path(case) and _val(case, "warning_decision") == "withdraw"


# 서면경고 경로에서 경고장을 수여하는 단계(이 단계 또는 철회한 7단계에서 종결(보관)할 수도 있다).
WARNING_LAST_STEP = 8
# 서면경고 경로에서 건너뛰는 단계(위원회 심의 — 5단계와 합침)
WARNING_SKIPPED = (6,)


def skipped(case: dict) -> tuple[int, ...]:
    """이 사건에서 해당 없어 건너뛰는 단계(다음 단계로 이동할 때 넘어감). 10단계 결과 정리는 모든 경로가 거친다(2026-12-14)."""
    if nonref_final(case):
        return (5, 6, 7, 8, 9)
    if withdrawn(case):
        return (6, 8, 9)
    if warning_path(case):
        return (6, 9)
    return ()


def label(case: dict) -> str | None:
    """징계권자 결정을 화면·알림에 보일 말(내부 값 'warning' 등을 그대로 보이지 않음, 2026-12-14 사용자 지적)."""
    d = final(case)
    if d == "warning":
        return "징계의결불요구(서면경고) 후 철회" if withdrawn(case) else "징계의결불요구(서면경고)"
    return {"request": "징계의결요구", "not_required": "징계의결불요구"}.get(d or "")
