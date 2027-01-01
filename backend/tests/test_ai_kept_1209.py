"""AI가 바르게 표시했는데 코드가 반영하지 못하던 두 갈래(2026-12-09, 공통 실패 원인 (c)).

① 말을 그대로 받는 칸의 규칙은 끝의 '요'를 떼고 저장한다('적을게요' → '적을게'). '규칙이 값을 풀어 읽었는가'를 마지막 어절이
   값에 그대로 있는지로만 보면 이 말을 '규칙이 읽은 답'으로 잘못 보아, 꼴로 확인된 AI의 '모름' 표시를 버렸다.
② 일을 가리키는 말에 풀이 괄호가 붙으면('두 번째 일(도박) …') 다른 일을 가리킨 것으로 읽지 못해 지금 일에 넣었다.
가상 값만.
"""
from __future__ import annotations

from app.dialogue import cells
from app.dialogue import read_common
from app.dialogue import read_topic
from tests.flow24 import EV, flow  # noqa: F401
from tests.test_wide_1208 import reader_of, turn


def _slots(msgs) -> list[str]:
    return [m["payload"].get("slot") for m in msgs if m.get("type") == "question"]


def test_unknown_marked_by_ai_and_confirmed_by_shape_is_stored_as_unknown_in_verbatim_slot(flow):  # noqa: F811
    for text in ("사유 문구는 아직 못 정했습니다. 중대장님 의견 듣고 적을게요.",
                 "이유는 아직 모르겠어요. 과장님과 상의해 보고 말씀드릴게요."):
        diff, msgs = turn(flow, "notreq", 4, "not_required_reason", text, reader_of([("U", text)]))
        assert diff.get("case/not_required_reason") == "<모름>", (text, diff)
        assert "confirm_answer" not in _slots(msgs)


def test_plain_reason_is_still_stored_when_ai_marks_unknown_without_the_shape(flow):  # noqa: F811
    text = "피해자와 원만히 합의하였고 초범인 점을 고려하였습니다"
    diff, _msgs = turn(flow, "notreq", 4, "not_required_reason", text, reader_of([("now", text)]))
    assert diff.get("case/not_required_reason", "").startswith("피해자와 원만히")


def test_rule_reads_does_not_count_a_verbatim_value_with_trimmed_ending(flow):  # noqa: F811
    cid, _q = flow.at("notreq", 4, "not_required_reason")
    case = flow.case(cid)
    cur = cells.Question("not_required_reason", "")
    assert not read_common._rule_reads(case, {"flags": []}, cur, "중대장님 의견 듣고 적을게요.")
    cid, _q = flow.at("base", 4, "decision")
    assert read_common._rule_reads(flow.case(cid), {"flags": []}, cells.Question("decision", ""), "요구로 갈게요")


def test_other_act_named_with_a_gloss_in_parentheses_goes_to_that_act(flow):  # noqa: F811
    for text in ("두 번째 일(도박) 의무 조항은 제27조 제1항 제4호로 이미 정해져 있어요.",
                 "두 번째 건(온라인 도박)은 제27조 제1항 제4호입니다"):
        diff, _msgs = turn(flow, "multi", 2, "duty", text, None)
        assert "act1/duty_basis" not in diff, (text, diff)
        assert "제27조" in diff.get("act2/duty_basis", ""), (text, diff)


def test_ordinal_pick_from_the_list_is_not_read_as_an_act(flow):  # noqa: F811
    cid, _q = flow.at("multi", 2, "duty")
    assert read_topic._act_mentions(flow.case(cid), "두 번째 걸로 할게요") == []
    assert read_topic._act_mentions(flow.case(cid), "두 번째(2번)로 해 주세요") == []
