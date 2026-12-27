"""교재(참고자료) 대목으로 AI 설명 만들기(2026-12-09 사용자 결정 — 검색한 교재 글을 A.X에 넘겨 문서 기반 답을 만든다).

- 설명 입력에서 교재 대목은 '참고자료(법령 아님)'로 표시하고, 교재가 있을 때만 지시문에 그 구분 규칙을 덧붙인다
  (법령만 있는 질문의 지시문·입력은 평가한 그대로).
- 법령 조문 없이 교재만 찾은 답도 설명을 만든다(문장 강조는 만들지 않음). 검사(근거 밖 숫자·조문 번호·법적 판단)는 그대로.
- 결과에 교재인 근거 번호(reference_nos)를 실어 화면이 '법령 아님'을 코드로 밝힌다(모델 말에 기대지 않음).
"""
from __future__ import annotations

from app.dialogue import copy as C
from app.dialogue import qa
from app.inference import explainer as X
from app.retrieval import answer as A
from app.retrieval import guide as G
from app.dialogue import turn_send as turn_send_mod
from tests.test_dialogue_review import _new
from tests.test_guide_search_1209 import db  # noqa: F401 — 교재 견본을 넣은 DB
from tests.test_qa_highlight import SRC

REF = {"id": "g1", "doc_id": "REF_GUIDE", "document_name": "징계업무 보충교재", "article_locator": "제2장 > 3. 제척", "title": "",
       "quotes": ["위원이 피해자와 친족 관계에 있으면 그 사건의 심의에 관여하지 못한다. 위원장은 출석 3일 전까지 이를 확인한다."],
       "reference": True, "reference_label": "참고자료 · 징계업무 보충교재(근거 법령 아님)"}


def test_law_only_input_is_unchanged():
    seen = []
    X.Explainer(complete=lambda s, u: seen.append((s, u)) or "3일 전입니다. [1]").explain("언제까지?", SRC)
    s, u = seen[0]
    assert s == X.SYSTEM and "참고자료" not in u and X.system_for(SRC) == X.SYSTEM


def test_reference_is_labelled_and_rule_added():
    seen = []
    r = X.Explainer(complete=lambda s, u: seen.append((s, u)) or "3일 전입니다 [1]. 참고자료에 따르면 친족이면 관여하지 못합니다 [3].").explain(
        "친족이면?", [*SRC, REF])
    s, u = seen[0]
    assert s.startswith(X.SYSTEM) and "참고자료" in s[len(X.SYSTEM):]
    assert "[3] 참고자료(법령 아님) 징계업무 보충교재 제2장 > 3. 제척" in u and "[1] 군인 징계령 제9조" in u
    assert r["state"] == "ok" and r["reference_nos"] == [3]


def test_reference_nos_only_for_cited_reference():
    r = X.Explainer(complete=lambda s, u: "3일 전입니다. [1]").explain("언제?", [*SRC, REF])
    assert r["state"] == "ok" and r["reference_nos"] == []


def test_reference_only_marks_every_source_and_keeps_checks():
    ok = X.Explainer(complete=lambda s, u: "친족 관계이면 심의에 관여하지 못합니다. [1]").explain("친족이면?", [REF])
    assert ok["state"] == "ok" and ok["reference_nos"] == [1] and ok["reference_only"] is True
    bad = X.Explainer(complete=lambda s, u: "출석 7일 전까지 확인합니다. [1]").explain("언제?", [REF])
    assert bad["state"] == "withheld" and bad["outside_numbers"] == ["7일"]
    art = X.Explainer(complete=lambda s, u: "훈령 제30조에 따라 제척됩니다. [1]").explain("근거?", [REF])
    assert art["state"] == "withheld"  # 교재 발췌에 없는 조문 번호
    judge = X.Explainer(complete=lambda s, u: "그 의결은 위법입니다. [1]").explain("위법?", [REF])
    assert judge["state"] == "withheld"


def test_select_prompt_untouched_by_reference_label():
    system, user = qa.build_prompt("친족이면?", [*SRC, REF])
    assert system == qa.SELECT_SYSTEM and "법령 아님" not in user  # 문장 고르기 입력은 예전 형식 그대로(15/15 검증)


def _reference_answer(api, c, monkeypatch, db):
    from app.dialogue import engine as E
    from tests.test_dialogue_engine import _case, _db, fake_extractor
    ref = G.find(db, "위원이 피해자와 친족이면 제척되나요?", alone=True)
    assert ref
    monkeypatch.setattr(A, "find_sources", lambda *a, **k: ref)
    m = E.handle(_db(api), _case(api, c), 1, "위원이 피해자와 친족이면 제척되나요?", fake_extractor, None, can_summarize=True)
    return next(x for x in m if x["type"] == "answer"), ref


