"""마디 해석기(칸 계약 1단계, 2026-12-10): 코드가 말을 마디로 나누고 AI는 마디마다 칸 번호만 고른다. 가상 값만."""
from __future__ import annotations

from app.dialogue import clause as CL
from app.dialogue import interpret as R
from tests.flow24 import EV, flow  # noqa: F401
from tests.test_wide_1208 import turn

TS = [R.Target(1, "now", "무엇을 건의할까요?", "decision"),
      R.Target(2, "next", "이유를 알려 주세요.", "not_required_reason")]


def test_split_spans_are_verbatim_and_short_tails_merge():
    text = "불요구로 건의하고, 사유는 초범이라서요. 네."
    spans = CL.split(text)
    assert len(spans) >= 2
    for a, b in spans:
        assert text[a:b] and text[a:b] in text
    assert text[spans[-1][0]:spans[-1][1]].rstrip().endswith("네.")  # 짧은 덧말은 앞 마디에 붙음
    assert CL.split("   ") == []


def test_mark_accepts_known_numbers_and_words_only():
    assert CL.mark({"label": "2"}, TS) == "2"
    assert CL.mark({"label": 1}, TS) == "1"
    assert CL.mark({"label": ["1"]}, TS) == "1"
    assert CL.mark({"label": "묻기"}, TS) == R.ASK
    assert CL.mark({"label": "기타"}, TS) == R.CHAT
    assert CL.mark({"label": "모름"}, TS) == R.UNK
    assert CL.mark({"label": "7"}, TS) is None
    assert CL.mark({"label": None}, TS) is None
    assert CL.mark({"x": "1"}, TS) is None
    assert CL.mark("1", TS) is None


def test_join_merges_neighbours_with_the_same_mark():
    text = "불요구로 건의합니다. 사유는 초범이고 합의도 했어요"
    spans = [(0, 11), (12, 20), (21, len(text))]
    rd = CL.join(text, spans, ["1", "2", "2"], TS)
    assert [p.to for p in rd.parts] == ["1", "2"]
    assert rd.parts[1].quote == text[12:].strip() and rd.parts[1].target is TS[1]


def test_read_with_one_call_per_clause_and_gives_up_on_bad_label():
    text = "불요구로 건의하고, 사유는 초범이라서요"
    calls = []

    def fake(system, user, schema, n):
        calls.append(user)
        return {"label": "2" if "사유" in user.rsplit("[판단할 마디]", 1)[1] else "1"}
    rd = CL.read_with(fake, text, TS)
    assert len(calls) == len(CL.split(text)) == 2
    assert all(u.startswith("[칸 목록]") for u in calls)
    assert [p.to for p in rd.parts] == ["1", "2"]
    assert CL.read_with(lambda *a: {"label": "9"}, text, TS) is None

    def boom(*a):
        raise RuntimeError
    assert CL.read_with(boom, text, TS) is None
    assert CL.read_with(fake, text, []) is None


def _contract(labels):
    """labels: [(칸 key 또는 Q/X/U, 구절)] — 칸 계약 모드 reader(엔진은 .contract로 칸 목록을 넓힌다)."""
    seen = []

    def f(text, targets, turns):
        seen.append(targets)
        parts = []
        for key, quote in labels:
            no = key if key in ("Q", "X", "U") else next((str(t.no) for t in targets if t.key == key), None)
            if no:
                parts.append({"to": no, "quote": quote})
        return R.parse({"parts": parts, "keywords": []}, text, targets)
    f.contract = True
    f.seen = seen
    return f


def test_contract_shows_branch_questions_with_their_condition(flow):  # noqa: F811
    rd = _contract([])
    turn(flow, "base", 4, "decision", "그건 잘 모르겠고 나중에 다시 말씀드릴게요 아무튼", rd)
    nexts = {t.key: t.cond for t in rd.seen[0] if t.kind == "next"}
    assert nexts.get("not_required_reason") and nexts.get("violation")


def test_contract_branch_answer_is_kept_only_when_its_condition_holds(flow):  # noqa: F811
    text = "징계의결불요구로 건의할게요, 사유는 초범이고 피해자와 합의한 점입니다"
    diff, _ = turn(flow, "base", 4, "decision", text,
                   _contract([("decision", "징계의결불요구로 건의할게요"), ("not_required_reason", "사유는 초범이고 피해자와 합의한 점입니다")]))
    assert diff.get("case/referral_decision") == "not_required"
    assert "초범" in (diff.get("case/not_required_reason") or ""), diff
    text = "징계의결요구로 건의할게요, 사유는 초범이고 피해자와 합의한 점입니다"
    diff, _ = turn(flow, "base", 4, "decision", text,
                   _contract([("decision", "징계의결요구로 건의할게요"), ("not_required_reason", "사유는 초범이고 피해자와 합의한 점입니다")]))
    assert diff.get("case/referral_decision") == "request"
    assert "case/not_required_reason" not in diff, diff


def test_contract_lists_answered_questions_without_a_fix_cue(flow):  # noqa: F811
    rd = _contract([])
    turn(flow, "base", 3, "victim_prefs", "그건 잘 모르겠고 나중에 다시 말씀드릴게요 아무튼", rd)
    assert any(t.kind == "prev" for t in rd.seen[0])
    plain = []

    def f(text, targets, turns):
        plain.append(targets)
        return R.Reading()
    turn(flow, "base", 3, "victim_prefs", "그건 잘 모르겠고 나중에 다시 말씀드릴게요 아무튼", f)
    assert not any(t.kind == "prev" for t in plain[0])  # 예전 방식은 고쳐 말하는 표지가 있을 때만
