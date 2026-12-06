"""2026-12-06 사용자 결정·점검 반영. 가상 문장만.
- ① 2단계 제목: '조사할 사실 정리' → '의무 조항·징계건명 정리'(실제 질문: 의무 조항 → 징계건명).
- ② 개인정보 유의사항: 삭제된 목격자 질문(s02_parties)에 묶여 한 번도 나오지 않던 안내를 1단계 행위 질문과 함께 한 번.
- 동기 답 '선처를 받기 위해서 합의를 하려고 했어.'는 기계적으로 넣지 않고 기재례 문체로('선처를 받기 위해서').
"""
from __future__ import annotations

from app.dialogue import engine as E
from app.dialogue import style as ST
from app.domain import steps as STEPS
from app.services import advice as ADV
from app.services import allegation as AL
from tests.conftest import new_case
from tests.test_dialogue_engine import _case, _db
from tests.test_dialogue_review import _one_act, f, say


def test_step2_title_matches_questions():
    assert STEPS.STEPS[2]["title"] == "의무 조항·징계건명 정리"
    from app.services import guide
    assert "조사할 사실" not in guide.GUIDE[2]["intro"] and "의무 조항" in guide.GUIDE[2]["intro"]


def test_privacy_advice_moved_to_step1():
    ids = {a.id: a for a in ADV.ADVICE}
    assert "a02_privacy" not in ids
    a = ids["a01_privacy"]
    assert a.step == 1 and "피해자 A(후임 일병)" in a.text and "주민등록번호" in a.text


def test_privacy_advice_shown_once_with_acts_question(api):
    c = new_case(api)
    out = list(E.start_step(_db(api), _case(api, c), 1, None) or [])
    for t in ("제3보병대대 1중대 상병 김가상이고 운전병이에요.", "나중에 알려 드릴게요.", "네, 같아요."):
        out += say(api, c, t)
    adv = [m for m in out if m["type"] == "advice" and m["payload"]["title"] == "관련자 개인정보"]
    qs = [m for m in out if m["type"] == "question"]
    assert len(adv) == 1 and qs[-1]["payload"]["slot"] == "acts"
    # 다음 답 뒤에는 다시 나오지 않는다
    more = say(api, c, "2026년 12월 5일 16시경 인사참모부 회의실에서 피해자 A에게 합의를 해달라고 요구했어")
    assert not any(m["type"] == "advice" and m["payload"]["title"] == "관련자 개인정보" for m in more)


def test_purpose_motive_written_style():
    assert ST.motive("선처를 받기 위해서 합의를 하려고 했어.") == "선처를 받기 위해서"
    assert ST.motive("돈을 갚기 위하여 그랬대") == "돈을 갚기 위하여"
    assert ST.motive("합의를 하려고 했어") == "합의를 하려고"
    # 예전 규칙 그대로
    assert ST.motive("말을 안들어서 그랬대.") == "말을 안들었다는 이유로"
    assert ST.motive("점호 준비가 늦었다는 이유로요") == "점호 준비가 늦었다는 이유로"


def test_purpose_motive_in_allegation_sentence(api):
    c = _one_act(api, "2026년 12월 5일 16시경 인사참모부 회의실에서 피해자 A에게 합의를 해달라고 요구했어")
    m = say(api, c, "선처를 받기 위해서 합의를 하려고 했어.")
    cs = _case(api, c)
    assert AL.compose_act(cs, cs["acts"][0]).split("\n")[0] == (
        "징계혐의자는 2026. 12. 5. 16:00경 인사참모부 회의실에서 선처를 받기 위해서 피해자 A에게 합의를 해달라고 요구하였다.")
    ack = " ".join(x["payload"].get("text", "") for x in m if x["type"] == "applied")
    assert "선처를 받기 위해서로" in ack and "했어로" not in ack
    assert f(api, c)["circumstance"]["value"]  # 사용자가 한 말은 기록에 남는다
