"""직접 고친 혐의사실 문장과 사건 정보 맞추기(2027-01-01 논문 기반 구조검토에서 재현한 결함 ①, 사용자 결정 '옛 값을 찾아 바꾸는 안').

혐의사실 문장을 한글이나 말로 직접 고친 뒤 사실을 고쳐 말하면, 문장 속 옛 값을 찾아 함께 바꾼다. 찾지 못하면 문장은 두고 묻는다.
"""
from __future__ import annotations

import pytest

from app.dialogue import directedit as DE
from tests.flow24 import flow  # noqa: F401
from tests.test_hangul_import_1212 import _open, _rewrite, _sentence, _sync


def _edited(flow, old, new, slot="change"):
    """한글에서 혐의사실 문장의 old를 new로 고쳐 저장한 사건."""
    cid, _q = flow.at("base", 4, slot)
    o = _open(flow, cid, "D09A")
    _rewrite(o["path"], old, new)
    assert _sync(flow, cid)["applied"]
    return cid


def _act(flow, cid):
    return {k: v.get("value") for k, v in flow.case(cid)["acts"][0]["fields"].items()}


def test_date_said_later_reaches_the_directly_edited_sentence(flow):
    cid = _edited(flow, "손바닥으로", "주먹으로")
    t = flow.say(cid, 4, "날짜가 11월 3일이 아니라 11월 5일이에요")
    f = _act(flow, cid)
    assert f["date_exact"] == "2026-11-05"
    assert "2026. 11. 5. 21:30경" in f["act_sentence"] and "2026. 11. 3." not in f["act_sentence"]
    assert "주먹으로" in f["act_sentence"]  # 직접 고친 글은 그대로
    assert "2026. 11. 5. 21:30경" in _sentence(flow, cid)
    assert t.next != "sentence_gap"


def test_time_and_place_together(flow):
    cid = _edited(flow, "손바닥으로", "주먹으로")
    flow.say(cid, 4, "시각은 21시 30분이 아니라 22시 10분이고 장소는 2생활관이 아니라 3생활관이에요")
    s = _act(flow, cid)["act_sentence"]
    assert "22:10경 3생활관에서" in s and "주먹으로" in s


def test_undo_puts_back_both(flow):
    cid = _edited(flow, "손바닥으로", "주먹으로")
    before = _act(flow, cid)
    flow.say(cid, 4, "날짜가 11월 3일이 아니라 11월 5일이에요")
    flow.say(cid, 4, "취소해 주세요")
    after = _act(flow, cid)
    assert after["date_exact"] == before["date_exact"] and after["act_sentence"] == before["act_sentence"]


REWORDED = ("뺨을 손바닥으로 2회 때려", "얼굴을 수차례 가격하여")


def _gap(flow):
    cid = _edited(flow, *REWORDED)
    t = flow.say(cid, 4, "횟수가 2회가 아니라 3회예요")
    assert "수차례 가격하여" in _act(flow, cid)["act_sentence"]  # 못 찾으면 문장은 건드리지 않는다
    assert t.next == "sentence_gap" and "3회" in t.text()
    return cid


def test_value_not_found_in_the_sentence_is_asked(flow):
    _gap(flow)


def test_gap_keep(flow):
    cid = _gap(flow)
    t = flow.say(cid, 4, "1번")
    assert "수차례 가격하여" in _act(flow, cid)["act_sentence"] and set(t.diff) <= {"act1/sentence_from"} and t.next == "decision"


def test_gap_use_program_sentence(flow):
    cid = _gap(flow)
    t = flow.say(cid, 4, "2")
    assert not _act(flow, cid).get("act_sentence") and "3회" in _sentence(flow, cid) and t.next == "decision"


def test_gap_new_sentence(flow):
    cid = _gap(flow)
    flow.say(cid, 4, "징계혐의자는 2026. 11. 3. 21:30경 2생활관에서 피해자 A(후임 일병)의 얼굴을 3회 가격하여 폭행하였다.")
    assert "얼굴을 3회 가격하여 폭행하였다" in _sentence(flow, cid)


def test_gap_other_answer_is_read_as_usual(flow):
    cid = _gap(flow)
    t = flow.say(cid, 4, "징계의결요구로 할게요")
    assert t.diff.get("case/referral_decision") == "request" and "수차례 가격하여" in _act(flow, cid)["act_sentence"]


def test_sentence_without_direct_edit_is_left_to_the_program(flow):
    cid, _q = flow.at("base", 4, "change")
    t = flow.say(cid, 4, "날짜가 11월 3일이 아니라 11월 5일이에요")
    assert "act1/act_sentence" not in t.diff and "2026. 11. 5." in _sentence(flow, cid)


@pytest.mark.parametrize("old,new,sent,out", [
    ("징계혐의자는 2026. 11. 3. 21:30경 때렸다.", "징계혐의자는 2026. 11. 5. 21:30경 때렸다.", "징계혐의자는 2026년 11월 3일 21:30경 가격하였다.", "징계혐의자는 2026년 11월 5일 21:30경 가격하였다."),
    ("징계혐의자는 2회 때렸다.", "징계혐의자는 3회 때렸다.", "징계혐의자는 12회 중 2회를 가격하였다.", "징계혐의자는 12회 중 3회를 가격하였다."),
    ("징계혐의자는 손바닥으로 때렸다.", "징계혐의자는 주먹으로 때렸다.", "징계혐의자는 손바닥을 휘둘렀다.", "징계혐의자는 주먹을 휘둘렀다."),
])
def test_resync_finds_the_same_value_in_other_words(old, new, sent, out):
    got, left = DE.resync(sent, old, new)
    assert got == out and not left


