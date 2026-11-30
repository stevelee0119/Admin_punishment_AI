"""계획 5 Task 3: Kanana 쉬운 말 정리 + 원문 대조 검사 + 정리 요청 API. 가짜 어댑터로 출력 고정."""
from __future__ import annotations

from app.dialogue import qa
from app.inference.base import AdapterStatus
from tests.test_dialogue_review import _new

SRC = [{"id": "DEC_MDD:제9조", "doc_id": "DEC_MDD", "document_name": "군인 징계령", "article_locator": "제9조", "title": "징계등 심의대상자의 출석",
        "quotes": ["①법제59조제2항 본문에 따라 … 출석통지서를 교부하되, 징계위원회 개최일 3일 전에 징계등 심의대상자에게 도달되도록 해야 한다."]}]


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


def test_guard_passes_grounded():
    assert qa.guard("출석통지서는 위원회가 열리기 3일 전까지 대상자에게 도착해야 해요. [1]", [1], SRC) is None


def test_guard_rejects_new_number():
    assert qa.guard("출석통지서는 7일 전까지 보내야 해요. [1]", [1], SRC)


def test_guard_rejects_bad_ref_and_length():
    assert qa.guard("3일 전까지 도착해야 해요. [2]", [2], SRC)
    assert qa.guard("가" * 301, [1], SRC)


def test_guard_rejects_case_judgment():
    assert qa.guard("이 사건은 시효가 지났어요. [1]", [1], SRC)


def test_summarize_states():
    assert qa.summarize(Fake({"found": True, "answer": "위원회가 열리기 3일 전까지 도착해야 해요. [1]", "used": [1]}), "언제까지?", SRC)["state"] == "ok"
    assert qa.summarize(Fake({"found": False, "answer": "", "used": []}), "언제까지?", SRC)["state"] == "not_found"
    assert qa.summarize(Fake({"found": True, "answer": "10일 전이에요 [1]", "used": [1]}), "언제까지?", SRC)["state"] == "failed"
    assert qa.summarize(Fake(exc=ValueError("truncated")), "언제까지?", SRC)["state"] == "failed"


def _cited(api, c):
    from app.dialogue import engine as E
    from tests.test_dialogue_engine import _case, _db, fake_extractor
    m = E.handle(_db(api), _case(api, c), 1, "출석통지서는 언제까지 보내야 하나요?", fake_extractor, None, can_summarize=True)
    return next(x for x in m if x["type"] == "answer"), next(x for x in m if x["type"] == "user_text")


def test_summary_endpoint_and_idempotent(api):
    c = _new(api)
    ans, _u = _cited(api, c)
    r1 = api.post(f"/v1/cases/{c['id']}/messages/{ans['id']}/summary", {})
    r2 = api.post(f"/v1/cases/{c['id']}/messages/{ans['id']}/summary", {})
    assert r1.status_code == 200 and r2.status_code == 200, r1.text
    d1, d2 = r1.json()["data"], r2.json()["data"]
    assert d1["id"] == d2["id"] and d1["type"] == "answer_summary" and d1["payload"]["for"] == ans["id"]
    assert d1["payload"]["state"] in ("ok", "not_found", "failed") and "법무 검토 전" in d1["payload"]["notice"]
    listed = api.get(f"/v1/cases/{c['id']}/messages", step=1).json()["data"]
    assert sum(1 for m in listed if m["type"] == "answer_summary") == 1


def test_summary_requires_cited(api):
    c = _new(api)
    _ans, u = _cited(api, c)
    r = api.post(f"/v1/cases/{c['id']}/messages/{u['id']}/summary", {})
    assert r.status_code == 422


def test_prompt_has_no_case_facts(api):
    f = Fake({"found": True, "answer": "3일 전까지 도착해야 해요. [1]", "used": [1]})
    qa.summarize(f, "김가상 사건에서 출석통지서는 언제까지 보내야 하나요?", SRC, redact=["김가상"])
    system, user = f.calls[0]
    assert "김가상" not in system + user and "출석통지서" in user and "[1]" in user


# ---- 실측(eval_qa --llm)에서 찾은 위험: 일부 값만 골라 단정, 조건 누락 ----
SIHYO = [{"id": "x", "doc_id": "ADM_3084", "document_name": "훈령", "article_locator": "제22조", "title": "징계시효",
          "quotes": ["① 징계의결등의 요구는 징계 사유가 발생한 날부터 다음 각 호의 구분에 따른 기간이 지나면 하지 못한다. 1. … 경우 : 10년 2. … 경우: 5년 3. 그 밖의 징계 사유에 해당하는 경우: 3년"]}]
VICTIM = [{"id": "y", "doc_id": "DEC_MDD", "document_name": "군인 징계령", "article_locator": "제22조의3", "title": "결과 통보",
           "quotes": ["① 징계권자는 징계처분의 사유가 제20조제2항제6호 또는 제8호에 해당하는 경우에는 그 피해자에게 결과의 통보를 요청할 수 있다는 사실을 안내해야 한다."]}]


def test_guard_rejects_partial_values():
    assert qa.guard("징계시효는 10년이에요. [1]", [1], SIHYO)
    assert qa.guard("사유에 따라 10년, 5년, 3년이 지나면 징계의결을 요구할 수 없어요. [1]", [1], SIHYO) is None


def test_guard_rejects_dropped_condition():
    assert qa.guard("피해자에게 징계 결과를 알려야 해요. [1]", [1], VICTIM)
    assert qa.guard("정해진 사유에 해당하는 경우에는 피해자에게 결과 통보를 요청할 수 있다고 안내해야 해요. [1]", [1], VICTIM) is None


def test_sources_keep_list_items(api):
    from app.retrieval import answer as A
    from tests.test_dialogue_engine import _db
    s = next(x for x in A.find_sources(_db(api), "징계시효는 얼마나 되나요?") if x["article_locator"] in ("제22조", "제60조의3"))
    joined = " ".join(s["quotes"])
    assert "10년" in joined and "5년" in joined and "3년" in joined
