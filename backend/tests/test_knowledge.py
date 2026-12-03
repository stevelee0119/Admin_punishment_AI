"""근거 검색 시험: §9.4, AT-30."""
from __future__ import annotations


def test_packages_installed_and_labelled(api):
    docs = api.get("/v1/knowledge/documents").json()["data"]
    names = {d["doc_id"]: d for d in docs}
    for d in ("LAW_MPA", "DEC_MDD", "RUL_MDD", "ADM_3084", "ADM_2795", "REF_MPM2022", "REF_MPM_YEGYU225", "STAT_DISMISSAL"):
        assert d in names, d
    assert all(d["review_state"] == "under_review" for d in docs)
    assert "법적 효력" in names["REF_MPM2022"]["notice"]


def test_locator_and_text_search(api):
    r = api.get("/v1/knowledge/search", q="징계령 제9조").json()["data"]
    assert any(x["id"] == "DEC_MDD:제9조" for x in r)
    r = api.get("/v1/knowledge/search", q="출석통지서", doc_id="DEC_MDD").json()["data"]
    assert r and all(x["doc_id"] == "DEC_MDD" for x in r)
    r = api.get("/v1/knowledge/search", q="시효").json()["data"]  # 2글자 경로
    assert any(x["id"] == "LAW_MPA:제60조의3" for x in r)


def test_fts_query_syntax_is_literal(api):
    for q in ('" OR 1=1 --', "NEAR(a b)", "*", "징계 AND", "a\"b"):
        assert api.get("/v1/knowledge/search", q=q).status_code == 200


def test_future_version_filtered_by_date(api):
    r = api.get("/v1/knowledge/search", q="제59조", doc_id="LAW_MPA", effective_date="2026-11-29").json()["data"]
    ids = {x["id"] for x in r}
    assert "LAW_MPA:제59조" in ids and "LAW_MPA:제59조@2026-12-10" not in ids


def test_article_detail(api):
    a = api.get("/v1/knowledge/articles/LAW_MPA:제60조의3").json()["data"]
    assert a["title"] == "징계 및 징계부가금 부과 사유의 시효" and "징계 사유가 발생한 날" in a["text"]
    assert api.get("/v1/knowledge/articles/LAW_MPA:제999조").status_code == 404


def test_forms_mapping(api):
    f = api.get("/v1/knowledge/forms").json()["data"]
    ids = {a["id"] for a in f["attachments"]}
    assert "ADM_3084:별지1" in ids and "RUL_MDD:별지제2호서식" in ids
    assert any(c["d_id"] == "D13" for c in f["mapping"]["candidates"])
