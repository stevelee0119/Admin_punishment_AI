"""별표 원문 글자화(RAG 개선안 A): 양정기준 표를 행 단위로 찾아 발췌한다. 가상 질문만."""
from __future__ import annotations

import json
from pathlib import Path

from app.retrieval import answer as A
from tests.test_answer_sources import _db

BY = Path(__file__).resolve().parents[2] / "packages/content/raw/byeolpyo"


def _src(api, q):
    return A.find_sources(_db(api), q)


def test_byeolpyo_rows_keep_row_and_column_names():
    d = json.loads((BY / "ADM_3084_별표2.json").read_text("utf-8"))
    assert any("최초 음주운전" in x and "0.08퍼센트 미만" in x and "처리기준: 정직-감봉" in x for x in d["lines"])
    assert not (BY / "ADM_3084_별표13.json").exists()  # 군무원 양정기준은 뺀다


def test_merged_columns_name_all_headers():
    d = json.loads((BY / "ADM_3084_별표8.json").read_text("utf-8"))
    row = next(x for x in d["lines"] if "가. 성폭력" in x)
    assert "비행의 정도가 중하고 고의가 있는 경우 또는 비행의 정도가 중하고 중과실이거나" in row


def test_sizing_question_quotes_table_row(api):
    s = _src(api, "성희롱한 부사관 징계 기준은?")
    hit = [x for x in s if x["article_locator"] in ("별표3", "별표1의3")]
    assert hit and all("별표" not in q[:6] for x in hit for q in x["quotes"])
    assert any("성희롱" in q for x in hit for q in x["quotes"])


def test_duty_question_prefers_articles_over_tables(api):
    s = _src(api, "윗사람 지시를 안 따르면 어떤 의무 위반이에요?")
    assert s[0]["doc_id"] == "LAW_MSB" and s[0]["article_locator"] == "제25조"
