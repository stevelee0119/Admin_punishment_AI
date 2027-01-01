"""3단계 피해자 의사 질문에서 놓치던 답(2026-12-07, 개발 세트에서 찾은 일반 결함) — 한 턴씩 사건 전체를 전후 비교한다.

문장 목록이 아니라 꼴로 고친다(가상 문장, AI 없음).
- 주제어로 다음 질문을 가리킨 말('증거요지에는 …', '자료는 …'): 답하면 새 항목이 생기는 질문(자료)도 그 항목의
  칸 이름표(자료 명칭 등)로 가리킬 수 있다. 주제어는 중심어(마지막 낱말)로 견준다 — 우리말 명사구는 뒤가 중심
  ('증거요지에 넣을 자료' → '자료'). 넣을지는 예전처럼 그 질문의 규칙이 남김없이 읽는지로 정한다.
- 전하는 말('알려 달라고 하셨어요', '알려 달라셨어요')은 프로그램에 부탁하는 말이 아니라 답이다.
"""
from __future__ import annotations

import pytest

from app.dialogue import intent as I
from app.dialogue import read_common
from app.dialogue import read_topic
from tests.flow24 import flow  # noqa: F401

_VICTIM = ("statement_intent", "schedule_notice", "result_notice")


def _materials(t) -> list[str]:
    return [v for k, v in t.after.items() if k.startswith("material") and k.endswith("/name")]


# ---- 주제어로 자료 질문을 가리킨 말 ----
@pytest.mark.parametrize("variant,text,names", [
    ("base", "증거요지에는 피해자 A 진술서하고 의무대 진료기록 넣으려고요.", ["진술서", "진료기록"]),
    ("officer", "자료는 피해자 B 진술서랑 사무실 CCTV 영상 확인서 두 가지로 할게요", ["진술서", "CCTV"]),
    ("base", "핵심 자료로는 당직사관 근무상황보고서 하나만 올릴 예정입니다.", ["근무상황보고서"]),
    ("officer", "증거자료는 피해자 B 진술서 하나만 넣을게요", ["진술서"]),
    ("base", "증거요지에 들어갈 자료는 피해자 A 진술서 하나입니다.", ["진술서"]),
])
def test_topic_names_the_materials_question(flow, variant, text, names):  # noqa: F811
    t = flow.turn(variant, 3, "victim_prefs", text)
    got = _materials(t)
    assert len(got) == len(names), (text, t.diff)
    for want in names:
        assert any(want in g for g in got), (want, got)
    # 피해자의 의사는 말하지 않았다: 예/아니요로 바꾸지 않는다(남기면 '모름' 또는 그대로)
    for k, v in t.diff.items():
        if k.rsplit("/", 1)[-1] in _VICTIM:
            assert v in (None, "<모름>"), (k, v)


@pytest.mark.parametrize("text,key,want", [
    ("결과는 꼭 알려 달래요", "result_notice", "yes"),
    ("진술은 안 한대요", "statement_intent", "no"),
])
def test_victim_answers_stay_victim_answers(flow, text, key, want):  # noqa: F811
    t = flow.turn("base", 3, "victim_prefs", text)
    assert not _materials(t), t.diff
    assert t.diff.get(f"party1/{key}") == want, (text, t.diff)


# ---- 전하는 말은 부탁이 아니다 ----
def test_reported_request_is_an_answer(flow):  # noqa: F811
    t = flow.turn("officer", 3, "victim_prefs",
                  "어제 통화했는데요 음 진술은 부담스러워서 못 하겠다고 하시더라고요. 그래도 위원회 언제 열리는지랑 결과는 꼭 알려 달라고 하셨어요.")
    assert t.diff.get("party1/statement_intent") == "no", t.diff
    assert t.diff.get("party1/schedule_notice") == "yes", t.diff
    assert t.diff.get("party1/result_notice") == "yes", t.diff