@pytest.mark.parametrize("old,new,sent", [
    ("징계혐의자는 2회 때렸다.", "징계혐의자는 3회 때렸다.", "징계혐의자는 2회 밀치고 2회 때렸다."),  # 어느 것인지 모름
    ("징계혐의자는 2회 때렸다.", "징계혐의자는 3회 때렸다.", "징계혐의자는 수차례 때렸다."),
])
def test_resync_leaves_what_it_cannot_place(old, new, sent):
    got, left = DE.resync(sent, old, new)
    assert got == sent and left == [("2회", "3회")]


def test_same_date_in_two_places_is_not_guessed():
    """옛 값이 두 곳이면 날짜라도 임의로 바꾸지 않고 묻는다(2027-01-01 사용자 결정)."""
    was = "징계혐의자는 2026. 11. 3. 밀치고 2026. 11. 3. 밤에 다시 때렸다."
    got, left = DE.resync(was, "징계혐의자는 2026. 11. 3. 때렸다.", "징계혐의자는 2026. 11. 5. 때렸다.")
    assert got == was and left == [("2026. 11. 3.", "2026. 11. 5.")]


def test_resync_skips_what_the_sentence_already_says():
    assert DE.resync("징계혐의자는 3회 때렸다.", "징계혐의자는 2회 때렸다.", "징계혐의자는 3회 때렸다.") == ("징계혐의자는 3회 때렸다.", [])


def test_resync_does_not_change_a_second_same_value_when_the_right_one_is_already_changed():
    """말한 구절을 이미 바꾼 문장('2회 밀치고 3회 때렸다')의 다른 '2회'는 건드리지 않는다."""
    was, now = "징계혐의자는 2회 밀치고 2회 때렸다.", "징계혐의자는 2회 밀치고 3회 때렸다."
    assert DE.resync(now, was, now, before=was) == (now, [])


def test_ai_reads_the_directly_edited_sentence(flow):
    """4단계 '달라진 점'을 읽는 AI에게는 문서에 쓰이는(직접 고친) 글을 보인다."""
    from app.dialogue import change as CH
    cid = _edited(flow, *REWORDED)
    assert "얼굴을 수차례 가격하여" in CH.record_lines(flow.case(cid)["acts"])


@pytest.mark.parametrize("text", ["장소를 3생활관으로 바꿔 줘", "장소를 3생활관으로 고쳐 줄래요?", "장소를 3생활관으로 바꿔줘"])
def test_spaced_request_ending_is_not_left_as_an_answer(flow, text):
    t = flow.turn("base", 4, "decision", text)
    assert t.diff.get("act1/location") == "3생활관" and "찾지 못해" not in t.text()


def test_count_fix_changes_the_count_in_the_act(flow):
    """'2회 때려'가 적힌 일의 횟수를 고쳐 달라면 그 횟수를 바꾼다('총 3회에 걸쳐 … 2회 때려'처럼 덧붙이지 않는다)."""
    t = flow.turn("base", 4, "decision", "횟수를 3회로 바꿔 줘")
    s = _sentence(flow, t.cid)
    assert "3회 때려" in s and "2회" not in s and "걸쳐" not in s


def test_ai_fixing_the_sentence_also_fixes_the_record(flow, monkeypatch):
    """AI가 직접 고친 문장의 구절('수차례')만 바꿔도, 규칙이 읽은 사건 기록의 옛 값('2회')을 함께 고친다(실제 모델로 찾음)."""
    from app.dialogue import change as CG, engine as E
    cid = _edited(flow, *REWORDED)
    orig = E.handle
    raw = {"판단": "고침", "고칠것": [{"일": 1, "원래": "수차례", "새": "3회"}]}
    monkeypatch.setattr(E, "handle", lambda *a, **k: orig(*a, **{**k, "changer": lambda acts, said: CG.check(acts, raw, said)}))
    flow.say(cid, 4, "횟수가 2회가 아니라 3회예요")
    f = _act(flow, cid)
    assert "얼굴을 3회 가격하여" in f["act_sentence"] and "3회" in f["content"] and "2회" not in f["content"]


def test_skipping_a_question_keeps_the_edited_sentence(flow):  # noqa: F811
    """같은 질문을 되풀이해 '모름'으로 넘어가도 담당자가 직접 고친 혐의사실 문장은 그대로 남는다(통합 확인 3, 2027-01-02)."""
    cid = _edited(flow, "손바닥으로", "주먹으로", slot="violation")
    was = _act(flow, cid)["act_sentence"]
    nexts = [flow.say(cid, 4, "음").next for _ in range(3)]
    assert "violation" in nexts and nexts[-1] != "violation", nexts  # 되풀이하다가 넘어갔다
    assert "주먹으로" in was and _act(flow, cid)["act_sentence"] == was
