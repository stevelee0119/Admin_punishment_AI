"""의문사로 묻는 말(2026-12-06, 실제 모델 평가에서 찾은 일반 결함).

물음표·물음 어미 없이 의문사와 현재형 끝맺음으로 묻는 말('장소는 어디에 적는 거예요', '징계 종류는 뭐가 있어요',
'시효는 언제까지예요')이 AI 없이 그대로 값으로 저장되었다. 끝맺음이 계사·존재 서술('예요', '있어요')이라 답으로 확신한 탓이다.

문장 목록이 아니라 꼴로 가른다(`intent.asks_now`):
 ① 의문사가 물음으로 쓰였다(부정칭·굳은 표현 '누구나·언제든·얼마 전·어느 정도·왜냐하면'이 아니다).
 ② 의문사가 마지막 마디에 있다(뒤에 안긴 물음·이음·전하는 말이 없다).
 ③ 끝맺음이 지난 일의 서술이 아니다(현재 계사, '…는 거예요', 현재 존재 서술).
지난 일을 말하는 꼴('누가 때렸어요')은 사실 답일 수 있어 예전처럼 둔다.

함께 고친 것:
- 값의 일부만 떼어 읽는 칸(위원회 이름·장소·통보처 등)은 값이 나온 마디에 물음말이 있으면 저장하지 않는다(`place.drop_misfits` said).
- 위원회 이름 앞의 주제어('위원회는 3대대 징계위원회입니다')는 이름에 넣지 않는다(`late.committee_parts`).
가상 값만.
"""
from __future__ import annotations

import pytest

from app.dialogue import engine as E
from app.dialogue import intent as I
from app.dialogue import late as L
from app.dialogue import place as P
from tests.test_dialogue_engine import _case, _db, _to_acts, fake_extractor, q, say
from tests.test_dialogue_s5_10 import cf, start

ASKS = [
    "장소는 어디에 적는 거예요", "이건 뭘 적는 거예요", "상대방은 누구를 말하는 거예요", "시간은 어떻게 적는 거예요",
    "징계 종류는 뭐가 있어요", "시효는 언제까지예요", "징계위원회는 누가 정하는 거예요", "징계권자는 누가 되는 거예요",
    "위원회는 어디예요", "간사는 누구예요", "이건 무슨 뜻이에요", "무슨 서류를 내는 거예요", "어느 서식에 적는 거예요",
    "통지서는 누구한테 보내는 거예요", "서명은 어디에 받는 거야", "그건 왜요", "위원장은 누가 하는 거죠",
    "출석통지서는 언제까지 주는 겁니까", "결재는 누가 하는거예요", "휴가 중이면 어떻게 되는 거예요.",
]
# 의문사가 있어도 묻는 말이 아닌 꼴: 지난 일, 부정칭·굳은 표현, 안긴 물음, 이음, 전하는 말
STATES = [
    "누가 때렸어요", "어디서 마셨는지 모른대요", "어디서 하는지는 미정이에요", "누가 봐도 폭행이에요",
    "왜 그랬냐면 화가 나서예요", "어디까지나 장난이었다는 거예요", "언제나 그러는 거예요", "뭐 그런 거예요",
    "얼마 전에 전입 온 거예요", "누구는 하고 누구는 안 하는 거예요", "피해자가 누구냐는 거예요",
    "언제 한번 보자는 거예요", "무슨 일이 있어도 출석하겠다는 거예요", "어떻게 보면 장난인 거예요",
    "누가 시켜서 하는 거예요", "누구든지 할 수 있는 거예요", "어느 정도 인정하는 거예요", "왜냐하면 후임이라서예요",
    "3대대 징계위원회예요", "본부 회의실이에요", "왜곡해서 말하는 거예요", "누구나 아는 거예요",
    "누구도 없어요", "언제였는지 기억이 안 난다는 거예요",
]


@pytest.mark.parametrize("text", ASKS)
def test_asks_now(text):
    assert I.asks_now(text), text


@pytest.mark.parametrize("text", STATES)
def test_not_asks_now(text):
    assert not I.asks_now(text), text


