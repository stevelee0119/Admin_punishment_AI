"""기한·확인사항 표(2026-12-05 사용자 요청·시안 승인): 모든 사건의 업무 일자를 처리 순서대로 모은다.

- 날짜는 대화에서 기록한 값만 보여 준다. 법정 기한을 계산해 새 날짜를 만들지 않는다.
- 경고는 검토된 규칙만 쓴다: 출석통지서가 위원회 개최 3일 전까지 도달했는지(군인 징계령 제9조제1항, 대화의 안내와 같은 계산).
- 진행 중/완료는 사건 상태로 가른다(종결·보관 = 완료). 담당자별 수행 현황은 만들지 않는다.
"""
from __future__ import annotations

from datetime import datetime, timedelta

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


def _dt(s: str | None) -> datetime | None:
    if not s:
        return None
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def _victim_requested(case: dict) -> bool:
    return any(_val(p["fields"].get("relation")) == "피해자" and _val(p["fields"].get("schedule_notice")) == "yes"
               for p in case["parties"])


def _attend_late(case: dict) -> bool:
    """출석통지서가 개최 일시 3일 전보다 늦게 도달했는지(징계령 제9조제1항). 실제 개최 일시가 없으면 예정 일시로 본다."""
    cf = case["case_fields"]
    hearing = _dt(_val(cf.get("hearing_held_at"))) or _dt(_val(cf.get("hearing_datetime")))
    got = _dt(_val(cf.get("attend_received_at")))
    return bool(hearing and got and got > hearing - timedelta(days=3))


def _row(case: dict) -> dict:
    from ..documents.catalog_c import _charge_names  # noqa: PLC0415
    cf = case["case_fields"]
    s = case["subject"]
    cells = []
    for key, field, step in COLUMNS:
        value = _val(cf.get(field))
        if key == "hearing" and not value:  # 열리기 전에는 예정 일시를 보여 준다
            planned = _val(cf.get("hearing_datetime"))
            cells.append({"key": key, "step": step, "value": planned, "state": "planned" if planned else "empty"})
            continue
        if key == "victim" and not value and not _victim_requested(case):
            cells.append({"key": key, "step": step, "value": None, "state": "na"})
            continue
        state = "done" if value else "empty"
        if key == "attend" and value and _attend_late(case):
            state = "late"
        cells.append({"key": key, "step": step, "value": value, "state": state})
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
    rows = [_row(case_svc.get_case(db, r["id"])) for r in db.q("SELECT id FROM cases ORDER BY updated_at DESC, id")]
    # 확인이 필요한 사건(출석통지서 늦은 도달)을 위로
    rows.sort(key=lambda r: (r["done"], not any(c["state"] == "late" for c in r["cells"])))
    return {"columns": [{"key": k, "field": f, "step": s} for k, f, s in COLUMNS], "rows": rows,
            "counts": {"active": sum(not r["done"] for r in rows), "done": sum(r["done"] for r in rows)}}
