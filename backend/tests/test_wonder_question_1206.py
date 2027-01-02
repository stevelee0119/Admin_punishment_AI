"""혼잣말로 묻는 말(2026-12-06, P3 규칙 보강): '…해야 하는 건지 모르겠네'는 '모른다'는 답이 아니라 프로그램에 묻는 말이다.

- 판별은 문장 목록이 아니라 꼴로 한다: 간접 물음절('…지') + 모르겠다·궁금하다·헷갈리다로 끝나고,
  물음절이 규범(…야 하는지)·허용(…도 되는지)·가능(…수 있는지, …이 되는지)·판단(맞는지·해당되는지·필요한지)을 묻거나
  조건('…면')을 달고 있을 때.
- 지난 사실을 모른다는 말('왜 그랬는지 모르겠어요', '언제 줬는지 모르겠어요')은 예전처럼 '모름' 답이다.
- 질문으로 본 말은 사건 정보를 바꾸지 않는다(AI가 없어도).
"""
from __future__ import annotations

import pytest

from app.dialogue import engine as E
from app.dialogue import intent as I
from app.dialogue import read_base
from tests.test_dialogue_engine import _case, _db
from tests.test_dialogue_review import _new, fake_extractor, q

WONDERS = [
    "이름은 꼭 적어야 하는 건지 모르겠네",
    "계급까지 써야 되는지 모르겠어요",
    "먼저 보고부터 해야 할지 모르겠습니다",
    "등기로 부쳐도 되는 건지 모르겠네요",
    "전화로 알려도 되는지 잘 모르겠어요",
    "이런 경우도 여기에 해당되는지 모르겠네",
    "둘 가운데 어느 쪽이 더 맞는지 모르겠어",
    "교육 중이면 집행이 되는지 모르겠네",
    "직접 건네면 받은 날이 기준인지 모르겠네요",
    "본인이 안 나오면 어떻게 진행하는지 몰라요",
    "서명 없이도 처리할 수 있는지 헷갈려요",
    "이 서류가 꼭 필요한지는 잘 모르겠습니다.",
    "대리인이 대신 받아도 괜찮은 건지 궁금하네",
]
UNKNOWNS = [
    "왜 그랬는지는 아직 모릅니다",
    "왜 그랬는지 모르겠어요",
    "언제 줬는지 모르겠어요",
    "누가 봤는지 몰라요",
    "승인이 됐는지 모르겠어요",
    "회신이 왔는지 아직 모르겠습니다",
    "어디였는지 기억이 안 나요",
    "작성일은 모름",
    "모르겠어요",
    "잘 모르겠네",
    "동기는 잘 모르겠어요",
    "피해자가 원하는지 모르겠어요",
    "관계가 어떻게 되는지 모르겠어요",
    "출석할지 모르겠어요",
    "승인이 날지 아직 몰라요",
    "누구인지 모르겠어요",
]


@pytest.mark.parametrize("text", WONDERS)
def test_wondering_about_rules_is_a_question(text):
    assert I.wonders(text), text


@pytest.mark.parametrize("text", UNKNOWNS)
def test_not_knowing_a_fact_stays_unknown(text):
    assert not I.wonders(text), text


def test_split_question_takes_wondering_sentence():
    qt, ft = read_base._split_question("이름은 꼭 적어야 하는 건지 모르겠네")  # noqa: SLF001
    assert qt and not ft
    qt, ft = read_base._split_question("왜 그랬는지 모르겠어요")  # noqa: SLF001
    assert qt is None and ft
    # 사실 문장과 섞이면 사실만 답으로 남긴다
    qt, ft = read_base._split_question("소속은 1중대예요. 군번도 꼭 적어야 하는 건지 모르겠네요.")  # noqa: SLF001
    assert qt == "군번도 꼭 적어야 하는 건지 모르겠네요." and ft == "소속은 1중대예요."


def test_wondering_does_not_change_case(api):
    c = _new(api)
    rev = _case(api, c)["revision"]
    slot0 = None
    msgs = E.handle(_db(api), _case(api, c), 1, "이름은 꼭 적어야 하는 건지 모르겠네", fake_extractor, None)
    after = _case(api, c)
    assert after["revision"] == rev  # 사건 정보 그대로('모름'으로 저장하지 않음)
    assert q(msgs)["slot"] not in ("q_or_a", slot0)
    assert any(m["type"] == "answer" or m["payload"].get("sources") is not None for m in msgs[1:])


def test_plain_unknown_still_recorded(api):
    """지난 사실을 모른다는 답은 예전처럼 '모름'으로 넘어간다(회귀 방지)."""
    c = _new(api)
    db = _db(api)
    E.handle(db, _case(api, c), 1, "1중대 병장 이가상", fake_extractor, None)
    before = _case(api, c)
    msgs = E.handle(db, before, 1, "모르겠어요", fake_extractor, None)
    assert q(msgs)["slot"] != "q_or_a"
    assert _case(api, c)["revision"] != before["revision"] or q(msgs)["slot"]  # 답으로 처리됨(되묻지 않음)
