"""행위 문장에 함께 말한 피해자를 관련자로 등록한다(2026-12-06, 평가 도구 P0가 찾은 결함).

'…피해자 A(후임 일병)의 뺨을 때렸어요'처럼 처음 행위를 말할 때 피해자를 함께 말하면 상대방(target)만 적히고
관련자(피해자)가 등록되지 않아 3단계 피해자 권리 질문·5단계 일정 안내·8단계 결과 통보 질문이 나오지 않았다.
상대방을 따로 물어 답한 경우(engine 'target' 칸)는 원래 등록되었다 — 같은 결과가 되도록 한다. 가상 자료만."""
from app.dialogue import cells
from tests.test_dialogue_engine import _case, _to_acts, say


def _victims(case):
    return [p for p in case["parties"] if cells.val(p["fields"], "relation") == "피해자"]


def test_victim_named_in_first_act_sentence_is_registered(api):
    c = _to_acts(api)
    say(api, c, "2026년 11월 3일 21시 30분경 2생활관에서 피해자 A(후임 일병)의 뺨을 손바닥으로 2회 때렸어요.")
    case = _case(api, c)
    vs = _victims(case)
    assert len(vs) == 1 and cells.val(vs[0]["fields"], "alias") == "피해자 A"
    assert cells.val(vs[0]["fields"], "linked_act_ids") == [case["acts"][0]["id"]]


def test_victim_before_relation_form_also_registered(api):
    c = _to_acts(api)
    say(api, c, "2026년 11월 3일 21시 30분경 2생활관에서 후임 일병 피해자 A의 뺨을 손바닥으로 2회 때렸어요.")
    assert [cells.val(p["fields"], "alias") for p in _victims(_case(api, c))] == ["피해자 A"]


def test_two_acts_same_victim_registered_once(api):
    c = _to_acts(api)
    say(api, c, "2026년 11월 3일 21시경 2생활관에서 피해자 A(후임 일병)의 뺨을 때렸고, "
                "2026년 11월 5일 21시경 2생활관에서 피해자 A(후임 일병)에게 욕설을 했어요.")
    case = _case(api, c)
    vs = _victims(case)
    assert len(vs) == 1
    assert sorted(cells.val(vs[0]["fields"], "linked_act_ids")) == sorted(a["id"] for a in case["acts"])


def test_no_alias_no_party(api):
    """가명이 없는 상대방('후임병 이서현')은 예전처럼 상대방으로만 적는다(관련자 등록은 가명 표기 때만)."""
    c = _to_acts(api)
    say(api, c, "2026년 11월 3일 21시경 생활관에서 후임병 이서현을 한 대 때렸어요.")
    assert _victims(_case(api, c)) == []
