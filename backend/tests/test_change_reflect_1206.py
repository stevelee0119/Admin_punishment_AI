"""4단계 '조사해 보니 처음 말씀과 달라진 점이 있나요?' — 달라진 내용을 징계혐의사실에 반영한다(2026-12-06 사용자 요청).

'달라진 내용을 설명하면, 징계혐의사실을 분석해서 달라진 부분을 수정해서 반영하도록 해야 해.'
문장 목록이 아니라 꼴로 읽는다(`dialogue/revise.py`): 값의 모양(날짜·시각·횟수·금액), 칸 이름(장소·부위·도구·이유·피해자),
지금 적힌 값('A가 아니라 B'의 A). 조사한 날짜·시각·횟수처럼 이 일의 값이 아닌 말은 건드리지 않는다.
어느 일·어느 값인지 가릴 수 없으면 바꾸지 않고 묻는다(짐작하지 않음). 가상 문장, AI 없음.
"""
from __future__ import annotations

import pytest

from app.dialogue import revise as RV
from app.services import allegation as AL
from app.dialogue import revise_text
from app.dialogue import revise_words
from tests.flow24 import flow  # noqa: F401


def _sentence(flow, cid: str, pos: int = 1) -> str:  # noqa: F811
    case = flow.case(cid)
    act = next(a for a in case["acts"] if a["position"] == pos)
    return AL.compose_act(case, act)


# ---- 달라진 값을 혐의사실에 반영한다 ----
@pytest.mark.parametrize("variant,text,want,pos,shown,gone", [
    # 횟수: 옛 값을 말하거나 말하지 않거나
    ("base", "횟수는 2회가 아니라 3회였습니다", {}, 1, "3회 때려", "2회"),
    ("base", "3회 때렸다고 합니다", {}, 1, "3회 때려", "2회"),
    ("base", "2회가 아니고 3회였어요", {}, 1, "3회 때려", "2회"),
    # 부위·수단: 조사 꼴을 새 낱말에 맞춘다('주먹으로으로' 금지)
    ("base", "뺨이 아니라 가슴을 때린 것으로 확인됐습니다", {}, 1, "가슴을 손바닥으로", "뺨"),
    ("base", "손바닥이 아니라 주먹으로 때렸습니다", {}, 1, "뺨을 주먹으로 2회", "으로으로"),
    ("base", "부위는 가슴이었습니다", {}, 1, "가슴을 손바닥으로", "뺨"),
    ("base", "도구는 몽둥이였습니다", {}, 1, "뺨을 몽둥이로", "손바닥"),
    # 장소: 서술어('…였습니다')를 값에 넣지 않는다
    ("base", "2생활관이 아니라 화장실이었습니다", {"act1/location": "화장실"}, 1, "화장실에서", "2생활관"),
    ("base", "장소는 화장실이었습니다", {"act1/location": "화장실"}, 1, "화장실에서", "2생활관"),
    ("base", "장소는 2생활관 앞 복도였습니다", {"act1/location": "2생활관 앞 복도"}, 1, "2생활관 앞 복도에서", "였습니다"),
    ("base", "2생활관에서 3생활관으로 정정합니다", {"act1/location": "3생활관"}, 1, "3생활관에서", "2생활관"),
    ("base", "장소가2생활관이아니고 3생활관 이엇음", {"act1/location": "3생활관"}, 1, "3생활관에서", "2생활관"),  # 개발 세트 K4-006
    # 동기
    ("base", "이유는 청소를 안 해서였습니다", {"act1/circumstance": "청소를 안 해서"}, 1, "청소", "말을 안 들었다"),
    ("base", "말을 안 들어서가 아니라 청소를 안 해서 때렸다고 합니다", {"act1/circumstance": "청소를 안 해서"}, 1, "청소", "말을 안 들었다"),
    # 일시
    ("base", "실제로는 22시경이었다고 합니다", {"act1/time_text": "22:00"}, 1, "22:00경", "21:30"),
    ("base", "시각이 21시 30분이 아니라 22시였어요", {"act1/time_text": "22:00"}, 1, "22:00경", "21:30"),
    ("base", "일시는 11월 4일 22시 10분이었습니다", {"act1/date_exact": "2026-11-04", "act1/time_text": "22:10"}, 1,
     "2026. 11. 4. 22:10경", "11. 3."),
    ("base", "3일이 아니라 4일이었습니다", {"act1/date_exact": "2026-11-04"}, 1, "2026. 11. 4.", "11. 3."),
    # 한 문장에 두 가지
    ("base", "횟수는 한 번이었고 장소도 화장실이었답니다", {"act1/location": "화장실"}, 1, "화장실에서", "2회"),
    # 일이 둘인 사건: 번호·지금 값·값이 적힌 일로 가린다
    ("multi", "두 번째 일 도박 금액이 30만 원이 아니라 45만 원으로 확인됐어요.", {"act2/amount": "45만 원"}, 2, "45만 원", "30만"),  # 개발 세트 K4-011
    ("multi", "도박 금액이 30만 원이 아니라 50만 원이었습니다", {"act2/amount": "50만 원"}, 2, "50만 원", "30만"),
    ("multi", "시각이 22시가 아니라 23시였습니다", {"act2/time_text": "23:00"}, 2, "23:00경", "22:00"),
    ("multi", "11월 12일이 아니라 11월 13일이었습니다", {"act2/date_exact": "2026-11-13"}, 2, "2026. 11. 13.", "11. 12."),
    ("multi", "매점이 아니라 PX였습니다", {}, 1, "PX에", "매점"),
    ("multi", "두 번째 일 장소는 4생활관이었습니다", {"act2/location": "4생활관"}, 2, "4생활관에서", "3생활관"),
    # 근무지 이탈: 시작·종료 시각
    ("multi", "첫번째 일 복귀시각 1440 아니고 1510임", {"act1/leave_to": "15:10"}, 1, "15:10경까지", "14:40"),  # 개발 세트 K4-012
    ("multi", "14시 10분부터 이탈했고 15시 20분에 복귀했습니다",
     {"act1/leave_from": "14:10", "act1/leave_to": "15:20", "act1/time_text": "14:10"}, 1, "14:10경부터 15:20경까지", "14:40"),
    ("multi", "근무지 이탈은 14시부터 15시까지였습니다", {"act1/leave_to": "15:00"}, 1, "14:00경부터 15:00경까지", "14:40"),
    ("multi", "복귀 시각은 15시였습니다", {"act1/leave_to": "15:00"}, 1, "15:00경까지", "14:40"),
    # 금품: 금액·장소·물건
    ("money", "50만원이 아니라 70만원이었습니다", {}, 1, "70만원", "50만원"),
    ("money", "인근 식당이 아니라 부대 앞 카페였습니다", {"act1/location": "부대 앞 카페"}, 1, "부대 앞 카페에서", "부대 부대"),
    ("money", "현금이 아니라 상품권이었습니다", {}, 1, "상품권 50만원", "현금"),
    ("money", "받은 날이 10월 15일이 아니라 10월 16일이었다고 업체 직원이 진술했습니다. 장소랑 시각은 그대로고요.",
     {"act1/date_exact": "2026-10-16"}, 1, "2026. 10. 16.", "10. 15."),  # 개발 세트 K4-017
])
def test_change_is_reflected_in_allegation(flow, variant, text, want, pos, shown, gone):  # noqa: F811
    t = flow.turn(variant, 4, "change", text)
    assert t.diff.get("case/allegation_change") == "changed", (text, t.diff)
    for k, v in want.items():
        assert t.diff.get(k) == v, (text, k, t.diff)
    line = _sentence(flow, t.cid, pos)
    assert shown in line and gone not in line, (text, line)
    assert t.next != "change", (text, t.next)          # 같은 질문을 되풀이하지 않는다


