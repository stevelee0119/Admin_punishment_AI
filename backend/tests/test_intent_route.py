"""말 의도 판별(2026-12-03 개선 1~4): 규칙이 확신하지 못하는 말만 AI에 묻고, AI가 없거나 애매하면 되묻는다."""
from __future__ import annotations

from app.dialogue import engine as E
from app.dialogue import intent as I
from app.dialogue import engine_base
from app.dialogue import turn_send
from tests.test_dialogue_engine import _case, _db
from tests.test_dialogue_review import _new, fake_extractor, q


def _say(api, c, text, router=None, step=1):
    return E.handle(_db(api), _case(api, c), step, text, fake_extractor, None, router=router)


def _r(intent, field="", quote=""):
    calls = []

    def router(text, question, step, fields):
        calls.append((text, question))
        return I.Route(intent, field, quote)
    router.calls = calls
    return router


def test_is_ambiguous_rules():
    for t in ("징계시효 기산점을 어떻게 확인해", "출석통지는 며칠 전까지 해야 돼", "이 경우 감경이 가능한지", "징계시효가 언제까지인지 알고 싶어요"):
        assert I.is_ambiguous(t), t
    for t in ("2026년 11월 20일 21시쯤이야", "목격자는 일병 최가상 한 명 있었어", "생활관에서 뺨을 때렸어요."):
        assert not I.is_ambiguous(t), t


def test_parse_rejects_quote_not_in_text():
    assert I.parse({"intent": "edit", "field": "소속", "quote": "3중대"}, "소속이 2중대였어요", ["소속"]).intent == "unclear"
    assert I.parse({"intent": "edit", "field": "주소", "quote": "2중대"}, "소속이 2중대였어요", ["소속"]).intent == "unclear"
    assert I.parse({"intent": "zzz"}, "x", []) is None
    r = I.parse({"intent": "edit", "field": "소속", "quote": "2중대"}, "소속이 2중대였어요", ["소속"])
    assert (r.intent, r.field, r.quote) == ("edit", "소속", "2중대")


def test_uncertain_without_ai_asks_and_keeps_case(api):
    c = _new(api)
    rev = _case(api, c)["revision"]
    msgs = _say(api, c, "징계시효 기산점을 어떻게 확인해")
    assert q(msgs)["slot"] == "q_or_a" and _case(api, c)["revision"] == rev  # 사건 정보 그대로
    msgs = _say(api, c, "질문이요")
    assert any(m["type"] == "answer" or m["payload"].get("sources") is not None for m in msgs[1:]) and _case(api, c)["revision"] == rev


def test_uncertain_ai_question_is_answered_not_saved(api):
    c = _new(api)
    rev = _case(api, c)["revision"]
    router = _r("question")
    msgs = _say(api, c, "출석통지는 며칠 전까지 해야 돼", router)
    assert router.calls and _case(api, c)["revision"] == rev
    assert q(msgs)["slot"] != "q_or_a"


def test_uncertain_answer_by_user_is_processed(api):
    c = _new(api)
    _say(api, c, "언제였는지 가능한지")  # 애매 → 되묻기
    msgs = _say(api, c, "답이에요")
    assert q(msgs)["slot"] != "q_or_a"


def test_done_state_edit_routed_to_field(api):
    c = _new(api)
    st = engine_base._state(_db(api), c["id"], 1)
    st["done"] = True
    engine_base._save(_db(api), c["id"], 1, st)
    import app.dialogue.plan as P
    from app.dialogue import turn_apply, turn_edit, turn_open, turn_state
    users = (turn_open, turn_state, turn_edit, turn_apply)  # 지금 질문을 묻는 모듈
    orig = turn_send._current
    for m in users:
        m._current = lambda case, step, st: None
    try:
        router = _r("edit", "소속", "2중대")
        msgs = _say(api, c, "아 그리고 소속이 2중대였어요", router)
    finally:
        for m in users:
            m._current = orig
    assert _case(api, c)["subject"]["unit"]["value"] == "2중대"
    assert any(m["type"] == "applied" for m in msgs)


def test_fallback_question_before_not_understood(api):
    c = _new(api)
    router = _r("question")
    _say(api, c, "다음 절차가 궁금해요", router)  # 규칙이 질문으로 확신 → AI 호출 없음
    assert not router.calls
    rev = _case(api, c)["revision"]
    router2 = _r("question")
    msgs = _say(api, c, "음 절차 쪽 얘기 좀", router2)  # 규칙이 아무것도 못 찾음 → AI에 한 번 더
    assert router2.calls and _case(api, c)["revision"] == rev
    assert not any("잘 알아듣지 못했어요" in (m["payload"].get("text") or "") for m in msgs)


