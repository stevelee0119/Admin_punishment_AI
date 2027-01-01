"""이미 답한 항목을 항목 이름으로 다시 말하면 그 항목만 고친다(2027-01-01 사용자 지시).

항목 이름은 글자 그대로 견준다('위원회 장소'는 비위 '장소'가 아니다). 실제 결함: '위원회 개최 일시를 …로 수정해 주세요'가 혐의사실의 비위 일시를 바꿈."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_sp = importlib.util.spec_from_file_location("eval_dialogue_amend", ROOT / "scripts" / "eval_dialogue.py")
EV = importlib.util.module_from_spec(_sp)
_sp.loader.exec_module(EV)
CANON = json.loads((ROOT / "tests/eval/dialogue_canon.json").read_text(encoding="utf-8"))["variants"]["base"]


@pytest.fixture(scope="module")
def api(tmp_path_factory):
    from app.inference.mock import MockInferenceAdapter
    m = MockInferenceAdapter()
    return EV.make(EV.Switch(m, m), tmp_path_factory.mktemp("amend"), "wide")


def at(api, step, slot):
    return EV.position(api, CANON, step, slot)[0]


def say(api, c, step, text):
    """(바뀐 칸들, 보낸 메시지)."""
    b = EV.flatten(api.get(f"/v1/cases/{c}"))
    m = [x for x in EV._say(api, c, step, text) if x["role"] == "assistant"]
    a = EV.flatten(api.get(f"/v1/cases/{c}"))
    return {k: a.get(k) for k in {*a, *b} if a.get(k) != b.get(k)}, m


@pytest.mark.parametrize("text", ["위원회 개최 일시를 2026년 12월 16일 15시로 수정해 주세요.", "개최 일시가 12월 16일 15시로 변경되었습니다.",
                                  "위원회 개최 일시 2026. 12. 16. 15:00"])
def test_hearing_time_never_touches_the_act(api, text):
    d, _ = say(api, at(api, 5, "directions"), 5, text)
    assert d == {"case/hearing_datetime": "2026-12-16 15:00"}


def test_only_the_said_part_of_a_time_changes(api):
    c = at(api, 5, "directions")
    assert say(api, c, 5, "개최일이 12월 17일로 변경되었습니다.")[0] == {"case/hearing_datetime": "2026-12-17 14:00"}
    assert say(api, c, 5, "개최 시간은 16시로 변경")[0] == {"case/hearing_datetime": "2026-12-17 16:00"}


def test_answer_and_changes_in_one_message(api):
    """지금 질문의 답과 앞 항목 두 개의 변경을 한 번에: 각각 제 칸에."""
    d, m = say(api, at(api, 5, "directions"), 5, "본관 2층 회의실입니다. 위원회 장소는 여단 소회의실로 변경되었고 의결요구일은 2026년 12월 6일로 변경되었습니다.")
    assert d == {"case/hearing_directions": "본관 2층 회의실", "case/hearing_place": "여단 소회의실", "case/referral_date": "2026-12-06"}
    assert any("대대 본부 회의실 → 여단 소회의실" in str(x["payload"].get("text")) for x in m)


def test_ambiguous_place_is_asked_then_chosen_by_number(api):
    c = at(api, 7, "final")
    d, m = say(api, c, 7, "장소를 여단 소회의실로 변경해 주세요.")
    assert d == {} and "비위 장소(2생활관)" in m[-1]["payload"]["text"] and "위원회 장소(대대 본부 회의실)" in m[-1]["payload"]["text"]
    d, m = say(api, c, 7, "2")
    assert d == {"case/hearing_place": "여단 소회의실"} and m[-1]["type"] == "question" and m[-1]["payload"]["slot"] == "final"


def test_ambiguous_question_does_not_trap_the_user(api):
    """되물음에 답하지 않고 지금 질문의 답을 말하면 그 답으로 읽는다."""
    c = at(api, 8, "disposition_date")
    say(api, c, 8, "장소를 여단 소회의실로 변경해 주세요.")
    assert say(api, c, 8, "2026년 12월 18일입니다.")[0] == {"case/disposition_date": "2026-12-18"}


def test_change_without_a_value_asks_for_it(api):
    c = at(api, 5, "directions")
    d, m = say(api, c, 5, "위원회 장소가 변경되었습니다.")
    assert d == {} and "위원회 장소는 무엇으로" in m[-1]["payload"]["text"]
    assert say(api, c, 5, "여단 소회의실")[0] == {"case/hearing_place": "여단 소회의실"}


def test_far_date_without_year_is_asked(api):
    """해를 말하지 않은 날짜가 적힌 날짜와 반년 넘게 차이 나면(12월 → 1월) 해를 짐작하지 않는다."""
    c = at(api, 5, "directions")
    d, m = say(api, c, 5, "위원회 개최 일시가 1월 5일 14시로 변경되었습니다.")
    assert d == {} and "몇 년" in m[-1]["payload"]["text"]
    assert say(api, c, 5, "2027년 1월 5일 14시")[0] == {"case/hearing_datetime": "2027-01-05 14:00"}


def test_same_value_is_said_to_be_recorded(api):
    d, m = say(api, at(api, 5, "directions"), 5, "위원회 장소는 대대 본부 회의실입니다.")
    assert d == {} and any("이미 그렇게" in str(x["payload"].get("text")) for x in m)


@pytest.mark.parametrize("text", ["위원회 장소는 어디로 되어 있나요?", "위원회 장소는 변경될 수도 있습니다.", "위원회 장소는 아직 모르겠습니다."])
def test_question_guess_and_unknown_change_nothing(api, text):
    d, _ = say(api, at(api, 5, "referral_date"), 5, text)
    assert "act1/location" not in d and "case/committee_name" not in d and "case/hearing_place" not in d


def test_rank_change_keeps_rank_at_act_and_says_so(api):
    d, m = say(api, at(api, 5, "directions"), 5, "계급이 병장으로 변경되었습니다.")
    assert d == {"subject/rank": "병장"}
    d, m = say(api, at(api, 5, "directions"), 5, "소속이 제5보병대대 2중대로 변경되었습니다.")
    assert d == {"subject/unit": "제5보병대대 2중대"}


def test_changed_person_does_not_add_a_second_victim(api):
    d, _ = say(api, at(api, 1, "notice"), 1, "상대방은 피해자 B(후임 이병)로 수정해 주세요.")
    assert "party/count" not in d and d["party1/alias"] == "피해자 B" and "후임 이병" in d["act1/target"]


def test_decision_change_follows_into_confirmed_disposition(api):
    """징계권자가 '확인'한 사건에서 의결 결과를 고치면 최종 처분도 같이 고친다(둘이 어긋나지 않게)."""
    d, _ = say(api, at(api, 8, "disposition_date"), 8, "의결 결과는 근신 10일로 정정합니다.")
    assert d == {"case/decision_disposition": "근신", "case/final_disposition": "근신"}


def test_undo_restores_every_changed_item(api):
    c = at(api, 5, "directions")
    say(api, c, 5, "위원회 장소는 여단 소회의실로 변경되었고 의결요구일은 2026년 12월 6일로 변경되었습니다.")
    assert say(api, c, 5, "취소해 주세요")[0] == {"case/hearing_place": "대대 본부 회의실", "case/referral_date": "2026-12-07"}


# ---- 한 번에 여러 항목을 적은 말 ----
def test_several_items_in_one_message_go_to_their_own_fields(api):
    want = {"case/committee_name": "제3보병대대 징계위원회", "case/authority_title": "대대장", "case/referral_date": "2026-12-07",
            "case/hearing_datetime": "2026-12-15 14:00", "case/hearing_place": "대대 본부 회의실"}
    for text in ("제3보병대대 징계위원회, 징계권자 대대장, 의결요구일 2026. 12. 7., 개최 일시 2026. 12. 15. 14:00, 장소 대대 본부 회의실",
                 "관할 징계위원회: 제3보병대대 징계위원회\n징계권자: 대대장\n의결요구일: 2026. 12. 7.\n개최 일시: 2026. 12. 15. 14:00\n개최 장소: 대대 본부 회의실"):
        assert say(api, at(api, 5, "committee"), 5, text)[0] == want


def test_place_in_the_hearing_question_is_not_the_act_place(api):
    d, _ = say(api, at(api, 5, "hearing"), 5, "2026년 12월 15일 14시이고 장소는 대대 본부 회의실입니다.")
    assert d == {"case/hearing_datetime": "2026-12-15 14:00", "case/hearing_place": "대대 본부 회의실"}


def test_change_wording_for_the_item_being_asked_is_the_answer(api):
    d, _ = say(api, at(api, 5, "hearing"), 5, "장소를 여단 소회의실로 바꿔 주세요.")
    assert d == {"case/hearing_place": "여단 소회의실"}


def test_member_count_is_set_not_added(api):
    assert say(api, at(api, 5, "notice_special"), 5, "위원 수는 6명으로 변경되었습니다.")[0]["member/count"] == "6"


# ---- 개조식 비위사실 ----
@pytest.mark.parametrize("text", [
    "일시: 2026. 11. 3. 21:30\n장소: 2생활관\n상대방: 피해자 A(후임 일병)\n내용: 뺨을 손바닥으로 2회 때림\n이유: 말을 듣지 않음",
    "- 일시: 2026. 11. 3. 21:30경\n- 장소: 2생활관\n- 내용: 피해자 A(후임 일병)의 뺨을 손바닥으로 2회 때림\n- 동기: 말을 듣지 않음"])
def test_outline_style_act_makes_a_clean_sentence(api, text):
    from app.services.allegation import compose_act
    c = at(api, 1, "acts")
    say(api, c, 1, text)
    case = api.get(f"/v1/cases/{c}")
    assert compose_act(case, case["acts"][0]).split("\n")[0] == ("징계혐의자는 2026. 11. 3. 21:30경 2생활관에서 말을 듣지 않았다는 이유로 "
                                                               "피해자 A(후임 일병)의 뺨을 손바닥으로 2회 때려 폭행하였다.")


def test_prose_leaves_ordinary_sentences_alone():
    from app.dialogue.amend_prose import prose
    for t in ("2026. 11. 3. 21:30경 2생활관에서 피해자 A의 뺨을 때렸습니다.", "2026. 11. 3. 21:30, 말다툼을 하다가, 피해자 A의 뺨을 때렸습니다",
              "일시: 2026. 11. 3. / 내용: 욕설 / 일시: 2026. 11. 5. / 내용: 폭행", "없어요"):
        assert prose(t) is None


# ---- 측정표 밖의 말(2027-01-01 점검) ----
def test_material_date_is_found_by_the_material_name(api):
    assert say(api, at(api, 5, "directions"), 5, "피해자 A의 진술서 작성일은 2026. 12. 3.로 정정합니다.")[0] == {"material1/made_date": "2026-12-03"}


def test_two_items_changed_without_values_are_asked(api):
    d, m = say(api, at(api, 5, "directions"), 5, "소속과 직책이 변경되었습니다.")
    assert d == {} and "소속" in m[-1]["payload"]["text"] and "직책" in m[-1]["payload"]["text"]


def test_past_copula_value_is_read_beside_the_answer(api):
    d, _ = say(api, at(api, 7, "final"), 7, "2026. 12. 16. 확인. 위원회 장소는 여단 소회의실이었습니다.")
    assert d["case/hearing_place"] == "여단 소회의실" and d["case/action_date"] == "2026-12-16" and d["case/authority_action"] == "확인"


def test_bare_time_word_is_not_assumed_to_be_the_act(api):
    d, m = say(api, at(api, 8, "disposition_date"), 8, "시간을 21시로 수정해 주세요.")
    assert d == {} and "비위 일시" in m[-1]["payload"]["text"] and "위원회" in m[-1]["payload"]["text"]


def test_listed_items_sharing_one_verb(api):
    d, _ = say(api, at(api, 9, "order_date"), 9, "통보처를 인사처로, 입소 예정일을 12월 23일로 변경해 주세요.")
    assert d == {"case/recipient_order": "인사처", "case/edu_planned_date": "2026-12-23"}


def test_a_sentence_that_only_mentions_an_item_is_an_answer(api):
    """항목 이름으로 시작해도 그 항목의 값을 말한 것이 아니면 지금 질문의 답이다."""
    d, _ = say(api, at(api, 6, "vote"), 6, "징계위원회는 군기교육 10일 3표, 근신 10일 2표로 의결했습니다.")
    assert "case/committee_name" not in d and "act1/location" not in d


def test_old_value_that_does_not_match_is_confirmed_first(api):
    """'A가 아니라 B'의 A가 적힌 값과 다르면 다른 항목을 말했을 수 있다: 바로 고치지 않고 확인한다."""
    c = at(api, 5, "directions")
    d, m = say(api, c, 5, "위원회 장소는 연대 회의실이 아니라 여단 소회의실입니다.")
    assert d == {} and "대대 본부 회의실" in m[-1]["payload"]["text"]
    assert say(api, c, 5, "네")[0] == {"case/hearing_place": "여단 소회의실"}


def test_act_place_change_reaches_the_act_text(api):
    d, _ = say(api, at(api, 5, "directions"), 5, "비위 장소를 3생활관으로 수정해 주세요.")
    assert d["act1/location"] == "3생활관" and "3생활관" in d["act1/content"] and "2생활관" not in d["act1/content"]


@pytest.mark.parametrize("step,slot,text", [(3, "victim_request", "문자메시지로 신청했고 날짜는 2026. 11. 28.입니다."), (10, "recipient_report", "연대장에게 보고하고 날짜는 2026. 12. 22.입니다."),
                                            (3, "victim_request", "2026. 12. 4. 면담하면서 신청했고 장소는 상담실입니다.")])
def test_bare_date_or_place_word_without_a_change_request_is_not_an_amendment(api, step, slot, text):
    d, _ = say(api, at(api, step, slot), step, text)
    assert not any(k.startswith(("act1/", "case/hearing")) for k in d), d


def test_hearing_time_in_step6_is_the_held_time(api):
    """6단계에서 막 답한 '위원회를 연 일시'를 고친 말이다(5단계의 예정 일시가 아니다)."""
    d, _ = say(api, at(api, 6, "admission"), 6, "개최 시각은 14시가 아니라 14시 30분입니다.")
    assert d == {"case/hearing_held_at": "2026-12-15 14:30"}


def test_text_item_is_read_like_its_own_question(api):
    d, _ = say(api, at(api, 10, "recipient_report"), 10, "남은 절차는 없습니다.")
    assert d.get("case/remaining_procedures") in ("없음", None) and "case/recipient_report" not in d


@pytest.mark.parametrize("text,place", [
    ("의결요구로 건의하겠습니다. 비위 장소를 2생활관이라고 적었는데 확인해 보니 3생활관이었습니다.", "3생활관"),
    ("비위 장소는 2생활관이 아니라 3생활관 복도로 정정하고 의결요구로 건의하겠습니다.", "3생활관 복도"),
    ("비위 장소는 2생활관이 아니라 3생활관이고, 건의는 징계의결요구입니다.", "3생활관"),
    ("비위 장소는 2생활관이 아니라 3생활관이 맞고 의결요구로 건의합니다.", "3생활관"),
    ("장소는 2생활관이 아니라 3생활관이었고, 징계의결요구로 하겠습니다.", "3생활관"),
    ("장소는 2생활관이 아니라 3생활관이니 고쳐 주시고 건의는 의결요구입니다.", "3생활관"),
    ("사건 장소가 3생활관으로 확인되었습니다. 징계의결요구로 건의합니다.", "3생활관"),
    ("비위 장소를 2생활관에서 3생활관으로 고쳐 주시고, 징계의결요구로 건의합니다.", "3생활관")])
def test_change_and_answer_in_any_order_both_land(api, text, place):
    """고친 장소와 지금 질문(건의)의 답을 한 말에: 둘 다 들어가고, '확인해 보니' 같은 말은 값에 들어가지 않는다."""
    d, _ = say(api, at(api, 4, "decision"), 4, text)
    assert d["act1/location"] == place and d["case/referral_decision"] == "request" and "확인해" not in d["act1/content"]


def test_changed_motive_keeps_its_particle(api):
    d, _ = say(api, at(api, 2, "charge"), 2, "1번. 비위 동기는 청소를 하지 않았다는 이유로 수정해 주세요.")
    assert d["act1/circumstance"] == "청소를 하지 않았다는 이유로" and d["act1/charge_category"]


def test_sentence_pieces_never_enter_names_and_places():
    from app.dialogue import amend_words as AW
    for bad in ("3생활관이고, 건의는 징계의결요구", "여단 소회의실인데 시간은 미정", "대대장이 결정한 곳"):
        assert AW._sentence_like(bad), bad
    for good in ("3생활관", "본부에서 떨어진 창고", "서울 용산구 국방컨벤션 3층 세미나실", "제3보병여단 징계위원회", "대대장 직무대리", "제5보병대대 2중대", "인사과", "2생활관 앞 복도"):
        assert not AW._sentence_like(good), good


def test_answer_lands_and_which_hearing_time_is_asked_in_their_own_words(api):
    """7단계: 조치 답은 넣고, 예정·실제 둘 다 '위원회 개최 일시'라 어느 것인지 친 말 그대로 묻는다. 번호로 고르면 그것만 바뀐다."""
    cid = at(api, 7, "final")
    d, msg = say(api, cid, 7, "2026. 12. 16. 확인. 위원회 개최 일시는 2026. 12. 16. 15:00로 변경")
    assert d["case/authority_action"] == "확인" and "case/hearing_datetime" not in d and any("‘위원회 개최 일시’" in str(m["payload"].get("text")) for m in msg)
    d, _ = say(api, cid, 7, "2")
    assert d == {"case/hearing_held_at": "2026-12-16 15:00"}


# ---- 규칙이 읽지 못한 고쳐 말하기 ----
@pytest.mark.parametrize("step,slot,text", [
    (9, "order_date", "처분서 교부 시각 09:00은 잘못 적은 것이고 수령증에는 13:40으로 되어 있습니다."),
    (8, "delivery", "앞에 입력한 일자를 12월 17일로 정정해 주세요."),
    (9, "order_date", "장소가 잘못됐습니다. 본관 1층으로 바꿔 주세요"),
    (5, "directions", "날짜가 하나 잘못 들어갔네요. 12월 9일로 고쳐 주세요")])
def test_later_steps_never_change_the_act_without_naming_it(api, step, slot, text):
    """'시각·장소·날짜'만 말한 것을 비위 일시·장소로 읽지 않는다: 바꾸지 않고 어느 항목인지 묻는다."""
    d, m = say(api, at(api, step, slot), step, text)
    assert d == {} and any(x["payload"].get("slot") == "amend" for x in m)


@pytest.mark.parametrize("text", ["찾아오는 방법은 본관 2층 회의실입니다.", "찾아오는 방법: 본관 2층 회의실", "본관 2층 회의실로 적어 주세요."])
def test_own_label_and_request_tail_do_not_enter_the_document(api, text):
    d, _ = say(api, at(api, 5, "directions"), 5, text)
    assert d == {"case/hearing_directions": "본관 2층 회의실"}


def test_nothing_special_is_recorded_as_none(api):
    d, _ = say(api, at(api, 5, "notice_special"), 5, "통지 관련 특이사항은 없습니다")
    assert d["case/notice_special"] == "<없음>"


def _case(api, step, slot):
    return api.get(f"/v1/cases/{at(api, step, slot)}")


@pytest.mark.parametrize("step,slot,text,ai,want", [
    (9, "order_date", "처분서 교부 시각 09:00은 잘못 적은 것이고 수령증에는 13:40으로 되어 있습니다.", [("처분서 전달 일시", "13:40")], {"delivered_at": "2026-12-18 13:40", "delivery_status": "delivered"}),
    (5, "notice_special", "찾아오는 방법에 적은 층수가 틀렸습니다. 2층이 아니라 3층 회의실이에요", [("찾아오는 방법", "3층 회의실")], {"hearing_directions": "본관 3층 회의실"}),
    (7, "final", "위원회가 실제로 열린 날은 12월 17일이에요. 15일은 잘못 넣은 겁니다", [("위원회 개최 일시", "2026. 12. 17. 14:00")], {"hearing_held_at": "2026-12-17 14:00"}),
    (8, "delivery", "조치일하고 처분일을 각각 12. 17., 12. 21.로 바꿔주세요", [("징계권자 조치일", "2026. 12. 17."), ("처분일", "2026. 12. 21.")],
     {"action_date": "2026-12-17", "disposition_date": "2026-12-21"})])
def test_ai_reads_what_the_rules_cannot_and_code_checks_it(api, step, slot, text, ai, want):
    from app.dialogue import amend as AM, cells
    c = _case(api, step, slot)
    fixer = lambda targets, q, said, find=None: [([n for n, _v in targets].index(name), v) for name, v in ai]  # noqa: E731
    got = AM.take(c, step, {}, cells.Question(slot, ""), text, None, fixer)
    assert {i["path"].split("/")[-1]: i["value"] for i in got.items} == want and not got.ask and not got.rest.strip()


@pytest.mark.parametrize("ai", [[("처분일", "2026. 12. 25.")], [("처분일", "2026. 12. 18.")], [("성명", "김나상")], [("처분서 전달 일시", "2027. 1. 18. 09:00")]])
def test_ai_values_not_in_what_was_said_are_thrown_away(api, ai):
    """말에 없는 날짜, 지금과 같은 값, 말이 가리키지 않은 항목은 넣지 않고 묻는다."""
    from app.dialogue import amend as AM, cells
    c = _case(api, 9, "order_date")
    fixer = lambda targets, q, said, find=None: [([n for n, _v in targets].index(name), v) for name, v in ai]  # noqa: E731
    got = AM.take(c, 9, {}, cells.Question("order_date", ""), "처분서 교부 시각 09:00은 잘못 적은 것이고 수령증에는 13:40으로 되어 있습니다.", None, fixer)
    assert got.items == [] and got.ask


def test_the_answer_next_to_an_ai_read_change_is_kept(api):
    from app.dialogue import amend as AM, cells
    c = _case(api, 7, "final")
    fixer = lambda targets, q, said, find=None: [([n for n, _v in targets].index("위원회 개최 일시"), "2026. 12. 15. 15:00")]  # noqa: E731
    got = AM.take(c, 7, {}, cells.Question("final", ""), "위원회를 실제로 연 시각이 15시라 이것부터 고쳐 주세요. 조치는 2026. 12. 16. 확인입니다.", None, fixer)
    assert got.items[0]["path"].endswith("hearing_held_at") and got.rest == "조치는 2026. 12. 16. 확인입니다."


@pytest.mark.parametrize("step,slot,text,want", [
    (8, "delivery", "징계권자가 조치한 날은 12월 17일입니다.", {"case/action_date": "2026-12-17"}),
    (8, "delivery", "조치일을 12. 16.에서 12. 17.로 바꿔 주세요.", {"case/action_date": "2026-12-17"}),
    (7, "final", "의결 결과는 군기교육 10일이 아니고 근신 5일입니다.", {"case/decision_disposition": "근신", "case/decision_period": "5일"}),
    (7, "final", "위원회가 실제로 열린 날은 12월 17일이에요.", {"case/hearing_held_at": "2026-12-17 14:00"})])
def test_described_items_and_old_new_pairs(api, step, slot, text, want):
    """항목을 풀어서 부르거나 옛 값과 새 값을 함께 적어도 새 값만 그 항목에 넣는다."""
    d, _ = say(api, at(api, step, slot), step, text)
    assert d == want


def test_described_place_changes_the_act_sentence_too(api):
    d, _ = say(api, at(api, 7, "final"), 7, "비위가 있었던 곳은 3생활관 앞 복도였습니다.")
    assert d["act1/location"] == "3생활관 앞 복도" and "3생활관 앞 복도에서" in d["act1/content"]


def test_item_called_by_another_name_is_found():
    from app.dialogue import fixread as FR
    assert FR.check({"고칠것": [{"항목": "의결된 처분", "새값": "감봉"}]}, ["의결 결과"], lambda n: 0) == [(0, "감봉")]
    assert FR.check({"고칠것": [{"항목": "없는 것", "새값": "감봉"}]}, ["의결 결과"], lambda n: None) == []


def test_ai_sees_every_answered_item_and_never_takes_the_current_answer(api):
    """의결 결과도 AI에게 보이는 목록에 있고, 지금 질문의 답('처분서는 … 전달했습니다')은 다른 항목으로 넘기지 않는다."""
    from app.dialogue import amend as AM, amend_targets as AT, cells
    c = _case(api, 8, "delivery")
    assert "case/decision_disposition" in AT.answered(c)
    text = "처분서는 2026. 12. 18. 09:00 직접 전달했습니다."
    fixer = lambda targets, q, said, find=None: [([n for n, _v in targets].index("고지서 전달 일시"), "2026. 12. 18. 09:00")]  # noqa: E731
    got = AM.take(c, 8, {}, cells.Question("delivery", ""), text, None, fixer)
    assert not got.items and not got.ask and got.rest == text
    c = _case(api, 7, "final")
    fixer = lambda targets, q, said, find=None: [(find("의결된 처분"), "감봉 2개월")]  # noqa: E731
    got = AM.take(c, 7, {}, cells.Question("final", ""), "의결된 처분은 감봉 2개월이었습니다.", None, fixer)
    assert {i["path"]: i["value"] for i in got.items} == {"/case/decision_disposition": "감봉", "/case/decision_period": "2개월"}


def test_plain_answer_is_never_handed_to_the_fixer(api):
    """'교육대로 통보해요'(입소 의뢰 수신처의 답)를 인사명령 통보처를 고치는 말로 읽지 않는다."""
    from app.dialogue import amend as AM, cells
    c = _case(api, 9, "edu_recipient")
    fixer = lambda *a: pytest.fail("AI를 부르지 않아야 한다")  # noqa: E731
    got = AM.take(c, 9, {}, cells.Question("edu_recipient", ""), "교육대로 통보해요.", None, fixer)
    assert not got and got.rest == "교육대로 통보해요."


@pytest.mark.parametrize("text", ["2생활관이라는 장소는 틀린 거라서 장소는 지워주세요", "장소 2생활관은 사실이 아니라서 빼 주세요"])
def test_removing_the_act_place_still_works(api, text):
    d, _ = say(api, at(api, 4, "change"), 4, text)
    assert "act1/location" in d and d["act1/location"] in (None, "<모름>") and "주세" not in str(d)


def test_question_with_write_word_is_not_a_change(api):
    """'확인서를 따로 써야 하는 거임'은 고쳐 달라는 말이 아니다."""
    d, m = say(api, at(api, 5, "notice_special"), 5, "수령 거부하면 거부했다는 확인서를 따로 써야 하는 거임")
    assert d == {} and any(x["type"] == "answer" for x in m)


def test_bare_fix_request_after_the_fix_asks_nothing(api):
    d, m = say(api, at(api, 5, "directions"), 5, "정정합니다. 의결요구일은 2026. 12. 6.입니다.")
    assert d == {"case/referral_date": "2026-12-06"} and not any(x["payload"].get("slot") in ("amend", "correction") for x in m)


def test_next_answer_is_not_taken_as_the_missing_new_value(api):
    """새 값 없이 '위원회 장소가 변경되었습니다'와 답을 함께 말함: 다음 말은 다음 질문의 답이다."""
    cid = at(api, 5, "directions")
    d, _ = say(api, cid, 5, "본관 2층 회의실입니다. 위원회 장소가 변경되었습니다.")
    assert d == {"case/hearing_directions": "본관 2층 회의실"}
    d, _ = say(api, cid, 5, "대상자가 입원 중입니다.")
    assert "case/hearing_place" not in d


@pytest.mark.parametrize("step, slot, text, want", [
    (5, "notice_special", "찾아오는 방법을 본관 2층으로 바꿔 줘", {"case/hearing_directions": "본관 2층"}),
    (5, "notice_special", "위원회 장소를 본관 2층 회의실로 바꿔 주세요", {"case/hearing_place": "본관 2층 회의실"}),
    (2, "duty", "직책을 통신병으로 바꿔 줘", {"subject/position": "통신병"}),
])
def test_label_with_particle_is_applied_once(api, step, slot, text, want):
    """항목 이름 속에 조사와 같은 글자가 있어도('찾아오는') 이름에서 끊기지 않고, 고치기와 말로 고치기(edit) 가운데 한쪽만 한 번 반영한다."""
    d, m = say(api, at(api, step, slot), step, text)
    assert d == want
    assert [x["type"] for x in m].count("applied") == 1, [x["payload"].get("text") for x in m]


class _NoModel:
    """모델을 아직 쓸 수 없는 어댑터(파일 없음·불러오는 중). 고치기가 AI를 부르려 하면 오류가 난다."""
    def status(self):
        from types import SimpleNamespace
        return SimpleNamespace(available=False, kind="llm", reason="불러오는 중")


@pytest.mark.parametrize("text, want", [
    ("위원회 장소는 여단 소회의실로 변경되었습니다.", {"case/hearing_place": "여단 소회의실"}),
    ("앞에 적은 것 하나가 잘못 들어갔으니 고쳐 주세요.", {}),
])
def test_amend_without_model(api, monkeypatch, text, want):
    """AI가 없거나 모델을 불러오는 중이어도 고치기는 규칙만으로 되고, 읽지 못한 말은 저장하지 않고 묻는다(오류 없음)."""
    from app.dialogue import fixread as FR
    assert FR.reader(_NoModel()) is None
    monkeypatch.setattr(FR, "reader", lambda _adapter: None)
    d, m = say(api, at(api, 5, "directions"), 5, text)
    assert d == want and m and m[-1]["type"] == "question"
