"""상대방을 프로그램이 권하는 표기('피해자 A(후임 일병)')로 말했을 때의 혐의사실 문장(2027-01-01).

'피해자 A(후임 일병)의 뺨을 …때렸습니다'가 '피해자 A에게 피해자(후임 일병)의 뺨을 …'로 깨지던 결함. 이미 저장된 사건도 바로잡히게 문장을 엮을 때 고친다."""
from __future__ import annotations

from app.services.allegation import compose_act


def _sent(**f) -> str:
    base = {"date_mode": "exact", "date_exact": "2026-11-03", "time_text": "21:30", "location": "2생활관"}
    act = {"id": "a", "position": 1, "fields": {k: {"value": v, "knowledge_state": "known"} for k, v in {**base, **f}.items()}}
    return compose_act({"subject": {}, "acts": [act], "parties": [], "case_fields": {}}, act).split("\n")[0]


def test_relation_after_alias_stays_with_the_person():
    s = _sent(target="피해자 A", specific="피해자(후임 일병)의 뺨을 손바닥으로 2회 때렸음", content="피해자 A(후임 일병)의 뺨을 손바닥으로 2회 때렸습니다")
    assert s == "징계혐의자는 2026. 11. 3. 21:30경 2생활관에서 피해자 A(후임 일병)의 뺨을 손바닥으로 2회 때려 폭행하였다."


def test_changed_person_replaces_the_old_relation():
    """상대방을 '피해자 B(후임 이병)'으로 고치면 옛 사람의 관계('후임 일병')가 남지 않는다."""
    s = _sent(target="후임 이병(피해자 B)", specific="피해자(후임 일병)의 뺨을 손바닥으로 2회 때렸음", content="피해자 A(후임 일병)의 뺨을 손바닥으로 2회 때렸습니다")
    assert "피해자 B(후임 이병)의 뺨을 손바닥으로 2회 때려 폭행하였다." in s and "일병" not in s


def test_time_is_not_written_twice_before_the_words_are_known():
    """실제 한 말을 아직 답하지 않은 일('욕설을 했습니다')은 처음 말을 쓰는데, 앞머리에 쓴 시각을 다시 쓰지 않는다."""
    s = _sent(target="피해자 A", content="21시 30분경 2생활관에서 피해자 A(후임 일병)에게 욕설을 했음")
    assert s == "징계혐의자는 2026. 11. 3. 21:30경 2생활관에서 피해자 A(후임 일병)에게 욕설을 하였다."
