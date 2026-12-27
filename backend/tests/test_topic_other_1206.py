"""주제어로 다른 질문을 가리킨 말(2026-12-06, P3 '확실한 빠른 길'): AI 없이 규칙으로 그 질문의 답으로 보낸다.

- 문장 첫머리 '○○은/는'의 낱말이 이 단계에서 곧 물을 질문 하나의 칸 이름 낱말과 같거나 그 낱말로 끝나고,
  지금 질문·지금 칸 이름에는 없는 낱말일 때만.
- 표시만 한다. 넣을지는 그 질문의 규칙이 그 말을 남김없이 읽을 때만(되물을 것이 남으면 넣지 않는다).
- 지금 질문은 그대로 남아 다시 묻는다. 넣을 수 없으면 예전처럼 지금 질문의 규칙에 맡긴다.
"""
from __future__ import annotations

from app.dialogue import engine_base
from app.dialogue import read_topic
from app.dialogue import turn_send
from tests.test_dialogue_engine import _case, _db
from tests.test_dialogue_s5_10 import cf, q, say, start


def _to_referral(api):
    c = start(api, 5)
    say(api, c, "대대 징계위원회요, 징계권자는 대대장이에요.", 5)
    return c


def test_topic_names_next_question_without_ai(api):
    c = _to_referral(api)
    m = say(api, c, "위원회는 2026년 12월 15일 14시에 대대 본부 회의실에서 열려요", 5)
    assert cf(api, c, "hearing_datetime")["value"] == "2026-12-15 14:00" and "회의실" in cf(api, c, "hearing_place")["value"]
    assert not cf(api, c, "referral_date").get("value")  # 의결요구일로 넣지 않는다
    assert q(m)["slot"] == "referral_date"               # 지금 질문은 다시 묻는다


def test_answer_then_topic_sentence(api):
    c = _to_referral(api)
    m = say(api, c, "2026년 12월 1일에 요구했어요. 위원회는 2026년 12월 15일 14시에 대대 본부 회의실에서 열려요.", 5)
    assert cf(api, c, "referral_date")["value"] == "2026-12-01"
    assert cf(api, c, "hearing_datetime")["value"] == "2026-12-15 14:00"
    assert q(m)["slot"] not in ("referral_date", "hearing")


def test_topic_of_current_question_is_a_plain_answer(api):
    c = _to_referral(api)
    m = say(api, c, "의결요구는 2026년 12월 1일에 했어요", 5)
    assert cf(api, c, "referral_date")["value"] == "2026-12-01" and q(m)["slot"] == "hearing"


def test_topic_sentence_the_other_rule_cannot_read_falls_back(api):
    """다른 질문의 규칙이 남김없이 읽지 못하면(연도·시각 없음) 넣지 않고, 예전처럼 지금 질문의 규칙이 읽는다."""
    c = _to_referral(api)
    say(api, c, "위원회는 다음 주에 열 예정이고 요구는 2026년 12월 1일에 했어요", 5)
    assert not cf(api, c, "hearing_datetime").get("value")
    assert cf(api, c, "referral_date")["value"] == "2026-12-01"


def test_topic_reading_shape(api):
    c = _to_referral(api)
    case = _case(api, c)
    st = engine_base._state(_db(api), case["id"], 5)  # noqa: SLF001
    cur = turn_send._current(case, 5, st)  # noqa: SLF001
    assert cur.slot == "referral_date"
    rd = read_topic._topic_reading(case, 5, st, cur, "위원회는 2026년 12월 15일 14시에 대대 본부 회의실에서 열려요")  # noqa: SLF001
    assert rd and [p.target.kind for p in rd.parts] == ["next"] and rd.parts[0].target.key == "hearing"
    assert rd.parts[0].quote == "2026년 12월 15일 14시에 대대 본부 회의실에서 열려요"
    # 지금 질문의 낱말이 주제어면 표시하지 않는다
    assert read_topic._topic_reading(case, 5, st, cur, "의결요구는 2026년 12월 1일에 했어요") is None  # noqa: SLF001
    # 주제어가 없으면 표시하지 않는다
    assert read_topic._topic_reading(case, 5, st, cur, "2026년 12월 1일이요") is None  # noqa: SLF001
    # 어느 질문의 낱말도 아니면 표시하지 않는다
    assert read_topic._topic_reading(case, 5, st, cur, "날씨는 맑았어요") is None  # noqa: SLF001


def test_free_narrative_slot_is_not_split(api):
    """행위 서술 질문에서는 주제어로 나누지 않는다(서술 전체가 답)."""
    from tests.test_dialogue_review import _new
    c = _new(api)
    case = _case(api, c)
    st = engine_base._state(_db(api), case["id"], 1)  # noqa: SLF001
    cur = turn_send._current(case, 1, st)  # noqa: SLF001
    assert cur.slot == "acts"
    assert read_topic._topic_reading(case, 1, st, cur, "통보는 아직 없고 12월 1일에 생활관에서 후임을 때렸어요") is None  # noqa: SLF001


def test_only_the_readable_topic_sentence_is_moved(api):
    """주제어 문장이 둘이면 그 질문의 규칙이 남김없이 읽은 문장만 옮긴다. 읽지 못한 문장 때문에 읽은 문장까지 지금 칸에 들어가지 않는다."""
    c = _to_referral(api)
    m = say(api, c, "위원회는 2026년 12월 15일 14시에 대대 본부 회의실에서 열려요. 고지서는 다음 주쯤에요.", 5)
    assert cf(api, c, "hearing_datetime")["value"] == "2026-12-15 14:00"
    assert not cf(api, c, "referral_date").get("value")           # 위원회 날짜가 의결요구일로 들어가지 않는다
    assert not cf(api, c, "notice_received_at").get("value")      # 연도·시각 없는 말은 고지서 받은 일시로 넣지 않는다
    assert q(m)["slot"] == "referral_date"


def test_flags_untouched_when_nothing_is_moved(api):
    """옮길 수 있는 문장이 없으면 단계 상태(물었던 질문 표시)는 그대로다."""
    c = _to_referral(api)
    db = _db(api)
    before = sorted(engine_base._state(db, _case(api, c)["id"], 5).get("flags", []))  # noqa: SLF001
    say(api, c, "고지서는 다음 주쯤에요", 5)
    after = sorted(engine_base._state(db, _case(api, c)["id"], 5).get("flags", []))  # noqa: SLF001
    assert before == after