def test_reference_only_answer_gets_explanation_without_sentence_picking(api, db, monkeypatch):
    seen = []
    def complete(s, u):
        seen.append((s, u))
        return "참고자료에 따르면 해당 위원은 심의에서 빠집니다. [1]"
    monkeypatch.setattr(X, "get", lambda: X.Explainer(complete=complete))
    c = _new(api)
    ans, ref = _reference_answer(api, c, monkeypatch, db)
    p = ans["payload"]
    assert p["text"] == C.REFERENCE_ONLY and p["reference_only"] is True and p["highlight"] == "pending"
    d = api.post(f"/v1/cases/{c['id']}/messages/{ans['id']}/highlight", {}).json()["data"]
    assert d["payload"]["state"] == "skipped" and d["payload"]["picks"] == []  # 교재 글에는 문장 강조를 만들지 않는다
    assert d["payload"]["explanation"]["state"] == "pending"
    e = api.post(f"/v1/cases/{c['id']}/messages/{ans['id']}/explain", {}).json()["data"]["payload"]["explanation"]
    assert e["state"] == "ok" and e["reference_only"] is True and e["reference_nos"] == [1]
    s, u = seen[0]
    assert "참고자료(법령 아님)" in u and s != X.SYSTEM


def test_reference_only_without_explainer_stays_plain(api, db, monkeypatch):
    monkeypatch.setattr(X, "get", lambda: None)
    c = _new(api)
    ans, _ref = _reference_answer(api, c, monkeypatch, db)
    d = api.post(f"/v1/cases/{c['id']}/messages/{ans['id']}/highlight", {}).json()["data"]
    assert d["payload"]["state"] == "skipped" and "explanation" not in d["payload"]


def test_reference_only_without_ai_is_unavailable(api, db, monkeypatch):
    from app.dialogue import turn_send  # noqa: PLC0415
    ref = G.find(db, "위원이 피해자와 친족이면 제척되나요?", alone=True)
    monkeypatch.setattr(A, "find_sources", lambda *a, **k: ref)
    sent = {}
    monkeypatch.setattr(turn_send, "_msg", lambda _db, _c, _s, role, kind, payload, rid: sent.update(payload) or payload)
    monkeypatch.setattr(turn_send, "_prev_question", lambda *_a: None)
    turn_send_mod._answer_msg(db, {"id": "c1", "acts": []}, 5, "위원 친족 제척?", "r1", can_summarize=False)  # noqa: SLF001
    assert sent["highlight"] == "unavailable" and sent["reference_only"] is True


# ---- 답 없는 질문 거르기(2026-12-16 실측: 개발 멈춤 7→11/12, 봉인 2→4/6, 답 있는 질문 손실 개발 1·봉인 0) ----

def test_reference_only_not_found_hides_excerpt_and_skips_explanation(api, db, monkeypatch):
    monkeypatch.setattr(X, "get", lambda: X.Explainer(complete=lambda s, u: "설명 [1]"))
    monkeypatch.setattr(qa, "select", lambda *a, **k: {"state": "not_found", "picks": []})
    c = _new(api)
    ans, _ref = _reference_answer(api, c, monkeypatch, db)
    d = api.post(f"/v1/cases/{c['id']}/messages/{ans['id']}/highlight", {}).json()["data"]["payload"]
    assert d["state"] == "not_found" and d["reference_hidden"] is True and "explanation" not in d


def test_reference_only_found_keeps_old_behaviour(api, db, monkeypatch):
    monkeypatch.setattr(X, "get", lambda: X.Explainer(complete=lambda s, u: "설명 [1]"))
    monkeypatch.setattr(qa, "select", lambda *a, **k: {"state": "ok", "picks": [{"label": "1-1", "source": 1, "text": "x"}]})
    c = _new(api)
    ans, _ref = _reference_answer(api, c, monkeypatch, db)
    d = api.post(f"/v1/cases/{c['id']}/messages/{ans['id']}/highlight", {}).json()["data"]["payload"]
    assert d["state"] == "skipped" and d["picks"] == [] and d["explanation"]["state"] == "pending"  # 교재 글에는 강조를 만들지 않는다


def test_reference_only_select_failure_keeps_excerpt(api, db, monkeypatch):
    monkeypatch.setattr(X, "get", lambda: None)
    monkeypatch.setattr(qa, "select", lambda *a, **k: {"state": "failed", "picks": [], "reason": "AI 응답을 받지 못함"})
    c = _new(api)
    ans, _ref = _reference_answer(api, c, monkeypatch, db)
    d = api.post(f"/v1/cases/{c['id']}/messages/{ans['id']}/highlight", {}).json()["data"]["payload"]
    assert d["state"] == "skipped" and "reference_hidden" not in d
