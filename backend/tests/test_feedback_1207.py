"""2026-12-07 사용자 점검 반영(가상 문장, AI 없음).

① 명사로 끝난 행위('…결제하도록 요구')도 '…요구하였다.'로 끝맺는다(꼴: 목적·부사 마디 뒤 맨 명사 한 낱말).
② 인용한 말 속 시각('…에게 앞으로 한달간 밤 12시까지 근무해야 한다고 …발언')은 행위 시각이 아니다.
   시각으로 읽지 않고 혐의사실 문장에서도 지우지 않는다. '밤 12시'는 0시다.
"""
from __future__ import annotations

import pytest

from app.dialogue import style as ST
from app.dialogue import when
from app.services import allegation as A_
from app.dialogue.engine_text import close_connective
from tests.flow24 import flow  # noqa: F401

SAID = ("12. 1. 오후에 후임자인 중령 김덕기에게 앞으로 한달간 밤 12시까지 근무해야 한다고 부적절한 발언을 하고, "
        "12. 3. 저녁에 김덕기에게 저녁 식사 비용을 결제하도록 요구")


def test_user_sentence_keeps_quoted_time_and_closes_noun_end(flow):  # noqa: F811
    t = flow.turn("officer", 1, "acts", SAID)
    a1 = t.after["act1/specific"]
    assert "밤 12시까지 근무해야 한다고" in a1, a1
    assert "act1/time_text" not in t.after or t.after["act1/time_text"] != "12:00", t.after.get("act1/time_text")
    assert t.after["act2/specific"].endswith("요구함"), t.after["act2/specific"]


def test_written_sentence_of_noun_end():
    # 혐의사실 문장은 ST.written(to_past(구체 행위))로 만든다(services/allegation.compose_act)
    for raw in ("저녁에 김덕기에게 저녁 식사 비용을 결제하도록 요구함", "저녁에 김덕기에게 저녁 식사 비용을 결제하도록 요구"):
        assert ST.written(A_.to_past(raw)).endswith("결제하도록 요구하였다."), raw
    assert close_connective("피해자 A를 폭행") == "피해자 A를 폭행함"
    assert close_connective("부대 물품을 무단 반출") == "부대 물품을 무단 반출함"


def test_noun_end_untouched_when_not_a_predicate():
    # 맨 명사가 앞 말의 목적·부사 마디를 받지 않으면(목록·이름) 그대로 둔다
    for s in ("피해자 A", "저녁 식사", "2생활관", "현금 30만원", "근신 10일"):
        assert close_connective(s) == s, s


def test_time_inside_quoted_speech_is_not_act_time():
    assert when.parse("12. 1. 오후에 김덕기에게 밤 12시까지 근무하라고 지시했어요").time_text is None
    assert when.parse("김덕기에게 다음 날 9시까지 보고서를 내라고 말했어요").time_text is None
    # 인용 밖의 시각은 그대로
    assert when.parse("오후 3시경 김덕기에게 밤 12시까지 근무하라고 지시했어요").time_text == "15:00"
    # 말 전체를 전해 들은 꼴('…했다고 했어요')은 인용 안이 아니다
    assert when.parse("새벽 2시에 나갔다가 2시 30분쯤 돌아왔다고 했어요").time_text == "02:00~02:30"
    assert when.parse("21시 30분경 때렸다고 해요").time_text == "21:30"


def test_night_twelve_is_midnight():
    assert when.parse("2026년 12월 1일 밤 12시에 생활관에서 때렸어요").time_text == "00:00"
    assert when.parse("2026년 12월 1일 오후 12시 30분에 때렸어요").time_text == "12:30"