# ---- 이 일의 값이 아닌 말은 혐의사실을 건드리지 않는다 ----
@pytest.mark.parametrize("variant,text", [
    ("base", "12월 3일 피해자 조사에서 3회 맞았다고 진술했습니다"),   # 조사한 날·진술 속 횟수
    ("base", "피해자를 3회 면담했는데 같은 내용이었습니다"),           # 면담 횟수
    ("base", "입원 5일 진단을 받았습니다"),
    ("base", "2번 초소 근무 중이었습니다"),
    ("base", "피해자는 처벌을 원하지 않는다고 합니다"),               # '피해자'가 칸 이름이 아니라 주어
    ("multi", "15시부터 조사를 시작했는데 같은 진술이었습니다"),       # 조사 시각('시작'은 이탈 시작이 아니다)
    ("multi", "15시에 끝난 조사에서 같은 진술이었습니다"),
    ("base", "다시 한번 확인해 보니 같은 내용이었습니다"),             # '한번'은 횟수가 아니다
])
def test_other_facts_do_not_touch_the_acts(flow, variant, text):  # noqa: F811
    t = flow.turn(variant, 4, "change", text)
    assert not [k for k in t.diff if k.startswith("act")], (text, t.diff)


def test_no_change_is_recorded(flow):  # noqa: F811
    t = flow.turn("base", 4, "change", "달라진 건 없습니다")
    assert t.diff == {"case/allegation_change": "none"} and t.next == "decision"


def test_other_field_date_is_not_an_act_date(flow):  # noqa: F811
    """다른 칸의 날짜를 고쳐 달라는 말(개발 세트 G4-005)은 행위 일시·기간으로 읽지 않는다. 앞 문장의 '달라진 건 없다'는 그대로 받는다."""
    t = flow.turn("base", 4, "change", "조사 결과 사실관계가 달라진 건 없습니다. 다만 아까 피해자 개최일시 안내 신청일을 "
                                        "2026년 12월 4일로 잘못 적었는데 12월 3일로 고쳐 주세요.")
    assert not [k for k in t.diff if k.startswith("act")], t.diff
    assert t.diff.get("case/allegation_change") == "none", t.diff


def test_label_word_inside_old_value(flow):  # noqa: F811
    """칸 이름이 옛 값의 일부('피해자가 피해자 A가 아니라 …')여도 옛 값 전체를 바꾼다."""
    t = flow.turn("base", 4, "change", "피해자가 피해자 A가 아니라 박가상 일병이었습니다")
    assert t.diff.get("act1/target") == "박가상 일병", t.diff


