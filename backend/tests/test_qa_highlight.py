"""계획 5 Task 3(원문 강조형, 사용자 결정 2026-11-30): Kanana는 근거 문장 번호만 고르고, 원문은 바꾸지 않는다."""
from __future__ import annotations

from app.dialogue import qa
from app.inference.base import AdapterStatus
from tests.test_dialogue_review import _new

SRC = [{"id": "a", "doc_id": "DEC_MDD", "document_name": "군인 징계령", "article_locator": "제9조", "title": "출석",
        "quotes": ["①출석통지서를 교부하되, 징계위원회 개최일 3일 전에 도달되도록 해야 한다. 다만, 부득이한 경우에는 그 기간을 단축할 수 있다."]},
       {"id": "b", "doc_id": "ADM_3084", "document_name": "훈령", "article_locator": "제22조", "title": "징계시효",
        "quotes": ["① 징계의결등의 요구는 다음 각 호의 구분에 따른 기간이 지나면 하지 못한다. 1. … 경우 : 10년 2. … 경우: 5년 3. 그 밖의 경우: 3년"]}]


class Fake:
    def __init__(self, out=None, exc=None):
        self.out, self.exc, self.calls = out, exc, []

    def status(self):
        return AdapterStatus(True, "fake", "kanana")

    def complete_json(self, system, user, schema, max_tokens=320):
        self.calls.append((system, user))
        if self.exc:
            raise self.exc
        return self.out


def test_sentences_numbered_and_list_kept_together():
    st = qa.sentences(SRC)
    labels = [s["label"] for s in st]
    assert labels == ["1-1", "1-2", "2-1"]
    assert "10년" in st[2]["text"] and "5년" in st[2]["text"] and "3년" in st[2]["text"]


def test_select_returns_original_text_only():
    r = qa.select(Fake({"found": True, "picks": ["1-1", "1-2"]}), "언제까지?", SRC)
    assert r["state"] == "ok" and [p["label"] for p in r["picks"]] == ["1-1", "1-2"]
    assert all(p["text"] in " ".join(SRC[p["source"] - 1]["quotes"]) for p in r["picks"])  # 원문 그대로


def test_select_rejects_unknown_labels_and_caps():
    assert qa.select(Fake({"found": True, "picks": ["9-9", "x"]}), "q", SRC)["state"] == "failed"
    r = qa.select(Fake({"found": True, "picks": ["1-1", "1-1", "[1-2]", "2-1", "1-2"]}), "q", SRC)
    assert [p["label"] for p in r["picks"]] == ["1-1", "1-2", "2-1"]


def test_select_not_found_and_errors():
    assert qa.select(Fake({"found": False, "picks": []}), "q", SRC)["state"] == "not_found"
    assert qa.select(Fake(exc=ValueError("truncated")), "q", SRC)["state"] == "failed"
    assert qa.select(Fake({"found": True, "picks": ["1-1"]}), "q", [])["state"] == "not_found"


def test_prompt_has_no_case_facts():
    f = Fake({"found": True, "picks": ["1-1"]})
    qa.select(f, "김가상 사건에서 출석통지서는 언제까지 보내야 하나요?", SRC, redact=["김가상"])
    system, user = f.calls[0]
    assert "김가상" not in system + user and "[1-1]" in user and "출석통지서" in user


def _cited(api, c):
    from app.dialogue import engine as E
    from tests.test_dialogue_engine import _case, _db, fake_extractor
    m = E.handle(_db(api), _case(api, c), 1, "출석통지서는 언제까지 보내야 하나요?", fake_extractor, None, can_summarize=True)
    return next(x for x in m if x["type"] == "answer"), next(x for x in m if x["type"] == "user_text")


def test_highlight_endpoint_and_idempotent(api):
    c = _new(api)
    ans, _u = _cited(api, c)
    r1 = api.post(f"/v1/cases/{c['id']}/messages/{ans['id']}/highlight", {})
    r2 = api.post(f"/v1/cases/{c['id']}/messages/{ans['id']}/highlight", {})
    assert r1.status_code == 200 and r2.status_code == 200, r1.text
    d1, d2 = r1.json()["data"], r2.json()["data"]
    assert d1["id"] == d2["id"] and d1["type"] == "answer_highlight" and d1["payload"]["for"] == ans["id"]
    assert d1["payload"]["state"] == "ok" and d1["payload"]["picks"][0]["label"] == "1-1" and "원문 그대로" in d1["payload"]["notice"]
    listed = api.get(f"/v1/cases/{c['id']}/messages", step=1).json()["data"]
    assert sum(1 for m in listed if m["type"] == "answer_highlight") == 1


def test_highlight_requires_cited(api):
    c = _new(api)
    _ans, u = _cited(api, c)
    assert api.post(f"/v1/cases/{c['id']}/messages/{u['id']}/highlight", {}).status_code == 422


def test_concurrent_highlight_runs_model_once(api, monkeypatch):
    """(2026-12-02) 같은 답변에 강조 요청이 겹치면 모델은 한 번만 돌고 두 요청 모두 같은 결과를 받는다."""
    import asyncio
    import time
    import uuid

    import httpx

    from tests.conftest import TOKEN
    c = _new(api)
    ans, _u = _cited(api, c)
    calls = []

    def slow_select(adapter, question, sources, redact=None, prev=None):
        calls.append(question)
        time.sleep(0.3)
        return {"state": "ok", "picks": qa.sentences(sources)[:1]}
    monkeypatch.setattr(qa, "select", slow_select)

    async def both():
        tr = httpx.ASGITransport(app=api.c.app)
        async with httpx.AsyncClient(transport=tr, base_url="http://127.0.0.1") as cl:
            def h():
                return {"X-DA-Token": TOKEN, "X-DA-Session": api.session, "Idempotency-Key": str(uuid.uuid4())}
            url = f"/v1/cases/{c['id']}/messages/{ans['id']}/highlight"
            return await asyncio.gather(cl.post(url, json={}, headers=h()), cl.post(url, json={}, headers=h()))
    r1, r2 = asyncio.run(both())
    assert r1.status_code == 200 and r2.status_code == 200, (r1.text, r2.text)
    assert r1.json()["data"]["id"] == r2.json()["data"]["id"] and len(calls) == 1


def test_highlight_passes_original_question_and_prev(api, monkeypatch):
    """이어 묻기로 합쳐 찾은 답변: 모델에는 사용자가 한 말 그대로와 앞 질문을 따로 넘긴다(합친 검색어가 아님)."""
    from tests.test_dialogue_review import say
    c = _new(api)
    say(api, c, "징계시효는 얼마나 되나요?")
    m = say(api, c, "병사는요?")
    ans = next(x for x in m if x["type"] == "answer")
    assert ans["payload"]["status"] == "cited"
    seen = []
    monkeypatch.setattr(qa, "select", lambda a, q, s, r=None, prev=None: seen.append((q, prev)) or {"state": "not_found", "picks": []})
    assert api.post(f"/v1/cases/{c['id']}/messages/{ans['id']}/highlight", {}).status_code == 200
    assert seen == [("병사는요?", "징계시효는 얼마나 되나요?")]
