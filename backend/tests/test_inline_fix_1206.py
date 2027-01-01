"""답에 섞인 고쳐 말하기(2026-12-06, P3 전체 흐름 평가에서 '고쳐 말하기' 유형 9건이 모두 놓침).

'한 번이요. 근데 장소가 2생활관이 아니라 3생활관이에요.' — 지금 질문의 답과, 이미 입력된 값을 고치는 문장이 한 말에 있다.
- 고치는 문장은 'A가 아니라/아니고/말고 B' 꼴이고, 그 문장에 (1) 고칠 칸의 이름표 낱말(또는 그 칸 종류를 가리키는 말: 날짜·시각·장소)이 있고
  (2) A가 그 칸의 지금 값과 맞을 때만 고친다(날짜·시각은 말한 부분만 견주고, 말한 부분만 바꾼다). AI 없이 규칙으로 한다.
- 둘 중 하나라도 아니면 아무것도 고치지 않는다(그 문장은 예전처럼 답의 일부로 남는다).
- 나머지 말은 지금 질문의 답으로 읽는다.
문장 목록이 아니라 꼴과 값 대조로 판별한다. 가상 값만.
"""
from __future__ import annotations

import pytest

from app.dialogue import engine as E
from app.dialogue import interpret as R
from app.dialogue import cells
from app.dialogue import engine_base
from app.dialogue import engine_interp
from app.dialogue import turn_send
from app.dialogue import targets
from tests.test_dialogue_engine import _case, _db, fake_extractor
from tests.test_dialogue_review import _new
from tests.test_dialogue_s5_10 import cf, q, start
from tests.test_interpret_1206 import fake_reader, say


def _to_directions(api):
    c = start(api, 5)
    say(api, c, "대대 징계위원회요, 징계권자는 대대장이에요.", 5)
    say(api, c, "2026년 12월 1일에 요구했어요.", 5)
    m = say(api, c, "2026년 12월 10일 14시, 대대 본부 회의실이요.", 5)
    assert q(m)["slot"] == "directions"
    return c


# ---- 5~10단계 값 칸 ----
def test_place_fixed_and_rest_answers_the_question(api):
    c = _to_directions(api)
    m = say(api, c, "본관 2층 회의실이요. 아 위원회 장소는 대대 본부 회의실이 아니라 대대 본부 소회의실로 바뀌었어요", 5)
    assert cf(api, c, "hearing_place")["value"] == "대대 본부 소회의실"
    d = cf(api, c, "hearing_directions")["value"]
    assert "본관 2층" in d and "소회의실" not in d
    assert q(m)["slot"] not in ("directions", "q_or_a")


def test_time_only_fix_keeps_the_date(api):
    c = _to_directions(api)
    say(api, c, "본관 2층 회의실이요. 그리고 개최 시각은 14시가 아니라 15시 30분이에요.", 5)
    assert cf(api, c, "hearing_datetime")["value"] == "2026-12-10 15:30"


def test_day_only_fix_keeps_year_and_month(api):
    c = _to_directions(api)
    say(api, c, "본관 2층 회의실이요. 참고로 의결요구일은 1일이 아니라 2일이었어요.", 5)
    assert cf(api, c, "referral_date")["value"] == "2026-12-02"
    assert cf(api, c, "hearing_datetime")["value"] == "2026-12-10 14:00"  # 다른 날짜 칸은 그대로


@pytest.mark.parametrize("text", [
    "본관 2층 회의실이요. 아 위원회 장소는 연대 회의실이 아니라 대대 본부 소회의실이에요",   # 고치기 전 값이 지금 값과 다르다
    "본관 2층 회의실이요. 대대 본부 회의실이 아니라 대대 본부 소회의실 옆이에요",               # 어느 칸인지 가리키는 말이 없다
    "본관 2층 회의실이요. 의결요구일은 3일이 아니라 2일이었어요",                                # 날짜의 일이 지금 값(1일)과 다르다
])
def test_nothing_is_fixed_without_both_grounds(api, text):
    c = _to_directions(api)
    say(api, c, text, 5)
    assert cf(api, c, "hearing_place")["value"] == "대대 본부 회의실"
    assert cf(api, c, "referral_date")["value"] == "2026-12-01"


def test_a_not_b_inside_the_answer_itself_is_left_alone(api):
    """지금 질문의 답 안에 있는 '…가 아니라 …'는 고쳐 말하기가 아니다(입력된 값과 맞지 않음)."""
    c = _to_directions(api)
    say(api, c, "정문이 아니라 후문으로 들어와서 본관 2층 회의실이에요.", 5)
    assert "후문" in cf(api, c, "hearing_directions")["value"]
    assert cf(api, c, "hearing_place")["value"] == "대대 본부 회의실"


# ---- 인적사항·행위 ----
def _cur(api, c):
    case = _case(api, c)
    return turn_send._current(case, 1, engine_base._state(_db(api), c["id"], 1))  # noqa: SLF001


