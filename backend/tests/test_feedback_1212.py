"""2026-12-12 Windows 실측에서 찾은 결함: 6단계 '도움 준 사람' 누락(12-11 퇴보), 반영 알림의 내부 값('applicable') 노출,
1단계 혐의사실 규칙 문장(장소 옮기기·이음 어미 끝·소수점 띄움)과 AI 정리 뒤 날짜의 '에'."""
import pytest

from app.dialogue import late as L
from app.dialogue import polish as P
from app.dialogue import style as ST
from app.services.allegation import join_decimal, to_past
from app.dialogue import engine_msgs
from app.dialogue import read_place
from app.dialogue import late_attend


# 6단계 출석: 출석·변호인 말고 다른 사람을 말하면 정해진 문장으로 바꾸지 않는다(개발 D115)
@pytest.mark.parametrize("text", ["대상자가 출석했고 중대장이 도움을 줬습니다.", "출석했어요. 소대장이 같이 왔어요"])
def test_other_participant_is_kept(text):
    assert late_attend.participation_other(text)


@pytest.mark.parametrize("text", ["본인이 출석했고 변호인은 없었어요", "대상자 본인이 출석했어요, 변호인은 없었고요", "네 출석했어요",
                                  "2026년 12월 15일 14시에 열렸고 대상자 본인이 출석했어요, 변호인은 없었고요"])
def test_plain_attendance_uses_fixed_sentence(text):
    assert not late_attend.participation_other(text)


def test_enum_values_are_shown_in_korean():
    for v in ("applicable", "not_applicable", "reduced"):
        assert v in engine_msgs._WORD and not engine_msgs._WORD[v].isascii()  # noqa: SLF001


# 장소 찾기: 날짜 조각·조사 붙은 앞 낱말·둘째 날짜 뒤 마디는 장소가 아니다
@pytest.mark.parametrize("text,place", [
    ("11. 20. 생활관에서 박가상 일병의 지갑에서 현금을 훔쳤고 이 사실이 11. 25. 피해자 신고로 드러났습니다.", "생활관"),
    ("11. 15. 술을 마시고 운전을 했다가 11. 18. 부대 자체 조사에서 적발됨.", None),
    ("김가상 하사가 12. 2. 면허 없이 3. 5톤 트럭을 영내에서 운전했음.", "영내"),
    ("11. 12. 사격훈련 뒤 5. 56mm 공포탄 3발을 반납하지 않고 숨겼다가 11. 14. 관물대 점검에서 발견됨", None),
    ("어제 생활관에서 때렸어", "생활관"),
    ("12월 1일 중대 행정반에서 후임을 때렸어", "중대 행정반"),
    ("11. 8. 근무지를 이탈하여 10. 2km 떨어진 시내 PC방에서 놀았다", "시내 PC방"),
    ("11. 18. 부대 자체 조사에서 적발됨", "부대 자체 조사"),      # 두 낱말만 떼면 '부대'가 홀로 남는다
    ("12. 1. 육군 본부 정문 앞에서 후임을 때렸어", "육군 본부 정문 앞"),
    ("12. 1. 오후 3시 1중대 행정반에서 때렸어", "1중대 행정반"),
    ("2026년 11월 20일 16시경 인사기획과 사무실에서 피해자 B의 허리를 감쌌다", "인사기획과 사무실"),  # '과'는 부서 이름 끝
])
def test_place_from_act_sentence(text, place):
    assert read_place._loc(text) == place  # noqa: SLF001


@pytest.mark.parametrize("raw,want", [
    ("근무지를 이탈하여 10. 2km 떨어진 시내 PC방에 갔다가", "근무지를 이탈하여 10. 2km 떨어진 시내 PC방에 갔다."),
    ("공포탄 3발을 반납하지 않고 숨겼다가", "공포탄 3발을 반납하지 않고 숨겼다."),
    ("술을 마시고 운전을 했다가", "술을 마시고 운전을 하였다."),
])
def test_connective_end_is_closed(raw, want):
    assert ST.written(to_past(raw), None) == want


@pytest.mark.parametrize("text,want", [
    ("3. 5톤 트럭", "3.5톤 트럭"), ("10. 2km 떨어진", "10.2km 떨어진"), ("5. 56mm 공포탄", "5.56mm 공포탄"),
    ("혈중알코올농도 0. 08%", "혈중알코올농도 0.08%"),
    ("12. 3. 행정반", "12. 3. 행정반"), ("12. 3일", "12. 3일"), ("11. 20. 생활관", "11. 20. 생활관"),
])
def test_decimal_with_space_is_joined(text, want):
    assert join_decimal(text) == want


def test_polish_drops_josa_after_date():
    rule = "징계혐의자는 2026. 11. 9. 헌병에게 발각되었다."
    out = P.ask_with(lambda *a, **k: {"text": "징계혐의자는 <1>에 헌병에게 발각되었다."}, rule)
    assert out == rule


def test_polish_keeps_josa_after_date_when_said():
    rule = "징계혐의자는 12. 5.에 보고서를 내라고 지시하였다."
    out = P.ask_with(lambda *a, **k: {"text": "징계혐의자는 <1>에 보고서를 내라고 지시하였다."}, rule)
    assert out == rule
