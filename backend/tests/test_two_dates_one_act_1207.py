"""2026-12-07 사용자 점검: 한 문장(하나의 비위사실)에 일시가 둘 이상 들어갈 수 있다.
날짜 앞의 말이 아직 끝나지 않은 마디(받는 사람·목적어·곳 등 조사로 끝남)면 그 날짜에서 일을 나누지 않는다."""
import pytest

from app.dialogue.engine_ctx import _split_acts
from app.dialogue.read_act import _strip_when
from app.dialogue import when
from tests.flow24 import flow  # noqa: F401

SAID = ("12. 1. 오후에 검찰단 소령 김검사에게 12. 2. 아침 출근길에 자신을 차량으로 태워달라고 부적절한 부탁, "
        "12. 3. 저녁에 이사랑에게 자신과 사적으로 저녁식사를 하자고 반복적으로 요청")


def test_reported_sentence_is_two_acts():
    parts = _split_acts(SAID)
    assert len(parts) == 2, parts
    assert parts[0].startswith("12. 1.") and "12. 2. 아침 출근길에" in parts[0] and parts[0].endswith("부탁")
    assert parts[1].startswith("12. 3.")


@pytest.mark.parametrize("text", [
    "12. 1. 후임병 김가상에게 12. 5.까지 보고서를 대신 쓰라고 지시했어",            # 받는 사람 뒤
    "11. 20. 행정반에서 12. 24. 휴가를 허위로 신청했어",                              # 곳 뒤
    "12. 1. 상황실에서 당직 근무 명령을 12. 2. 08:00까지 이행하지 않았어",             # 목적어 뒤
    "12. 1. 인사과 하사 박가상의 12. 3. 자 근무표를 임의로 고쳤어",                    # '…의' 뒤
    "12. 1. 후임에게 돈을 빌려주지 않는다는 이유로 12. 2. 생활관에서 욕설을 했어",     # '…로' 뒤
])
def test_date_after_unfinished_clause_stays_in_the_same_act(text):
    assert _split_acts(text) == [text] or len(_split_acts(text)) == 1, _split_acts(text)


@pytest.mark.parametrize("text,n", [
    ("12. 1. 후임병을 때렸고, 12. 3.에는 욕을 했어", 2),
    ("11. 13. 오후에 후임병에게 업무를 하도록 하고 몰래 생활관에 가서 게임을 했고, 11. 15. 저녁에 초소를 이탈했어", 2),
    ("12. 1. 오후에 초소에서 무단 이탈, 12. 3. 저녁에 생활관에서 음주", 2),
    ("12. 1. 후임을 때린 뒤에 12. 3. 다시 때렸어", 2),
    ("12. 1. 술을 마셨기 때문에 12. 2. 근무에 늦었어", 2),
    ("12월 1일과 12월 3일에 두 번 때렸어", 1),
])
def test_finished_clause_before_date_still_splits(text, n):
    assert len(_split_acts(text)) == n, _split_acts(text)


def test_flow_makes_two_acts_and_keeps_second_date_in_sentence(flow):  # noqa: F811
    t = flow.turn("officer", 1, "acts", SAID)
    acts = sorted(k for k in t.after if k.endswith("/specific"))
    assert len(acts) == 2, t.after
    assert "12. 2. 아침 출근길에" in t.after[acts[0]] and "김검사" in t.after[acts[0]], t.after[acts[0]]
    assert "이사랑" in t.after[acts[1]]


def test_inner_date_is_not_the_act_date_and_stays_in_the_sentence():
    one = _split_acts(SAID)[0]
    w = when.parse(one, prev_year=2026)
    assert w.dates == ["2026-12-01"] and "12. 2. 아침 출근길에" in _strip_when(one) and "12. 1." not in _strip_when(one)
    late = "12. 1. 상황실에서 당직 근무 명령을 12. 2. 08:00까지 이행하지 않았어"
    w = when.parse(late, prev_year=2026)
    assert w.dates == ["2026-12-01"] and w.time_text is None and "12. 2. 08:00까지" in _strip_when(late)


@pytest.mark.parametrize("text,dates", [
    ("2026년 12월 1일부터 12월 5일까지 근무지를 이탈했어", ["2026-12-01", "2026-12-05"]),
    ("2026. 12. 1. 오후부터 12. 3. 아침까지 부대에 복귀하지 않았어", ["2026-12-01", "2026-12-03"]),
    ("2026년 11월 3일, 7일, 10일에 때렸어", ["2026-11-03", "2026-11-07", "2026-11-10"]),
])
def test_ranges_and_listed_dates_are_read_as_before(text, dates):
    assert when.parse(text).dates == dates


# ---- 꾸밈말 바로 뒤의 명사로 끝난 행위: 명사는 그대로 두고 '…을/를 하였다'로 맺는다 ----
from app.dialogue import style as ST  # noqa: E402


