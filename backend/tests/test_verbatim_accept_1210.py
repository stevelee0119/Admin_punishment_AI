"""말을 그대로 받는 칸의 적극 수용 조건(칸 계약 D4, 2026-12-10).

AI(마디 해석기·말 해석기)가 지금 질문의 답으로 표시해도, 그 칸의 답다운 꼴이 아니면 저장하지 않는다.
- 의무 근거: 규범 문장(…하여야 한다·…아니 된다, 높임 '…해야 합니다' 포함)·의무·법령 조문을 말한 글만. 지난 일 서술('…이었습니다')·
  말하는 사람이 할 일('고쳐야 돼요')·맨 명사는 아니다.
- 자료 목록: 확인을 구하거나 묻는 끝맺음('…건 아니죠', '…나요?')의 문장은 자료 이름이 아니다.
- 불요구 사유: 말끝을 흐린 혼잣말('이유라..')은 사유가 아니다.
- 모름: '아직 못 골랐다·판단이 안 선다'도 정하지 못했다는 꼴이고, '의견 듣고 적을게요'는 미루는 말이다.
가상 값만. 개발 세트 사례(W2-010·W3-036·W4-039·W4-040·W2-011)와 같은 꼴의 다른 문장을 함께 둔다.
"""
from __future__ import annotations

import pytest

from app.dialogue import shape as SH
from app.dialogue import engine_slots
from app.dialogue.questions import step2
from tests.flow24 import EV, flow  # noqa: F401
from tests.test_wide_1208 import reader_of, turn


@pytest.mark.parametrize("t", ["아직 조문을 못 골랐습니다.", "어느 건명으로 할지 아직 선택을 못 했어요",
                               "어느 조항이 맞는지 아직 판단이 안 섭니다.", "결론이 아직 안 났습니다"])
def test_not_chosen_yet_is_undecided(t):
    assert SH.undecided(t)


@pytest.mark.parametrize("t", ["피해자를 때린 적은 없다고 판단했습니다", "1번으로 골랐어요", "형사처벌은 받지 않았습니다"])
def test_facts_are_not_undecided(t):
    assert not SH.undecided(t)


@pytest.mark.parametrize("t", ["중대장님 의견 듣고 적을게요.", "법무관에게 여쭙고 정할게요", "회신 받고 알려 드릴게요"])
def test_will_answer_after_asking_is_deferring(t):
    assert SH.defers(t)


@pytest.mark.parametrize("t", ["군인은 직무를 성실히 수행하여야 한다.", "군인은 상관의 명령에 복종해야 합니다",
                               "군인은 품위를 손상하는 행위를 하여서는 아니 된다", "기본법 제25조 성실 의무 위반입니다"])
def test_duty_statement_accepts_norms(t):
    assert step2._duty_statement(t)


@pytest.mark.parametrize("t", ["그 전에 발생일부터 고쳐야 돼요. 11월 20일이 아니라 2026년 11월 19일이었습니다.",
                               "피해자가 그때 3생활관에 있었습니다", "직권남용"])
def test_duty_statement_rejects_non_norms(t):
    assert not step2._duty_statement(t)


@pytest.mark.parametrize("t", ["증거요지에 피해자 진술서를 넣으면 피해자 실명이 그대로 나가는 건 아니죠",
                               "목격자 진술서도 증거요지에 넣어야 하나요?", "CCTV 영상은 증거로 쓸 수 있는 거죠"])
def test_material_rejects_questions(t):
    assert engine_slots._not_material_sentence(t)


@pytest.mark.parametrize("t", ["피해자 진술서랑 CCTV 영상입니다", "목격자 진술서와 당직 근무일지예요"])
def test_material_keeps_lists(t):
    assert not engine_slots._not_material_sentence(t)


def test_now_marked_question_is_not_a_material(flow):  # noqa: F811
    text = "증거요지에 피해자 진술서를 넣으면 피해자 실명이 그대로 나가는 건 아니죠"
    diff, _ = turn(flow, "officer", 3, "materials", text, reader_of([("now", text)]))
    assert not any(k.startswith("material") for k in diff), diff


def test_trailing_reason_fragment_is_not_stored(flow):  # noqa: F811
    text = "이유라.. 잠시만요, 메모해 둔 게 있는데 찾아볼게요"
    diff, _ = turn(flow, "notreq", 4, "not_required_reason", text,
                   reader_of([("now", "이유라.."), ("X", "잠시만요, 메모해 둔 게 있는데 찾아볼게요")]))
    assert "case/not_required_reason" not in diff, diff


def test_undecided_reason_with_plan_is_unknown_even_if_ai_says_answer(flow):  # noqa: F811
    text = "사유 문구는 아직 못 정했습니다. 중대장님 의견 듣고 적을게요."
    diff, _ = turn(flow, "notreq", 4, "not_required_reason", text, reader_of([("now", text)]))
    assert diff.get("case/not_required_reason") == "<모름>", diff


def test_plain_reason_still_stored(flow):  # noqa: F811
    text = "피해자와 원만히 합의하였고 초범인 점을 고려하였습니다"
    diff, _ = turn(flow, "notreq", 4, "not_required_reason", text, reader_of([("now", text)]))
    assert diff.get("case/not_required_reason", "").startswith("피해자와 원만히")


def test_date_fix_is_not_a_duty(flow):  # noqa: F811
    text = "아 잠시만요, 그 전에 발생일부터 고쳐야 돼요. 11월 20일이 아니라 2026년 11월 19일이었습니다."
    diff, _ = turn(flow, "officer", 2, "duty", text,
                   reader_of([("X", "아 잠시만요"), ("now", "그 전에 발생일부터 고쳐야 돼요. 11월 20일이 아니라 2026년 11월 19일이었습니다.")]))
    assert "act1/duty_basis" not in diff, diff


def test_not_chosen_duty_is_unknown(flow):  # noqa: F811
    text = "아직 조문을 못 골랐습니다. 감찰 쪽 의견을 받아야 해서 지금은 모르겠어요"
    diff, _ = turn(flow, "officer", 2, "duty", text, reader_of([("now", "아직 조문을 못 골랐습니다."), ("U", "감찰 쪽 의견을 받아야 해서 지금은 모르겠어요")]))
    assert diff.get("act1/duty_basis") == "<모름>", diff


def test_question_shaped_material_answer_is_confirmed_even_without_ai(flow):  # noqa: F811
    """묻는 꼴뿐인 자료 답은 AI가 없어도 저장하지 않고 '답으로 적을까요?'로 되묻는다(예전에는 그대로 자료로 저장)."""
    from tests.test_dissent_1209 import _asks
    text = "CCTV 영상은 증거로 쓸 수 있는 거죠"
    diff, msgs = turn(flow, "base", 3, "materials", text, None)
    assert not any(k.startswith("material") for k in diff), diff
    assert _asks(msgs)[-1]["payload"]["slot"] == "confirm_answer"
    # 목록을 내밀며 맞는지 묻는 말은 예전처럼 자료다
    diff, _m = turn(flow, "base", 3, "materials", "진술서, 계좌 내역 이 정도 넣으면 되겠죠", None)
    assert any(k.startswith("material") for k in diff), diff
