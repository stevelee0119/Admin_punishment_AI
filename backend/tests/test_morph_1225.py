"""2026-12-25 사용자 결정: 「대화 엔진 개선 보고서(v8)」 4장 요소 채택(형태소 분석 기반 판정·절 배정·보류/질문·사전 판단·이름 지시문).
실측: docs/eval/2026-12-25-v8-실측. 예문은 보고서의 공개 예문과 그 꼴을 바꾼 것."""
from __future__ import annotations

import pytest

from app.dialogue import interpret as R
from app.dialogue import morph as MO

from .flow24 import EV, flow  # noqa: F401

needs_kiwi = pytest.mark.skipif(not MO.available(), reason="형태소 분석기(kiwipiepy) 없음")


@needs_kiwi
def test_utterance_type_table():
    assert MO.utype("12월 3일에 전달했습니다") == "S"
    assert MO.utype("인사과요") == "S"
    assert MO.utype("인사과로 해도 되나요") == "Q"
    assert MO.utype("생활관 2층 휴게실이었던 것 같아요") == "H"
    assert MO.utype("본부 회의실로 할게요") == "H"


@needs_kiwi
def test_clause_split_at_connectives_only():
    assert MO.split_clauses("3월 11일 오후 2시고 장소는 본관 소회의실이에요") == ["3월 11일 오후 2시고", "장소는 본관 소회의실이에요"]
    assert MO.split_clauses("본관 소회의실이에요") == ["본관 소회의실이에요"]
    # 금지 표현(규범 문장)은 나누지 않는다
    assert MO.split_clauses("군인은 직무를 태만히 하고 근무지를 이탈하여서는 아니 된다") == ["군인은 직무를 태만히 하고 근무지를 이탈하여서는 아니 된다"]


@needs_kiwi
def test_defers_and_asks():
    assert MO.defers("일정표 보고 알려 드릴게요") and MO.defers("확인하고 알려 드리겠습니다") and MO.defers("확인 후 말씀드리겠습니다")
    assert not MO.defers("인사과로 알려 드리겠습니다")  # 받는 곳이 있는 말은 답
    assert not MO.defers("본부 회의실로 할게요")
    assert MO.asks("26조가 맞는지 확신이 없네") and MO.asks("인사과로 해도 되나요")
    assert not MO.asks("왜 그랬는지는 아직 모릅니다") and not MO.asks("피해자가 원하는지 확인했습니다")


@needs_kiwi
def test_deferral_is_not_stored_without_ai(flow):  # noqa: F811
    t = flow.turn("base", 5, "hearing", "일정표 보고 알려 드릴게요")
    assert not t.diff and t.next == "hearing", (t.diff, t.next)


@needs_kiwi
def test_recipient_promise_is_still_an_answer(flow):  # noqa: F811
    t = flow.turn("base", 9, "order", "인사과로 통보할게요")
    assert t.diff.get("case/recipient_order") == "인사과", t.diff


def test_name_prompt_lists_names_and_maps_back():
    """칸을 이름으로 가리키는 지시문: 형태소 분석기 없이도 쓴다."""
    assert MO.on("n")
    assert "칸 이름" in R.SYSTEM_N or "이름" in R.SYSTEM_N


def test_without_analyzer_elements_are_off(monkeypatch):
    """형태소 분석기를 불러오지 못하면 k·q·g는 꺼지고(예전 동작), 판정 함수는 오류 없이 '모름' 쪽으로 답한다."""
    monkeypatch.setattr(MO, "_KIWI", None)
    monkeypatch.setattr(MO, "_FAILED", True)
    assert not MO.available() and not MO.on("k") and not MO.on("q") and not MO.on("g") and MO.on("n")
    assert MO.utype("12월 3일에 전달했습니다") == "H"
    assert MO.split_clauses("2시고 장소는 본관") == ["2시고 장소는 본관"]
    assert not MO.defers("확인하고 알려 드리겠습니다")


