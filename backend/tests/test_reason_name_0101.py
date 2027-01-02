"""'이유는 …·사유는 …'이라고만 부른 말(2027-01-01 사용자 요청).

이름만으로는 비위 동기인지 의결불요구 사유인지 가릴 수 없다. 4단계 건의 질문에서 비위 동기를 고쳐 말한 것이 의결불요구 사유로,
형사처벌·집행 여건 질문에서는 '안 했다'가 '없음·이상 없음'으로 저장되던 결함. 가리킬 수 있는 항목이 둘이면 묻고, 하나면 확인하고 고친다."""
from __future__ import annotations

import pytest

from .flow24 import EV, flow  # noqa: F401

SAID = "이유는 청소를 안 했다는 이유였어요"
NEW = "청소를 안 했다는 이유로"


def more(flow, t, step, text):
    b = EV.flatten(flow.api.get(f"/v1/cases/{t.cid}"))
    ms = EV._say(flow.api, t.cid, step, text)
    a = EV.flatten(flow.api.get(f"/v1/cases/{t.cid}"))
    return {k: a.get(k) for k in {*a, *b} if a.get(k) != b.get(k)}, ms


@pytest.mark.parametrize("said", [SAID, "사유는 청소를 안 해서였습니다"])
def test_undecided_recommendation_asks_which_reason(flow, said):
    t = flow.turn("base", 4, "decision", said)
    assert not t.diff and t.next == "amend"
    assert "경위·이유" in t.text() and "의결불요구 사유" in t.text() and "아직 적지 않음" in t.text()


def test_reason_after_another_remark_is_asked_too(flow):
    """답이 아닌 말이 앞에 있어도 저장하지 않고 어느 것인지 묻는다. 번호로 고르면 그것만 바뀐다."""
    t = flow.turn("base", 4, "decision", "잠시만요. 이유는 청소를 안 해서예요")
    assert not t.diff and "경위·이유" in t.text() and "의결불요구 사유" in t.text()
    d, _ms = more(flow, t, 4, "1번")
    assert "청소" in d["act1/circumstance"] and "case/not_required_reason" not in d


def test_choosing_the_motive_fixes_the_act(flow):
    t = flow.turn("base", 4, "decision", SAID)
    d, ms = more(flow, t, 4, "1번")
    assert d["act1/circumstance"] == NEW and "case/not_required_reason" not in d
    assert EV._last_question(ms)["slot"] == "decision"


def test_choosing_the_recommendation_reason_keeps_the_act(flow):
    t = flow.turn("base", 4, "decision", "사유는 피해자와 합의하고 반성하고 있어서요")
    d, ms = more(flow, t, 4, "의결불요구 사유요")
    assert "합의" in d["case/not_required_reason"] and "act1/circumstance" not in d and not d["case/not_required_reason"].endswith("요함")
    assert EV._last_question(ms)["slot"] == "decision"


@pytest.mark.parametrize(("step", "slot"), [(3, "materials"), (4, "violation"), (4, "execution"), (5, "referral_date"), (5, "recusal"), (5, "victim_notice"),
                                            (7, "legality"), (9, "order_date"), (1, "more_acts"), (1, "notice")])
def test_reason_is_not_an_answer_to_another_question(flow, step, slot):
    """'안 했다'가 '없음'으로, 말 전체가 자료 이름·둘째 비위사실로 저장되지 않는다. 적힌 동기와 새 동기를 보이고 확인받는다."""
    t = flow.turn("base", step, slot, SAID)
    assert not t.diff and t.next == "amend" and "말을 안 들었다" in t.text() and "청소를 안 했다" in t.text()
    d, ms = more(flow, t, step, "네")
    assert d["act1/circumstance"] == NEW and EV._last_question(ms)["slot"] == slot


@pytest.mark.parametrize("no", ["아니요", "아니에요", "아뇨, 그대로 두세요"])
def test_saying_no_changes_nothing_and_returns_to_the_question(flow, no):
    """확인 물음의 '아니요'는 원래 질문의 답이 아니다(형사처벌 질문이면 '없음'으로 저장될 뻔한 말)."""
    t = flow.turn("base", 4, "violation", SAID)
    d, ms = more(flow, t, 4, no)
    assert not d and EV._last_question(ms)["slot"] == "violation"


