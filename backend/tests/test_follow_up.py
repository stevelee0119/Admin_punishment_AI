"""이어 묻기(RAG 개선안 D): 짧은 후속 질문은 앞 규정 질문과 합쳐 근거를 찾는다. 가상 질문만."""
from __future__ import annotations

from app.retrieval import answer as A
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
