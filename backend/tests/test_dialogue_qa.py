"""계획 5 Task 2: 대화의 근거 인용 답변과 '정리 보기'. 가상 문장만."""
from __future__ import annotations

from app.dialogue import copy as C
from app.dialogue import engine as E
from tests.conftest import new_case
from tests.test_dialogue_engine import _case, _db, fake_extractor
from tests.test_dialogue_review import _new, q


def ask(api, c, text, can=True):
    return E.handle(_db(api), _case(api, c), 1, text, fake_extractor, None, can_summarize=can)


def test_question_gets_cited_sources(api):
    c = _new(api)
    before = _case(api, c)["revision"]
    m = ask(api, c, "출석통지서는 언제까지 보내야 하나요?")
    a = next(x for x in m if x["type"] == "answer")["payload"]
    assert a["status"] == "cited" and a["sources"][0]["quotes"] and a["highlight"] == "pending" and a["text"] == C.CITED
    assert any(s["doc_id"] == "DEC_MDD" and s["article_locator"] == "제9조" for s in a["sources"])
    assert _case(api, c)["revision"] == before


def test_unknown_question_withheld(api):
    c = _new(api)
    m = ask(api, c, "음…?")
    a = [x for x in m if x["type"] == "answer"]
    assert not a or a[0]["payload"]["status"] == "withheld"


def test_facts_summary_request(api):
    c = _new(api)
    cur = q(ask(api, c, "후임한테 폭언을 했어요."))["slot"]
    for t in ("지금까지 정리된 내용 보여줘", "정리해 줘", "요약해 주세요"):
        m = ask(api, c, t)
        f = next(x for x in m if x["type"] == "facts")["payload"]
        flat = str(f["sections"])
        assert f["text"] == C.FACTS_HEAD and "성명" in flat and "김가상" in flat and "폭언" in flat
        assert not any(C.NOTHING in x["payload"].get("text", "") for x in m)
        assert q(m)["slot"] == cur


def test_summary_flag(api):
    c = _new(api)
    m = ask(api, c, "출석통지서는 언제까지 보내야 하나요?", can=False)
    assert next(x for x in m if x["type"] == "answer")["payload"]["highlight"] == "unavailable"
