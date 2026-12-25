"""2026-12-25 사용자 결정 '결함 5건 수정': v8 보고서 실측(docs/eval/2026-12-25-v8-실측) 중 현재 제품에서 재현된 결함.
모두 꼴로 고친다(형태소 분석기 없이). 예문은 보고서의 공개 예문에 연도만 보탠 것."""
from __future__ import annotations

from .flow24 import EV, flow  # noqa: F401


# ---- 1. 일시 뒤 이음 끝('…2시고 장소는 …')의 찌꺼기와 칸 이름이 장소 값에 붙지 않는다 ----
def test_place_after_connective_is_clean(flow):  # noqa: F811
    t = flow.turn("base", 5, "hearing", "2027년 3월 11일 오후 2시고 장소는 본관 소회의실이에요")
    assert t.diff.get("case/hearing_datetime") == "2027-03-11 14:00" and t.diff.get("case/hearing_place") == "본관 소회의실", t.diff


def test_place_after_copula_connective_variants(flow):  # noqa: F811
    for said in ("2027년 3월 11일 14시이고 곳은 본관 소회의실입니다", "2027년 3월 11일 14시이며 장소는 본관 소회의실"):
        t = flow.turn("base", 5, "hearing", said)
        assert t.diff.get("case/hearing_place") == "본관 소회의실", (said, t.diff)


def test_plain_place_answers_unchanged(flow):  # noqa: F811
    t = flow.turn("base", 5, "hearing", "2027년 3월 11일 14시 본관 소회의실")
    assert t.diff.get("case/hearing_place") == "본관 소회의실", t.diff
    t = flow.turn("base", 5, "hearing", "2027년 3월 11일 14시, 고등군사법원 회의실에서 열려요")
    assert t.diff.get("case/hearing_place") == "고등군사법원 회의실", t.diff


# ---- 2. 위원을 짚지 않고 제척·기피 대상이 없다고 한 답은 '해당 없음' ----
def test_no_recusal_with_topic_word(flow):  # noqa: F811
    for said in ("기피 대상자는 없습니다", "제척 사유 있는 위원은 없어요", "회피할 사람 없습니다"):
        t = flow.turn("base", 5, "recusal", said)
        vals = {v for k, v in t.diff.items() if k.endswith("/recusal")}
        assert vals == {"해당 없음"}, (said, t.diff)


def test_recusal_word_without_no_still_checks(flow):  # noqa: F811
    t = flow.turn("base", 5, "recusal", "기피 신청이 들어왔어요")
    vals = {v for k, v in t.diff.items() if k.endswith("/recusal")}
    assert "해당 없음" not in vals, t.diff


# ---- 3. 간접 물음절 + 확신·자신이 없다는 서술은 묻는 말이다(값으로 넣지 않는다) ----
def test_unsure_whether_is_question(flow):  # noqa: F811
    for said in ("26조가 맞는지 확신이 없네", "제26조로 해도 되는지 자신이 없어요", "1번이 맞는지 확신이 안 서네요"):
        t = flow.turn("base", 2, "duty", said)
        assert not t.diff and t.next == "duty", (said, t.diff, t.next)


def test_unknown_past_fact_is_not_question(flow):  # noqa: F811
    """지난 사실을 모른다는 말은 예전처럼 질문으로 보지 않는다."""
    from app.dialogue import intent as I
    assert not I.wonders("왜 그랬는지는 아직 모릅니다")
    assert not I.wonders("누가 때렸는지 확신이 없어요")


# ---- 4. 같은 말 안의 즉시 정정: 뒤 값을 쓴다 ----
def test_immediate_retract_uses_later_choice(flow):  # noqa: F811
    t = flow.turn("base", 2, "duty", "2번이요. 아 아니에요 1번으로 할게요")
    assert "제26조" in (t.diff.get("act1/duty_basis") or ""), t.diff


def test_immediate_retract_date(flow):  # noqa: F811
    t = flow.turn("base", 8, "disposition_date", "2026년 12월 6일이요. 아니요 2026년 12월 5일입니다")
    assert t.diff.get("case/disposition_date") == "2026-12-05", t.diff


def test_no_alone_is_not_retract(flow):  # noqa: F811
    """'아니요'로 시작하는 한 문장 답·부정 답은 정정이 아니다."""
    t = flow.turn("base", 4, "change", "아니요. 달라진 것 없습니다")
    assert t.diff.get("case/allegation_change") == "none", t.diff


# ---- 5. 앞서 답한 일시의 일부만 고쳐 말하기: 나머지는 그대로 ----
def test_time_only_change_keeps_date(flow):  # noqa: F811
    t = flow.turn("base", 5, "directions", "시간은 15시로 바뀌었습니다")
    assert t.diff.get("case/hearing_datetime") == "2026-12-15 15:00" and "case/hearing_directions" not in t.diff, t.diff
    assert t.next == "directions", t.next


def test_date_only_change_keeps_time(flow):  # noqa: F811
    t = flow.turn("base", 5, "directions", "위원회 날짜는 12월 16일로 변경됐어요")
    assert t.diff.get("case/hearing_datetime") == "2026-12-16 14:00", t.diff


def test_date_change_without_target_is_not_guessed(flow):  # noqa: F811
    """이 단계에 날짜 칸이 둘(의결요구일·개최 일시)인데 어느 것인지 말하지 않으면 바꾸지 않는다(찾아오는 방법으로도 넣지 않음)."""
    t = flow.turn("base", 5, "directions", "날짜는 12월 16일로 변경됐어요")
    assert not t.diff, t.diff


def test_look_again_is_not_a_retraction():
    """둘째 문장이 '다시 …'로 시작해도 다시 말한다는 뜻이 아니면 앞 답을 버리지 않는다(전체 시험에서 찾은 퇴보: '진술서요. 다시 볼게요')."""
    from app.dialogue import shape as SH  # noqa: PLC0415
    assert SH.retract("진술서요. 다시 볼게요") is None
    assert SH.retract("CCTV 영상입니다. 다시 확인해 볼게요") is None
    assert SH.retract("14시요. 다시 말씀드리면 15시입니다") == "15시입니다"
