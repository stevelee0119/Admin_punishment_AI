"""출석통지서 도달 기한: 개최일과 도달일 사이에 온전한 3일(2026-12-31 사용자 결정, 12-05 '개최 일시 − 72시간'을 대신함).

근거: 군인 징계령 제9조제1항, 법제처 21-0074(행정기본법 제6조제1항 → 민법 제157조·제159조 준용, 토요일·공휴일 포함).
같은 셈의 예: 전남지방우정청예규 제101호 '11월 11일 개최 시 11월 7일까지 도달'.
"""
from datetime import date, datetime

import pytest

from app.dialogue import late_when
from app.rules import deadlines as DL
from app.services import reminders


def _case(hearing, attend=None, **more):
    cells = {"hearing_datetime": hearing, "attend_received_at": attend, **more}
    return {"case_fields": {k: {"value": v, "knowledge_state": "known"} for k, v in cells.items() if v}, "parties": [], "acts": [], "subject": {}}


@pytest.mark.parametrize("hearing, last", [
    ("2026-11-11 10:00", date(2026, 11, 7)),   # 예규의 예. 11. 7.은 토요일이지만 그대로 센다
    ("2026-12-10 14:00", date(2026, 12, 6)),
    ("2026-12-10 09:00", date(2026, 12, 6)),   # 개최 시각과 상관없이 날로 센다
    ("2027-01-02 10:00", date(2026, 12, 29)),  # 해를 넘김
    ("2028-03-02 10:00", date(2028, 2, 27)),   # 윤년
])
def test_last_day_leaves_three_whole_days(hearing, last):
    assert DL.last_day(_case(hearing)) == last


@pytest.mark.parametrize("attend, is_late", [
    ("2026-12-06 23:59", False),  # 기한 날의 끝까지
    ("2026-12-07 00:00", True),
    ("2026-12-07 09:00", True),   # 72시간보다는 앞섬: 예전 계산이 경고하지 않던 구간
    ("2026-12-08 09:00", True),
])
def test_late_boundary_is_shared_by_dialogue_and_table(attend, is_late):
    case = _case("2026-12-10 14:00", attend)
    assert DL.attend_late(case) is is_late and reminders._attend_late(case) is is_late
    note = late_when.notice_period_note(case, {"/case/attend_received_at"})
    assert bool(note) is is_late
    if is_late:
        assert note["level"] == "warning" and "2026. 12. 6.까지" in note["text"]


@pytest.mark.parametrize("now, level", [
    (datetime(2026, 12, 6, 18, 0), "info"),     # 오늘 안에 전달하면 된다
    (datetime(2026, 12, 7, 9, 0), "warning"),   # 개최까지 72시간이 넘게 남았어도 온전한 3일은 없다
])
def test_planning_note_uses_the_same_day(monkeypatch, now, level):
    monkeypatch.setattr(late_when, "_now", lambda: now)
    note = late_when.notice_period_note(_case("2026-12-10 14:00"), {"/case/hearing_datetime"})
    assert note["level"] == level and "2026. 12. 6.까지" in note["text"]


def test_no_hearing_no_deadline():
    assert DL.last_day(_case(None)) is None and DL.late_docs(_case(None, "2026-12-08 09:00")) == []


def test_rule_shows_day_and_judges_after_legal_review():
    """2026-12-31 법무 검토(Q4-1 맞음) 뒤: 기한 날짜를 보이고, 받은 일시가 있으면 기한 안인지 판정한다."""
    from app.rules import engine
    rule = next(r for r in engine.REGISTRY if r.rule_id == "R05_NOTICE_PERIOD")
    for attend, want in ((None, "needs_confirmation"), ("2026-12-05 09:00", "pass"), ("2026-12-07 09:00", "fail")):
        status, text = engine.shown(rule, rule.evaluate(_case("2026-12-10 14:00", attend), {}))
        assert status == want and "2026. 12. 6." in text
