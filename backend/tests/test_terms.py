"""계획 4 Task 4: 구법 용어 안내(검토 상태 기반). 검토 전에는 안내만 하고 검색어를 바꾸지 않는다."""
from __future__ import annotations

import dataclasses

from app.dialogue import engine as E
from app.dialogue.copy import lint
from app.retrieval import knowledge as K
from app.retrieval import terms
from tests.conftest import new_case
from tests.test_dialogue_engine import _case, _db, fake_extractor


def test_hint_for_old_term():
    h = terms.hints("영창 보내는 처분")
    assert h[0]["current"] == "군기교육" and h[0]["review_state"] == "under_review" and "군인사법" in h[0]["source"]


def test_hint_texts_pass_lint():
    assert all(not lint(t.note) for t in terms.TERMS)


def test_unreviewed_not_expanded(api):
    assert K.search(_db(api), "영창") == []


def test_reviewed_expands(api, monkeypatch):
    monkeypatch.setattr(terms, "TERMS", [dataclasses.replace(t, review_state="reviewed") if t.term == "영창" else t for t in terms.TERMS])
    r = K.search(_db(api), "영창")
    assert r and all(x.get("matched_via") == "구법 용어 대응" for x in r) and any("군기교육" in (x.get("snippet") or "") for x in r)


def test_terms_api(api):
    r = api.get("/v1/knowledge/terms", q="휴가제한")
    assert r.status_code == 200 and r.json()["data"][0]["current"] == "휴가단축"


def test_withheld_answer_carries_hint(api):
    c = new_case(api)
    E.start_step(_db(api), _case(api, c), 1, None)
    m = E.handle(_db(api), _case(api, c), 1, "영창은 며칠까지 가능한가요?", fake_extractor, None)
    ans = next(x for x in m if x["type"] == "answer")
    assert ans["payload"]["term_hints"][0]["current"] == "군기교육"