@pytest.mark.parametrize("text", [
    "결과는 꼭 알려 달라고 하셨어요.", "결과도 알려 달라셨어요", "일정은 알려 달라고 하시더라고요", "결과는 알려 달라고 말했어요",
    "결과 알려 달라고 요청했습니다",
])
def test_reported_request_shape(text):
    assert not I._ASKING.search(text), text  # noqa: SLF001
    assert not I.likely_question(text), text


@pytest.mark.parametrize("text", ["결과 알려 주세요", "이거 어떻게 하는지 알려 줘", "절차 좀 알려 주실래요"])
def test_request_to_the_program_is_still_asking(text):
    assert I._ASKING.search(text), text  # noqa: SLF001


# ---- 4단계 확인서: 형사처벌·변상은 그 낱말이 나온 마디의 끝맺음으로 읽는다(early.crime_status) ----
@pytest.mark.parametrize("variant,text,want_crim,want_types", [
    ("base", "해당하는 유형 없고, 형사처벌이나 변상도 진행된 것 없습니다.", "없음", None),
    ("base", "해당업슴 형사처벌변상 다 없음", "없음", None),
    ("money", "부정청탁해당,형사처벌X 변상X", "없음", '["solicitation"]'),
    ("base", "비위 유형 중에는 갑질에 해당하고요, 형사처벌이나 변상 진행된 내역은 없습니다.", "없음", '["abuse_of_power"]'),
    ("multi", "직무태만에해당하구여 형사처벌이나변상은업음", "없음", '["neglect"]'),
    ("officer", "성희롱에 해당합니다. 형사 쪽은 군사경찰에서 수사 중이고 변상은 없습니다.", "*수사", '["harassment"]'),
    ("base", "아홉 가지 비위 유형엔 딱히 겹치는 거 없고 피해자 치료비 명목으로 20만 원 개인 합의금 물어준 건 있어요", "*20만", None),
    ("officer", "유형은 해당 없는데, 형사처벌이 어떻게 됐는지는 수사기관에서 아직 회신이 없어서 모릅니다.", "<모름>", None),
    # 예전부터 되던 답(회귀 확인)
    ("officer", "성희롱에 해당하고 형사처벌은 없어요", "없음", '["harassment"]'),
    ("base", "없어요", "없음", None),
    ("base", "해당 없고 벌금 100만 원 선고받았어요", "*벌금", None),
])
def test_violation_criminal_status(flow, variant, text, want_crim, want_types):  # noqa: F811
    t = flow.turn(variant, 4, "violation", text)
    got = t.after.get("case/criminal_status")
    if want_crim.startswith("*"):
        assert want_crim[1:] in (got or ""), (text, t.diff)
    else:
        assert got == want_crim, (text, t.diff)
    if want_types is not None:
        assert t.after.get("case/violation_types") == want_types, (text, t.diff)
    else:
        assert t.after.get("case/violation_types") in (None, "[]"), (text, t.diff)


def test_violation_both_unknown(flow):  # noqa: F811
    t = flow.turn("officer", 4, "violation",
                  "성폭력으로 볼지 성희롱으로 볼지 비위 유형 해당 여부랑 형사처벌·변상 진행 상황 둘 다 아직 법무실 확인 전이라 모릅니다.")
    assert t.after.get("case/violation_types") == "<모름>", t.diff
    assert t.after.get("case/criminal_status") == "<모름>", t.diff


# ---- 4단계 집행 여건: 사정을 말한 마디가 없고 모든 마디가 '없다'로 끝나면 지장 없음(early.execution_clear) ----
@pytest.mark.parametrize("text,want", [
    ("예정된 휴가나 파견 없이 문제없습니다.", "ok"),
    ("전역이나 휴가 예정은 전혀 없어요", "ok"),
    ("없어요", "ok"),
    ("다음 주에 휴가 예정이에요", "issue"),
    ("12월 20일에 전역 예정입니다", "issue"),
])
def test_execution_check(flow, text, want):  # noqa: F811
    t = flow.turn("base", 4, "execution", text)
    assert t.after.get("case/execution_check") == want, (text, t.diff)


