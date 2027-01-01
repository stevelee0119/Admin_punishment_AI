"""2단계 의무 조항·건명 질문의 AI 추천 연결(2026-12-11 사용자 결정 '연결', 가상 문장만).
규칙 추천에 AI 추천을 합치고(규칙 첫째 후보는 항상 남김, AI만 고른 후보는 'AI 추천 · 확인 필요'),
제27조 제1항 제4호를 마지막 후보로 항상 보인다. 화면에 보인 목록을 저장해 번호 고르기가 그 목록을 따른다."""
from __future__ import annotations

import pytest

from app.dialogue import engine as E, turn_edit, recommend as RC
from tests.test_feedback_1205 import _talk, _case, _last_q
from tests.test_feedback_1205_install import _to_step2_b


class FakeAI:
    """의무 조항 질문에는 duty, 건명 질문에는 charges를 답한다. 부른 횟수를 센다."""

    def __init__(self, duty=None, charges=None):
        self.duty, self.charges, self.calls = duty, charges, []

    def complete_json(self, system, user, schema, max_tokens):
        self.calls.append(system[:20])
        if "의무 조문" in system:
            return {"조문": self.duty} if self.duty is not None else None
        return {"건명": self.charges} if self.charges is not None else None


@pytest.fixture
def with_ai(monkeypatch):
    holder = {}

    def wrap(fn):
        def inner(*a, **k):
            k["recommender"] = holder.get("ai")
            return fn(*a, **k)
        return inner
    for mod, name in ((E, "handle"), (E, "start_step"), (turn_edit, "reask")):
        monkeypatch.setattr(mod, name, wrap(getattr(mod, name)))
    return holder


def _labels(q):
    return [o["label"] for o in q["duty_options"]]


def test_rules_only_keeps_rule_order_and_adds_27_4_last(api):
    """AI가 없으면 규칙 추천 그대로 + 마지막 후보 제27조 제1항 제4호."""
    c = _to_step2_b(api)
    q = _last_q(_talk(api, c, 2, []))
    labels = _labels(q)
    assert labels[0].startswith("제21조(성실의 의무)·제29조(직무이탈 금지)")
    assert labels[-1] == "제27조 제1항 제4호(군기문란 행위 등의 금지)"
    assert "그 밖에 군기를 문란하게 하는 행위" in q["duty_options"][-1]["text"]
    assert not any(o.get("ai") for o in q["duty_options"])


def test_no_rule_match_offers_27_4_and_pick_saves_it(api):
    """규칙이 맞는 조문을 찾지 못한 일에도 제27조 제1항 제4호가 1번으로 보이고, '1'로 고르면 그 원문 문장이 들어간다."""
    c = _to_step2_b(api)
    q = _last_q(_talk(api, c, 2, ["1"]))
    assert q["slot"] == "duty" and _labels(q) == ["제27조 제1항 제4호(군기문란 행위 등의 금지)"]
    _talk(api, c, 2, ["1"])
    cs = _case(api, c)
    assert "제27조 제1항 제4호에 따르면 군인은 그 밖에 군기를 문란하게 하는 행위를" in cs["acts"][1]["fields"]["duty_basis"]["value"]


def test_ai_pick_is_merged_marked_and_number_follows_shown_list(api, with_ai):
    """AI만 고른 조문은 'AI 추천 · 확인 필요'로 보이고, 규칙 첫째 후보는 남는다. 번호 고르기는 보인 목록을 따른다
    (AI를 다시 부르지 않고, AI 답이 바뀌어도 같은 목록)."""
    ai = FakeAI(duty=["제22조"])
    with_ai["ai"] = ai
    c = _to_step2_b(api)
    q = _last_q(_talk(api, c, 2, []))
    opts = q["duty_options"]
    assert opts[0]["label"].startswith("제22조") and opts[0]["reason"] == RC.AI_REASON and opts[0].get("ai")
    assert any(o["label"].startswith("제21조(성실의 의무)·제29조") for o in opts)  # 규칙 첫째 후보
    assert opts[-1]["label"].startswith("제27조 제1항 제4호")
    assert "AI 추천 · 확인 필요" not in q["text"]  # 2026-12-12 사용자 지정: 후보마다 표시하지 않음(모두 추천·모두 확인 필요)
    ai.duty = ["제26조"]  # 다시 부르면 다른 답 — 번호 고르기는 보인 목록을 써야 한다
    _talk(api, c, 2, ["1"])
    cs = _case(api, c)
    assert "제22조" in cs["acts"][0]["fields"]["duty_basis"]["value"]