def test_rank_fixed_by_old_value_and_label(api):
    c = _new(api)  # 상병 김가상, 운전병
    db = _db(api)
    assert _case(api, c)["subject"]["rank"]["value"] == "상등병"
    slot = _cur(api, c).slot
    m = E.handle(db, _case(api, c), 1, "아 그리고 계급 상병 아니고 병장이었네요", fake_extractor, None)
    assert _case(api, c)["subject"]["rank"]["value"] == "병장"
    assert q(m)["slot"] == slot  # 지금 질문은 그대로 다시 묻는다
    # 지금 값과 다른 계급을 고치기 전 값으로 말하면 고치지 않는다
    E.handle(db, _case(api, c), 1, "아 계급 일병 아니고 상병이었네요", fake_extractor, None)
    assert _case(api, c)["subject"]["rank"]["value"] == "병장"


def _act_case(api):
    c = _new(api, subject=True)
    db = _db(api)
    E.handle(db, _case(api, c), 1, "2026년 11월 3일 21시 30분경 2생활관에서 피해자 A(후임 일병)의 뺨을 손바닥으로 2회 때렸습니다.", fake_extractor, None)
    return c, db


def test_act_place_fixed_everywhere_in_that_act(api):
    c, db = _act_case(api)
    a0 = _case(api, c)["acts"][0]["fields"]
    assert cells.val(a0, "location") == "2생활관"
    slot = _cur(api, c).slot
    E.handle(db, _case(api, c), 1, "모릅니다. 근데 장소가 2생활관이 아니라 3생활관이에요.", fake_extractor, None)
    a = _case(api, c)["acts"][0]["fields"]
    assert cells.val(a, "location") == "3생활관" and "3생활관" in cells.val(a, "content") and "2생활관" not in cells.val(a, "content")
    assert _cur(api, c).slot != slot  # 나머지 말('모릅니다')은 지금 질문의 답으로 받았다


def test_act_date_fixed_keeps_the_year(api):
    c, db = _act_case(api)
    E.handle(db, _case(api, c), 1, "모릅니다. 아 날짜를 잘못 말했네요, 11월 3일이 아니라 11월 4일이에요", fake_extractor, None)
    a = _case(api, c)["acts"][0]["fields"]
    assert cells.val(a, "date_exact") == "2026-11-04" and cells.val(a, "time_text") == "21:30"


def test_fix_only_turn_keeps_the_question(api):
    c, db = _act_case(api)
    slot = _cur(api, c).slot
    m = E.handle(db, _case(api, c), 1, "근데 장소가 2생활관이 아니라 3생활관이에요.", fake_extractor, None)
    assert cells.val(_case(api, c)["acts"][0]["fields"], "location") == "3생활관"
    assert q(m)["slot"] == slot and not any("못 알아들" in (x["payload"].get("text") or "") for x in m)


# ---- 해석기 표시 검증(말의 종류는 꼴로 확인한다) ----
@pytest.mark.parametrize("text", ["진행한대요", "문자로 신청했대요", "작성일은 모름", "기본법 25조", "결과 통보는 받고 싶대요"])
def test_statement_marked_as_question_is_not_a_question(text):
    ts = [targets.Target(1, "now", "지금 질문", "x")]
    rd = engine_interp._vet(R.Reading(parts=[R.Part("Q", text)]), ts)  # noqa: SLF001
    assert [(p.to, p.quote) for p in rd.parts] == [("1", text)]


@pytest.mark.parametrize("text", ["명단은 같이 보내는 게 원칙인가", "출석을 거부하면 어떻게 하나", "서명 없이도 처리할 수 있을까요",
                                  "이름은 꼭 적어야 하는 건지 모르겠네", "대리인이 받아도 되는지"])
def test_question_form_marked_as_question_stays(text):
    ts = [targets.Target(1, "now", "지금 질문", "x")]
    rd = engine_interp._vet(R.Reading(parts=[R.Part("Q", text)]), ts)  # noqa: SLF001
    assert [p.to for p in rd.parts] == ["Q"]


def test_chat_mark_needs_a_waiting_form():
    ts = [targets.Target(1, "now", "지금 질문", "x")]
    keep = engine_interp._vet(R.Reading(parts=[R.Part("X", "잠깐만요, 메모 좀 보고 올게요")]), ts)  # noqa: SLF001
    assert [p.to for p in keep.parts] == ["X"]
    back = engine_interp._vet(R.Reading(parts=[R.Part("X", "제5공병대대 2중대 일병 박가상 건이에요"), R.Part("1", "제5공병대대 2중대 일병 박가상 건이에요", ts[0])]), ts)  # noqa: SLF001
    assert [(p.to, p.quote) for p in back.parts] == [("1", "제5공병대대 2중대 일병 박가상 건이에요")]  # 같은 조각은 한 번만
    assert engine_interp._vet(None, ts) is None  # noqa: SLF001


def test_statement_marked_question_is_stored_as_answer(api):
    """실제 모델이 '진행한대요'를 질문으로 표시해 답이 저장되지 않던 사례(가상 문장)."""
    c = start(api, 5)
    rd = fake_reader([("Q", "대대 징계위원회래요")])
    say(api, c, "대대 징계위원회래요", 5, rd, read_all=True)
    assert "대대" in (cf(api, c, "committee_name").get("value") or "")