@needs_kiwi
def test_split_politeness_particle_keeps_the_ending():
    """Kiwi가 '…인가요'를 '인가' + '요'로 나눠도 종결 꼴은 그 앞 어미로 본다(마지막 '요'만 보고 진술로 읽던 결함)."""
    assert MO.utype("징계시효는 몇 년인가요") == "Q"
    assert MO.utype("대상자는 병장인가요") == "Q"
    assert MO.utype("인사과요") == "S"  # 명사 + '요'는 그대로 답
    assert MO.utype("15시요") == "S"


@needs_kiwi
def test_indirect_clause_before_a_past_statement_is_not_a_question():
    """간접 의문절 뒤가 지난 일 서술이면 제 사정을 말한 것이다(AI의 '질문' 표시를 받지 않는다)."""
    assert not MO.question_form("어느 건명으로 할지 법무실에 물어봐서 아직 못 정했습니다")
    assert not MO.question_form("위원을 누구로 할지 어제 정했어요")
    assert MO.question_form("시효가 어떻게 되는지 좀…")
    assert MO.question_form("출석통지서를 언제까지 보내야 하는지 알려 주세요")
    assert MO.question_form("26조가 맞는지 확신이 없네")
    assert MO.question_form("몇 명까지 넣어야 하는지 궁금했어요")


def test_prepare_is_safe_with_and_without_analyzer(monkeypatch):
    MO.prepare()  # 있으면 올리고
    monkeypatch.setattr(MO, "_KIWI", None)
    monkeypatch.setattr(MO, "_FAILED", True)
    MO.prepare()  # 없으면 아무 일도 하지 않는다(오류 없음)


@needs_kiwi
def test_ask_predicate_must_follow_the_indirect_clause():
    """묻는 서술어는 간접 의문절 뒤에 있을 때만 질문이다. 앞 마디의 서술어('알렸는데')나 '알 수 없다'는 묻는 말이 아니다."""
    assert MO.utype("권리는 알렸는데 출석해서 진술할지 결과 통보를 받을지 아직 모르겠답니다") != "Q"
    assert MO.utype("진술할지 알 수 없어요") != "Q"
    assert MO.utype("피해자가 구두로 말한 것도 신청 방법으로 인정되는지 알고 싶습니다") == "Q"
    assert MO.utype("몇 명까지 넣어야 하는지 궁금했어요") == "Q"


@needs_kiwi
def test_deferral_of_a_later_topic_does_not_hold_the_whole_utterance():
    """앞 마디가 값을 말했거나 뒤 마디가 제 주제어를 가졌으면 미룬 것은 그 주제뿐이다(앞 마디의 답을 버리지 않는다)."""
    assert not MO.defers("2026-12이고 통보는 아직 확인 중이라 내일 알려 드릴게요")
    assert not MO.defers("위원회는 다음 주에 열고 장소는 정해지면 알려 드릴게요")
    assert MO.defers("확인하고 알려 드리겠습니다") and MO.defers("일정표 보고 알려 드릴게요")


@needs_kiwi
def test_auxiliary_connective_is_not_a_clause_boundary():
    """'-고 싶다·-고 있다'의 '-고'에서는 마디를 나누지 않는다."""
    assert MO.clause_cuts("신청 방법으로 인정되는지 알고 싶습니다") == []
    assert len(MO.clause_cuts("진술서는 받고 있고 영상은 확보했어요")) == 1
    assert len(MO.clause_cuts("12월 1일에 요구했고 장소는 회의실이에요")) == 1


@needs_kiwi
def test_lead_clause_is_a_clause_with_its_own_predicate():
    assert MO.lead_clause("피해자가 일병인데 진술권이 있는지 궁금해요")
    assert not MO.lead_clause("진술서 말고 문자 캡처 같은 것도 자료로 쳐주는지 궁금함")  # '말고'는 서술 마디가 아니다
    assert not MO.lead_clause("신청 방법으로 인정되는지 알고 싶습니다")
