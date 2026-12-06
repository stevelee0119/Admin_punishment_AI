"""징계번호 질문의 답 받기·곧 물을 질문의 답 미리 읽기(2026-12-06, P3 평가에서 찾은 결함).

- 징계번호 질문에서 번호 꼴이 아닌 말은 '숫자가 든 짧은 말'일 때만 번호로 받는다.
  (예전에는 어떤 말이든 번호로 저장되어 다음 질문의 답이 징계번호 칸에 들어갔다.)
- 말 해석기가 '곧 물을 질문'으로 고른 조각은 그 질문의 규칙과 추출 후보(원문 근거 검증)로 읽는다.
"""
from __future__ import annotations

import pytest

from app.dialogue import engine as E
from app.inference.mock import MockInferenceAdapter
from app.services import conversation as conv
from tests.conftest import new_case
from tests.test_dialogue_engine import _case, _db
from tests.test_feedback_1205 import _last_q, _talk
from tests.test_interpret_1206 import fake_reader


def rule_extractor(text, case, slot):
    ad = MockInferenceAdapter()
    ex, *_ = conv._run_extraction(text, case, slot, ad, ad.status())  # noqa: SLF001
    return ex.candidates


def _at_number(api):
    c = new_case(api)
    msgs = _talk(api, c, 1, ["군수과 보급병 상병 손희진입니다.", "나중에", "네, 같아요.", "2026년 12월 1일 13시에 행정반에서 후임병에게 담배를 빌려서 갚지 않았어."])
    for t in ("없어", "한 번", "없어"):
        if _last_q(msgs)["slot"] == "number":
            break
        msgs = _talk(api, c, 1, [t])
    assert _last_q(msgs)["slot"] == "number"
    return c


def _number(api, c):
    return _case(api, c)["case_fields"].get("official_number") or {}


@pytest.mark.parametrize("text,value", [("2026-12", "2026-12"), ("제 7 호", "제7호"), ("12번", "12번"), ("징계 26-3", "26-3")])
def test_number_shapes_still_stored(api, text, value):
    c = _at_number(api)
    E.handle(_db(api), _case(api, c), 1, text, rule_extractor, None)
    assert _number(api, c).get("value") == value


@pytest.mark.parametrize("text", ["군사경찰대에서 수사 개시 통보가 왔다고 들었습니다", "담당 부서에서 따로 관리한다고 합니다", "글쎄요"])
def test_sentences_are_not_stored_as_number(api, text):
    c = _at_number(api)
    msgs = E.handle(_db(api), _case(api, c), 1, text, rule_extractor, None)
    assert not _number(api, c).get("value"), _number(api, c)
    assert _last_q(msgs)["slot"] in ("number", "q_or_a")  # 번호를 다시 묻거나 되묻는다


def test_long_sentence_with_digits_is_not_a_number(api):
    c = _at_number(api)
    E.handle(_db(api), _case(api, c), 1, "어제 3시쯤 인사과에 물어봤는데 담당자가 자리에 없었다고 합니다", rule_extractor, None)
    assert not _number(api, c).get("value")


def test_next_question_answer_read_with_grounded_candidates(api):
    """지금 질문(징계번호)의 답 + 곧 물을 질문(수사·감사 통보)의 답을 한 번에 말하면 둘 다 반영한다(통보는 원문 근거가 확인된 후보만)."""
    c = _at_number(api)
    text = "2026-12이고 통보는 11월 20일에 군사경찰대에서 수사 개시 통보를 받았어요"
    rd = fake_reader([("now", "2026-12"), ("통보", "통보는 11월 20일에 군사경찰대에서 수사 개시 통보를 받았어요")])
    E.handle(_db(api), _case(api, c), 1, text, rule_extractor, None, reader=rd, read_all=True)
    cf = _case(api, c)["case_fields"]
    assert cf["official_number"]["value"] == "2026-12"
    assert cf["notice_kind"]["value"] == "수사기관"  # 규칙 추출이 원문 낱말('수사')로 정한 값(기관 이름·연도 없는 날짜는 규칙만으로는 넣지 않는다)


def test_next_question_piece_without_grounds_is_dropped(api):
    """곧 물을 질문으로 고른 조각이 그 질문의 답으로 읽히지 않으면 넣지 않는다(곧 묻는다)."""
    c = _at_number(api)
    text = "2026-12이고 통보는 아직 확인 중이라 내일 알려 드릴게요"
    rd = fake_reader([("now", "2026-12"), ("통보", "통보는 아직 확인 중이라 내일 알려 드릴게요")])
    msgs = E.handle(_db(api), _case(api, c), 1, text, rule_extractor, None, reader=rd, read_all=True)
    cf = _case(api, c)["case_fields"]
    assert cf["official_number"]["value"] == "2026-12"
    assert not (cf.get("notice_kind") or {}).get("value")
    assert _last_q(msgs)["slot"] == "notice"