@pytest.mark.parametrize("text,end", [
    ("김검사에게 자신을 차량으로 태워달라고 부적절한 부탁", "부적절한 부탁을 하였다"),
    ("후임에게 과도한 요구", "과도한 요구를 하였다"),
    ("생활관에서 후임에게 심한 욕설", "심한 욕설을 하였다"),
    ("이사랑에게 만나자고 집요한 요청", "집요한 요청을 하였다"),
])
def test_modified_noun_end_is_closed_with_object_particle(text, end):
    assert ST.past(text).endswith(end), ST.past(text)


@pytest.mark.parametrize("text", ["행정반에서 근무한 병장 김가상", "행정반에서 근무한 후임", "저녁 식사", "근신 10일"])
def test_modified_name_is_not_closed(text):
    assert ST.past(text) == text


def test_allegation_sentences_for_the_reported_answer(flow):  # noqa: F811
    t = flow.turn("officer", 1, "acts", SAID)
    assert t.after["act1/specific"].endswith("부적절한 부탁을 함"), t.after["act1/specific"]
    assert t.after["act2/specific"].endswith("요청함")
    assert t.after.get("act1/date_text") == "12. 1." and t.after.get("act2/date_text") == "12. 3."
    assert t.after.get("act1/date_mode") == "free_text"   # 12. 2.와 묶인 기간으로 읽지 않는다


def test_allegation_head_keeps_the_act_date_when_body_has_an_inner_date():
    from app.services import allegation as AL
    def sentence(content):
        f = {"content": content, "specific": content, "date_mode": "free_text", "date_text": "2026. 12. 1."}
        act = {"id": "a", "position": 1, "fields": {k: {"value": v, "knowledge_state": "known"} for k, v in f.items()}}
        return AL.compose_act({"acts": [act]}, act).split("\n")[0]
    text = sentence("오후에 검찰단 소령 김검사에게 12. 2. 아침 출근길에 자신을 차량으로 태워달라고 부적절한 부탁을 함")
    assert text.startswith("징계혐의자는 2026. 12. 1. 오후에 검찰단 소령 김검사에게 12. 2. 아침 출근길에"), text
    assert text.rstrip().endswith("부적절한 부탁을 하였다.")


def test_leading_act_date_is_written_once(flow):  # noqa: F811
    """말 첫머리의 날짜는 행위 일자로 떼어 적으므로 혐의사실 문장에 한 번만 나온다."""
    from app.services import allegation as AL
    t = flow.turn("officer", 1, "acts", "2026. 12. 1. 오후 3시에 김검사에게 욕설을 했어")
    f = {k.split("/", 1)[1]: v for k, v in t.after.items() if k.startswith("act1/")}
    act = {"id": "a", "position": 1, "fields": {k: {"value": v, "knowledge_state": "known"} for k, v in f.items()}}
    assert AL.compose_act({"acts": [act]}, act).count("2026. 12. 1.") == 1, f


@pytest.mark.parametrize("text", [
    "12. 1. 상급자가 12. 2. 훈련에 참가하라고 한 지시를 따르지 않았어",                 # 주어 뒤
    "12. 1. 오후에 인사과장으로부터 12. 3.까지 보고하라는 지시를 받고도 이행하지 않았어",  # '…로부터' 뒤
    "12. 1. 22:00경 생활관에서 12. 2. 02:00경까지 도박을 했어",
])
def test_more_unfinished_shapes_stay_one_act(text):
    assert len(_split_acts(text)) == 1, _split_acts(text)


@pytest.mark.parametrize("text,dates", [
    # 날짜가 서술어인 꼴('A는 날짜이고 B는 날짜'): 둘 다 그 말의 답이다(자료 작성일 등)
    ("피해자꺼는 26/11/10 이구여 이가상꺼는 26/11/12 임다", ["2026-11-10", "2026-11-12"]),
    ("오가상 진술서는 2026년 11월 18일 작성이고, 위병소 근무일지는 2026년 11월 10일자입니다.", ["2026-11-18", "2026-11-10"]),
    # 앞말 안에서 이미 한 마디가 끝남: 뒤 날짜는 새 마디의 일시
    ("2026년 12월 1일에 의결을 요구했고, 위원회는 2026년 12월 10일 14시에 대대 본부 회의실에서 열립니다.", ["2026-12-01", "2026-12-10"]),
])
def test_dates_of_separate_statements_are_all_read(text, dates):
    assert when.parse(text).dates == dates


@pytest.mark.parametrize("text,n", [
    ("12. 1. 음주운전을 했다가 12. 3. 적발됐어", 2),          # '했다가'는 주어가 아니라 이음 어미
    ("12. 1. 무단으로 외출했는데 12. 2. 아침에야 복귀했어", 2),
    ("12. 1. 생활관에서 후임을 때리고 12. 3. 행정반에서 욕설을 했어", 2),
    ("11. 5. 피해자 A에게 욕설, 11. 7. 피해자 A를 폭행, 11. 9. 피해자 A의 물건을 파손", 3),
])
def test_connective_end_before_date_still_splits(text, n):
    assert len(_split_acts(text)) == n, _split_acts(text)
