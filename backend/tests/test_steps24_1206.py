"""2~4단계 규칙 보강(2026-12-06, 새 개발 세트에서 찾은 일반 결함) — 한 턴씩 사건 전체를 전후 비교한다.

문장 목록이 아니라 꼴로 고친다. 개발 세트의 실제 문장과 같은 꼴의 다른 문장·반대 꼴 문장을 함께 둔다(가상 문장, AI 없음).
- 의무 조항: 문장 속 번호('…인 1번으로 가야 한대요')·조문 번호('…26조로 가라고 하시네요. 그걸로요')로 고른다.
  고르는 말·미루는 말을 의무 문장으로 그대로 저장하지 않는다. 사용자가 적은 규범 문장은 예전처럼 그대로 받는다.
- 아직 모른다·정하지 못했다('아직 못 정했습니다. 회신 받으면 알려 드릴게요')는 그 칸을 '모름'으로.
- 나중에 답하겠다는 말만('좀 더 볼게요')·기다려 달라는 말('잠깐만요 … 좀 꺼내 올게')은 저장하지 않고 다시 묻는다.
"""
from __future__ import annotations

import pytest

from app.dialogue.questions import step2
from app.dialogue import read_base
from tests.flow24 import flow  # noqa: F401


# ---- 의무 조항: 문장 속 번호 ----
@pytest.mark.parametrize("variant,nth,text,piece", [
    ("base", 1, "사적 제재 금지 조문인 1번으로 하겠습니다.", "제26조"),
    ("base", 1, "대대 법무담당한테 물어보니까 후임 뺨 때린 건 구타니까 무조건 사적 제재 금지인 1번으로 가야 한대요", "제26조"),
    ("multi", 2, "일번으로 하겟습니다", "제27조"),
    ("multi", 2, "토토 한 거니까 당연히 군기문란이지 1번 그대로 박음", "제27조"),
    ("multi", 2, "추천해 주신 1번 조문으로 적용할게요.", "제27조"),
    ("money", 1, "ㅇㅇ 1번 ㄱㄱ", "제23조"),
    ("money", 1, "1번청렴의무조항으루할게요", "제23조"),
    ("base", 1, "법무참모님 의견대로 ①번 넣어 주세요", "제26조"),
])
def test_duty_number_inside_a_sentence(flow, variant, nth, text, piece):  # noqa: F811
    t = flow.turn(variant, 2, "duty", text, nth)
    key = f"act{nth}/duty_basis"
    assert piece in (t.diff.get(key) or ""), (text, t.diff)
    assert set(t.diff) == {key}, t.diff


@pytest.mark.parametrize("text,want", [
    ("1번으로 할게요", {1}), ("1번 말고 2번으로 할게요", {2}), ("일번이요", {1}), ("이번에는 그냥 넘어갈게요", set()),
    ("첫 번째 일은 1번, 두 번째 일은 2번", {1, 2}), ("2번째 일 얘기인데요", set()), ("11번 버스를 탔어요", set()),
    ("이번 건은 3번 조항으로", {3}), ("1번은 아니고 2번이 맞아요", {2}),
])
def test_picks_shape(text, want):
    assert step2._picks(text) == want, text  # noqa: SLF001


# ---- 의무 조항: 문장 속 조문 번호 ----
@pytest.mark.parametrize("variant,text,piece", [
    ("base", "법무참모님이 폭행이면 26조로 가라고 하시네요. 그걸로 해주세요", "제26조"),
    ("multi", "중대장이 그냥 21조 적용하면 된다던데요, 그걸로요", "제21조"),
    ("base", "검토해 보니 기본법 제26조가 맞겠습니다", "제26조"),
])
def test_duty_citation_inside_a_sentence(flow, variant, text, piece):  # noqa: F811
    t = flow.turn(variant, 2, "duty", text)
    assert piece in (t.diff.get("act1/duty_basis") or ""), (text, t.diff)
    assert set(t.diff) == {"act1/duty_basis"}, t.diff