def test_fallback_on_when_slot(api):
    c = _new(api)
    _say(api, c, "생활관에서 후임 일병 박가상의 뺨을 때렸어요.")
    assert q(_say(api, c, "모르겠어요")) is not None
    c = _new(api)
    _say(api, c, "생활관에서 후임 일병 박가상의 뺨을 때렸어요.")
    rev = _case(api, c)["revision"]
    router = _r("question")
    msgs = _say(api, c, "음 절차 쪽 얘기 좀", router)
    # 이름까지 말한 상대방은 다시 묻지 않으므로(2026-12-04) 지금 질문은 일시다.
    assert router.calls and router.calls[0][1].startswith("언제") and _case(api, c)["revision"] == rev
    assert not any("잘 알아듣지 못했어요" in (m["payload"].get("text") or "") for m in msgs)


def test_acts_slot_identity_routed_not_saved_as_act(api):
    c = _new(api)
    router = _r("edit", "소속", "제2보병대대 3중대")
    _say(api, c, "아 소속은 제2보병대대 3중대예요", router)
    case = _case(api, c)
    assert not case["acts"]


# ---- 2026-12-03 일반 규칙: 끝맺음으로 모호함 판단, AI는 재료만, 판정은 코드(I.decide) ----
def _raw(reply=False, values=(), keywords=()):
    return {"reply": reply, "case_values": [{"field": f, "quote": q} for f, q in values], "keywords": list(keywords)}


def test_ambiguous_by_ending_not_phrase_list():
    for t in ("징계혐의자에게 의견진술 기회를 줘야 하나", "피해자 진술을 받아야 하는데", "경고 처분도 상벌 기록에 남는지"):
        assert I.is_ambiguous(t), t
    for t in ("아 그리고 소속이 2중대였어요", "생활관 앞", "없어요", "주먹으로 때렸다", "홍길동 하사"):
        assert not I.is_ambiguous(t), t


def test_parse_new_format_keeps_only_verbatim():
    t = "징계혐의자에게 의견진술 기회를 줘야 하나"
    r = I.parse(_raw(values=[("상대방", "피해자 A")], keywords=["의견진술 기회", "진술권"]), t, ["상대방"])
    assert r.values == [] and r.keywords == ["의견진술 기회"] and r.intent == "question"


def test_decide_rules():
    f = ["소속", "계급", "성명"]
    t = "징계혐의자에게 의견진술 기회를 줘야 하나"
    d = I.decide(I.parse(_raw(keywords=["의견진술 기회"]), t, f), [], t, f)
    assert (d.kind, d.query) == ("question", "의견진술 기회")  # 사건 정보 없음 → 질문(핵심어 검색)
    t2 = "홍가상 하사에게 의견진술 기회를 줘야 하나"
    known = ["홍가상", "하사", "1중대"]
    d = I.decide(I.parse(_raw(values=[("성명", "홍가상"), ("계급", "하사")], keywords=["의견진술 기회"]), t2, f), known, t2, f)
    assert d.kind == "question"  # 이미 입력된 정보 → 질문
    t3 = "소속이 2중대인데 그것도 적어야 하나"
    d = I.decide(I.parse(_raw(values=[("소속", "2중대")]), t3, f), known, t3, f)
    assert (d.kind, d.field, d.quote) == ("edit", "소속", "2중대")  # 새 정보 → 입력
    assert I.decide(I.parse(_raw(reply=True), t3, f), known, t3, f).kind == "answer"
    assert I.decide(None, known, t3, f).kind == "ask"


def test_known_values_reads_case(api):
    c = _new(api)
    case = _case(api, c)
    vals = I.known_values(case)
    assert all(isinstance(v, str) and v for v in vals)


def test_question_without_case_info_searches_keywords(api):
    c = _new(api)
    rev = _case(api, c)["revision"]
    t = "징계혐의자에게 의견진술 기회를 줘야 하나"

    def router(text, question, step, fields):
        return I.parse(_raw(keywords=["의견진술 기회"]), text, fields)
    msgs = _say(api, c, t, router)
    ans = [m for m in msgs if m["type"] == "answer"]
    assert ans and ans[0]["payload"]["question"] == t
    assert ans[0]["payload"].get("search_question") == "의견진술 기회" and ans[0]["payload"].get("search_keywords")
    assert ans[0]["payload"]["status"] == "cited"
    assert _case(api, c)["revision"] == rev  # 사건 정보 그대로


def test_without_ai_only_clear_questions_reask():
    # AI가 없으면 묻는 꼴이 뚜렷한 말만 되묻고, 모호한 현재형 답('보고해요')·명사+요 답은 그대로 답으로 받는다.
    for t in ("징계혐의자에게 의견진술 기회를 줘야 하나", "이 경우 감경이 가능한지", "징계시효 기산점을 어떻게 확인해"):
        assert I.likely_question(t), t
    for t in ("대대장에게 보고해요", "14시부터 15시 30분까지요", "나중에 알려 드릴게요.", "위병소 근무일지요."):
        assert not I.likely_question(t), t
    assert I.is_ambiguous("대대장에게 보고해요")  # AI가 있으면 AI가 본다