def test_allegation_sentences_of_user_input(flow):  # noqa: F811
    from app.dialogue import revise  # noqa: PLC0415
    t = flow.turn("officer", 1, "acts", SAID)
    case = flow.case(t.cid)
    s1, s2 = (revise_acts.sentence_of(case, a) for a in case["acts"][:2])
    assert "앞으로 한달간 밤 12시까지 근무해야 한다고 부적절한 발언을 하였다." in s1, s1
    assert "12:00" not in s1, s1
    assert s2.endswith("저녁 식사 비용을 결제하도록 요구하였다."), s2


# ---- ③ 징계건명 낱말 검색(괄호 속 세부 항목까지) · ④ 숫자만 답해도 고르기 ----
from app.dialogue import charges as CH  # noqa: E402


def test_keyword_search_reads_detail_in_parentheses():
    assert CH.search("직권남용", "officer") == ["성실의무위반(직권남용으로 인한 타인 권리 침해)"]
    assert CH.search("권리 침해 쪽인 것 같아요", "officer")[0] == "성실의무위반(직권남용으로 인한 타인 권리 침해)"
    assert CH.search("갑질", "officer")[0] == "성실의무위반(갑질행위)"
    assert CH.search("도박으로 해줘", "officer")[:2] == ["품위유지의무위반(도박)", "품위유지의무위반(상습도박)"]
    assert CH.search("지시불이행", "officer")[0] == "복종의무위반(기타 지시불이행)"
    assert CH.search("불륜", "officer") == ["품위유지의무위반(기타)"]          # 별표 원문 '기타(불륜 등)'
    assert CH.search("성희롱", "enlisted") == ["품위유지의무위반(성희롱)"]
    assert all(1 <= len(CH.search(k, "officer")) <= 3 for k in ("직권남용", "도박", "유출", "부정청탁", "폭행"))
    # 별표에 없는 낱말·건명과 상관없는 말은 찾지 않는다
    for s in ("잘 모르겠어요", "해당하는 게 없어요", "조금 이따 정할게요", "네", "그건 뭐예요"):
        assert CH.search(s, "officer") == [], s
    # 모든 결과는 그 표의 공식 건명
    assert set(CH.search("폭행", "enlisted")) <= set(CH.official_names("enlisted"))


def test_keyword_then_bare_number_picks_from_shown_list(flow):  # noqa: F811
    cid, q = flow.at("officer", 2, "charge")
    t = flow.say(cid, 2, "직권남용", q)
    assert not t.diff and t.next == "charge", t.diff
    assert "성실의무위반(직권남용으로 인한 타인 권리 침해)" in t.text() and "못했어요" not in t.text(), t.text()
    t2 = flow.say(cid, 2, "1", q)
    assert t2.diff.get("act1/charge_category") == "성실의무위반(직권남용으로 인한 타인 권리 침해)", t2.diff


def test_bare_number_after_nearest_list(flow):  # noqa: F811
    cid, q = flow.at("officer", 2, "charge")
    t = flow.say(cid, 2, "성실의무위반으로 할게", q)
    assert not t.diff
    t2 = flow.say(cid, 2, "3", q)   # 안내한 가까운 공식 건명 목록의 3번
    assert t2.diff.get("act1/charge_category") == "성실의무위반(직권남용으로 인한 타인 권리 침해)", (t2.diff, t2.text())


def test_bare_number_picks_recommendation(flow):  # noqa: F811
    for said in ("1", "1번", "1.", "①", "1이요"):
        t = flow.turn("base", 2, "charge", said)
        assert t.diff.get("act1/charge_category"), (said, t.text())


# ---- ⑤ 위원 수: 고쳐 말하기·숫자만·나눠 말한 인원 ----
from app.dialogue import late as L  # noqa: E402


def test_member_count_shapes():
    assert L.member_count("3명")[0] == 3
    assert L.member_count("3인이요")[0] == 3
    assert L.member_count("위원장 1명, 위원 2명")[0] == 3
    assert L.member_count("위원장 1명과 위원 2명 총 3명")[0] == 3
    assert L.member_count("위원장 대령 1명, 위원 중령 2명, 소령 2명")[0] == 5
    assert L.member_count("5명, 1명 불참")[:2] == (5, 1)
    assert L.member_count("5명 중 2명은 여성")[0] == 5


