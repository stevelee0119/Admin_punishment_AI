"""실제 모델로 잰 뒤 찾은 두 결함(2027-01-01 Windows 실측). AI가 켜져 있을 때만 나타난다. 가상 값만.
① 날짜가 없는 말을 AI가 일시 칸으로 고르면 '…는 위원회를 연 일시인 것 같아요. 몇 년도였나요?'라고 끝없이 되물었다.
② '나중에 알려 드릴게요'를 AI가 '답이 아님'으로 표시하면 '모름'으로 두지 않고 다시 물었다(AI가 없으면 '모름', 2026-12-14 결정)."""
from __future__ import annotations

import pytest

from app.dialogue import place as P
from tests.flow24 import flow  # noqa: F401
from tests.test_wide_1208 import reader_of, turn


def _verify(key: str, quote: str) -> P.Placement:
    return P.verify({"values": [{"field": P.FIELDS[key][0], "quote": quote}]}, quote, [key])


@pytest.mark.parametrize("key", ["hearing_held_at", "victim_notice_at", "delivered_at", "order_date"])
@pytest.mark.parametrize("quote", ["그게 좀 그래요", "담당자가 처리했어요"])
def test_date_field_needs_something_about_when(key, quote):
    pl = _verify(key, quote)
    assert not pl.items and not pl.need_year


@pytest.mark.parametrize("quote", ["12월 3일 10시", "10시에", "어제 줬어요"])
def test_part_of_a_date_is_still_followed_up(quote):
    assert _verify("delivered_at", quote).need_year


def test_later_word_is_unknown_even_when_ai_calls_it_chatter(flow):  # noqa: F811
    text = "나중에 알려 드릴게요"
    diff, _ = turn(flow, "base", 7, "legality_reply", text, reader_of([("X", text)]))
    assert diff == {"case/legality_reply": "<모름>"}, diff

