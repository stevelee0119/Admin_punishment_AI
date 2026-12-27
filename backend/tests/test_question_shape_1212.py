"""2026-12-12 물음꼴·혐의사실 규칙 보강 회귀 시험.

문장은 평가 세트에 없는 새 문장으로 쓴다(꼴로 고쳤는지 보기 위함 — 평가 세트 문장을 시험에 넣지 않는다).
"""
from app.dialogue import intent as I
from app.dialogue import structure as SU
from app.dialogue import when as W
from app.dialogue import read_base


# ── 물음꼴: 물음표·'요' 없이 묻는 말 ──────────────────────────────

def test_tag_questions_without_question_mark_are_questions():
    for s in [
        "징계위원 명단은 언제까지 확정하는 건가",
        "그럼 이 서류도 같이 붙여야 하는 거임",
        "출석통지서를 다시 보내야 되는 거냐",
        "이거 어떡하지",
        "작성 요령 좀 알려 줄 수 있어",
    ]:
        assert I.likely_question(s), s


def test_favor_request_needs_connective_form_before_jul():
    # '-아/어' 연결형(받침 없는 ㅏ·ㅓ·ㅕ·ㅐ·ㅘ·ㅝ 끝) 뒤 '줄 수 있어'만 부탁이다
    for s in ["양식 좀 보내 줄 수 있어", "한번 봐 줄래", "다시 확인해 줄 수 있나"]:
        assert I.tag_question(s), s
    for s in ["휴가를 줄 수 있어", "그 사람은 줄 수 있어"]:
        assert not I.tag_question(s), s


def test_indirect_wonder_ending_in_na_or_ga_is_question():
    for s in [
        "진술서를 한 부만 받아도 되나 모르겠네",
        "위원장이 빠지면 다시 열어야 하는가 헷갈린다",
        "의결서에 서명을 먼저 받는 게 나은지 판단이 안 서네",
    ]:
        assert I.likely_question(s), s


def test_past_statements_stay_answers():
    # 지난 일 서술은 묻는 꼴이 아니다(질문으로 바꾸면 사실 답을 놓친다)
    for s in [
        "피해자 진술서는 이미 받았다",
        "위원회는 3대대 회의실에서 열렸어요",
        "그날 혐의자가 먼저 때렸다고 했어요",
        "몰래 나갔다가 새벽에 돌아왔음",
    ]:
        assert not I.likely_question(s), s


def test_wh_word_with_present_verb_ji_is_question():
    assert I.asks_now("징계사유는 어떻게 적지")
    assert not I.asks_now("누가 때렸는지 모른다고 했어요")


def test_date_dot_does_not_end_the_sentence():
    q, f = read_base._split_question("통지 날짜를 2026. 12. 4. 이렇게 적는 게 맞나 모르겠네")
    assert q is not None and f == ""
    # 날짜가 아닌 문장 끝 마침표는 예전처럼 나눈다
    q, f = read_base._split_question("11. 30. 훈련장에서 욕설을 했어요. 근데 이건 어디에 적어야 하나요?")
    assert q.startswith("근데") and f.endswith("했어요.")


# ── 혐의사실: 날짜 사이 내용·인용·끝맺음 ─────────────────────────

def test_particle_letters_inside_words_are_content():
    # '정보과'의 '과', '교육과정'의 '과'는 조사가 아니라 낱말의 일부다
    assert W.has_content(" 정보과 사무실에서 ")
    assert W.has_content(" 교육과정 중에 ")
    # 날짜 나열의 이음말은 내용이 아니다
    assert not W.has_content("과 ")
    assert not W.has_content("부터 ")
    assert not W.has_content(" 및 ")
    assert not W.has_content("에서 ")


def test_quoted_words_in_quote_marks_are_quotation():
    s = "후임에게 '오전 9시까지 보고서를 내라'라고 지시하였다"
    spans = W.quoted_spans(s)
    pos = s.index("9시")
    assert any(a <= pos < b for a, b in spans)


def test_close_with_does_not_rewrite_noun_ending_in_m():
    # 'ㅁ' 받침 끝 낱말(명사인지 명사형인지 꼴로 가를 수 없음)은 끝 글자를 바꿔 쓰지 않는다
    assert SU.close_with("근무 중 무단 수면", "무단 수였다") is None
    assert SU.close_with("근무 중 무단 수면", "수였다") is None
    # 덧붙이기와 어미로 끝난 낱말의 끝맺음은 받는다
    assert SU.close_with("상관에게 휴가를 요청", "요청하였다") is not None
    assert SU.close_with("후임을 때린 사실", "때렸다") is not None