def _n_members(flow, cid):  # noqa: F811
    return len(flow.case(cid)["members"])


def test_bare_digit_is_a_count_not_a_position(flow):  # noqa: F811
    t = flow.turn("base", 5, "members", "3")
    assert t.after.get("member/count") == "3" and "member1/position" not in t.after, t.diff


@pytest.mark.parametrize("said", ["위원 수는 3명이에요", "위원을 3명으로 바꿔 줘", "위원은 3명이야", "위원장 포함 3명으로 고쳐 주세요"])
def test_restated_smaller_count_is_applied(flow, said):  # noqa: F811
    cid, q = flow.at("base", 5, "members")
    flow.say(cid, 5, "5명", q)
    t = flow.say(cid, 5, said, q)
    case = flow.case(cid)
    assert len(case["members"]) == 3, (said, t.text())
    assert [m["fields"]["role"]["value"] for m in case["members"]] == ["위원장", "위원", "위원"]
    assert "3명" in t.text() and "5명으로 적혀" not in t.text(), t.text()
    assert t.after.get("case/committee_name") == t.before.get("case/committee_name")   # 다른 칸을 건드리지 않는다
    back = flow.say(cid, 5, "취소해 주세요", q)                                        # 되돌리면 다시 5명
    assert _n_members(flow, cid) == 5, back.text()


def test_restated_larger_count_still_adds(flow):  # noqa: F811
    cid, q = flow.at("base", 5, "members")
    flow.say(cid, 5, "3명", q)
    flow.say(cid, 5, "위원 수는 5명이에요", q)
    assert _n_members(flow, cid) == 5


def test_other_answers_with_member_numbers_are_not_resizes():
    for said in ("위원장과 위원 2명은 남성, 위원 2명은 여성이에요.", "위원 1명이 피해자의 친척이에요", "위원 1명 불참", "위원 3명이 근신 10일 의견이었어요"):
        assert late_members.resize_count(said) is None, said


# ---- ⑥ 의결서 '바. 의결내용 및 결론': 표결(불리한 의견부터) + 최종 의결 ----
from app.documents import catalog_c as CC  # noqa: E402
from app.dialogue import late_members  # noqa: E402
from app.dialogue import revise_acts  # noqa: E402


def _case_with(votes, dec, period=None):
    cell = lambda x: {"value": x, "knowledge_state": "known"}  # noqa: E731
    return {"votes": [{"id": str(i), "fields": {"disposition": cell(d), "period": cell(p), "count": cell(n)}} for i, (d, p, n) in enumerate(votes)],
            "members": [], "case_fields": {"decision_disposition": cell(dec), **({"decision_period": cell(period)} if period else {})}}


def test_conclusion_lists_votes_from_most_severe():
    # 말한 순서와 상관없이 무거운 처분·긴 기간부터
    c = _case_with([("근신", "5일", "1"), ("정직", "1월", "2")], "정직", "1월")
    assert CC.conclusion_text(c) == "정직 1월 2표, 근신 5일 1표로 최종 정직 1월로 의결함."
    c = _case_with([("근신", "10일", "2"), ("견책", None, "1"), ("근신", "5일", "2")], "근신", "10일")
    assert CC.conclusion_text(c) == "근신 10일 2표, 근신 5일 2표, 견책 1표로 최종 근신 10일로 의결함."
    c = _case_with([("견책", None, "1"), ("불문", None, "2")], "불문")
    assert CC.conclusion_text(c) == "견책 1표, 불문 2표로 최종 불문으로 의결함."
    # 표결 기록이 없으면 의결 결과만(표결을 만들어 적지 않는다)
    assert CC.conclusion_text(_case_with([], "견책")) == "견책"
    assert CC.conclusion_text(_case_with([("견책", None, "3")], None)) is None


