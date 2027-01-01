"""대상자 인적사항을 항목별로 한꺼번에 적은 말(2027-01-01 Windows 실측 M03: '소속: …/계급: …/성명: …/직책: …/군번: …'). 모두 가상 값."""
from __future__ import annotations

import pytest

from app.dialogue import cells
from app.dialogue import engine as E
from app.dialogue import engine as E
from app.dialogue import engine_public
from app.inference import extract as X
from tests.test_dialogue_engine import _case, _db
from tests.test_dialogue_review import _new

WANT = ["본부대대 통신중대", "하사", "이가상", "통신반장", "22-12345"]
SHEETS = [
    "소속: 본부대대 통신중대\n계급: 하사\n성명: 이가상\n직책: 통신반장\n군번: 22-12345",
    "소속: 본부대대 통신중대, 계급: 하사, 성명: 이가상, 직책: 통신반장, 군번: 22-12345",
    "소속 본부대대 통신중대, 계급 하사, 성명 이가상, 직책 통신반장, 군번 22-12345",
    "- 소속 : 본부대대 통신중대\n- 계급 : 하사\n- 성명 : 이가상\n- 보직 : 통신반장\n- 군번 : 22-12345",
    "1. 소속: 본부대대 통신중대 / 2. 계급: 하사 / 3. 성명: 이가상 / 4. 직책: 통신반장 / 5. 군번: 22-12345",
    "이름이 이가상이고 계급은 하사, 소속은 본부대대 통신중대, 직책은 통신반장, 군번은 22-12345입니다.",
    "성명: 이가상, 계급: 하사, 군번: 22-12345, 직책: 통신반장, 소속: 본부대대 통신중대",
]


def _rule(t, _case_, spec):
    return X.rule_extract(t, X.SPECS[spec], {})


def _never(*_a, **_k):
    raise AssertionError("항목을 모두 밝혀 적은 말은 규칙이 남김없이 읽으므로 AI를 부르지 않는다")


@pytest.mark.parametrize("text", SHEETS)
def test_labelled_sheet_fills_every_field_without_ai(api, text):
    c = _new(api, subject=False)
    E.handle(_db(api), _case(api, c), 1, text, _rule, None, reader=_never)
    sub = _case(api, c)["subject"]
    assert [cells.val(sub, k) for k in ("unit", "rank", "name", "position", "service_number")] == WANT


@pytest.mark.parametrize("text, name", [
    ("성명 이가상", "이가상"), ("성명이 이가상입니다", "이가상"), ("성명은 이가상이에요", "이가상"), ("이름은 은가상", "은가상"), ("성명이가상", "이가상"),
])
def test_surname_is_not_read_as_a_particle(text, name):
    got = {c.path: c.value for c in X.rule_extract(text, X.SPECS["s01_subject"], {})}
    assert got["/subject/name"] == name


@pytest.mark.parametrize("text, value", [("성명 이가상으로 고쳐 주세요", None), ("성명은 이가상이에요", "이가상이에요"), ("성명: 이가상", "이가상"), ("군번 22-12345", "22-12345")])
def test_label_form_keeps_the_surname(text, value):
    m = engine_public._label(text)  # noqa: SLF001
    assert (m and m.group(2)) == value
