"""업무 동의어 사전(RAG 개선안 B): 더하는 낱말은 규정에 실제로 있는 표현이어야 하고, 바꿔 말한 질문이 맞는 조문을 찾아야 한다. 가상 질문만."""
from __future__ import annotations

from app.retrieval import answer as A
from app.retrieval import synonyms as S
from tests.test_answer_sources import _db


def test_synonym_terms_exist_in_corpus(api):
    db = _db(api)
    rows = db.q(f"SELECT title, text FROM source_articles WHERE doc_id IN ({','.join('?' * len(A.LEGAL_DOCS))})", A.LEGAL_DOCS)
    hay = "\n".join((r["title"] or "") + " " + (r["text"] or "") for r in rows)
    missing = sorted({t for _p, terms in S.SYNONYMS for t in terms if t not in hay})
    assert missing == []


def test_expand_maps_colloquial_words():
    assert "상호간" in S.expand("병사끼리 명령이나 지시를 해도 되나요?")
    assert {"제척", "기피"} <= set(S.expand("징계위원 중에 친한 사람이 있으면 바꿀 수 있나요?"))
    assert "감경" in S.expand("표창 받은 적 있으면 징계를 줄여 주나요?")
    assert S.expand("징계위원회는 몇 명으로 구성되나요?") == []


def _top(api, q):
    return [f"{s['doc_id']}:{s['article_locator']}" for s in A.find_sources(_db(api), q)]


def test_paraphrased_questions_find_articles(api):
    assert "LAW_MSB:제35조" in _top(api, "병사끼리 명령이나 지시를 해도 되나요?")
    assert {"ADM_3084:제30조", "LAW_MPA:제58조의3"} & set(_top(api, "위원이 혐의자 친척이면 빠져야 하나요?"))
    assert {"ADM_3084:제25조", "DEC_MDD:제9조"} & set(_top(api, "징계위원회 열기 전에 당사자한테 언제까지 알려줘야 해?"))