# ---- 주제어의 중심어 앞 낱말은 명사구의 꾸밈말이어야 한다(절을 이룬 말이면 주제어가 아니다) ----
def test_clause_before_topic_is_not_a_topic(flow):  # noqa: F811
    t = flow.turn("base", 9, "order", "인사과로 통보하고 명령은 2026년 12월 19일에 냈어요")
    assert t.after.get("case/recipient_order") == "인사과", t.diff
    assert t.after.get("case/order_date") == "2026-12-19", t.diff


@pytest.mark.parametrize("mods,ok", [
    (["증거요지에", "넣을"], True), (["핵심"], True), (["들어갈"], True), (["제가", "정리한"], False),
    (["인사과로", "통보하고"], False), (["피해자", "진술서하고"], False), ([], True), (["이", "건"], True),
])
def test_np_mods_shape(mods, ok):
    assert read_topic._np_mods(mods, {"자료", "명칭"}, {"증거요지", "핵심", "자료"}) is ok  # noqa: SLF001


# ---- 의무 조항 질문에서 다음 질문(징계건명)을 주제어로 먼저 답한 말 ----
@pytest.mark.parametrize("variant,text,charge,duty", [
    ("money", "건명은 청렴의무위반(법 제56조의2제1항제1호에 해당하는 비위)로 처리하면 됩니다.",
     "청렴의무위반(법 제56조의2제1항제1호에 해당하는 비위)", None),
    ("money", "청렴의무 1번이요. 건명은 청렴의무위반(법 제56조의2제1항제1호에 해당하는 비위)로 하겠습니다.",
     "청렴의무위반(법 제56조의2제1항제1호에 해당하는 비위)", "제23조"),
    ("base", "징계건명은 품위유지의무위반(영내 폭행·가혹행위)로 하겠습니다.", "품위유지의무위반(영내 폭행·가혹행위)", None),
    # 관형사·의존 명사('이 건')와 이 사건 행위 기록의 낱말('위병소')도 주제어의 꾸밈말이다
    ("base", "이 건 징계건명은 품위유지의무위반(영내 폭행·가혹행위)로 적용하면 됩니다.", "품위유지의무위반(영내 폭행·가혹행위)", None),
    # 일이 둘이면 징계건명 질문도 둘이다: 지금 묻는 일(첫째 일)의 질문으로
    ("multi", "이 위병소 건 징계건명은 근무지이탈금지의무위반으로 잡아 두면 돼요.", "근무지이탈금지의무위반", None),
])
def test_charge_named_at_the_duty_question(flow, variant, text, charge, duty):  # noqa: F811
    t = flow.turn(variant, 2, "duty", text)
    assert t.after.get("act1/charge_category") == charge, (text, t.diff)
    assert [k for k in t.diff if k.endswith("/charge_category")] == ["act1/charge_category"], t.diff  # 다른 일의 건명은 그대로
    if duty:
        assert duty in (t.after.get("act1/duty_basis") or ""), t.diff
    else:
        assert "act1/duty_basis" not in t.diff, t.diff  # 의무 조항은 말하지 않았다: 다시 묻는다
        assert t.next == "duty", t.next


@pytest.mark.parametrize("w,text,ok", [
    ("진술", "피해자 B 진술서랑 CCTV", False), ("의무", "청렴의무위반으로", False), ("진술", "진술이랑 결과는", True),
    ("진술", "진술했대요", True), ("의무", "청렴의무 1번", True), ("근거", "의무 근거는", True), ("희망", "진술희망", True),
])
def test_word_occurs_shape(w, text, ok):
    assert read_common._word_occurs(w, text) is ok  # noqa: SLF001