def _flat(cs):
    out = {f"case.{k}": (v.get("value"), v.get("knowledge_state")) for k, v in cs["case_fields"].items()}
    for a in cs.get("acts", []):
        out.update({f"act.{k}": (v.get("value"), v.get("knowledge_state")) for k, v in a["fields"].items()})
    return out


@pytest.mark.parametrize("text", ["장소는 어디에 적는 거예요", "이건 뭘 적는 거예요", "상대방은 누구를 말하는 거예요",
                                  "시간은 어떻게 적는 거예요", "징계 종류는 뭐가 있어요", "시효는 언제까지예요"])
def test_step1_wh_question_is_not_stored_without_ai(api, text):
    c = _to_acts(api)
    say(api, c, "2026년 11월 20일 21시경 생활관에서 후임 일병을 때렸어요")
    before = _case(api, c)
    m = say(api, c, text)
    after = _case(api, c)
    assert _flat(after) == _flat(before), text
    assert after["revision"] == before["revision"], text
    assert not [x for x in m if x["type"] == "applied"], text
    assert q(m), text  # 지금 질문을 다시 묻는다


@pytest.mark.parametrize("text", ["징계위원회는 누가 정하는 거예요", "징계위원회는 누가 정해요", "징계위원회는 어디서 정합니까"])
def test_committee_word_in_a_question_is_not_a_name(api, text):
    c = start(api, 5)
    rev = _case(api, c)["revision"]
    E.handle(_db(api), _case(api, c), 5, text, fake_extractor, None)
    assert _case(api, c)["revision"] == rev, text
    assert not cf(api, c, "committee_name"), text


# ---- 값의 일부만 떼어 읽는 칸: 값이 나온 마디에 물음말이 있으면 넣지 않는다 ----
def _one(key, value):
    return [{"path": f"/case/{key}", "value": value, "knowledge_state": "known"}]


@pytest.mark.parametrize("key,value,said", [
    ("committee_name", "징계위원회", "징계위원회는 누가 정해요"),
    ("committee_name", "징계위원회", "징계위원회는 누가 정하는 거예요"),
    ("hearing_place", "본부 회의실", "본부 회의실은 어디로 들어가요"),
])
def test_value_from_a_question_clause_is_dropped_even_when_marked_as_answer(key, value, said):
    for answered in (False, True):
        keep, bad = P.drop_misfits(_one(key, value), answered, said)
        assert bad and not keep, (said, answered)


@pytest.mark.parametrize("key,value,said", [
    ("committee_name", "3대대 징계위원회", "3대대 징계위원회입니다. 뭐 다른 건 없어요"),
    ("committee_name", "3대대 징계위원회", "3대대 징계위원회예요"),
    ("hearing_place", "본부 회의실", "본부 회의실인데 어디로 들어오는지는 따로 알려 줄게요"),
    ("hearing_place", "본부 회의실", "본부 회의실이고, 언제 할지는 아직 안 정했어요"),
    ("committee_name", "3대대 징계위원회", "위원장이 '왜 늦었어요'라고 물었고 3대대 징계위원회에서 했어요"),
])
def test_value_from_its_own_clause_is_kept(key, value, said):
    keep, bad = P.drop_misfits(_one(key, value), False, said)
    assert keep and not bad, said


def test_without_the_utterance_only_the_value_is_checked():
    keep, bad = P.drop_misfits(_one("committee_name", "징계위원회"))
    assert keep and not bad


# ---- 위원회 이름 앞의 주제어 ----
@pytest.mark.parametrize("text,want", [
    ("위원회는 3대대 징계위원회입니다", "3대대 징계위원회"),
    ("징계위원회는 3대대 징계위원회예요", "3대대 징계위원회"),
    ("관할은 제1보병사단 3대대 징계위원회예요", "제1보병사단 3대대 징계위원회"),
    ("요구는 3대대 징계위원회에 해요", "3대대 징계위원회"),
    ("3대대 징계위원회이고 징계권자는 3대대장이에요", "3대대 징계위원회"),
    ("제1보병사단 3대대 징계위원회요", "제1보병사단 3대대 징계위원회"),
    ("본부근무대 징계위원회", "본부근무대 징계위원회"),
    ("○○부대 징계위원회에서 합니다", "○○부대 징계위원회"),
])
def test_committee_name_without_topic_word(text, want):
    assert L.committee_parts(text)[0] == want, text
