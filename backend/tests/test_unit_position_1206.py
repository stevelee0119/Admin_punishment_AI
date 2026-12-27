"""목록 밖 부서 이름·긴 간부 직책 추출(2026-12-06 사용자 점검, 가상 사건).
'정책실 인공지능정책과'의 '과'를 조사로 읽지 않고, '인사참모부 인사제도관리과 장교진급제도발전장교'를 소속·직책으로 모두 읽는다."""
from __future__ import annotations

import pytest

from app.inference import extract as X
from app.services import allegation as AL
from tests.conftest import new_case
from tests.test_dialogue_engine import _case
from tests.test_feedback_1205 import _last_q, _talk


def _pos(t, u):
    return extract_names.find_position(t, 0, ((t.find(u), t.find(u) + len(u)),) if u else ())


@pytest.mark.parametrize("text,unit,pos", [
    ("정책실 인공지능정책과 병장 홍길동입니다.", "정책실 인공지능정책과", None),
    ("예전에는 인사참모부 인사제도관리과 장교진급제도발전장교였어.", "인사참모부 인사제도관리과", "장교진급제도발전장교"),
    ("정책실 인공지능정책과 인공지능정책장교 소령 홍길동", "정책실 인공지능정책과", "인공지능정책장교"),
    ("정책실 인공지능정책과 소속이에요", "정책실 인공지능정책과", None),
    ("정책실 인공지능정책과에서 근무해요", "정책실 인공지능정책과", None),
    ("군수과 보급병 상병 손희진입니다.", "군수과", "보급병"),  # 기존 동작 유지
    ("제3보병대대 1중대 병장 홍길동", "제3보병대대 1중대", None),
])
def test_unit_and_position(text, unit, pos):
    u = extract_names.find_unit(text)
    assert u == unit
    m = _pos(text, u)
    assert (m.group(1) if m else None) == pos


@pytest.mark.parametrize("text", ["사무실에서 병장 홍길동을 때렸어", "행정반 사무실에서 때렸어", "회의실 앞에서", "그 결과 병장이 됐어"])
def test_places_and_common_words_are_not_units(text):
    assert extract_names.find_unit(text) is None


def test_widen_ai_quote_cut_mid_word():
    """AI가 '과'를 조사로 읽어 '정책실 인공지능정책'만 고르면 낱말 끝까지 넓힌다. 조사만 붙은 경우는 그대로."""
    t = "정책실 인공지능정책과 병장 홍길동입니다."
    assert extract_names.widen_unit_quote(t, "정책실 인공지능정책") == "정책실 인공지능정책과"
    assert extract_names.widen_unit_quote("제3대대는 병장", "제3대대") == "제3대대"
    assert extract_names.widen_unit_quote("정책실 인공지능정책과에서 근무", "정책실 인공지능정책") == "정책실 인공지능정책과"
    spec = extract_fields.SPECS["s01_subject"]
    got = X.from_llm_items(t, spec, [{"field": "unit", "entity": "", "quote": "정책실 인공지능정책"}], {})
    assert [(c.value, c.source_quote) for c in got] == [("정책실 인공지능정책과", "정책실 인공지능정책과")]


def test_position_sentence_with_previous_unit_and_position(api):
    """사용자 지정 문장: '징계혐의자는 사건발생당시 인사참모부 인사제도관리과 장교진급제도발전장교로 근무하다
    현재는 정책실 인공지능정책과 인공지능정책장교로 근무하는 자이다.'"""
    c = new_case(api)
    msgs = _talk(api, c, 1, ["정책실 인공지능정책과 인공지능정책장교 소령 홍길동입니다."])
    for _ in range(4):
        q = _last_q(msgs) or {}
        if "비위가 있던 때" in (q.get("text") or ""):
            break
        msgs = _talk(api, c, 1, ["나중에" if "징계번호" in (q.get("text") or "") else "모름"])
    assert "비위가 있던 때" in (_last_q(msgs) or {}).get("text", ""), _last_q(msgs)
    _talk(api, c, 1, ["예전에는 인사참모부 인사제도관리과 장교진급제도발전장교였어."])
    s = _case(api, c)["subject"]
    assert s["unit"]["value"] == "정책실 인공지능정책과" and s["position"]["value"] == "인공지능정책장교"
    assert s["unit_at_act"]["value"] == "인사참모부 인사제도관리과" and s["position_at_act"]["value"] == "장교진급제도발전장교"
    sent, _w = AL.position_text(_case(api, c))
    assert sent == ("징계혐의자는 사건발생당시 인사참모부 인사제도관리과 장교진급제도발전장교로 근무하다 "
                    "현재는 정책실 인공지능정책과 인공지능정책장교로 근무하는 자이다.")


# ---------- 상대방·동기 중복 기재 방지와 동기 문어체(2026-12-06 사용자 점검) ----------
from app.dialogue import style as ST  # noqa: E402
from app.inference import extract_fields  # noqa: E402
from app.inference import extract_names  # noqa: E402

