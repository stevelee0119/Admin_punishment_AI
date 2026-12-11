"""혐의사실 문장 다듬기의 원문 대조 검사(dialogue/polish.check). AI가 낸 글은 사실을 바꾸지 못한다."""
import pytest

from app.dialogue import polish as PL

RULE = "징계혐의자는 2026. 12. 1. 15:00경 행정반에서 후임병 이서현에게 '똑바로 안 해'라고 말을 하고 뺨을 2회 때려서 폭행하였다."


def test_wording_only_change_passes():
    cand = "징계혐의자는 2026. 12. 1. 15:00경 행정반에서 후임병 이서현에게 '똑바로 안 해'라고 말하고 뺨을 2회 때려 폭행하였다."
    assert PL.check(RULE, cand) is None


@pytest.mark.parametrize("cand, why", [
    # 숫자(날짜·시각·횟수)가 바뀜
    ("징계혐의자는 2026. 12. 2. 15:00경 행정반에서 후임병 이서현에게 '똑바로 안 해'라고 말하고 뺨을 2회 때려 폭행하였다.", "숫자"),
    ("징계혐의자는 2026. 12. 1. 15:00경 행정반에서 후임병 이서현에게 '똑바로 안 해'라고 말하고 뺨을 3회 때려 폭행하였다.", "숫자"),
    # 인용한 말이 바뀜
    ("징계혐의자는 2026. 12. 1. 15:00경 행정반에서 후임병 이서현에게 '똑바로 해'라고 말하고 뺨을 2회 때려 폭행하였다.", "인용"),
    # 앞머리·끝맺음
    ("2026. 12. 1. 15:00경 징계혐의자는 행정반에서 후임병 이서현에게 '똑바로 안 해'라고 말하고 뺨을 2회 때려 폭행하였다.", "앞머리"),
    ("징계혐의자는 2026. 12. 1. 15:00경 행정반에서 후임병 이서현에게 '똑바로 안 해'라고 말하고 뺨을 2회 때려 폭행함.", "끝맺음"),
    # 원문에 없는 내용을 더함
    ("징계혐의자는 2026. 12. 1. 15:00경 행정반에서 후임병 이서현에게 '똑바로 안 해'라고 말하고 뺨을 2회 세게 때려 전치 상해를 입혀 폭행하였다.", "새 내용"),
])
def test_fact_changes_are_rejected(cand, why):
    got = PL.check(RULE, cand)
    assert got is not None and got.startswith(why), got


def test_subject_object_swap_is_rejected():
    rule = "징계혐의자는 2026. 12. 1. 15:00경 식당에서 김가상 하사가 박가상 일병을 밀치는 것을 보고도 말리지 않았다."
    cand = "징계혐의자는 2026. 12. 1. 15:00경 식당에서 박가상 일병이 김가상 하사를 밀치는 것을 보고도 말리지 않았다."
    assert (PL.check(rule, cand) or "").startswith("격 바뀜")


def test_dropped_negation_is_rejected():
    rule = "징계혐의자는 일시불상경 후임 3명에게 돈을 빌리고 갚지 않았다."
    cand = "징계혐의자는 일시불상경 후임 3명에게 돈을 빌리고 갚았다."
    assert PL.check(rule, cand) is not None


def test_dropped_words_are_not_blocked():
    """원문 낱말이 빠지는 수정은 막지 않는다(2026-12-11 사용자 결정 — 막는 유형은 사용자가 승인한 것만)."""
    rule = "징계혐의자는 2026. 12. 1. 15:00경 창고에서 담배를 피우고 술을 마신 뒤 근무지를 이탈하였다."
    assert PL.check(rule, "징계혐의자는 2026. 12. 1. 15:00경 창고에서 담배를 피우고 술을 마신 뒤 이탈하였다.") is None
    assert PL.check(RULE, "징계혐의자는 2026. 12. 1. 15:00경 후임병 이서현에게 '똑바로 안 해'라고 말하고 뺨을 2회 때려 폭행하였다.") is None


def test_lead_with_duty_connective_is_kept():
    rule = "그럼에도 불구하고 징계혐의자는 2026. 12. 1. 15:00경 행정반에서 의자를 발로 차서 부쉈다."
    assert PL.check(rule, "그럼에도 불구하고 징계혐의자는 2026. 12. 1. 15:00경 행정반에서 의자를 발로 차 부쉈다.") is None
    assert PL.check(rule, "징계혐의자는 2026. 12. 1. 15:00경 행정반에서 의자를 발로 차 부쉈다.") == "앞머리"


