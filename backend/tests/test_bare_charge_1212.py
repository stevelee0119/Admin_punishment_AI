"""행동 없이 죄명·평가 명사만 말한 행위는 실제 말·행동을 다시 묻는다(감사 6.2-3 → 규칙 보완, 2026-12-12 사용자 결정).
낱말 목록이 아니라 문장 꼴: [때·곳·받는 사람] + 명사 1~3낱말 + '하다·치다·저지르다·있다·심하다·이다'(+전하는 말), 또는 서술어 없는 명사 메모."""
import pytest

from app.dialogue import concrete as C


@pytest.mark.parametrize("text,noun", [
    ("사기를 쳤어요.", "사기"),
    ("횡령했대요", "횡령"),
    ("보안위반 했어요", "보안위반"),
    ("도박함", "도박"),
    ("부정 수령을 했다고 합니다", "부정 수령"),
    ("11월 3일 사기를 쳤어요", "사기"),
    ("11. 3. 22시경 생활관에서 도박함", "도박"),
    ("동기한테 사기를 쳤어요", "사기"),
    ("사기를 쳤대요 동기한테. 동기 진술서 있음", "사기"),
    ("허위 보고를 했어요", "허위 보고"),
    ("음주운전 햇대요", "음주운전"),
    ("보안위반임 USB관련", "보안위반"),
    ("인터넷도박함 휴대폰으로", "인터넷도박"),
    ("군사비밀 유출 건", "군사비밀 유출"),
    ("지시불이행 수차례", "지시불이행 수차례"),
])
def test_bare_charge_is_asked_again(text, noun):
    assert C.category(text) == "general" and C.bare_charge(text) == noun
    assert C.lead_word(text, "general") == noun


@pytest.mark.parametrize("text", [
    "출장비를 허위로 청구했어요",              # 목적어·방법이 있다
    "후임을 때렸어요",
    "보고를 안 했어요",                       # 부정 서술(한 일이 드러남)
    "회식을 했는데 술을 많이 마셨대요",
    "근무 중에 잠을 잤어요",
    "진술서를 작성했어요",
    "술 마시고 운전했어요",
    "PX에서 물건을 훔쳤대요",
    "11월 3일 22시경 2생활관에서 후임 일병의 뺨을 손바닥으로 두 번 때렸대요.",
    "'바보냐'라고 소리쳤대요",
])
def test_concrete_descriptions_are_not_asked_again(text):
    assert C.category(text) != "general"


def test_existing_word_categories_come_first():
    assert C.category("후임한테 폭언했대요") == "speech"     # 기존 낱말 갈래가 먼저
    assert C.category("갑질 심했다고 함") == "abuse"
    assert C.lead_word("후임한테 폭언했대요", "speech") == "폭언"