@pytest.mark.parametrize(("path", "step", "slot", "first", "said"), [
    ("base", 5, "recusal", "인사과장은 좀 애매해요", "이유는 피해자의 친척이라서요"),
    ("base", 7, "legality", None, "사유는 군기교육이 아니라 해당 없어요"),
    ("base", 2, "duty", None, "1번이요. 이유는 지시를 어겨서요"),
    ("base", 1, "more_acts", None, "이유도 없이 후임을 때렸어요"),
    ("base", 7, "final", None, "확인입니다. 사유는 의결이 적정해서요"),
])
def test_reason_that_belongs_to_the_question_stays(flow, path, step, slot, first, said):
    """지금 질문의 사유이거나 이름이 아닌 말: 비위 동기를 고칠지 묻지 않는다."""
    t = flow.turn(path, step, slot, first or said)
    if first:
        t = flow.say(t.cid, step, said, t.asked)
    assert "경위·이유에는 지금" not in t.text() and "act1/circumstance" not in t.diff
    assert t.diff or t.next != slot  # 저장했거나 그 질문을 마치고 넘어간다


def test_old_motive_said_is_fixed_at_once(flow):
    for slot in ("decision", "execution"):
        t = flow.turn("base", 4, slot, "이유가 말을 안 들어서가 아니라 청소를 안 해서였어요")
        assert "청소" in t.diff["act1/circumstance"] and "case/not_required_reason" not in t.diff and "case/execution_check" not in t.diff


@pytest.mark.parametrize(("path", "step", "slot", "said", "key", "want"), [
    ("notreq", 4, "not_required_reason", "이유는 피해자와 원만히 합의한 점입니다.", "case/not_required_reason", "피해자와 원만히 합의한 점"),
    ("notreq", 4, "not_required_reason", "사유는 피해자와 합의했고 초범이라서요", "case/not_required_reason", "피해자와 합의했고 초범이라서임"),
    ("notreq", 4, "not_required_reason", "사유는 피해자와 합의했고, 초범이라서요.", "case/not_required_reason", "피해자와 합의했고, 초범이라서임"),
    ("defer", 7, "deferral_reason", "사유는 표창 공적이 있어서입니다.", "case/deferral_reason", "표창 공적이 있어서"),
    ("base", 1, "circumstance", SAID, "act1/circumstance", "청소를 안 했다는 이유"),
])
def test_reason_question_drops_the_label(flow, path, step, slot, said, key, want):
    """지금 질문이 사유를 묻는 것이면 그 답이다. '이유는'이라는 이름은 값에 남기지 않는다(문서에 그대로 들어간다)."""
    v = flow.turn(path, step, slot, said).diff[key]
    assert v.startswith(want) and "이유는" not in v and "사유는" not in v


@pytest.mark.parametrize(("said", "want"), [
    ("청소를 안 했다는 이유로", NEW), ("청소를 안 했다는 이유로 그랬대", NEW), ("청소를 안 했다는 이유였어요", NEW), ("청소를 안 해서였어요", NEW),
    ("청소를 안 했기 때문에 때렸대요", "청소를 안 했기 때문에"), ("생활관에서였어요", "생활관에서"), ("화가 났기 때문에 그랬대", "화가 났기 때문에"),
])
def test_motive_keeps_what_was_said(said, want):
    """'…했다는 이유로'의 '했다는'을 전하는 말끝으로 보고 지워 '청소를 안'만 남던 결함."""
    from app.dialogue import style as ST
    assert ST.motive(said) == want


@pytest.mark.parametrize(("said", "want"), [
    ("피해자와 합의해서요", "피해자와 합의해서임"), ("깊이 반성하고 있어서요", "깊이 반성하고 있어서임"), ("초범이기 때문에요", "초범이기 때문임"),
    ("피해자 A 진술서요", "피해자 A 진술서"), ("징계처분서예요", "징계처분서임"),
])
def test_reason_ending_is_closed_as_a_record(said, want):
    """프로그램이 보기로 든 답('…반성하고 있어서요')이 '…있어서요함'으로 사유서·결정서에 들어가던 결함."""
    from app.dialogue import engine_text
    assert engine_text.formal(said) == want


@pytest.mark.parametrize(("said", "want"), [
    ("불요구로 건의하고요, 이유는 피해자 처벌불원서가 있어서예요", {"case/referral_decision": "not_required"}),
    ("징계의결요구로 건의합니다. 사유는 피해가 커서요.", {"case/referral_decision": "request"}),
])
def test_reason_of_the_same_answer_stays(flow, said, want):
    """건의와 함께 말한 사유는 그 건의의 사유다: 비위 동기로 보지 않는다."""
    t = flow.turn("notreq" if "불요구" in said else "base", 4, "decision", said)
    assert "act1/circumstance" not in t.diff and t.next != "amend" and all(t.diff[k] == v for k, v in want.items())


@pytest.mark.parametrize("said", ["이유는 아직 모르겠어요", "사유는 뭐라고 적나요", "이유는 안 적어도 되나요"])
def test_unknown_or_question_is_not_a_fix(flow, said):
    t = flow.turn("base", 4, "decision", said)
    assert "act1/circumstance" not in t.diff and "case/not_required_reason" not in t.diff