def test_ai_unreadable_falls_back_to_rules(api, with_ai):
    with_ai["ai"] = FakeAI(duty=["제99조", "아무 말"])  # 목록 밖 답은 버린다
    c = _to_step2_b(api)
    q = _last_q(_talk(api, c, 2, []))
    labels = _labels(q)
    assert labels[0].startswith("제21조(성실의 의무)·제29조") and not any(o.get("ai") for o in q["duty_options"])
    assert labels[-1].startswith("제27조 제1항 제4호")


def test_ai_choice_article_without_item_is_not_guessed(api, with_ai):
    """호를 골라야 문장이 되는 조문(제31조 등)을 AI가 고르면 짐작해 넣지 않는다."""
    with_ai["ai"] = FakeAI(duty=["제31조"])
    c = _to_step2_b(api)
    q = _last_q(_talk(api, c, 2, []))
    assert not any(l.startswith("제31조") for l in _labels(q))


def test_charge_ai_only_official_names_and_rule_first_kept(api, with_ai):
    """건명: 별표에 없는 글은 버리고, AI만 고른 공식 건명은 표시, 규칙 첫째 후보는 남는다. 번호는 보인 목록대로."""
    ai = FakeAI(duty=[], charges=["성실의무위반(직무태만)", "지어낸 건명(폭행)"])
    with_ai["ai"] = ai
    c = _to_step2_b(api)
    q = _last_q(_talk(api, c, 2, []))
    for _ in range(3):  # 의무 조항을 고르며 건명 질문까지
        if q["slot"] == "charge":
            break
        q = _last_q(_talk(api, c, 2, ["1"]))
    assert q["slot"] == "charge"
    act = next(a for a in _case(api, c)["acts"] if a["id"] == q["act_id"])
    cats = [r["category"] for r in q["recommendations"]]
    assert "지어낸 건명(폭행)" not in cats and len(cats) <= 3
    rule_first = RC.CH.recommend(act, RC.CH.subject_class(_case(api, c)), act["fields"]["duty_basis"]["value"])[0]["category"]
    assert rule_first in cats
    ai_items = [r for r in q["recommendations"] if r.get("ai")]
    assert "성실의무위반(직무태만)" in cats and all(r["reason"] == RC.AI_REASON for r in ai_items)
    assert ai_items and "AI 추천 · 확인 필요" not in q["text"]  # 2026-12-14 사용자 지정: 건명 후보에도 표시하지 않음(모두 추천·모두 확인 필요)
    pick = cats.index(cats[-1]) + 1
    ai.charges = ["품위유지의무위반(그 밖의 비행사실)"]  # 다시 불러도 보인 목록을 쓴다
    _talk(api, c, 2, [str(pick)])
    act = next(a for a in _case(api, c)["acts"] if a["id"] == q["act_id"])
    assert act["fields"]["charge_category"]["value"] == cats[-1]


def test_merge_options_keeps_rule_first():
    rule = [{"k": "a"}, {"k": "b"}]
    ai = [{"k": "x"}, {"k": "y"}, {"k": "z"}]
    out = RC.merge_options(ai, rule, 3, lambda o: o["k"])
    assert [o["k"] for o in out] == ["x", "y", "a"]
    out = RC.merge_options([{"k": "b"}, {"k": "x"}], rule, 3, lambda o: o["k"])
    assert [o["k"] for o in out] == ["b", "x", "a"]
