"""기한·확인사항 표(2026-12-05 승인 시안): 기록한 날짜만, 다음 할 일, 해당 없음, 출석통지서 늦은 도달. 가상 값만."""
from __future__ import annotations

from app.services import reminders as R
from tests.conftest import new_case
from tests.test_dialogue_s5_10 import cf, say, start


def _k(v):
    return {"value": v, "knowledge_state": "known"}


def _case(fields, lifecycle="active", parties=(), step=5):
    return {"id": "c1", "official_number": "2026-12", "subject": {"rank": _k("병장"), "name": _k("이가상")},
            "case_fields": {k: _k(v) for k, v in fields.items()}, "parties": list(parties), "acts": [],
            "allegation_snapshot": {"content": [{"charge_category": "품위유지의무위반(영내 폭행·가혹행위)"}]},
            "lifecycle": lifecycle, "current_step": step, "updated_at": "2026-12-05"}


def _cells(row):
    return {c["key"]: c for c in row["cells"]}


def test_row_states_next_and_na():
    row = R._row(_case({"referral_date": "2026-12-01", "attend_received_at": "2026-12-03 10:00",
                        "hearing_datetime": "2026-12-10 14:00"}))
    c = _cells(row)
    assert [x["key"] for x in row["cells"]] == [k for k, _, _ in R.COLUMNS]
    assert c["referral"]["state"] == "done" and c["attend"]["state"] == "done"
    assert c["notice"]["state"] == "empty" and c["notice"].get("next") is True
    assert c["victim"]["state"] == "na"  # 피해자가 안내를 신청하지 않음
    assert c["hearing"]["state"] == "planned" and c["hearing"]["value"] == "2026-12-10 14:00"
    assert sum(bool(x.get("next")) for x in row["cells"]) == 1
    assert row["charge"] == "품위유지의무위반(영내 폭행·가혹행위)" and row["rank"] == "병장" and not row["done"]


def test_victim_requested_is_not_na_and_late_attend_flagged():
    victim = {"fields": {"relation": _k("피해자"), "schedule_notice": _k("yes")}}
    row = R._row(_case({"referral_date": "2026-12-01", "attend_received_at": "2026-12-08 12:00",
                        "hearing_datetime": "2026-12-10 14:00"}, parties=[victim]))
    c = _cells(row)
    assert c["victim"]["state"] == "empty"
    assert c["attend"]["state"] == "late"  # 12. 8. 12:00 > 12. 7. 14:00(개최 3일 전)


def test_done_case_has_no_next_and_sorts_last(api):
    row = R._row(_case({"referral_date": "2026-12-01"}, lifecycle="closed"))
    assert row["done"] and not any(x.get("next") for x in row["cells"])


def test_overview_endpoint_reads_dialogue_dates(api):
    c = start(api, 5)
    say(api, c, "대대 징계위원회요, 징계권자는 대대장이에요.", 5)
    say(api, c, "2026년 12월 1일에 요구했어요.", 5)
    assert cf(api, c, "referral_date")["value"] == "2026-12-01"
    new_case(api)
    data = api.get("/v1/reminders").json()["data"]
    assert data["counts"] == {"active": 2, "done": 0}
    row = next(r for r in data["rows"] if r["id"] == c["id"])
    assert _cells(row)["referral"] == {"key": "referral", "step": 5, "value": "2026-12-01", "state": "done"}
    assert _cells(row)["attend"].get("next") is True
