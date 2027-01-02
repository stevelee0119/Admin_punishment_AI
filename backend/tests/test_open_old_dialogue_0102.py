"""이전 릴리스(v0.1.0-pilot.427)에서 진행하던 대화를 이어서 연다(통합 확인 4, 2027-01-02).

STATES는 그 판의 코드를 실제로 돌려 남은 대화 상태를 그대로 적은 것이다(되풀이 세기 reask, 일부만 들은 날짜, 연도를 되묻는 중)."""
from __future__ import annotations

import json

import pytest

from app.dialogue.engine_base import _save
from tests.flow24 import flow  # noqa: F401
from tests.test_dialogue_engine import _db

_YEAR_PENDING = {"need": "dt_year", "slot": "hearing", "text": "12월 10일", "ask": "year", "extra": None}
STATES = [
    (5, "hearing", {"ack_n": 2, "flags": [], "pending": _YEAR_PENDING, "shown": ["a05_victim"], "started": True,
                    "reask": {"key": '5:hearing:{"need": "dt_year", "text": "12월 10일"}', "n": 0}},
     "2026년 14시 대대 본부 회의실입니다", {"case/hearing_datetime": "2026-12-10 14:00"}),
    (5, "directions", {"ack_n": 3, "flags": [], "reask": {"key": "5:directions:", "n": 1}, "shown": ["a05_victim"], "started": True},
     "본관 2층입니다", {"case/hearing_directions": "본관 2층"}),
    (3, "material_dates", {"ack_n": 3, "flags": ["material_year", "materials", "victim_prefs", "victim_request"], "material_yearless": "12월 2일",
                           "reask": {"key": "3:material_dates:12월 2일", "n": 1}, "shown": ["a03_investigate"], "started": True},
     "2026년이요", {"material1/made_date": "2026-12-02"}),
    (6, "vote", {"ack_n": 3, "flags": ["record"], "reask": {"key": "6:vote:", "n": 1}, "shown": ["a06_vote"], "started": True},
     "근신 10일 3표, 견책 2표입니다", {"vote1/disposition": "근신", "vote2/disposition": "견책"}),
]


@pytest.mark.parametrize("step, slot, state, text, want", STATES, ids=[s[1] for s in STATES])
def test_dialogue_left_by_the_last_release_goes_on(flow, step, slot, state, text, want):  # noqa: F811
    cid, q = flow.at("base", step, slot)
    _save(_db(flow.api), cid, step, json.loads(json.dumps(state)))
    t = flow.say(cid, step, text, q)
    assert {k: t.after.get(k) for k in want} == want, (t.diff, t.text())
    assert t.next
