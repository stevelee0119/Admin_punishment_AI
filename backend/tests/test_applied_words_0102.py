"""반영 알림에는 프로그램 안의 영문 값이 보이지 않는다(2027-01-02 검토: 'harassment으로 정리했어요')."""
from __future__ import annotations

import re

from app.dialogue.engine_msgs import _WORD
from app.domain import fields as F
from tests.flow24 import flow  # noqa: F401 — fixture


def _applied(t):
    return [m["payload"] for m in t.msgs if m["type"] == "applied"]


def test_violation_types_are_shown_in_korean(flow):
    t = flow.turn("base", 4, "violation", "성희롱이랑 부정청탁에 해당해요. 형사처벌은 없어요.")
    got = _applied(t)
    text = " ".join(p["text"] for p in got)
    assert "성희롱" in text and "부정청탁" in text and not re.search(r"[a-z]{4,}", text), text
    shown = next(c for p in got for c in p["changes"] if c["path"].endswith("violation_types"))
    assert shown["shown"] == "성희롱, 부정청탁" and shown["new"] == ["harassment", "solicitation"]


def test_choices_are_shown_in_korean_in_the_value_tags(flow):
    t = flow.turn("base", 4, "decision", "징계의결요구로 건의할게요.")
    assert [c["shown"] for p in _applied(t) for c in p["changes"] if c["path"].endswith("referral_decision")] == ["징계의결요구"]


def test_every_choice_has_a_korean_name():
    left = [(k, c) for k, s in F.FIELDS.items() for c in s.choices or () if re.search("[a-z]", str(c)) and c not in _WORD]
    assert left == []