# ---- ① 보강(2026-12-07 사용자 원칙): 낱말이 아니라 문장 꼴로 — 어떤 동작 명사로 끝나도 끝맺는다 ----
import pytest  # noqa: E402


@pytest.mark.parametrize("raw", [
    "피해자 A에게 폭언", "초소에서 무단 이탈", "부대 밖에서 음주", "후임과 도박", "군사자료를 무단 반출",
    "행정반에서 서류를 위조 후 제출", "허위로 출장비 청구", "피해자 A에게 돈을 빌려 달라고 부탁", "영내에 주류 반입",
    "상관에게 보고 없이 외출", "훈련 중 휴대전화 사용", "SNS에 부대 사진 게시", "피해자 A에게 2회 폭언",
    "피해자 A에게 현금 30만원 갈취", "후임을 학대", "휴대전화로 보안 구역을 촬영", "피해자 A에게 심부름을 강요",
])
def test_any_action_noun_end_is_closed(raw):
    assert close_connective(raw) == raw + "함"
    assert ST.written(A_.to_past(raw)) == raw + "하였다."


@pytest.mark.parametrize("raw", [
    "피해자 A", "저녁 식사", "근신 10일", "현금 30만원", "3대대 본부중대 행정반", "인사과 김가상 대위",
    "초소에서 근무한 병장 김가상", "피해자 A의 어깨",
    "피해자 A와 말다툼", "피해자 A를 주먹으로 때림",   # ㅁ 받침: 이미 명사형일 수 있어 붙이지 않는다
    "술을 마시고", "상관에게 허위로 보고",              # 이음 어미와 꼴이 같은 끝: 붙이지 않는다
    "피해자 A에게 욕설을 했다", "피해자 A를 때렸대",
])
def test_noun_end_not_touched_when_shape_is_not_a_bare_predicate(raw):
    assert close_connective(raw) == raw


# ---- 같은 취지의 질문이 여러 번 나올 때(일이 여러 건): 고친 규칙이 모든 일에 똑같이 적용된다 ----
THREE = ("12. 1. 오후에 후임자인 중령 김덕기에게 앞으로 한달간 밤 12시까지 근무해야 한다고 부적절한 발언을 하고, "
         "12. 3. 저녁에 김덕기에게 저녁 식사 비용을 결제하도록 요구, "
         "12. 5. 오전에 김덕기에게 다음 날 새벽 5시까지 보고서를 내라고 지시")


def test_every_act_in_one_answer_gets_the_same_rules(flow):  # noqa: F811
    t = flow.turn("officer", 1, "acts", THREE)
    acts = sorted(k for k in t.after if k.endswith("/specific"))
    assert len(acts) == 3, t.after
    assert "밤 12시까지" in t.after[acts[0]] and "새벽 5시까지" in t.after[acts[2]]
    assert t.after[acts[1]].endswith("요구함") and t.after[acts[2]].endswith("지시함")
    for a in acts:  # 인용 속 시각은 어느 일에서도 행위 시각이 아니다
        assert t.after.get(a.replace("specific", "time_text")) in (None, "<모름>"), (a, t.after)


@pytest.mark.parametrize("nth", [1, 2])
def test_charge_keyword_and_bare_number_work_for_each_act(flow, nth):  # noqa: F811
    cid, q = flow.at("multi", 2, "charge", nth)
    names = CH.search("도박", "enlisted")   # 이 경로의 징계혐의자는 병(별표 8)
    assert names
    t = flow.say(cid, 2, "도박", q)
    assert not [k for k in t.diff if k.endswith("charge_category")] and names[0] in t.text(), t.text()
    t2 = flow.say(cid, 2, "1", q)
    assert {k: v for k, v in t2.diff.items() if k.endswith("charge_category")} == {f"act{nth}/charge_category": names[0]}, t2.diff
