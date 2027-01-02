"""통합 뒤 독립 검토에서 찾은 결함(2027-01-02): 저장하지 않은 것을 '반영했어요'라고 하거나, 고치기·되묻기의 말을 다른 값으로 넣던 것."""
from __future__ import annotations

import pytest

from app.domain import ranks
from tests.flow24 import flow  # noqa: F401


@pytest.mark.parametrize("step, slot", [(5, "committee"), (6, "admission")])
def test_nothing_saved_is_not_told_as_applied(flow, step, slot):  # noqa: F811
    t = flow.turn("base", step, slot, "장소는 연병장이에요")
    assert t.diff == {} and "반영했어요" not in t.text() and "applied" not in t.types
    assert "장소는 연병장이에요" in t.text().replace("장소는 연병장이에요", "", 1), t.text()  # 못 넣은 말을 짚어 준다
    assert t.next == slot


@pytest.mark.parametrize("said, n", [("위원 수를 3명으로 바꿔 줘", 3), ("위원 수 3명으로 수정", 3), ("위원 수를 7명으로 바꿔 줘", 7)])
def test_member_count_fixed_while_asked_about_recusal(flow, said, n):  # noqa: F811
    cid, q = flow.at("base", 5, "recusal")
    t = flow.say(cid, 5, said, q)
    ms = [m for m in flow.case(cid)["members"]]
    assert len(ms) == n and t.next == "recusal"
    assert all((m["fields"].get("recusal") or {}).get("value") is None for m in ms[:5])  # 묻지 않은 제척 답을 짐작해 적지 않는다


def test_member_count_and_recusal_in_one_answer(flow):  # noqa: F811
    cid, q = flow.at("base", 5, "recusal")
    flow.say(cid, 5, "위원 수를 4명으로 바꿔 줘. 제척은 해당 없어요", q)
    ms = flow.case(cid)["members"]
    assert [m["fields"]["recusal"]["value"] for m in ms] == ["해당 없음"] * 4


@pytest.mark.parametrize("short", ["이병", "일병", "상병", "병장", "중사"])
@pytest.mark.parametrize("form", ["계급을 {}으로 바꿔 줘", "계급은 {}으로 고쳐 주세요"])
def test_rank_short_forms_can_be_fixed(flow, short, form):  # noqa: F811
    cid, q = flow.at("base", 5, "directions")
    t = flow.say(cid, 5, form.format(short), q)
    got = flow.case(cid)["subject"]["rank"]["value"]
    assert got == ranks.canonical(short) and t.next == "directions"


WAITS = ["잠깐만요", "잠시만요", "확인해 볼게요", "네", "음..."]


@pytest.mark.parametrize("said", WAITS)
@pytest.mark.parametrize("ask", ["비위 장소를 바꿔 줘", "이름을 고쳐 주세요"])
def test_wait_is_not_the_new_value(flow, ask, said):  # noqa: F811
    cid, q = flow.at("base", 5, "directions")
    flow.say(cid, 5, ask, q)
    t = flow.say(cid, 5, said, q)
    assert t.diff == {} and t.next == "amend", t.text()


def test_value_after_waiting_still_lands(flow):  # noqa: F811
    cid, q = flow.at("base", 5, "directions")
    for x in ("비위 장소를 바꿔 줘", "잠깐만요"):
        flow.say(cid, 5, x, q)
    t = flow.say(cid, 5, "3생활관이요", q)
    assert t.diff["act1/location"] == "3생활관" and t.next == "directions"


@pytest.mark.parametrize("said", ["모르겠어요", "아니요"])
def test_giving_up_keeps_the_old_value(flow, said):  # noqa: F811
    cid, q = flow.at("base", 5, "directions")
    flow.say(cid, 5, "비위 장소를 바꿔 줘", q)
    t = flow.say(cid, 5, said, q)
    assert t.diff == {} and "그대로 두었어요" in t.text() and t.next == "directions"


def test_answer_to_the_question_is_not_taken_as_the_new_date(flow):  # noqa: F811
    cid, q = flow.at("base", 6, "vote")
    flow.say(cid, 6, "의결요구일을 바꿔 줘", q)
    t = flow.say(cid, 6, "근신 10일 3표, 견책 2표", q)
    assert "case/referral_date" not in t.diff and t.diff["vote1/disposition"] == "근신"


@pytest.mark.parametrize("said", ["2026. 12. 6.이요", "12월 6일로 해 주세요", "결재한 날이 12월 6일이에요"])
def test_new_date_is_taken(flow, said):  # noqa: F811
    cid, q = flow.at("base", 6, "vote")
    flow.say(cid, 6, "의결요구일을 바꿔 줘", q)
    assert flow.say(cid, 6, said, q).diff == {"case/referral_date": "2026-12-06"}


@pytest.mark.parametrize("said", ["상대방은 피해자 B예요", "상대방을 피해자 B로 바꿔 줘"])
def test_target_alias_alone_has_no_placeholder(flow, said):  # noqa: F811
    cid, q = flow.at("base", 5, "directions")
    t = flow.say(cid, 5, said, q)
    assert t.diff["act1/target"] == "피해자 B"
    from app.services import allegation as AL
    c = flow.case(cid)
    assert "상대방" not in AL.compose_act(c, c["acts"][0])
