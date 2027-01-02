"""조문을 이름으로 부르면 지금 시행 중인 판을 준다(2027-01-01). 개정으로 같은 조가 두 판 있으면('…제59조' ~2026-12-09, '…제59조@2026-12-10')
예전에는 늘 옛 판이 나와, 안내에서 조문을 누르면 이미 바뀐 글이 보였다. 행위일의 조문을 쓰는 의무 조항은 고른 판 그대로 둔다."""
from __future__ import annotations

from app.retrieval import cite, knowledge
from tests.test_dialogue_engine import _db


def test_name_resolves_to_the_version_in_force(api):
    db = _db(api)
    assert knowledge.current_id(db, "LAW_MPA:제59조", "2026-12-09") == "LAW_MPA:제59조"
    assert knowledge.current_id(db, "LAW_MPA:제59조", "2026-12-10") == "LAW_MPA:제59조@2026-12-10"
    assert knowledge.current_id(db, "LAW_MPA:제58조", "2026-12-10") == "LAW_MPA:제58조"  # 판이 하나면 그대로
    assert knowledge.current_id(db, "LAW_MPA:제9999조", "2026-12-10") == "LAW_MPA:제9999조"
    assert knowledge.current_id(db, "LAW_MPA:제59조@2026-12-10", "2026-12-10") == "LAW_MPA:제59조@2026-12-10"


def test_guidance_sources_and_links_show_the_current_text(api, monkeypatch):
    db = _db(api)
    monkeypatch.setattr(knowledge, "_today", lambda: "2027-01-01")
    got = knowledge.get_articles(db, ["LAW_MPA:제59조"])
    assert got[0]["id"] == "LAW_MPA:제59조@2026-12-10"
    assert "지위나 관계 등의 우위" in knowledge.get_article(db, got[0]["id"])["text"]
    assert [r["id"] for r in cite.refs(db, "군인사법 제59조제8항에 따라 통보한다")] == ["LAW_MPA:제59조@2026-12-10"]
    # 행위일 기준으로 고른 조문은 바꾸지 않는다
    assert knowledge.get_articles(db, ["LAW_MSB:제34조"], exact=True)[0]["id"] == "LAW_MSB:제34조"
