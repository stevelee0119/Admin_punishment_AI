"""기한·확인사항 표(2026-12-05 사용자 요청·시안 승인): 모든 사건의 업무 일자를 처리 순서대로 모은다.

- 날짜는 대화에서 기록한 값만 보여 준다. 법정 기한을 계산해 새 날짜를 만들지 않는다.
- 경고는 검토된 규칙만 쓴다: 출석통지서가 위원회 개최 3일 전까지 도달했는지(군인 징계령 제9조제1항, 대화의 안내와 같은 계산).
- 진행 중/완료는 사건 상태로 가른다(종결·보관 = 완료). 담당자별 수행 현황은 만들지 않는다.
"""
from __future__ import annotations

from ..repositories.db import Database
from . import cases as case_svc

# (열 이름, 사건 칸, 단계). 업무 처리 순서. 묶음 이름·머리글은 화면이 정한다.
COLUMNS = [
    ("referral", "referral_date", 5),
    ("attend", "attend_received_at", 5),
    ("notice", "notice_received_at", 5),
    ("victim", "victim_notice_at", 5),
    ("hearing", "hearing_held_at", 6),
    ("action", "action_date", 7),
    ("delivered", "delivered_at", 8),
    ("order", "order_date", 9),
    ("report", "report_date", 10),
]
DONE = ("closed", "archived")


def _val(cell: dict | None):
    c = cell or {}
    return c.get("value") if c.get("knowledge_state") == "known" else None


def _victim_requested(case: dict) -> bool:
    return any(_val(p["fields"].get("relation")) == "피해자" and _val(p["fields"].get("schedule_notice")) == "yes"
               for p in case["parties"])


def _attend_late(case: dict) -> bool:
    """출석통지서가 개최 일시 3일 전보다 늦게 도달했는지(징계령 제9조제1항). 계산은 rules/deadlines 하나."""
    from ..rules import deadlines as DL  # noqa: PLC0415
    return DL.attend_late(case)


# 징계권자가 의결을 요구하지 않은 사건(2026-12-14 사용자 요청): 위원회 절차 칸은 해당 없음, '징계의결요구일' 칸에는 결정을 적는다.
# 서면경고는 '지휘관 조치일'에 유지·철회 결정일, '처분서 교부'에 경고장 수여일(날짜 아래 '(서면경고)').
_NONREF_NA = {"attend", "notice", "victim", "hearing", "action", "delivered", "order"}
_WARNING_NA = {"attend", "notice", "victim", "hearing", "order"}


def _route_cell(case: dict, key: str, step: int) -> dict | None:
    """불요구·서면경고 사건의 칸. 표준 경로(또는 결정 전)면 None."""
    from ..domain import route  # noqa: PLC0415
    final = route.final(case)
    if final not in ("not_required", "warning"):
        return None
    cf = case["case_fields"]
    if key == "referral":
        return {"key": key, "step": step, "value": None, "state": "route",
                "label": "종결(불요구)" if final == "not_required" else "불요구(서면경고)"}
    if final == "not_required":
        return {"key": key, "step": step, "value": None, "state": "na"} if key in _NONREF_NA else None
    if key in _WARNING_NA:
        return {"key": key, "step": step, "value": None, "state": "na"}
    withdrawn = route.withdrawn(case)
    if key == "action":
        v = _val(cf.get("warning_decision_date"))
        return {"key": key, "step": step, "value": v, "state": "done" if v else "empty",
                **({"sub": "(서면경고 철회)" if withdrawn else "(서면경고 유지)"} if v else {})}
    if key == "delivered":
        if withdrawn:
            return {"key": key, "step": step, "value": None, "state": "na"}
        v = _val(cf.get("warning_date"))
        return {"key": key, "step": step, "value": v, "state": "done" if v else "empty", **({"sub": "(서면경고)"} if v else {})}
    return None


def _row(case: dict) -> dict:
    from ..documents.catalog_c import _charge_names  # noqa: PLC0415
    cf = case["case_fields"]
    s = case["subject"]
    cells = []
    for key, field, step in COLUMNS:
        rc = _route_cell(case, key, step)
        if rc is not None:
            cells.append(rc)
            continue
        value = _val(cf.get(field))
        if key == "hearing" and not value:  # 열리기 전에는 예정 일시를 보여 준다
            planned = _val(cf.get("hearing_datetime"))
            cells.append({"key": key, "step": step, "value": planned, "state": "planned" if planned else "empty"})
            continue
        if key == "victim" and not value and not _victim_requested(case):
            cells.append({"key": key, "step": step, "value": None, "state": "na"})
            continue
        state = "done" if value else "empty"
        note = None
        if key == "attend" and value and _attend_late(case):
            # 통지 관련 특별한 사정을 기록했으면 빨간 경고 대신 주황 '사유 있음'(2026-12-13 사용자 요청; 위법 여부는 판단하지 않음)
            note = _val(cf.get("notice_special"))
            state = "late_excused" if note else "late"
        cells.append({"key": key, "step": step, "value": value, "state": state, **({"note": note} if note else {})})
    done = case["lifecycle"] in DONE
    if not done:  # 다음 할 일: 아직 비어 있는 첫 칸(해당 없는 칸 제외)
        nxt = next((c for c in cells if c["state"] in ("empty", "planned")), None)
        if nxt:
            nxt["next"] = True
    names = _charge_names(case)
    return {"id": case["id"], "official_number": case.get("official_number") or None,
            "rank": _val(s.get("rank")), "name": _val(s.get("name")), "charge": names[0] if names else None,
            "more_charges": max(0, len(names) - 1), "current_step": case["current_step"], "done": done,
            "updated_at": case["updated_at"], "cells": cells}


def overview(db: Database) -> dict:
    # 확인할 항목(open_items) 계산은 이 표에 필요 없어 기본 사건 정보만 읽는다
    rows = [_row(case_svc._get_case_base(db, r["id"])) for r in db.q("SELECT id FROM cases ORDER BY updated_at DESC, id")]
    # 확인이 필요한 사건(출석통지서 늦은 도달)을 위로
    rows.sort(key=lambda r: (r["done"], not any(c["state"] == "late" for c in r["cells"])))
    return {"columns": [{"key": k, "field": f, "step": s} for k, f, s in COLUMNS], "rows": rows,
            "counts": {"active": sum(not r["done"] for r in rows), "done": sum(r["done"] for r in rows)}}
