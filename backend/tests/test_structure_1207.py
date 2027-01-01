"""행위 답의 AI 구조 해석(2026-12-07 'AI 적극 활용'): AI는 자를 날짜 번호와 끝맺음만 내고, 본문은 코드가 원문에서 자른다.

실제 모델 평가는 scripts/eval_acts.py(프로그램 경로 그대로). 여기서는 코드 쪽 검사만 고정한다.
"""
from app.dialogue import structure as SU
from app.dialogue import engine_ctx

USER = ("12. 1. 오후에 검찰단 소령 김검사에게 12. 2. 아침 출근길에 자신을 차량으로 태워달라고 부적절한 부탁, "
        "12. 3. 저녁에 이사랑에게 자신과 사적으로 저녁식사를 하자고 반복적으로 요청")


def test_simple_only_for_plainly_simple_sentences():
    assert SU.simple("12. 1. 저녁에 생활관에서 후임의 뺨을 두 대 때렸어요.")
    assert SU.simple("어제 행정반에서 욕설을 했습니다")
    assert not SU.simple(USER)                                         # 날짜 둘 이상
    assert not SU.simple("12. 1. 주간 회의 중 피해자 A의 외모에 대한 부적절한 발언")   # 명사로 끝남
    assert not SU.simple("12. 1. 뺨을 때렸고 욕설도 했어요")             # 지난 일 마디가 둘
    assert not SU.simple("12. 1. 뺨을 때렸어요. 다음 날에도 때렸어요.")   # 문장 둘


def test_marked_numbers_every_date():
    out, hits = SU.marked(USER)
    assert out.count("<1>") == out.count("<2>") == out.count("<3>") == 1 and len(hits) == 3
    assert out.replace("<1>", "").replace("<2>", "").replace("<3>", "") == USER


def _raw(roles, ends):
    return {"비위": True, "날짜": roles, "끝": ends}


def test_apply_cuts_original_text_at_act_dates():
    parts = SU.apply(USER, _raw(["행위", "내용", "행위"], ["부탁을 하였다", "요청하였다"]))
    assert [p.closed for p in parts] == [True, True]
    assert parts[0].text.startswith("12. 1. 오후에") and "12. 2. 아침 출근길에" in parts[0].text
    assert parts[0].text.endswith("부적절한 부탁을 하였다")
    assert parts[1].text == "12. 3. 저녁에 이사랑에게 자신과 사적으로 저녁식사를 하자고 반복적으로 요청하였다"


def test_apply_one_act_keeps_whole_text():
    t = "11. 15. 술을 마시고 운전을 했다가 11. 18. 부대 자체 조사에서 적발됨"
    parts = SU.apply(t, _raw(["행위", "이어짐"], ["적발되었다"]))
    assert len(parts) == 1 and "11. 18." in parts[0].text and parts[0].text.startswith("11. 15.")


def test_apply_rejects_malformed_answers():
    for raw in (None, {}, {"비위": False}, {"비위": "true", "날짜": ["행위", "내용", "행위"]},
                _raw(["내용", "행위", "행위"], []),       # 첫 날짜 앞의 말을 버림
                _raw(["행위", "행위"], []),               # 날짜 수와 다름
                _raw(["행위", "딴것", "행위"], []), {"비위": True, "날짜": "행위"}):
        assert SU.apply(USER, raw) is None, raw


def test_cut_in_the_middle_of_one_act_is_rejected():
    """받는 사람·목적어에서 끊긴 조각은 한 행위의 가운데를 자른 것이다(실제 모델이 보기의 순서를 따라 한 오류, 2026-12-07 실측)."""
    assert SU.apply(USER, _raw(["행위", "행위", "행위"], [])) is None      # '…김검사에게' | '12. 2. 아침 …'
    t = "12. 2. 무단으로 부대를 이탈했음. 12. 4. 이가상 일병에게 12. 10.까지 30만 원을 빌려 오라고 강요했음."
    assert SU.apply(t, _raw(["행위", "내용", "행위"], [])) is None
    ok = SU.apply(t, _raw(["행위", "행위", "내용"], ["이탈하였다", "강요하였다"]))
    assert [p.text for p in ok] == ["12. 2. 무단으로 부대를 이탈하였다",
                                    "12. 4. 이가상 일병에게 12. 10.까지 30만 원을 빌려 오라고 강요하였다"]


