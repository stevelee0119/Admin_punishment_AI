"""같은 질문을 세 번째로는 묻지 않는다 — 5~10단계 모든 질문(2027-01-01 사용자 결정). 가상 값만.
배경: 되풀이를 막는 _reask가 1~4단계용 칸 표만 불러 5~10단계 질문은 몇 번이고 되풀이됐다. 넘어간 질문은 나중에 말하면 받는다."""
from __future__ import annotations

import re

import pytest

from tests.flow24 import CANON, flow  # noqa: F401

LATE = [("base", s, k) for s in range(5, 11) for k in CANON["base"]["steps"][str(s)]] + [
    ("officer", 7, "approval"), ("officer", 7, "approval_reply"), ("defer", 7, "deferral_reason"), ("base", 3, "material_dates")]


@pytest.mark.parametrize("variant, step, slot", LATE)
def test_third_time_moves_on(flow, variant, step, slot):  # noqa: F811
    cid, q = flow.at(variant, step, slot)
    texts = []
    for _ in range(3):
        t = flow.say(cid, step, "음", q)
        texts.append(t.text())
        if t.next != slot:
            break
    assert t.next != slot, texts
    assert "세 번째로 같은 질문을 드리지 않을게요" in texts[-1] and "이 항목" not in texts[-1], texts[-1]
    assert all("음" != v for v in t.diff.values())


def test_vote_is_taken_after_being_skipped(flow):  # noqa: F811
    """넘어간 표결을 나중에 말하면 받는다(안내가 그렇게 말한다) — 다음 질문이 떠 있을 때도, 단계가 끝난 뒤에도."""
    for before in (["음", "음"], ["모르겠어요", "모르겠어요"]):
        cid, _ = flow.at("base", 6, "vote")
        for s in before:
            flow.say(cid, 6, s)
        t = flow.say(cid, 6, "표결은 근신 10일 3표, 견책 2표예요")
        votes = flow.case(cid)["votes"]
        assert sorted(v["fields"]["count"]["value"] if "fields" in v else v["count"] for v in votes) in ([2, 3], ["2", "3"]), (t.diff, t.text())


def test_skipped_date_is_taken_after_the_step_is_done(flow):  # noqa: F811
    cid, _ = flow.at("base", 10, "report_date")
    flow.say(cid, 10, "모르겠어요")
    t = flow.say(cid, 10, "최종 결과보고일은 2026년 12월 30일이에요")
    assert t.diff.get("case/report_date") == "2026-12-30", (t.diff, t.text())


def test_mismatched_votes_are_dropped_when_moving_on(flow):  # noqa: F811
    """출석 인원과 맞지 않는 표결은 저장하지 않은 채 넘어가고, 되묻던 상태도 남기지 않는다."""
    cid, _ = flow.at("base", 6, "vote")
    for s in ("근신 10일 2표요", "음", "음"):
        t = flow.say(cid, 6, s)
    assert t.next == "decision_result" and not flow.case(cid)["votes"]


def test_unknown_place_keeps_known_values(flow):  # noqa: F811
    """위원회 장소를 모른다는 답이 이미 적은 개최 일시나 비위 장소를 지우지 않는다."""
    for said in ("장소는 모르겠어요", "모르겠어요"):
        cid, _ = flow.at("base", 5, "hearing")
        flow.say(cid, 5, "2026년 12월 15일 14시예요")
        t = flow.say(cid, 5, said)
        assert t.diff == {"case/hearing_place": "<모름>"}, (said, t.diff)
        assert t.next == "directions"


def test_place_label_answers_the_asked_place(flow):  # noqa: F811
    cid, _ = flow.at("base", 5, "hearing")
    flow.say(cid, 5, "2026년 12월 15일 14시예요")
    t = flow.say(cid, 5, "장소는 대대 회의실이에요")
    assert t.diff == {"case/hearing_place": "대대 회의실"}, t.diff


def test_confirmed_without_decision_does_not_loop(flow):  # noqa: F811
    """의결 결과를 모르는 채 '확인'이면 처분을 한 번 묻고, 모른다고 하면 넘어간다."""
    cid, _ = flow.at("base", 6, "decision_result")
    flow.say(cid, 6, "모르겠어요")
    flow.api.post(f"/v1/cases/{cid}/dialogue/start", {"step": 7})
    t = flow.say(cid, 7, "2026년 12월 16일에 확인했어요")
    if t.next == "final":
        t = flow.say(cid, 7, "모르겠어요")
    assert t.next != "final", (t.diff, t.text())


@pytest.mark.parametrize("step, slot, answer", [
    (6, "vote", "근신 10일 3표, 견책 2표예요"), (8, "victim_result", "원하지 않는대요"), (6, "record", "최후 진술에서 깊이 반성한다고 했어요"),
    (7, "legality", "2026년 12월 16일에 요청했어요"), (5, "members", "5명이에요")])
def test_named_question_is_taken_later_as_the_notice_says(flow, step, slot, answer):  # noqa: F811
    """말로 고치기가 되지 않는 칸은 '‘○○은 …’처럼' 말하라고 안내한다: 그대로 말하면 실제로 그 질문의 답으로 들어간다(2027-01-02 통합)."""
    cid, q = flow.at("base", step, slot)
    texts = [flow.say(cid, step, "음", q).text() for _ in range(2)]
    said = re.search(r"‘([^’]+[은는]) …’처럼", texts[-1])
    assert said, texts[-1]
    t = flow.say(cid, step, f"{said.group(1)} {answer}")
    assert t.diff, t.text()


@pytest.mark.parametrize("said, place", [
    ("장소는 본관 소회의실이고 2026년 12월 15일 14시예요", "본관 소회의실"),
    ("비위 장소는 3생활관이에요", None),  # 다른 장소를 가리킨 말은 위원회 장소가 아니다
])
def test_hearing_place_value_is_only_the_place(flow, said, place):  # noqa: F811
    t = flow.turn("base", 5, "hearing", said)
    assert t.diff.get("case/hearing_place") == place, t.diff
    # '비위 장소는 …'이라고 밝혀 말하면 그 장소를 고치고(2027-01-01 사용자 지시), 이름 없이 말한 장소는 비위 장소를 건드리지 않는다
    assert t.diff.get("act1/location") == ("3생활관" if said.startswith("비위 장소") else None)


def test_skip_notice_wording(flow):  # noqa: F811
    cid, _ = flow.at("base", 5, "committee")
    for _ in range(2):
        t = flow.say(cid, 5, "음")
    assert "징계권자(직위)’는 ‘모름’" in t.text() and "‘관할 징계위원회를 …(으)로 바꿔 줘’" in t.text(), t.text()
    cid, _ = flow.at("base", 6, "vote")
    for s in ("근신 10일 2표요", "음", "음"):
        t = flow.say(cid, 6, s)
    assert "되여쭤본 답은 적지 않았어요" in t.text() and "‘표결 결과는 …’처럼" in t.text(), t.text()


def test_partial_answers_are_not_counted_as_repeats(flow):  # noqa: F811
    """일시를 나눠 답하는 동안은 알아듣고 있는 것이다: 되풀이 안내도, 넘어가기도 없다."""
    cid, _ = flow.at("base", 5, "hearing")
    for s in ("12. 3.", "26"):
        t = flow.say(cid, 5, s)
        assert t.next == "hearing" and "같은 질문을 다시" not in t.text(), t.text()
    assert flow.say(cid, 5, "14").diff.get("case/hearing_datetime") == "2026-12-03 14:00"
