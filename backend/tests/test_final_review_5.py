"""계획 5 최종 검토 반영: 시행일·중복 조문, 정리 요청 변형, 관련 없는 근거, AI 사용 중 멈춤, 입력 길이. 가상 값만."""
from __future__ import annotations

from app.dialogue import engine as E
from app.dialogue import qa
from app.retrieval import answer as A
from tests.test_dialogue_engine import _case, _db, fake_extractor
from tests.test_dialogue_review import _new


def test_sources_only_effective_and_unique(api):
    db = _db(api)
    # 제59조는 절차 조문이라 행위일이 개정 앞이어도 지금 시행 중인 판 하나만 보인다(2027-01-02 사용자 결정: 판정은 새 자료 기준).
    # 행위 때의 글로 답하는 조문은 test_asof_0102가 본다.
    for day, bad in (("2026-11-30", "LAW_MPA:제59조"), ("2026-12-15", "LAW_MPA:제59조")):
        s = A.find_sources(db, "징계의 절차는 어떻게 되나요?", on_date=day)
        keys = [(x["doc_id"], x["article_locator"]) for x in s]
        assert len(keys) == len(set(keys)) and bad not in [x["id"] for x in s], (day, keys)


def test_facts_request_variants_not_saved_as_facts(api):
    c = _new(api)
    for t in ("지금까지 내용 정리해 주세요", "지금까지 정리한 내용 좀 보여 줘", "요약 좀 해 주세요", "정리한 거 보여 주세요"):
        m = E.handle(_db(api), _case(api, c), 1, t, fake_extractor, None)
        assert any(x["type"] == "facts" for x in m), t
        assert not _case(api, c)["acts"], t


def test_irrelevant_questions_get_no_sources(api):
    db = _db(api)
    for q in ("담당자는 누구예요?", "날짜를 모르면 어떻게 해요?", "지금까지 정리된 내용 보여줘", "오늘 점심 뭐 먹어요?"):
        assert A.find_sources(db, q) == [], q
    assert A.find_sources(db, "출석통지서는 언제까지 보내야 하나요?")


def test_prompt_fits_token_budget():
    src = [{"document_name": "군인 징계령", "article_locator": f"제{i}조", "title": "가" * 20, "quotes": ["나" * 600, "다" * 600]} for i in range(3)]

    class Tok:  # 글자당 1토큰으로 셈(보수적)
        n_ctx = 2048

        def count(self, text):
            return len(text)
    trimmed = qa.fit_sources("라" * 300, src, Tok(), max_tokens=64)
    system, user = qa.build_prompt("라" * 300, trimmed)
    assert len(system) + len(user) + 64 + qa.TOKEN_MARGIN <= 2048 and trimmed