# ---- 가릴 수 없으면 묻는다 ----
def test_which_act_is_asked_then_read_with_the_number(flow):  # noqa: F811
    """일이 둘인데 어느 일의 장소인지 말하지 않았다: 바꾸지 않고 묻고, '두 번째 일'이라고만 답해도 앞 말을 그 일로 읽는다."""
    t = flow.turn("multi", 4, "change", "장소는 화장실이었습니다")
    assert t.held and "어느 일" in t.text() and "두 번째 일" in t.text(), (t.diff, t.text())
    t2 = flow.say(t.cid, 4, "두 번째 일이에요")
    assert t2.diff.get("act2/location") == "화장실" and t2.diff.get("case/allegation_change") == "changed", t2.diff
    assert "act1/location" not in t2.diff


def test_vague_change_shows_sentence_then_records_without_rewriting(flow):  # noqa: F811
    """달라졌다고만 하면 지금 혐의사실을 보여 주고 어디가 어떻게 달라졌는지 묻는다(저장하지 않음).
    두 번째에도 읽지 못하면 '변경 있음'만 적고 문장은 그대로 둔다고 알린다(같은 질문을 되풀이하지 않음)."""
    t = flow.turn("base", 4, "change", "네 있어요")
    # 2026-12-13 사용자 목표: 같은 일반 문구가 아니라 그 말을 되짚고 이 사건 기록의 값을 보인다(혐의사실 문장도 함께)
    assert t.held and "징계혐의자는" in t.text() and "‘네 있어요’를" in t.text() and "장소 ‘2생활관’" in t.text(), t.text()
    t2 = flow.say(t.cid, 4, "피해자 진술이 조금 달라졌어요")
    assert t2.diff == {"case/allegation_change": "changed"}, t2.diff
    assert "바꾸지 않고" in t2.text() and t2.next == "decision"


def test_vague_then_specific_answer_is_reflected(flow):  # noqa: F811
    t = flow.turn("base", 4, "change", "네 있어요")
    t2 = flow.say(t.cid, 4, "횟수가 2회가 아니라 3회였어요")
    assert t2.diff.get("case/allegation_change") == "changed" and "3회 때려" in _sentence(flow, t.cid), t2.diff


def test_said_value_already_in_allegation(flow):  # noqa: F811
    """'3회라고 했는데 실제로는 2회': 혐의사실에 이미 2회로 적혀 있으면 고치지 않고 알린다."""
    t = flow.turn("base", 4, "change", "3회라고 했는데 실제로는 2회였습니다")
    assert t.diff == {"case/allegation_change": "none"}, t.diff
    assert "이미" in t.text() and "2회 때려" in _sentence(flow, t.cid)


def test_addition_or_denial_is_not_guessed(flow):  # noqa: F811
    """더해진 행위·부인처럼 값으로 읽을 수 없는 말은 혐의사실을 바꾸지 않고 어떻게 달라졌는지 묻는다."""
    for text in ("뺨을 때린 뒤에 욕설도 했다고 합니다", "폭행은 사실이 아닌 것으로 확인됐습니다"):
        t = flow.turn("base", 4, "change", text)
        assert t.held and f"‘{text}’" in t.text() and "어느 부분에 어떻게 넣을지" in t.text(), (text, t.diff)


# ---- 말로 고치기·이름표 말도 '변경 있음'으로 이어진다 ----
def test_edit_command_at_change_question_counts_as_change(flow):  # noqa: F811
    t = flow.turn("base", 4, "change", "장소를 화장실로 바꿔 줘")
    assert t.diff.get("act1/location") == "화장실" and t.diff.get("case/allegation_change") == "changed", t.diff
    assert t.next == "decision"


# ---- 부품 ----
@pytest.mark.parametrize("text,old,new,want", [
    ("뺨을 손바닥으로 때렸다", "손바닥", "주먹", "뺨을 주먹으로 때렸다"),
    ("뺨을 손바닥으로 때렸다", "뺨", "가슴", "가슴을 손바닥으로 때렸다"),
    ("가슴을 주먹으로 때렸다", "가슴", "배", "배를 주먹으로 때렸다"),
    ("2생활관에서 때렸다", "2생활관", "화장실", "화장실에서 때렸다"),
    ("현금 50만원을 받았음", "현금", "상품권", "상품권 50만원을 받았음"),
])
def test_swap_fits_josa(text, old, new, want):
    assert revise_words.swap(text, old, new) == want


@pytest.mark.parametrize("text,want", [
    ("횟수는 한 번이었고 장소도 화장실이었답니다", ["횟수는 한 번이었고", "장소도 화장실이었답니다"]),
    ("3회라고 했는데 실제로는 2회였습니다", ["3회라고 했는데 실제로는 2회였습니다"]),   # 견주는 말은 붙여 둔다
    ("2회가 아니고 3회였어요", ["2회가 아니고 3회였어요"]),
])
def test_units_keep_contrast_together(text, want):
    assert revise_text._units(text) == want  # noqa: SLF001
