"""④ 조사 정보 빼기(2026-12-12 사용자 결정 '측정 후 결정'): AI 문장 정리가 끝쪽 조사·처리 마디를 통째로 빼는 것만 받는다."""
from app.dialogue import copy as C
from app.dialogue import polish as PL

LEAD = "징계혐의자는 일시불상경 "


def test_trailing_sentence_dropped_is_accepted_and_reported():
    r = LEAD + "후임에게 폭언을 하였다. 피해자는 처벌을 원한다고 하였다."
    c = LEAD + "후임에게 폭언을 하였다."
    assert PL.check(r, c) is None
    assert PL.dropped(r, c) == ["피해자는 처벌을 원한다고 하였다."]


def test_trailing_clause_with_number_dropped_keeps_number_check_on_rest():
    r = "징계혐의자는 2026. 12. 3. 도박 사이트에서 50번 베팅하여 300만 원을 잃었으며, 계좌 내역 2장을 받아 놓았다."
    c = "징계혐의자는 2026. 12. 3. 도박 사이트에서 50번 베팅하여 300만 원을 잃었다."
    assert PL.check(r, c) is None
    assert PL.dropped(r, c) == ["계좌 내역 2장을 받아 놓았다."]


def test_number_in_kept_part_still_guarded():
    r = "징계혐의자는 2026. 12. 3. 도박 사이트에서 50번 베팅하였으며, 계좌 내역을 받아 놓았다."
    c = "징계혐의자는 2026. 12. 3. 도박 사이트에서 5번 베팅하였다."
    assert PL.check(r, c) == "숫자"


def test_middle_act_clause_dropped_is_rejected():
    r = LEAD + "후임 일병에게 매일 전투화를 닦게 하고, 빨래를 시켰으며, 진술서를 받아 놓았다."
    c = LEAD + "후임 일병에게 매일 전투화를 닦게 하고, 진술서를 받아 놓았다."
    assert PL.check(r, c) == "행위 마디 빠짐"


def test_first_clause_never_counts_as_dropped():
    r = LEAD + "보안구역에 개인 휴대전화를 반입하였다. 보안담당관이 적발하였다."
    c = LEAD + "보안담당관이 적발하였다."
    assert PL.dropped(r, c) == []
    assert PL.check(r, c) is not None


def test_no_drop_when_only_reworded():
    r = LEAD + "창고 창고에서 상자를 무단 반출."
    c = LEAD + "창고에서 상자를 무단으로 반출하였다."
    assert PL.dropped(r, c) == []
    assert PL.check(r, c) is None


def test_notice_wording_names_the_dropped_words():
    t = C.POLISH_DROPPED.format(words="피해자는 처벌을 원한다고 하였다.")
    assert "뺐어요" in t and "피해자는 처벌을 원한다고 하였다." in t


def test_prompt_asks_to_drop_only_investigation_clauses():
    assert "조사·처리" in PL.SYSTEM and "하나도 빼지 않는다" in PL.SYSTEM
