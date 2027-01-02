"""칸마다 받을 값의 약속을 한 표(domain/fields.py)에 적는다(2027-01-01, 리팩토링 4단계 앞부분). 가상 값만.
배경: 5~10단계 사건 칸 62개 중 38개가 모양 검사 표에 없고, 없으면 조용히 통과해 '…물어보고 적을게요함'이 문서 값으로 저장됐다."""
from __future__ import annotations

import pytest

from app.dialogue import place as P
from app.domain.fields import FIELDS, KINDS
from tests.flow24 import flow  # noqa: F401


def test_every_late_text_field_declares_its_kind():
    """새 글 칸을 더하면 종류를 밝혀야 한다(검사하지 않는 칸도 'free'라고 적는다)."""
    missing = [s.key for s in FIELDS.values() if s.scope == "case" and s.step >= 5 and s.type == "text" and not s.kind]
    assert not missing, missing
    assert {s.kind for s in FIELDS.values() if s.kind} <= set(KINDS)


def test_place_table_is_built_from_the_contract():
    assert list(P.FIELDS) == list(P.SLOT_OF)  # AI에게 보이는 칸 순서
    for k, (label, kind, step) in P.FIELDS.items():
        s = FIELDS[f"case/{k}"]
        assert (label, kind, step) == (s.talk, s.kind, s.step) and kind != "free"


@pytest.mark.parametrize("step, slot, path", [
    (7, "legality_reply", "case/legality_reply"), (5, "notice_special", "case/notice_special"), (5, "directions", "case/hearing_directions"),
])
@pytest.mark.parametrize("text", ["담당자한테 다시 물어보고 적을게요", "회신 받으면 알려 드릴게요"])
def test_deferring_answer_is_never_stored_in_late_steps(flow, step, slot, path, text):  # noqa: F811
    """나중에 답하겠다는 말은 저장하지 않고 다시 묻는다 — 2~4단계와 같은 동작(shape.defers)."""
    t = flow.turn("base", step, slot, text)
    assert path not in t.diff, t.diff
    assert t.held, (t.diff, t.next)


def test_later_word_still_means_unknown_in_late_steps(flow):  # noqa: F811
    """'나중에 알려 드릴게요'는 예전 결정대로 '모름'으로 두고 넘어간다(2026-12-14)."""
    t = flow.turn("base", 7, "legality_reply", "나중에 알려 드릴게요")
    assert t.diff == {"case/legality_reply": "<모름>"}


def test_real_reply_with_a_later_part_is_kept(flow):  # noqa: F811
    t = flow.turn("base", 7, "legality_reply", "적법하다는 회신을 받았어요. 공문은 받으면 알려 드릴게요")
    assert "적법" in str(t.diff.get("case/legality_reply")), t.diff


def test_leftover_syllable_is_not_part_of_the_place(flow):  # noqa: F811
    """일시를 떼고 남은 한 글자('아')는 장소 이름이 아니다."""
    t = flow.turn("base", 5, "hearing", "2026년 12월 15일 14시 대대 회의실이요. 아 15시요")
    assert t.diff.get("case/hearing_place") == "대대 회의실", t.diff
