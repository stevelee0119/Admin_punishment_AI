"""별표 수치 범위 행 찾기(2026-12-06 사용자 결정): 질문의 숫자가 드는 행을 원문 그대로 발췌한다.
처분 수위는 판단하지 않는다. 범위의 수·단위는 행 원문에서 읽는다. 가상 질문만."""
from __future__ import annotations

import json
from decimal import Decimal as D
from pathlib import Path

from app.retrieval import answer as A
from app.retrieval import ranges as R
from tests.test_answer_sources import _db

BY = Path(__file__).resolve().parents[2] / "packages/content/raw/byeolpyo"
ROW_MID = "1. 최초 음주운전을 한 경우 / 나. 자전거등 외 음주운전의 경우 / 2) 혈중알코올농도가 0.08퍼센트 이상 0.2퍼센트 미만인 경우 — 처리기준: 강등 - 정직"
ROW_CELLS = "1. 금품을 받거나 제공한 경우 — 100만원 미만 수동: 강등 - 감봉; 100만원 미만 능동: 해임 - 정직; 100만원 이상: 파면 - 강등"


def _quotes(api, q, doc, loc):
    return [x for s in A.find_sources(_db(api), q) if (s["doc_id"], s["article_locator"]) == (doc, loc) for x in s["quotes"]]


def test_row_ranges_are_read_from_the_row_text():
    assert R.ranges(ROW_MID) == [("퍼센트", [(">=", D("0.08")), ("<", D("0.2"))])]
    assert R.ranges("3회 이상 음주운전 — 처리기준: 파면-해임") == [("회", [(">=", D("3"))])]
    assert R.ranges(ROW_CELLS) == [("원", [("<", D("1000000"))]), ("원", [("<", D("1000000"))]), ("원", [(">=", D("1000000"))])]
    assert R.ranges("2회 음주운전 — 처리기준: 파면-강등") == []  # 비교 말이 없으면 범위가 아니다


def test_negated_comparator_is_inverted():
    assert R.ranges("금품수수액 등의 5배를 초과하지 않는 범위") == [("배", [("<=", D("5"))])]


def test_question_numbers_use_the_row_units():
    assert R.quantities("혈중알코올농도 0.06%였어요", {"퍼센트"}) == [(D("0.06"), "퍼센트")]
    assert R.quantities("0.06 퍼센트, 3회째", {"퍼센트", "회"}) == [(D("0.06"), "퍼센트"), (D("3"), "회")]
    assert R.quantities("150만 원을 받았어요", {"원"}) == [(D("1500000"), "원")]
    assert R.quantities("1,500,000원", {"원"}) == [(D("1500000"), "원")]
    assert R.quantities("혈중알코올농도 0.06%", {"회"}) == []  # 행에 없는 단위는 읽지 않는다


def test_dates_and_times_are_not_quantities():
    assert R.quantities("2026년 12월 1일 14시 30분에 3회 했어요", {"년", "월", "일", "시", "분", "회"}) == [(D("3"), "회")]
    assert R.quantities("2026. 12. 1. 15:00경", {"년", "일"}) == []


def test_fits_true_false_or_not_applicable():
    assert R.fits(ROW_MID, "혈중알코올농도 0.1퍼센트") is True
    assert R.fits(ROW_MID, "0.08%") is True       # 이상: 경계 포함
    assert R.fits(ROW_MID, "0.2%") is False       # 미만: 경계 제외
    assert R.fits(ROW_MID, "0.06%") is False
    assert R.fits(ROW_MID, "3회째 음주운전") is None  # 이 행에는 횟수 범위가 없다
    assert R.fits(ROW_MID, "음주운전 징계 기준은?") is None
    assert R.fits("최초 음주운전 / 혈중알코올농도가 0.08퍼센트 이상 또는 음주측정 불응 — 처리기준: 강등-정직", "0.06%") is False


def test_cells_in_one_row_are_alternatives():
    assert R.fits(ROW_CELLS, "50만원을 받았어요") is True
    assert R.fits(ROW_CELLS, "300만원을 받았어요") is True


def test_low_value_quotes_only_the_row_it_falls_in(api):
    for q in ("혈중알코올농도 0.06%로 음주운전을 했으면 징계 기준이 어떻게 되나요?", "혈중알코올농도 0.06퍼센트 음주운전 처리기준"):
        a = _quotes(api, q, "ADM_3084", "별표2")
        b = _quotes(api, q, "RUL_MDD", "별표1의4")
        assert any("0.08퍼센트 미만" in x for x in a) and not any("0.08퍼센트 이상" in x for x in a), (q, a)
        assert any("0.08퍼센트 미만인 경우" in x for x in b) and not any("0.08퍼센트 이상" in x or "0.2퍼센트 이상" in x for x in b), (q, b)


def test_high_value_reaches_the_last_row(api):
    b = _quotes(api, "혈중알코올농도 0.25퍼센트 음주운전 징계 기준은?", "RUL_MDD", "별표1의4")
    assert any("0.2퍼센트 이상인 경우" in x for x in b) and not any("미만" in x.split(" — ")[0] for x in b), b
    a = _quotes(api, "혈중알코올농도 0.25퍼센트 음주운전 징계 기준은?", "ADM_3084", "별표2")
    assert any("0.08퍼센트 이상" in x for x in a) and not any("0.08퍼센트 미만" in x for x in a), a


def test_boundary_value_goes_to_the_inclusive_row(api):
    b = _quotes(api, "혈중알코올농도 0.08% 음주운전", "RUL_MDD", "별표1의4")
    assert any("0.08퍼센트 이상 0.2퍼센트 미만" in x for x in b) and not any("0.08퍼센트 미만인 경우" in x for x in b), b


def test_amount_picks_the_matching_row(api):
    a = _quotes(api, "수당을 150만원 부정수령했으면 처리기준은?", "ADM_3084", "별표1의2")
    assert any("부당수령 금액: 100만원 이상" in x for x in a) and not any("부당수령 금액: 100만원 미만" in x for x in a), a


def test_quotes_stay_verbatim_rows(api):
    for q, name in (("혈중알코올농도 0.25퍼센트 음주운전 징계 기준은?", "RUL_MDD_별표1의4"), ("혈중알코올농도 0.06% 음주운전 처리기준", "ADM_3084_별표2")):
        lines = {x.strip() for x in json.loads((BY / f"{name}.json").read_text("utf-8"))["lines"]}
        doc, loc = name.rsplit("_", 1)
        got = _quotes(api, q, doc, loc)
        assert got and all(x in lines for x in got), got


def test_question_without_a_number_is_unchanged(api):
    a = _quotes(api, "음주운전 징계 기준은?", "ADM_3084", "별표2")
    assert a == ["최초 음주운전 / 혈중알코올농도가 0.08퍼센트 미만 — 처리기준: 정직-감봉",
                 "최초 음주운전 / 혈중알코올농도가 0.08퍼센트 이상 또는 음주측정 불응 — 처리기준: 강등-정직"]
    assert _quotes(api, "3회째 음주운전이면 어떻게 되나요?", "ADM_3084", "별표2") == ["3회 이상 음주운전 — 처리기준: 파면-해임"]
