"""제1항 함께 보기(2026-12-06, 외부 검토 의견 반영).

고른 항이 같은 조 제1항을 가리키는데('제1항에 따라 …') 제1항이 발췌에 없으면, 제1항 본문을 '함께 보는 항'(lead)으로 붙인다.
- 발췌(quotes)와 조문 순위는 바꾸지 않는다. 남은 글자 한도 안에서만 붙인다(고른 항이 밀리지 않게).
- 제1항 본문은 원칙과 단서를 함께 둔다(단서를 말없이 자르지 않는다). 각 호 목록은 빼고 '…'로 표시한다.
- AI 입력(문장 고르기·설명)에는 넣지 않는다(검증된 입력 형식을 바꾸지 않음). 가상 질문만.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from app.dialogue import qa
from app.inference import explainer
from app.retrieval import answer as A
from app.retrieval import passages
from tests.test_answer_sources import _db

EVAL = Path(__file__).resolve().parents[2] / "tests/eval"
Q_WARN = "징계 안 하기로 하면 경고장만 줘도 되나요?"  # 훈령 제21조 ③④를 고른다. ③이 '제1항에 따라'로 시작한다.


def _plain(s: dict) -> dict:
    return {k: v for k, v in s.items() if k != "lead"}


@pytest.mark.parametrize("quote", [
    "③ 제1항에 따라 징계의결을 요구하지 아니하는 경우 징계권자는 경고장을 수여할 수 있다.",
    "② 징계등 심의대상자는 제1항에 규정된 서류나 자료 외에도 열람이나 복사를 신청할 수 있다.",
    "④제1항에도 불구하고 승인권자의 승인을 받아야 하는 경우에는 그러하지 아니하다.",
    "③ 제1항 및 제2항에도 불구하고 다음 각 호의 경우에는 참작하지 않는다.",
])
def test_bare_reference_to_first_paragraph(quote):
    assert A.cites_first(quote)


@pytest.mark.parametrize("quote", [
    "② 징계위원회가 법제56조의2제1항에 따라 징계부가금 부과 의결을 요구받은 때에는 조사하여야 한다.",  # 다른 법의 조문
    "② 징계권자는 제20조제1항에 따른 보고를 받은 때에는 조치하여야 한다.",                              # 다른 조
    "③ 「행정절차법」 제21조 제1항에 따라 사전 통지를 하여야 한다.",
    "④ 같은 조 제1항에 따른 기간은 산입하지 아니한다.",
    "③ 제2항에 따른 피해자의 요청으로 통보하는 경우에는 별지 서식에 따른다.",                          # 제1항이 아님
    "⑤ 제11항에 따른 사항은 따로 정한다.",
    "① 징계권자는 징계의결을 요구할 수 있다.",
])
def test_other_references_are_not_first_paragraph(quote):
    assert not A.cites_first(quote)


def test_first_paragraph_keeps_proviso_and_marks_omitted_items():
    text = ("①징계권자는 다음 각 호의 어느 하나에 해당하면 징계의결을 요구하여야 한다. 다만, 경미한 경우에는 그러하지 아니하다.\n"
            "1. 첫째 사유\n2. 둘째 사유\n②제1항에 따른 요구는 서면으로 한다.")
    lead = A.first_paragraph(text)
    assert lead == "①징계권자는 다음 각 호의 어느 하나에 해당하면 징계의결을 요구하여야 한다. 다만, 경미한 경우에는 그러하지 아니하다. …"
    # 각 호가 없으면 표시 없이 본문 그대로
    assert A.first_paragraph("①위원은 3명 이상으로 한다.\n②제1항의 위원은 장교로 한다.") == "①위원은 3명 이상으로 한다."
    # 항 번호가 없는 조문(한 문단)·빈 글은 함께 볼 항이 없다
    assert A.first_paragraph("징계는 공정하게 하여야 한다.") is None and A.first_paragraph("") is None


def test_long_first_paragraph_is_clipped_visibly():
    lead = A.first_paragraph("①" + "가" * 900 + "\n②제1항에 따른다.")
    assert len(lead) <= passages.QUOTE_MAX and lead.endswith("…")


def test_lead_is_added_when_a_picked_paragraph_cites_it(api):
    db = _db(api)
    s = next(x for x in A.find_sources(db, Q_WARN) if (x["doc_id"], x["article_locator"]) == ("ADM_3084", "제21조"))
    assert not any(q.lstrip().startswith("①") for q in s["quotes"]) and any(A.cites_first(q) for q in s["quotes"])
    lead = s["lead"]
    assert lead.startswith("①")
    raw = next(r for r in A.legal_rows(db) if r["id"] == s["id"])["text"]
    norm = lambda t: re.sub(r"\s+", "", t)  # noqa: E731
    assert norm(lead.removesuffix("…")) in norm(passages._AMEND.sub("", raw))  # 원문 그대로


def test_no_lead_when_first_paragraph_is_already_quoted_or_not_cited(api):
    for s in A.find_sources(_db(api), "징계권자는 누구예요?"):
        if any(q.lstrip().startswith("①") for q in s.get("quotes") or []):
            assert "lead" not in s
    for s in A.find_sources(_db(api), "혈중알코올농도 0.06%면 처리기준이 어떻게 되나요?"):
        if s.get("chapter") == "별표" or s.get("reference"):
            assert "lead" not in s  # 별표·참고자료에는 붙이지 않는다


def _questions() -> list[str]:
    out = []
    for f in ("qa_cases.json", "qa_paraphrase_cases.json"):
        out += [c["q"] for c in json.loads((EVAL / f).read_text("utf-8"))["cases"]]
    return out


def test_quotes_and_ranking_are_unchanged_by_leads(api, monkeypatch):
    """함께 보는 항은 덧붙이기만 한다: 조문·순위·발췌는 붙이지 않을 때와 같고, 전체 글자 수는 한도를 넘지 않는다."""
    db = _db(api)
    qs = _questions()
    with_lead = {q: A.find_sources(db, q) for q in qs}
    monkeypatch.setattr(A, "first_paragraph", lambda text: None)
    n = 0
    for q in qs:
        assert [_plain(s) for s in with_lead[q]] == A.find_sources(db, q)
        legal = [s for s in with_lead[q] if not s.get("reference")]
        assert sum(len(x) for s in legal for x in s["quotes"]) + sum(len(s.get("lead") or "") for s in legal) <= A.TOTAL_MAX
        n += sum(1 for s in with_lead[q] if s.get("lead"))
    assert n >= 3  # 실제 자료에서 이 규칙이 걸리는 발췌가 있다


def test_no_room_means_no_lead_and_quotes_stay(api, monkeypatch):
    db = _db(api)
    before = A.find_sources(db, Q_WARN)
    used = sum(len(x) for s in before if not s.get("reference") for x in s["quotes"])
    monkeypatch.setattr(A, "TOTAL_MAX", used)  # 발췌만으로 한도가 찬 경우
    after = A.find_sources(db, Q_WARN)
    assert [_plain(s) for s in before] == after and not any(s.get("lead") for s in after)


def test_ai_inputs_do_not_include_the_lead(api):
    src = A.find_sources(_db(api), Q_WARN, reference=False)
    assert any(s.get("lead") for s in src)
    bare = [_plain(s) for s in src]
    assert qa.sentences(src) == qa.sentences(bare)
    assert qa.build_prompt(Q_WARN, src) == qa.build_prompt(Q_WARN, bare)
    assert explainer.build_user(Q_WARN, src) == explainer.build_user(Q_WARN, bare)
