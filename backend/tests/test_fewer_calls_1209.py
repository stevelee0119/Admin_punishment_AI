"""1단계 AI 이중 호출 줄이기(2026-12-09 사용자 요청).

대상자 답은 한 턴에 AI를 두 번 불렀다(말 해석기 → 추출). 규칙이 말의 모든 낱말을 읽었으면(남는 말이 끝맺음·칸 이름뿐)
AI가 더 읽을 것이 없으므로 두 호출을 모두 건너뛴다. 남는 말이 있으면 예전처럼 AI가 본다. 가상 값만.
"""
from __future__ import annotations

import pytest

from app.dialogue import engine as E
from app.inference import extract as X
from app.inference.base import Extraction
from app.services import conversation as conv
from app.inference import extract_fields
from tests.flow24 import EV, flow  # noqa: F401
from tests.test_wide_1208 import reader_of

SPEC = extract_fields.SPECS["s01_subject"]


def cov(text: str) -> bool:
    return X.covered(text, SPEC, X.rule_extract(text, SPEC, {}))


@pytest.mark.parametrize("text", [
    "제3보병대대 병장 홍길동입니다.", "본부근무대 행정병 상병 이가상이에요", "12사단 51연대 2대대 5중대 일병 박가상",
    "병장 김가상이고 소속은 수송대대예요", "대상자는 통신대대 통신병 일병 정가상입니다", "상병 한가상", "정보처 정보장교 중위 윤가상이요",
])
def test_fully_read_answers_are_covered(text):
    assert cov(text)


@pytest.mark.parametrize("text", [
    "이가상 중사입니다. 정비대대 정비반장이에요",   # 이름을 규칙이 못 읽음
    "박가상 대위, 3중대장입니다",                   # 이름·'3'이 남음
    "병장 홍길동인데요 소속은 아직 몰라요",          # 딴말
    "3대대 병장 홍길동이 후임을 때렸어요",           # 행위까지 말함
    "제3보병대대 병장 홍길동인가요?",                # 묻는 말
    "제3보병대대 병장 홍길동이 맞나요",
    "잘 모르겠어요", "",
])
def test_anything_left_over_is_not_covered(text):
    assert not cov(text)


class _Counting:
    """실제 모델 자리의 가짜: 추출 지시가 몇 번 왔는지만 센다."""
    _llm = object()

    def __init__(self):
        self.n = 0

    def use(self):
        raise AssertionError("쓰지 않는다")


class _St:
    kind, available, build_id = "llm", True, "t"


def test_extraction_skips_the_model_when_rules_read_everything(monkeypatch):
    from app.inference import llm as K
    calls = []
    monkeypatch.setattr(K, "extract_items", lambda adapter, prompt, schema, text, max_tokens=256: calls.append(text) or [])
    monkeypatch.setattr(conv, "_guide_texts", lambda case, sid: [])
    case = {"acts": [], "parties": [], "subject": {}, "case_fields": {}}
    monkeypatch.setattr(conv, "_context_for", lambda c, t: {})
    ex, *_ = conv._run_extraction("제3보병대대 병장 홍길동입니다.", case, "s01_subject", _Counting(), _St())
    assert not calls and {c.path for c in ex.candidates} >= {"/subject/unit", "/subject/rank", "/subject/name"}
    ex, *_ = conv._run_extraction("이가상 중사입니다. 정비대대 정비반장이에요", case, "s01_subject", _Counting(), _St())
    assert calls == ["이가상 중사입니다. 정비대대 정비반장이에요"]  # 남는 말이 있으면 예전처럼 모델이 본다
    assert isinstance(ex, Extraction)


def _turn(flow, text, reader):  # noqa: F811
    cid, _q = flow.at("base", 1, "subject")
    db = flow.api.c.app.state.da.require(flow.api.session).db
    seen = []

    def extractor(t, case, slot):
        seen.append(slot)
        return X.rule_extract(t, extract_fields.SPECS[slot], {}) if slot in extract_fields.SPECS else []
    E.handle(db, flow.case(cid), 1, text, extractor, None, reader=reader, read_wide=True)
    return EV.flatten(flow.case(cid)), seen


def test_reader_is_not_called_for_a_fully_read_subject_answer(flow):  # noqa: F811
    reader = reader_of([("X", "제3보병대대 병장 홍길동입니다")])  # 불리면 '딴말'로 표시해 저장을 막는 가짜
    after, _seen = _turn(flow, "제3보병대대 병장 홍길동입니다.", reader)
    assert reader.calls == []
    assert after["subject/name"] == "홍길동" and after["subject/rank"] == "병장" and after["subject/unit"] == "제3보병대대"


def test_reader_still_reads_answers_with_something_left(flow):  # noqa: F811
    reader = reader_of([("now", "병장 홍길동인데요")])
    _turn(flow, "병장 홍길동인데요 소속은 아직 몰라요", reader)
    assert reader.calls  # 남는 말이 있으면 해석기가 본다
