"""행위를 평가하는 조문은 행위한 날의 글, 절차 조문은 지금 글로 답한다(2027-01-02 사용자 결정: '행위시에 적용되는 법령, 규정이 적용되도록').
부칙이 적용 시점을 따로 정했으면 그것이 먼저다. 자료는 실제 공포된 글과 부칙이다."""
from __future__ import annotations

from pathlib import Path

import pytest

from app.repositories.db import Database
from app.retrieval import answer, asof, knowledge

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    d = Database(tmp_path_factory.mktemp("asof") / "v.db", b"k" * 32)
    knowledge.install_package(d, ROOT / "packages/content/dev-package")
    yield d
    d.close()


def _row(db, article, act):
    return db.q1("SELECT * FROM source_articles WHERE id = ?", (asof.pick(db, article, act),))


def _state(db, article, act):
    return asof.note(db, _row(db, article, act), act)["state"]


def test_duty_and_sanction_articles_follow_the_act_day(db):
    """음주운전 금지(도로교통법 제44조)와 징계시효(군인사법 제60조의3)는 행위한 날의 글이다."""
    assert _row(db, "LAW_RTA:제44조", "2023-08-01")["effective_from"] == "2023-07-04"
    old, now = _row(db, "LAW_MPA:제60조의3", "2024-12-02"), _row(db, "LAW_MPA:제60조의3", "2024-12-03")
    assert old["text"] != now["text"] and old["effective_to"] == "2024-12-02" and now["effective_to"] is None
    n = asof.note(db, old, "2024-12-02")
    assert n["state"] == "old" and n["now"] == "LAW_MPA:제60조의3"
    assert any("종전의 규정에 따른다" in r["text"] for r in n["rules"])  # 부칙 원문을 함께 보인다


def test_procedure_articles_stay_current_whatever_the_act_day(db):
    """통지·위원회 같은 절차 조문은 행위가 오래전이어도 지금 시행 중인 글이다(행위일로 찾아 옛 절차를 보이던 결함)."""
    for article in ("DEC_MDD:제9조", "DEC_MDD:제5조", "LAW_MPA:제59조"):
        assert not asof.by_act(article)
        row = _row(db, article, "2021-01-05")
        assert row["id"] == knowledge.current_id(db, article) and asof.note(db, row, "2021-01-05") is None
    rows = [r for r in answer.legal_rows(db, "2021-01-05") if r["doc_id"] == "LAW_MPA" and r["article_locator"] == "제59조"]
    assert [r["effective_from"] for r in rows] == ["2026-12-10"]


@pytest.mark.parametrize("article, act, state", [
    ("RUL_MDD:별표2", "2023-05-01", "new"),      # 국방부령 제1119호 부칙 제2조: 시행 당시 징계 절차가 진행 중인 사람에게도 적용
    ("ADM_3084:별표2", "2021-03-01", "new"),     # 훈령 제2656호 부칙 제2조: 시행 전 사유로 아직 의결되지 않은 사람에게도 적용
    ("RUL_MDD:별표1", "2023-05-01", "old"),      # 같은 부령 부칙 제3조: 시행 전 사유는 종전의 규정
    ("ADM_3084:제33조", "2022-01-10", "old"),    # 훈령 제2656호 부칙 제3조
    ("ADM_3084:제22조", "2025-01-10", "new"),    # 훈령 제3084호 부칙 제5조: 2024. 12. 3. 이전 사유만 종전의 규정
    ("ADM_3084:제22조", "2024-11-30", "old"),
    ("ADM_3084:제45조", "2024-07-02", "new"),    # 같은 훈령 부칙 제2조: 2024. 7. 2. 이후 사유부터
    ("ADM_3084:제45조", "2024-07-01", "old"),
    ("LAW_MSB:제27조", "2025-03-01", "same"),
    ("ADM_3084:제10조", "2020-12-01", "unknown"),  # 그때의 훈령 글은 자료에 없다 — 모른다고 밝힌다
])
def test_supplementary_provisions_come_first(db, article, act, state):
    assert _state(db, article, act) == state


def test_answer_marks_which_day_the_text_is_from(db):
    found = {s["article_locator"]: s for s in answer.find_sources(db, "징계시효는 몇 년인가요", on_date="2024-06-01")}
    assert found["제60조의3"]["as_of"]["state"] == "old"
    assert "10년" not in " ".join(found["제60조의3"]["quotes"])  # 성폭력 등 10년 시효는 2024. 12. 3. 뒤의 사유부터
    assert all("as_of" not in s for s in answer.find_sources(db, "징계시효는 몇 년인가요"))  # 행위일을 모르면 지금 글만


def test_other_act_days_get_their_own_text(db):
    src = answer.find_sources(db, "징계시효는 몇 년인가요", on_date="2024-06-01")
    asof.add_others(db, src, ["2024-08-01", "2025-02-01"])
    other = next(s for s in src if s["article_locator"] == "제60조의3" and s["doc_id"] == "LAW_MPA")["as_of"]["others"]
    assert other == [{"act_day": "2025-02-01", "id": "LAW_MPA:제60조의3"}]


def test_old_texts_are_not_listed_or_searched(db):
    """법령 보기 목록과 검색에는 지금 글(과 시행 예정인 글)만 있다."""
    assert all("@" not in a["id"] for a in knowledge.list_articles(db, "ADM_3084"))
    assert all("@20" not in r["id"] or r["effective_to"] is None for r in knowledge.search(db, "징계시효"))


def test_articles_without_history_still_work(db):
    """자료에 이력이 없는 조문(옛 자료 묶음)은 예전처럼 시행 기간만 본다."""
    r = dict(_row(db, "LAW_MSB:제27조", None))
    r["history_json"] = None
    assert asof.text_day(r, "2025-03-01") == "2025-03-01" and asof.note(db, r, "2025-03-01")["state"] == "same"
