"""의결서 '나. 징계등 심의대상자의 진술' 정리(2026-12-05 사용자 점검). 가상 값만."""
from __future__ import annotations

from app.dialogue import place as P
from app.dialogue import engine_text
from tests.test_dialogue_s5_10 import MEMBERS, cf, q, say, start


def test_record_sentence_general_rules():
    s = "징계심의대상자"
    assert engine_text.record_sentence("휴대전화 반입은 인정했으나 촬영한 사실은 부인했어요", s) == \
        "징계심의대상자는 휴대전화 반입은 인정했으나 촬영한 사실은 부인함."
    assert engine_text.record_sentence("본인은 음주운전을 모두 시인했습니다.", s) == "징계심의대상자는 음주운전을 모두 시인함."
    assert engine_text.record_sentence("중사 박민수는 근무지 이탈을 인정했대요", s, ("중사", "박민수")) == \
        "징계심의대상자는 근무지 이탈을 인정했다고 함."
    once = engine_text.record_sentence("모두 인정했어", s)
    assert once == "징계심의대상자는 모두 인정함." and engine_text.record_sentence(once, s) == once  # 여러 번 불러도 같음
    assert engine_text.record_sentence("다른 사람이 시켜서 했다고 말했어. 위원회는 반성 여부를 논의했어") == \
        "다른 사람이 시켜서 했다고 말함. 위원회는 반성 여부를 논의함."


def test_reported_question_is_record_not_question():
    t = "왜 보고하지 않았느냐는 물음에 대상자는 깜빡했다고 답변함."
    assert P.why_not("main_qa", t) is None
    assert P.why_not("main_qa", "이건 왜 적어야 하나요?") == "question"


def test_s6_statement_saved_and_ordered(api):
    c = start(api, 6)
    for t in (MEMBERS, "해당 없어요", "2026년 12월 10일 14시에 열렸어요", "본인이 출석했고 변호인은 없었어요",
              "탄약고 출입 기록 누락은 인정했으나 열쇠를 분실한 사실은 부인했어."):
        m = say(api, c, t, 6)
    assert q(m)["slot"] == "record"
    say(api, c, "열쇠를 왜 반납하지 않았냐는 질문에 대상자는 교대자에게 넘겼다고 답변했고, 선처해 달라고 진술함.", 6)
    assert cf(api, c, "fact_admission")["value"] == \
        "징계심의대상자는 탄약고 출입 기록 누락은 인정했으나 열쇠를 분실한 사실은 부인함."
    assert cf(api, c, "main_qa")["value"].startswith("열쇠를 왜 반납하지 않았냐는 질문에")
