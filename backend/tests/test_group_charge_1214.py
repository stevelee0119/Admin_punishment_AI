"""같은 징계건명의 사실을 한 항으로 묶기(2026-12-14 사용자 요청). 가상 값만."""
from __future__ import annotations

from app.services import allegation as AL
from app.dialogue import engine_slots
from app.dialogue import engine_text

D27 = "군인의 지위 및 복무에 관한 기본법 제27조 제1항 제4호에 따르면 군인은 그 밖에 군기를 문란하게 하는 행위를 하여서는 아니 된다."
D26 = ("군인의 지위 및 복무에 관한 기본법 제26조에 따르면 군인은 어떠한 경우에도 구타, 폭언, 가혹행위 및 집단 따돌림 등 "
       "사적 제재를 하거나 직권을 남용하여서는 아니 된다.")
CAT = "품위유지의무위반(폭행·협박·상해·명예훼손·모욕)"
CONCL = "이로써 징계혐의자는 품위유지의무를 위반(폭행·협박·상해·명예훼손·모욕)하였다."


def _f(date, time):
    k = "known"
    return {"date_mode": {"value": "exact", "knowledge_state": k}, "date_exact": {"value": date, "knowledge_state": k},
            "time_text": {"value": time or None, "knowledge_state": k}}


def test_same_charge_is_one_item_with_sub_items_merged_duty_and_one_conclusion():
    a = f"{D27}\n그럼에도 불구하고 징계혐의자는 2024. 12. 3. 08:00경 회계과 사무실에서 요구하였다.\n{CONCL}"
    b = f"{D26}\n그럼에도 불구하고 징계혐의자는 2024. 12. 3. 23:00경 예산과 사무실에서 소리를 질렀다.\n{CONCL}"
    rows = AL.group_rows([(CAT, a, _f("2024-12-03", "08:00")), (CAT, b, _f("2024-12-03", "23:00"))])
    assert len(rows) == 1
    text = rows[0]
    assert text.startswith(f"1. {CAT}\n")
    assert ("군인의 지위 및 복무에 관한 기본법 제27조 제1항 제4호에 따르면 군인은 그 밖에 군기를 문란하게 하는 행위를 하여서는 아니 되고, "
            "제26조에 따르면 군인은 어떠한 경우에도") in text            # 같은 법 이름은 한 번, 앞 문장은 '…되고,'로 이음
    assert text.count("그럼에도 불구하고") == 1 and text.count("이로써") == 1 and text.rstrip().endswith(CONCL)
    assert "  가. 2024. 12. 3. 08시경 관련" in text and "  나. 2024. 12. 3. 23시경 관련" in text
    assert "    징계혐의자는 2024. 12. 3. 08:00경 회계과 사무실에서 요구하였다." in text   # 사실 문장은 그대로


def test_same_duty_written_once_and_other_charges_keep_old_form():
    a = f"{D26}\n그럼에도 불구하고 징계혐의자는 2024. 12. 1. 10:30경 행정반에서 때렸다.\n{CONCL}"
    b = f"{D26}\n그럼에도 불구하고 징계혐의자는 2024. 12. 2. 행정반에서 욕설하였다.\n{CONCL}"
    other = "법령 문장.\n그럼에도 불구하고 징계혐의자는 도박하였다.\n이로써 징계혐의자는 성실의무를 위반하였다."
    rows = AL.group_rows([(CAT, a, _f("2024-12-01", "10:30")), ("성실의무위반", other, {}), (CAT, b, _f("2024-12-02", ""))])
    assert len(rows) == 2 and rows[1] == f"2. 성실의무위반\n{other}"        # 하나뿐인 건명은 예전 그대로, 번호만 다시
    assert rows[0].count(D26) == 1 and "10시 30분경 관련" in rows[0] and "나. 2024. 12. 2. 관련" in rows[0]


def test_duties_that_cannot_be_joined_stay_side_by_side():
    odd = "도로교통법 제44조 제1항에 따라 누구든지 술에 취한 상태에서 자동차등을 운전하여서는 아니 됨"
    assert AL.merge_duties([odd, D26]) == f"{odd} {D26}"
    assert AL.merge_duties([D26, D26]) == D26


def test_any_past_syllable_before_connective_is_closed():
    # '…소리를 질렀고, 12. 5. …'로 나눈 앞 일이 '질렀고.'로 남던 결함(2026-12-14): 받침 ㅆ 음절 + '고·며'는 모두 끝맺는다
    assert engine_text.close_connective("소리를 질렀고") == "소리를 질렀음"
    assert engine_text.close_connective("물건을 가져왔고") == "물건을 가져왔음"
    assert engine_text.close_connective("밥을 먹었으며") == "밥을 먹었음"
    assert engine_text.close_connective("후임을 때리고") != "후임을 때리음"   # 지난 일 꼴이 아니면 이 규칙을 쓰지 않음


def test_more_acts_answer_without_an_act_is_not_a_new_act():
    assert not engine_slots._tells_act("행정반") and not engine_slots._tells_act("생활관이요")
    assert engine_slots._tells_act("12월 7일 행정반에서 후임에게 욕설했어요") and engine_slots._tells_act("후임 일병 피해자 B에게 욕설 함")
