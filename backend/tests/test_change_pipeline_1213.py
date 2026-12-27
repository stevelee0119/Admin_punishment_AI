"""4단계 '달라진 점' 처리 구조(2026-12-13): AI가 먼저 읽고 규칙 결과는 후보 — 낱말 목록은 AI가 없을 때만.
가짜 AI(정해 둔 판단)를 프로그램 경로에 끼워 구조만 고정한다(실제 모델 실측은 eval_dialogue)."""
from tests.flow24 import flow  # noqa: F401
from app.dialogue import engine as E, change as CG
from app.dialogue import change_check


def _with_ai(monkeypatch, raw_of):
    orig = E.handle
    monkeypatch.setattr(E, "handle", lambda *a, **k: orig(*a, **{**k, "changer": lambda acts, said: change_check.check(acts, raw_of(said), said)}))


def test_ai_kinds_replace_word_lists(flow, monkeypatch):  # noqa: F811
    kinds = {"A": "확인중", "B": "보류", "C": "모름"}
    _with_ai(monkeypatch, lambda said: {"판단": kinds[said[0]], "고칠것": [], "물음": ""})
    cid, _q = flow.at("base", 4, "change")
    t = flow.say(cid, 4, "A 목격자 말이 엇갈려서 횟수는 확인하는 중입니다")
    assert not t.diff and "아직 확인되지 않은 내용" in t.text()
    t = flow.say(cid, 4, "B 회의 끝나고 정리해서 말씀드릴게요")
    assert not t.diff and "확인하시고 알려 주세요" in t.text()
    t = flow.say(cid, 4, "C 피해자 추가 조사가 남아서 달라진 게 있는지 모르겠어요")
    assert t.diff.get("case/allegation_change") in ("<모름>", "unknown"), t.diff


def test_partial_rule_reading_is_not_saved_when_ai_could_not_place_it(flow, monkeypatch):  # noqa: F811
    _with_ai(monkeypatch, lambda said: {"판단": "불명", "고칠것": [], "물음": ""})
    cid, _q = flow.at("multi", 4, "change")
    t = flow.say(cid, 4, "시작은 1시 반, 돌아온 건 3시였대요")
    assert not t.diff and "1시 반" in t.text() and "어디에 넣을지" in t.text(), (t.diff, t.text())


def test_verified_ai_time_edit_wins_over_partial_rule_reading(flow, monkeypatch):  # noqa: F811
    _with_ai(monkeypatch, lambda said: {"판단": "고침", "고칠것": [{"일": 1, "원래": "14시경", "새": "13시 30분경"},
                                                              {"일": 1, "원래": "14:40", "새": "15:00"}]})
    cid, _q = flow.at("multi", 4, "change")
    t = flow.say(cid, 4, "시작은 1시 반, 돌아온 건 3시였대요")
    assert t.diff.get("act1/leave_from") == "13:30" and t.diff.get("act1/leave_to") == "15:00", t.diff
    assert t.diff["act1/content"].startswith("13시 30분경") and t.diff.get("case/allegation_change") == "changed"


def test_drop_request_goes_to_change_handler_when_ai_is_on(flow, monkeypatch):  # noqa: F811
    _with_ai(monkeypatch, lambda said: {"판단": "고침", "고칠것": [{"일": 1, "원래": "2생활관에서", "새": ""}]})
    cid, _q = flow.at("base", 4, "change")
    t = flow.say(cid, 4, "2생활관이라는 건 확인이 안 돼서 장소는 빼 주세요")
    assert "2생활관" not in t.diff.get("act1/content", "2생활관") and t.diff.get("case/allegation_change") == "changed", t.diff


def test_without_ai_rule_result_is_kept(flow):  # noqa: F811
    """AI가 없으면 예전 규칙 결과 그대로(스스로 고쳐 말한 100만 원 → 70만 원)."""
    cid, _q = flow.at("money", 4, "change")
    t = flow.say(cid, 4, "처음엔 백만 원이라고 했다가... 아니 칠십만 원이었다고 다시 정정했어요. 칠십.")
    assert t.diff.get("case/allegation_change") == "changed", t.diff


