"""대화 평가 도구의 실패 갈래·다음 질문 판정(scripts/eval_dialogue.classify, 2027-01-01). 기존 바르게·잘못·놓침 판정은 바꾸지 않는다."""
from __future__ import annotations

import pytest

from tests.flow24 import EV

NEXT = {"same": False, "next": "charge", "done": False, "full": False}


def _run(before, after, expect, text, **turn):
    res, why = EV.judge(before, after, expect, text)
    return res, *EV.classify(res, why, before, after, expect, text, {**NEXT, **turn})


@pytest.mark.parametrize("before,after,expect,text,res,kinds,fix", [
    ({}, {}, {"case/a": "3대대"}, "3대대요", "missed", ["빠뜨림"], ["write case/a=3대대"]),
    ({"case/a": "2대대"}, {"case/a": "2대대"}, {"case/a": "3대대"}, "3대대로 고쳐요", "missed", ["옛 값 남음"], ["write case/a=3대대"]),
    ({}, {"case/a": "4대대"}, {"case/a": "3대대"}, "4대대 말고 3대대요", "wrong", ["값 다름"], ["write case/a=3대대"]),
    ({}, {"case/b": "3대대"}, {"case/a": "3대대"}, "3대대요", "wrong", ["칸 잘못", "빠뜨림"], ["move case/b→case/a", "write case/a=3대대"]),
    ({}, {"case/a": "2026-12-09"}, {}, "그날 줬어요", "wrong", ["근거 없음"], ["remove case/a"]),
])
def test_kinds(before, after, expect, text, res, kinds, fix):
    assert _run(before, after, expect, text) == (res, kinds, fix)


def test_question_asked_again_counts_only_when_fully_answered():
    done = ({}, {"case/a": "3대대"}, {"case/a": "3대대"}, "3대대요")
    assert _run(*done, same=True, full=True)[1] == ["되풀이"]
    assert _run(*done, same=True, full=False)[1] == []  # 다른 질문에 먼저 답해 원래 질문으로 돌아간 것


def test_passed_without_answer():
    assert _run({}, {}, {}, "최소 인원이 몇 명인지 모르겠네")[1] == ["지나감"]
    assert _run({}, {}, {}, "최소 인원이 몇 명인지 모르겠네", same=True)[1] == []
    assert _run({}, {}, {}, "최소 인원이 몇 명인지 모르겠네", next="q_or_a")[1] == []


def test_step_finished_with_a_miss():
    assert "마침 때 누락" in _run({}, {}, {"case/a": "3대대"}, "3대대요", done=True)[1]


def test_scores_need_both_sides():
    ok, miss, bad = {"result": "ok", "wants": True}, {"result": "missed", "wants": True}, {"result": "wrong", "wants": True}
    assert EV.scores([ok, ok])["F"] == 1.0
    assert EV.scores([miss, miss])["F"] == 0.0  # 아무것도 저장하지 않으면 안전성이 1이어도 0점
    assert EV.scores([{"result": "ok", "wants": True, "kinds": ["되풀이"]}])["C"] == 0.0
    a, b = EV.scores([ok] * 8 + [miss] * 2)["F"], EV.scores([ok] * 8 + [bad] * 2)["F"]
    assert a > b  # 같은 수를 틀려도 잘못 저장이 더 나쁘다
    assert EV.scores([{"result": "ok", "wants": False}]) is None