def test_cites_skip_rejected_and_charge_parentheses():
    assert step2._cites("26조 말고 21조로 할게요") == ["제21조"]  # noqa: SLF001
    assert step2._cites("건명은 청렴의무위반(법 제56조의2제1항제1호에 해당하는 비위)로 하겠습니다") == []  # noqa: SLF001


# ---- 의무 조항: 고르는 말·미루는 말을 의무 문장으로 저장하지 않는다 ----
@pytest.mark.parametrize("text", ["조항은 좀 더 보고요.", "그건 추천대로 해 주세요", "알아서 넣어 주시면 됩니다", "법무실에서 정해 준대요"])
def test_duty_choice_talk_is_not_stored_as_the_duty(flow, text):  # noqa: F811
    t = flow.turn("base", 2, "duty", text)
    assert "act1/duty_basis" not in t.diff, (text, t.diff)
    assert t.next == "duty"


@pytest.mark.parametrize("text", [
    "군인은 어떠한 경우에도 구타, 폭언, 가혹행위 및 집단 따돌림 등 사적 제재를 하여서는 아니 된다.",
    "군인은 상관의 직무상 명령에 복종하여야 한다",
])
def test_typed_duty_sentence_is_still_stored_as_written(flow, text):  # noqa: F811
    t = flow.turn("base", 2, "duty", text)
    assert (t.diff.get("act1/duty_basis") or "").rstrip(".") == text.rstrip("."), t.diff


@pytest.mark.parametrize("text,want", [
    ("군인은 사적 제재를 하여서는 아니 된다", True), ("직무를 성실히 수행하여야 한다", True),
    ("그걸로 할게요", False), ("추천대로 해 주세요", False), ("아직 못 정했습니다", False), ("나중에 알려 드릴게요", False),
])
def test_duty_statement_shape(text, want):
    assert step2._duty_statement(text) is want, text  # noqa: SLF001


# ---- 아직 모른다·정하지 못했다 → 그 칸 '모름' ----
@pytest.mark.parametrize("variant,step,slot,text,keys", [
    ("officer", 2, "duty", "아직 어떤 조문을 적용할지 못 정했습니다. 법무실 회신 받으면 알려 드릴게요.", ["act1/duty_basis"]),
    ("officer", 2, "duty", "어느 의무 조항을 걸어야 할지 상급부대 법무실에 질의해 놔서 아직 못 정했어요.", ["act1/duty_basis"]),
    ("officer", 2, "charge", "둘 중에 뭐가 맞는지 모르겠습니다. 법무관한테 물어보고 다시 말씀드릴게요.", ["act1/charge_category"]),
    ("base", 3, "victim_request", "신청한 건 맞는데 언제 어떻게 했는지는 인수인계를 못 받아서 모르겠어요",
     ["party1/schedule_request_date", "party1/schedule_request_method"]),
    ("officer", 4, "change", "피해자 추가 조사가 아직 안 끝나서 달라진 게 있는지 지금은 모르겠습니다.", ["case/allegation_change"]),
    ("multi", 4, "change", "아직 대상자 최종 문답서 대조가 안 끝나서 처음 보고랑 달라진 게 있는지 확정을 못 지었어요.", ["case/allegation_change"]),
    ("officer", 4, "decision", "아직 과장님 결심을 못 받아서 뭘로 건의할지 못 정했습니다. 내일 알려드릴게요.", ["case/referral_decision"]),
    ("notreq", 4, "not_required_reason", "사유는 아직 정리를 못 했어요. 중대장님 의견 받아서 나중에 넣을게요.", ["case/not_required_reason"]),
    ("notreq", 4, "not_required_reason", "불요구 사유 문구를 법무참모님이 다듬어 주시기로 해서 정확한 내용은 아직 못 받았습니다.", ["case/not_required_reason"]),
    ("officer", 4, "execution", "전역일이랑 휴가 계획은 인사과에 물어봐야 알아요. 아직 확인 못 했습니다.", ["case/execution_check"]),
    ("multi", 4, "execution", "포대 행정반에 파견이나 진료 일정 있는지 물어봐 놨는데 아직 답이 안 와서 모르겠어요.", ["case/execution_check"]),
    ("base", 4, "decision", "그건 아직 미정입니다", ["case/referral_decision"]),
])
def test_not_decided_yet_is_unknown(flow, variant, step, slot, text, keys):  # noqa: F811
    t = flow.turn(variant, step, slot, text)
    for k in keys:
        assert t.diff.get(k) in ("<모름>", "unknown"), (text, t.diff)
    extra = set(t.diff) - set(keys) - {"case/surcharge_applicable"}
    assert not extra, (text, t.diff)