def test_is_act_reads_the_models_judgement():
    assert SU.is_act({"비위": True}) is True and SU.is_act({"비위": False}) is False
    assert SU.is_act(None) is None and SU.is_act({"비위": "네"}) is None


def test_closing_must_come_from_the_original_last_words():
    c = "저녁에 이사랑에게 반복적으로 요청"
    assert SU.close_with(c, "요청하였다") == "저녁에 이사랑에게 반복적으로 요청하였다"
    assert SU.close_with("후임을 때린 사실", "때렸다") == "후임을 때렸다"
    assert SU.close_with(c, "협박하였다") is None            # 원문에 없는 낱말
    assert SU.close_with(c, "요청을 3회 하였다") is None       # 원문에 없는 숫자
    assert SU.close_with(c, "요청하고") is None               # 맺는 꼴이 아님
    assert SU.close_with(c, "요청한다") is None               # 지난 일 서술이 아님
    # 뒤 낱말의 내용을 버리는 끝맺음은 받지 않는다(실측: '…라고 말하며 협박했음' → '말하였다')
    assert SU.close_with('"돈 안 가져오면 죽는다"라고 말하며 협박했음', "말하였다") is None
    assert SU.close_with("소대장에 대한 모욕적인 언행", "모욕하였다") is None


def test_bad_closing_keeps_the_piece_unclosed():
    parts = SU.apply(USER, _raw(["행위", "내용", "행위"], ["강요하였다", "요청하였다"]))
    assert [p.closed for p in parts] == [False, True] and parts[0].text.endswith("부적절한 부탁")


def test_range_end_and_bare_date_pieces_are_not_new_acts():
    """실제 모델 실측(2026-12-07): 기간의 끝 날·나열한 날짜를 새 행위로 표시한 답은 받지 않는다(규칙 결과를 쓴다)."""
    t = "2026. 11. 2. 인사과에 2026. 10. 1.부터 2026. 10. 31.까지 초과근무를 한 것처럼 허위 내역을 제출하였습니다."
    assert SU.apply(t, _raw(["행위", "내용", "행위"], [])) is None
    assert len(SU.apply(t, _raw(["행위", "내용", "내용"], []))) == 1
    t = "김가상 하사 11월 2일, 11월 9일, 11월 16일 세 차례 당직근무 중 무단 취침"
    assert SU.apply(t, _raw(["행위", "행위", "행위"], [])) is None
    assert len(SU.apply(t, _raw(["행위", "이어짐", "이어짐"], []))) == 1


def _clauses(text, raw):
    """엔진이 행위 답을 나눈 결과(AI 답을 정해 준 채로)."""
    tok = engine_ctx._STRUCTURER.set(lambda _t: raw)  # noqa: SLF001
    try:
        return engine_ctx._act_clauses(text)  # noqa: SLF001
    finally:
        engine_ctx._STRUCTURER.reset(tok)  # noqa: SLF001


def test_one_date_two_acts_keeps_the_rule_split():
    """AI는 날짜에서만 자를 수 있다. 날짜가 하나뿐인 말을 규칙이 이음말로 둘로 나눴으면 AI 결과가 그것을 하나로 합치지 않는다
    (2026-12-08 외부 검토 지적: 규칙이 나누던 것을 AI 결과가 덮어씀). 끝맺음은 마지막 조각에 그대로 쓴다."""
    t = "12. 1. 창고에서 담배를 피웠고, 생활관에서 후임병을 때렸어요"
    got = _clauses(t, _raw(["행위"], ["때렸다"]))
    assert [c for c, _r in got] == ["12. 1. 창고에서 담배를 피웠고", "생활관에서 후임병을 때렸다"]
    assert got[0][1] == ["행위"] and got[1][1] is None
    assert [c for c, _r in _clauses(t, None)] == ["12. 1. 창고에서 담배를 피웠고", "생활관에서 후임병을 때렸어요"]  # AI 없음: 예전 그대로


def test_ai_pieces_are_kept_when_dates_decide_the_split():
    got = _clauses(USER, _raw(["행위", "내용", "행위"], ["부탁을 하였다", "요청하였다"]))
    assert len(got) == 2 and got[0][1] == ["행위", "내용"] and got[1][1] == ["행위"]
    t = "11. 15. 술을 마시고 운전을 했다가 11. 18. 부대 자체 조사에서 적발됨"   # 뒤 조각에 날짜가 있으면 AI가 본 한 행위 그대로
    assert len(_clauses(t, _raw(["행위", "이어짐"], ["적발되었다"]))) == 1