def test_polish_falls_back_to_rule_sentence():
    bad = lambda s: s.replace("2회", "5회")  # noqa: E731
    assert PL.polish(RULE, bad) == (RULE, "숫자")
    assert PL.polish(RULE, None) == (RULE, "AI 없음")
    assert PL.polish(RULE, lambda s: None)[0] == RULE
    assert PL.polish(RULE, lambda s: s) == (RULE, "그대로")
    good = lambda s: s.replace("때려서", "때려")  # noqa: E731
    out, why = PL.polish(RULE, good)
    assert why is None and "때려 폭행하였다." in out


def test_ask_with_reads_text_and_survives_errors():
    assert PL.ask_with(lambda *_a: {"text": " 징계혐의자는  갔다. "}, "x") == "징계혐의자는 갔다."
    assert PL.ask_with(lambda *_a: {"nope": 1}, "x") is None

    def boom(*_a):
        raise RuntimeError

    assert PL.ask_with(boom, "x") is None


def test_date_notation_must_stay_verbatim():
    rule = "징계혐의자는 2026. 12. 2. 14:30경 행정반에서 김가상 하사에게 서류를 던졌다."
    assert PL.check(rule, "징계혐의자는 2026년 12월 2일 14:30경 행정반에서 김가상 하사에게 서류를 던졌다.").startswith("숫자 표기")
    assert PL.check(rule, "징계혐의자는 2026. 12. 2. 14:30경 행정반에서 서류를 김가상 하사에게 던졌다.") is None


def test_mask_hides_numbers_and_quotes_and_unmask_restores_them():
    s = "징계혐의자는 2026. 12. 2. 14:30경 김가상에게 '내일까지 3만 원 내라'고 말하였다."
    m, kept = PL.mask(s)
    assert "2026" not in m and "내일까지" not in m and kept[0] == "2026. 12. 2. 14:30"
    assert PL.unmask(m, kept) == s
    assert PL.unmask(m.replace("<1>", ""), kept) is None          # 번호표가 빠짐
    assert PL.unmask(m.replace("<1>", "<1> <1>"), kept) is None   # 두 번 씀
    assert PL.unmask(m + " 5일", kept) is None                     # 새 숫자


def test_ask_with_sends_masked_text_and_restores():
    seen = {}

    def fake(system, user, schema, n):
        seen["u"] = user
        return {"text": user[len("글: "):-len("\n답:")].replace("보고를 하였다", "보고하였다")}

    out = PL.ask_with(fake, "징계혐의자는 2026. 12. 2. 행정반에서 허위로 보고를 하였다.")
    assert "2026" not in seen["u"] and out == "징계혐의자는 2026. 12. 2. 행정반에서 허위로 보고하였다."


def test_unfinished_rule_sentence_is_finished_by_ai():
    """끝맺지 않은 규칙 문장도 AI가 끝맺는다(2026-12-11 사용자 요청). 행위를 뒤집는 것(받았다)만 막는다."""
    rule = "징계혐의자는 12. 4. 05:00경 집합 지시(사적 이사 도움 목적)."
    assert PL.check(rule, "징계혐의자는 12. 4. 05:00경 집합 지시를 받았다(사적 이사 도움 목적).") is not None
    assert PL.check("징계혐의자는 11. 13. 김가상 병장 폭행.", "징계혐의자는 11. 13. 김가상 병장을 폭행하였다.") is None
    assert PL.check("징계혐의자는 2026. 12. 1. 생활관에서 박가상 일병의 가슴을 주먹으로 때렸고.",
                    "징계혐의자는 2026. 12. 1. 생활관에서 박가상 일병의 가슴을 주먹으로 때렸다.") is None
    assert PL.check("징계혐의자는 12. 3. 불침번 대신 서라 강요.", "징계혐의자는 12. 3. 불침번 대신 서라 강요받았다.") is not None
    # 원문에 없는 동사로 끝맺는 것은 막지 않는다(2026-12-11 사용자 결정)
    assert PL.check("징계혐의자는 2026. 11. 14. 훈련 불참하고, PC방 감 /.",
                    "징계혐의자는 2026. 11. 14. 훈련에 불참하고, PC방에서 시간을 보냈다.") is None


def test_new_subject_and_lost_quote_mark_are_blocked():
    """사용자 승인 유형(2026-12-11): 누가 했는지 바뀜·인용 부호가 사라짐은 막는다."""
    rule = "징계혐의자는 2026. 12. 8. 김가상 중위 소대원들에게 1인당 5만 원씩 내라고 강요하였다."
    assert PL.check(rule, rule.replace("김가상 중위 소대원들에게", "김가상 중위가 소대원들에게")).startswith("주어 생김")
    assert PL.check(rule, rule.replace("김가상 중위 소대원들에게", "김가상 중위를 통해 소대원들에게")) is None
    q = '징계혐의자는 12. 1. 피해자 A에게 돈 안 가져오면 죽는다"라고 말하며 협박하였다.'
    assert PL.check(q, q.replace('"', "")) == "인용 부호"