# ---- 나중에 답하겠다·기다려 달라 → 저장하지 않고 다시 묻는다 ----
@pytest.mark.parametrize("variant,step,slot,text", [
    ("base", 3, "victim_request", "아 서면 신청서 어디 뒀더라… 잠시만요"),
    ("multi", 3, "materials", "잠깐만 증거요지에 쓸 서류 봉투가 캐비닛 맨 밑칸에 있어서 좀 꺼내 올게"),
    ("multi", 4, "change", "잠시만요 조사결과 보고서 초안 출력해 놓은 거 보고 대조 좀 해 볼게요"),
    ("base", 4, "execution", "잠깐만요 국방인사정보체계 열어서 김가상 상병 전역일이랑 휴가 잔여일수 좀 띄워 볼게요"),
    ("base", 2, "charge", "건명은 좀 더 볼게요"),
    ("base", 4, "decision", "과장님께 보고드리고 나서 말씀드리겠습니다"),
])
def test_wait_or_later_is_held(flow, variant, step, slot, text):  # noqa: F811
    t = flow.turn(variant, step, slot, text)
    assert t.held, (text, t.diff, t.next)


def test_materials_not_decided_stores_nothing(flow):  # noqa: F811
    """자료 목록은 '모름'을 담을 칸이 없다: 예전의 '모르겠어요'와 같이 아무것도 저장하지 않고 넘어간다(자료 이름으로 저장하지 않음)."""
    t = flow.turn("base", 3, "materials", "아직 뭘 넣을지 못 정했어요. 조사 끝나면 알려 드릴게요.")
    assert t.diff == {}, t.diff


# ---- 반대 꼴: 값·사실을 말한 답은 예전처럼 저장한다 ----
@pytest.mark.parametrize("variant,step,slot,text,key", [
    ("base", 4, "decision", "징계의결을 요구하는 것으로 건의하겠습니다", "case/referral_decision"),
    ("notreq", 4, "not_required_reason", "피해자와 합의했고 본인이 깊이 반성하고 있어 서면경고로 충분하다고 판단했습니다.", "case/not_required_reason"),
    ("base", 4, "change", "달라진 내용은 없습니다", "case/allegation_change"),
    ("base", 4, "execution", "전역 예정일이나 휴가 계획은 없습니다", "case/execution_check"),
])
def test_plain_answers_still_stored(flow, variant, step, slot, text, key):  # noqa: F811
    t = flow.turn(variant, step, slot, text)
    assert t.diff.get(key) not in (None, "<모름>"), (text, t.diff)


# ---- 감탄으로 끝난 물음도 질문 ----
@pytest.mark.parametrize("text", ["이거 꼭 넣어야 하나요 참", "징계시효가 얼마나 남았나요 ㅠㅠ"])
def test_question_with_trailing_interjection(text):
    q, rest = read_base._split_question(text)  # noqa: SLF001
    assert q and not rest, (q, rest)


@pytest.mark.parametrize("text", ["진짜 때렸어요 참", "두 번 했습니다 ㅠㅠ"])
def test_statement_with_trailing_interjection_is_not_a_question(text):
    q, rest = read_base._split_question(text)  # noqa: SLF001
    assert not q, (q, rest)