def test_question_kind_asks_question_or_answer_without_saving(flow, monkeypatch):  # noqa: F811
    _with_ai(monkeypatch, lambda said: {"판단": "질문", "고칠것": [], "물음": ""})
    cid, _q = flow.at("multi", 4, "change")
    t = flow.say(cid, 4, "도박 금액 30만원은 사실이 아닌 걸로 나와서 삭제해야 해요")
    assert not t.diff and "질문" in t.text() and "답" in t.text()


def test_unconfirmed_speech_is_not_saved_by_rules_even_if_ai_is_unsure(flow, monkeypatch):  # noqa: F811
    """AI가 '불명'으로 보고 규칙이 값을 읽은 말이라도, 말 전체가 확인 전·가능성 꼴이면 사실로 적지 않는다(세트 5 개발 S5-043·063 꼴)."""
    _with_ai(monkeypatch, lambda said: {"판단": "불명", "고칠것": [], "물음": ""})
    cid, _q = flow.at("multi", 4, "change")
    t = flow.say(cid, 4, "도박 금액 100만원 넘는다는 소문이 있긴 한데 확인 전이에요")
    assert not t.diff and "아직 확인되지 않은" in t.text(), (t.diff, t.text())


def test_progress_kind_saves_nothing(flow, monkeypatch):  # noqa: F811
    """조사·처리 경과('군사경찰에 통보해 놨어요')는 혐의사실도 '변경 없음'도 적지 않는다(세트 6 개발 S6-049 꼴)."""
    _with_ai(monkeypatch, lambda said: {"판단": "경과", "고칠것": [], "물음": ""})
    cid, _q = flow.at("multi", 4, "change")
    t = flow.say(cid, 4, "도박 건은 군사경찰에 통보해 놨어요")
    assert not t.diff and "조사·처리 경과" in t.text(), (t.diff, t.text())


def test_none_is_recorded_only_when_officer_says_nothing_changed(flow, monkeypatch):  # noqa: F811
    """AI가 '없음'으로 봐도 담당자 말이 없다·그대로·같다는 꼴이 아니면 '변경 없음'을 적지 않는다(세트 6 개발 S6-049 꼴)."""
    _with_ai(monkeypatch, lambda said: {"판단": "없음", "고칠것": [], "물음": ""})
    cid, _q = flow.at("multi", 4, "change")
    t = flow.say(cid, 4, "도박 건은 군사경찰에 통보해 놨어요")
    assert not t.diff and "읽지 못해" in t.text(), (t.diff, t.text())
    t = flow.say(cid, 4, "조사해 보니 처음 말씀드린 그대로예요")
    assert t.diff.get("case/allegation_change") == "none", t.diff


def test_rule_field_differs_from_ai_anchor_is_not_saved(flow, monkeypatch):  # noqa: F811
    """규칙이 '동기한테'의 '동기'를 칸 이름으로 읽어 동기 칸을 바꾸려 하고 AI는 행위 내용을 가리켰다면(검증에는 걸림)
    규칙 결과를 저장하지 않고 그 말에 맞게 묻는다(세트 3 개발 M-046 꼴)."""
    _with_ai(monkeypatch, lambda said: {"판단": "고침", "고칠것": [{"일": 1, "원래": "매점에 다녀왔고",
                                                               "새": "매점에 다녀왔으며, 동기에게 보고하지 말라고 지시했음"}], "물음": ""})
    cid, _q = flow.at("multi", 4, "change")
    t = flow.say(cid, 4, "근무지 이탈할 때 같이 근무 서던 동기한테 '보고하지 마라'고 시켰답니다.")
    assert not any(k.endswith("circumstance") for k in t.diff), (t.diff, t.text())