SAID = ("11. 1. 15시 경 과장이던 이철호 대령에게 '못해먹겠네'라고 불손한 발언을 하였고, "
        "10. 15. 에는 후임으로 인수인계 중이던 이진석 중령에게 똑바로 하라는 이유로 엉덩이를 한대 때렸다.")


@pytest.mark.parametrize("text,who", [
    ("과장이던 이철호 대령에게 '못해먹겠네'라고", "이철호 대령"),
    ("후임으로 인수인계 중이던 이진석 중령에게 똑바로", "이진석 중령"),
    ("후임병 이서현을 한대 때렸어", "후임병 이서현"),
    ("엉덩이를 때린 상병에게", None),
    ("후임 일병을", None),
])
def test_person_with_rank_after_name(text, who):
    assert ST.person_in(text) == who


@pytest.mark.parametrize("said,written", [
    ("보고서를 반복해서 수정하라고 해서 화가났대.", "보고서를 반복해서 수정하라고 해 화가 난다는 이유로"),
    ("말을 안 들어서 짜증이 났대", "말을 안 들어 짜증이 난다는 이유로"),
    ("휴가를 못 가서 억울했대", "휴가를 못 가 억울하다는 이유로"),
    ("말을 안들어서 그랬대", "말을 안들었다는 이유로"),  # 기존 동작 유지
])
def test_emotion_motive_is_written_style(said, written):
    assert ST.motive(said) == written


def test_no_duplicate_target_or_motive_in_draft(api):
    """상대방·동기를 이미 말했으면 다시 묻지 않고, 혐의사실에 두 번 쓰지 않는다. 구어 동기는 기재례 문체로."""
    c = new_case(api)
    msgs = _talk(api, c, 1, ["정책실 인공지능정책과 인공지능정책장교 소령 홍길동입니다.", "나중에", "같아요", SAID])
    asked = []
    for _ in range(16):
        t = (_last_q(msgs) or {}).get("text") or ""
        if not t:
            break
        asked.append(t)
        a = ("2026년" if "몇 년도" in t else "인사제도관리과 사무실" if "어디" in t else "없어" if "통보" in t
             else "보고서를 반복해서 수정하라고 해서 화가났대." if "왜 그랬는지" in t else "모름")
        msgs = _talk(api, c, 1, [a])
    assert not any("누구에게" in t for t in asked)  # 상대방을 다시 묻지 않음
    assert sum("왜 그랬는지" in t for t in asked) == 1  # 동기를 말하지 않은 첫 번째 일만 묻는다
    cs = _case(api, c)
    got = [next(x for x in AL.compose_act(cs, a).split("\n") if "징계혐의자는" in x) for a in cs["acts"]]  # 의무·결론 문장 줄은 빼고 비교
    assert got == [
        "징계혐의자는 2026. 10. 15. 시간불상경 인사제도관리과 사무실에서 후임으로 인수인계 중이던 이진석 중령에게 "
        "똑바로 하라는 이유로 엉덩이를 한대 때려 폭행하였다.",
        "징계혐의자는 2026. 11. 1. 15:00경 인사제도관리과 사무실에서 보고서를 반복해서 수정하라고 해 화가 난다는 이유로 "
        "과장이던 이철호 대령에게 '못해먹겠네'라고 불손한 발언을 하였다."]


def test_separately_answered_target_not_repeated():
    """예전처럼 상대방을 따로 답한 값('상관인 대령 이철호')이 있어도 문장에 같은 이름이 있으면 '…에게'를 앞에 다시 쓰지 않는다."""
    act = {"fields": {k: {"value": v, "knowledge_state": "known"} for k, v in {
        "date_mode": "exact", "date_exact": "2026-11-01", "time_text": "15:00", "location": "인사제도관리과 사무실",
        "target": "상관인 대령 이철호", "content": "과장이던 이철호 대령에게 '못해먹겠네'라고 불손한 발언을 하였음",
        "specific": "과장이던 이철호 대령에게 '못해먹겠네'라고 불손한 발언을 하였음"}.items()}}
    s = AL.compose_act({"case_fields": {}, "subject": {}, "acts": [act]}, act)
    assert s.count("이철호") == 1 and "상관인 대령 이철호에게" not in s


def test_service_number_said_later_with_request_tail(api):
    """2026-12-06 사용자 점검: 처음에 군번을 빼고, 나중에 '군번을 06-10129로 반영'이라고 하면 원문 전체가 들어가던 오류."""
    from tests.test_feedback_1203 import _one_act, _to_step2, say
    from tests.test_dialogue_engine import _case
    c = _one_act(api)
    for t, want in (("군번을 06-10129로 반영", "06-10129"), ("군번은 06-10130으로 해 줘", "06-10130"),
                    ("군번 06-10131로 적어 주세요", "06-10131")):
        say(api, c, t, step=1)
        assert _case(api, c)["subject"]["service_number"]["value"] == want, t
    c = _to_step2(api)
    say(api, c, "군번을 06-10129로 반영", step=2)
    assert _case(api, c)["subject"]["service_number"]["value"] == "06-10129"
