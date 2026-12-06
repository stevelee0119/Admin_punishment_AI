"""의무 근거: 행위 문장으로 1·2순위 추천, 조문 번호 답을 원문 문장으로(2026-12-06 사용자 점검, 가상 사건).
원인: 의무 조항을 징계건명보다 먼저 묻도록 바꾼 뒤(2026-12-05) 건명 낱말로만 찾던 추천이 비었고,
'법 제25조'·'…로 적어 줘'처럼 다른 말이 붙은 조문 번호는 원문 문장으로 바꾸지 않고 말한 그대로 저장했다."""
from __future__ import annotations

import pytest

from app.dialogue import duty as D
from tests.test_act_order_1205 import _finish_step1
from tests.test_dialogue_engine import _case
from tests.test_dialogue_review import _db
from tests.test_feedback_1205 import _last_q, _talk

DAY = "2026-11-01"


@pytest.mark.parametrize("said,first,second", [
    ("과장이던 이철호 대령에게 '못해먹겠네'라고 불손한 발언을 하였음", "제27조 제1항 제4호", "제26조"),
    ("후임으로 인수인계 중이던 이진석 중령에게 똑바로 하라는 이유로 엉덩이를 한대 때렸다", "제26조", "제27조 제1항 제4호"),
    ("후임 일병 피해자 A의 엉덩이를 만지며 성희롱을 했다", "제27조 제1항 제1호", "제27조 제1항 제4호"),
    ("상관의 지시를 따르지 않고 훈련에 불참했다", "제25조", "제21조"),
    ("중대장에게 허위로 보고했다", "제22조", "제21조"),
    ("당직 근무 중 술을 마셨다", "제21조", "제27조 제1항 제4호"),
])
def test_recommend_from_act_text_top_two(api, said, first, second):
    recs = D.recommend(_db(api), None, DAY, said)
    assert len(recs) == 2
    assert recs[0]["label"].startswith(first) and recs[1]["label"].startswith(second)
    assert all("군인의 지위 및 복무에 관한 기본법" in r["text"] for r in recs)


def test_category_rules_still_win_and_unknown_act_gets_nothing(api):
    db = _db(api)
    r = D.recommend(db, "근무지이탈", DAY, "x")
    assert r[0]["label"].startswith("제25조")  # 건명 규칙은 예전 그대로(묶음 + 낱개, 개수 제한 없음 — 12-05 시험 회귀 방지)
    assert [o["label"].split("(")[0] for o in r[1:]] == ["제29조", "제21조"]
    assert D.recommend(db, None, DAY, "부대 지원금 50만원을 개인 용도로 썼다") == []  # 맞는 조문이 없으면 짓지 않음


@pytest.mark.parametrize("said,loc", [
    ("제27조 제1항 제1호", "제27조 제1항 제1호"), ("법 제25조", "제25조"), ("제25조", "제25조"), ("의무근거는 제25조", "제25조"),
    ("제27조 제1항 제1호로 적어줘", "제27조 제1항 제1호"), ("의무근거: 제27조 제1항 제1호", "제27조 제1항 제1호"),
    ("법 제25조입니다", "제25조"), ("제21조와 제29조로 할게요", "제21조, 제29조"), ("기본법 제25조", "제25조"),
])
def test_citation_without_law_name_is_basic_law(api, said, loc):
    s = D.from_citation(_db(api), said, DAY)
    assert s and s.startswith(f"군인의 지위 및 복무에 관한 기본법 {loc}에 따르면 군인은")


@pytest.mark.parametrize("said", ["도로교통법 제44조", "군형법 제64조", "제25조 위반으로 폭행함", "상관에게 제25조를 어기고 대들었다"])
def test_other_law_or_mixed_sentence_is_not_guessed(api, said):
    assert D.from_citation(_db(api), said, DAY) is None


SAID = "26. 11. 1. 15시 경 과장이던 이철호 대령에게 '못해먹겠네'라고 불손한 발언을 하였다"


def test_step2_duty_question_recommends_and_lists_other_articles(api):
    c, _ = _finish_step1(api, SAID)
    q = _last_q(_talk(api, c, 2, []))
    assert q["slot"] == "duty" and len(q["duty_options"]) == 2
    assert "1. 제27조 제1항 제4호" in q["text"] and "2. 제26조" in q["text"]
    locs = [r["article_locator"] for r in q["refs"]]
    assert "제20조" in locs and "제27조" not in locs and "제26조" not in locs  # 추천 밖의 규정만 목록으로


@pytest.mark.parametrize("said,loc", [("법 제25조", "제25조"), ("제27조 제1항 제1호로 적어줘", "제27조 제1항 제1호")])
def test_step2_cited_answer_saved_as_article_sentence(api, said, loc):
    c, _ = _finish_step1(api, SAID)
    _talk(api, c, 2, [said])
    v = _case(api, c)["acts"][0]["fields"]["duty_basis"]["value"]
    assert v.startswith(f"군인의 지위 및 복무에 관한 기본법 {loc}에 따르면 군인은")
