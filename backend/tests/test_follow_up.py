"""이어 묻기(RAG 개선안 D): 짧은 후속 질문은 앞 규정 질문과 합쳐 근거를 찾는다. 가상 질문만."""
from __future__ import annotations

from app.retrieval import answer as A
from app.dialogue import engine_interp
from tests.test_dialogue_review import _new, say


def test_follow_up_joins_short_question():
    assert A.follow_up("징계위원회는 몇 명으로 구성되나요?", "그럼 항고심사위원회는요?") == "징계위원회는 몇 명으로 구성되나요? 항고심사위원회는요?"
    assert A.follow_up("징계시효는 얼마나 되나요?", "병사는요?") is not None


def test_follow_up_keeps_standalone_question():
    assert A.follow_up("징계시효는 얼마나 되나요?", "출석통지서는 언제까지 보내야 하나요?") is None
    assert A.follow_up(None, "그럼 병사는요?") is None


def _answer(m):
    return next(x for x in m if x["type"] == "answer")["payload"]


def test_dialogue_follow_up_uses_previous_question(api):
    c = _new(api)
    say(api, c, "징계위원회는 몇 명으로 구성되나요?")
    p = _answer(say(api, c, "그럼 항고심사위원회는요?"))
    assert p["follow_up_of"] == "징계위원회는 몇 명으로 구성되나요?"
    got = {f"{s['doc_id']}:{s['article_locator']}" for s in p["sources"]}
    assert got & {"ADM_3084:제58조", "DEC_MDD:제30조", "LAW_MPA:제60조의2"}


def test_follow_up_does_not_join_new_topic():
    """(2026-12-02 점검) 스스로 주제가 있는 짧은 질문은 앞 질문과 합치지 않는다."""
    assert A.follow_up("징계위원회는 몇 명으로 구성되나요?", "음주운전은?") is None
    assert A.follow_up("징계시효는 얼마나 되나요?", "항고는요?") is None
    assert A.follow_up("징계시효는 얼마나 되나요?", "간부는요?") is not None
    assert A.follow_up("정직 기간은 얼마나 되나요?", "감봉은요?") is not None
    assert A.follow_up("징계위원회는 몇 명으로 구성되나요?", "그럼 음주운전은?") is not None  # 이어 말하는 말은 합침


def test_prev_question_is_original_and_does_not_accumulate(api):
    c = _new(api)
    say(api, c, "징계시효는 얼마나 되나요?")
    p2 = _answer(say(api, c, "병사는요?"))
    assert p2["question"] == "병사는요?" and p2["follow_up_of"] == "징계시효는 얼마나 되나요?"
    p3 = _answer(say(api, c, "간부는요?"))
    assert p3["follow_up_of"] == "징계시효는 얼마나 되나요?"  # 합친 검색어가 쌓이지 않음
    assert p3["search_question"] == "징계시효는 얼마나 되나요? 간부는요?"


def test_short_new_topic_not_joined_in_dialogue(api):
    c = _new(api)
    say(api, c, "징계위원회는 몇 명으로 구성되나요?")
    p = _answer(say(api, c, "음주운전은?"))
    assert "follow_up_of" not in p and "search_question" not in p


def test_act_date_is_basis_for_regulation_questions():
    """(2026-12-02) 사건 안 규정 질문은 행위일(가장 이른 날)에 시행 중인 조문으로 찾는다(dialogue/duty와 같음). 없으면 오늘."""
    def act(d):
        return {"fields": {"date_exact": {"value": d, "knowledge_state": "known"}}}
    case = {"acts": [act("2026-03-05 21:00"), act("2025-11-02")]}
    assert engine_interp._act_days(case)[0] == "2025-11-02"  # 가장 이른 행위일
    assert engine_interp._act_days({"acts": []}) == []
