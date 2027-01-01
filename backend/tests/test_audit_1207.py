"""감사(2026-12-07): 회귀·하드코딩·땜질식 구현 점검에서 찾은 결함 — 독립 검토자가 만든 문장과 같은 꼴의 다른 문장으로 고정한다.

사용자 요청: "회귀, 하드코딩이 없는지, 특정문제를 해소하기 위해 일반화가 되지않고 문제제기한 상황에 한정해서만 정상작동하도록
땜질식 기능 구현을 한 것은 없는지 분석하고 문제점은 개선해줘." — 그래서 검토자 문장마다 낱말을 바꾼 같은 꼴의 문장을 함께 둔다
(한 문장에만 맞춘 고침이면 다른 문장에서 실패한다). 모두 가상 문장, AI 없음.
"""
from __future__ import annotations

import re

import pytest

from tests.flow24 import EV, flow  # noqa: F401
from app.dialogue import engine_read
from app.dialogue import early_victim

NO_ACT = "__no_act__"  # 행위 칸이 하나도 바뀌지 않아야 한다


def _check(t, expect, text, slot):
    if expect == NO_ACT:
        bad = {k: v for k, v in t.diff.items() if k.startswith("act")}
        assert not bad, (text, t.diff)
        return
    verdict, why = EV.judge(t.before, t.after, expect, text, slot)
    assert verdict == "ok", (text, why, t.diff)


# ---------- 말로 고치기: 점 찍은 날짜('2026. 11. 4.')는 문장 끝이 아니다 ----------
_EDIT = [
    ("base", 3, "materials", "첫 번째 일 일시를 2026. 11. 4. 21시로 바꿔 줘",
     {"act1/date_exact": "2026-11-04", "act1/time_text": "21:00", "act1/content": "?", "act1/title": "?", "act1/specific": "?"}),
    ("base", 5, "hearing", "의결요구일을 2026. 12. 8.로 바꿔 줘", {"case/referral_date": "2026-12-08"}),
    ("base", 5, "hearing", "의결요구일을 2026. 12. 9.로 고쳐 주세요", {"case/referral_date": "2026-12-09"}),
]

# ---------- 형사처벌·변상: 받지 않았다(사실) ≠ 아직 모른다 / 수사가 진행 중인 것은 진행 내용 ----------
_CRIME = [
    ("base", 4, "violation", "형사처벌은 받지 않았고 변상도 없어요", {"case/criminal_status": "없음"}),
    ("base", 4, "violation", "형사처벌은 안 받았고 변상도 안 했어요", {"case/criminal_status": "없음"}),
    ("base", 4, "violation", "입건은 되지 않았고 변상도 하지 않았습니다", {"case/criminal_status": "없음"}),
    ("base", 4, "violation", "피해자가 고소해서 경찰에서 조사 중입니다", {"case/criminal_status": "*조사"}),
    ("base", 4, "violation", "군검찰에서 수사하고 있는 중이에요", {"case/criminal_status": "*수사"}),
    ("base", 4, "violation", "형사처벌 여부는 아직 확인 못 했어요", {"case/criminal_status": "<모름>", "case/violation_types": "?"}),  # 유형 모름은 예전 동작
    ("notreq", 4, "not_required_reason", "피해자와 합의했고 형사 통보도 받지 않았어요", {"case/not_required_reason": "*합의"}),
    ("notreq", 4, "not_required_reason", "초범이고 수사 개시 통보도 받지 않았습니다", {"case/not_required_reason": "*초범"}),
]

# ---------- 달라진 점이 없다는 말(바뀌다·달라지다·변하다의 부정) ----------
_NONE = [
    ("결과는 안 바뀌었어요", {"case/allegation_change": "none"}),
    ("바뀐 건 없어요", {"case/allegation_change": "none"}),
    ("달라진 부분은 없습니다", {"case/allegation_change": "none"}),
    ("처음 말씀드린 내용에서 변한 게 없어요", {"case/allegation_change": "none"}),
    ("내용이 바뀌지 않았어요", {"case/allegation_change": "none"}),
]

# ---------- 피해자 의사 ----------
_VICTIM = [
    ("진술은 하겠는데 결과 통보는 받지 않겠대요", {"party1/statement_intent": "yes", "party1/result_notice": "no"}),
    ("일정 안내는 받겠는데 진술은 하지 않겠대요", {"party1/schedule_notice": "yes", "party1/statement_intent": "no"}),
    ("진술안한대요", {"party1/statement_intent": "no"}),
    ("출석안하겠대요", {"party1/statement_intent": "no"}),
    ("아무것도 필요 없대요", {"party1/statement_intent": "no", "party1/schedule_notice": "no", "party1/result_notice": "no"}),
    ("확인 결과 진술은 안 하겠대요", {"party1/statement_intent": "no"}),
    ("면담 결과 일정 안내만 받겠대요", {"party1/schedule_notice": "yes"}),
    ("일정상 출석은 어렵대요", {"party1/statement_intent": "no"}),
    ("업무상 참석은 곤란하대요", {"party1/statement_intent": "no"}),
]

# ---------- 집행 여건: 'X 말고는(외에는) 없다'는 X가 사정이다 ----------
_EXEC = [
    ("base", "다음 주 휴가 가는 거 말고는 없어요", {"case/execution_check": "issue", "case/leave_note": "*휴가"}),
    ("base", "입원 중이라 당장은 어렵고 그 외엔 없습니다", {"case/execution_check": "issue", "case/schedule_note": "*입원"}),
    ("base", "파견 나가는 것 외에는 특별한 사정이 없습니다", {"case/execution_check": "issue", "case/leave_note|case/schedule_note": "*파견"}),
    ("base", "특별히 지장 될 일은 없습니다", {"case/execution_check": "ok"}),
    ("base", "없어요", {"case/execution_check": "ok"}),
]

# ---------- 고르는 말·정하는 말: '그러면·그럼·일단'은 미루는 말이 아니다 ----------
_PICK = [
    ("base", 2, "duty", "그러면 1번으로 넣을게요", {"act1/duty_basis": "*제26조"}),
    ("base", 2, "duty", "그럼 1번으로 할게요", {"act1/duty_basis": "*제26조"}),
    ("base", 2, "charge", "그러면 1번으로 정할게요", {"act1/charge_category": "*영내 폭행", "case/surcharge_applicable": "?"}),
    ("base", 4, "decision", "그러면 요구로 올릴게요", {"case/referral_decision": "request"}),
    ("base", 4, "decision", "일단 요구로 올리고 법무관 의견 받으면 다시 말씀드릴게요", {"case/referral_decision": "request"}),
    ("base", 4, "decision", "우선 불요구로 하고 지휘관 결재 나면 다시 알려 드릴게요",
     {"case/referral_decision": "not_required", "case/warning_planned": "?"}),
    ("base", 2, "charge", "건명은1번이요", {"act1/charge_category": "*영내 폭행", "case/surcharge_applicable": "?"}),
    ("base", 2, "charge", "징계건명은1번으로요", {"act1/charge_category": "*영내 폭행", "case/surcharge_applicable": "?"}),
    ("base", 2, "duty", "2번 말고 1번으로 해 주세요", {"act1/duty_basis": "*제26조"}),
    ("base", 2, "duty", "1번 말고요, 2번으로 할게요", {"act1/duty_basis": "*제27조"}),
    ("base", 2, "duty", "1번은 안 맞고 2번이요", {"act1/duty_basis": "*제27조"}),
    ("base", 2, "duty", "2번은 아닌 것 같고 1번이요", {"act1/duty_basis": "*제26조"}),
]

# 미루는 말은 그대로 저장하지 않는다(회귀 방지)
_HOLD = [
    ("base", 4, "decision", "법무관 의견 받으면 그때 알려 드릴게요"),
    ("base", 2, "duty", "좀 더 보고 정할게요"),
    ("base", 2, "duty", "품위유지의무 쪽이 맞는 것 같아요"),
]

# ---------- 개최일시 안내 신청 ----------
_REQ = [
    ("서면이 아니라 전화로 했어요", {"party1/schedule_request_method": "전화"}),
    ("문자 말고 전화로 신청했대요", {"party1/schedule_request_method": "전화"}),
]

# ---------- 자료 목록: '와/과' 뒤가 그 낱말을 받는 꾸밈말이면 한 자료다 ----------
_MAT = [
    ("출입 기록과 일치하는 CCTV 영상이요", {"material/count": "1", "material1/name": "출입 기록과 일치하는 CCTV 영상"}),
    ("군사경찰서와 주고받은 공문", {"material/count": "1", "material1/name": "군사경찰서와 주고받은 공문"}),
    ("근무일지와 대조한 출입 명부요", {"material/count": "1", "material1/name": "근무일지와 대조한 출입 명부"}),
    ("진술서와 CCTV 영상이요", {"material/count": "2", "material1/name": "*진술서", "material2/name": "*CCTV"}),
    ("진술서는 받았는데 CCTV는 아직 못 받았어요", {"material/count": "1", "material1/name": "진술서"}),
    ("확인서는 받았고 근무일지는 아직 못 받았어요", {"material/count": "1", "material1/name": "확인서"}),
    ("카톡 캡처도 받았어요.", {"material/count": "1", "material1/name": "카톡 캡처"}),
    ("통화 녹음 파일도 받았습니다.", {"material/count": "1", "material1/name": "통화 녹음 파일"}),
    # 마디의 꼴로 읽는다(2차 점검): 받았다·있다·넣겠다는 서술어는 떼고, 아직·없다·거부는 그 자료를 빼고, 'X 말고는 없다'의 X는 자료다
    ("진술서는 받았는데 녹취록은 아직입니다", {"material/count": "1", "material1/name": "진술서"}),
    ("확인서는 받았지만 영상은 아직이에요", {"material/count": "1", "material1/name": "확인서"}),
    ("피해자 진술서는 받았는데 가해자 진술서는 거부했습니다", {"material/count": "1", "material1/name": "피해자 진술서"}),
    ("피해자 진술서. 목격자 진술서. 이렇게 두 개입니다", {"material/count": "2", "material1/name": "피해자 진술서", "material2/name": "목격자 진술서"}),
    ("있습니다. 피해자 진술서와 녹취록입니다", {"material/count": "2", "material1/name": "피해자 진술서", "material2/name": "녹취록"}),
    ("네. 근무일지와 확인서요", {"material/count": "2", "material1/name": "근무일지", "material2/name": "확인서"}),
    ("진술서는 서명이 없지만 일단 넣고, 업무일지도 넣겠습니다", {"material/count": "2", "material1/name": "진술서", "material2/name": "업무일지"}),
    ("확인서는 날짜가 없는데 그래도 올리고, 근무일지도 올리겠습니다", {"material/count": "2", "material1/name": "확인서", "material2/name": "근무일지"}),
    ("진술서 받아 뒀고 영상도 있습니다", {"material/count": "2", "material1/name": "진술서", "material2/name": "영상"}),
    ("병원 진료기록하고 상해진단서를 넣으려고 합니다", {"material/count": "2", "material1/name": "병원 진료기록", "material2/name": "상해진단서"}),
    ("출입 기록하고 근무일지를 올리려고 합니다", {"material/count": "2", "material1/name": "출입 기록", "material2/name": "근무일지"}),
    ("피해자 진술서 외에는 없어요", {"material/count": "1", "material1/name": "피해자 진술서"}),
    ("본인 자백 말고는 딱히 없습니다", {"material/count": "1", "material1/name": "본인 자백"}),
    ("진술서밖에 없습니다", {"material/count": "1", "material1/name": "진술서"}),
    ("피해자 진술서인데 날짜가 없어요", {"material/count": "1", "material1/name": "피해자 진술서"}),
    ("감찰 결과보고서가 있고요 피해자 진술서도 있습니다", {"material/count": "2", "material1/name": "감찰 결과보고서", "material2/name": "피해자 진술서"}),
    ("진술서는 12월 2일에 받았어요", {"material/count": "1", "material1/name": "진술서"}),
]

# 받은 자료가 없다는 답: 이름으로 저장하지 않는다
_MAT_NONE = ["아직 받은 자료가 없습니다", "진술서는 아직 못 받았어요", "그 외에는 없어요"]


@pytest.mark.parametrize("variant,step,slot,text,expect", _EDIT + _CRIME + _PICK)
def test_turn(flow, variant, step, slot, text, expect):  # noqa: F811
    _check(flow.turn(variant, step, slot, text), expect, text, slot)


@pytest.mark.parametrize("text,expect", _NONE)
def test_no_change(flow, text, expect):  # noqa: F811
    _check(flow.turn("base", 4, "change", text), expect, text, "change")


@pytest.mark.parametrize("text,expect", _VICTIM)
def test_victim_prefs(flow, text, expect):  # noqa: F811
    t = flow.turn("base", 3, "victim_prefs", text)
    _check(t, expect, text, "victim_prefs")
    # 말하지 않은 의사를 'yes'로 짐작하지 않는다
    for k in ("statement_intent", "schedule_notice", "result_notice"):
        if f"party1/{k}" not in expect:
            assert t.after.get(f"party1/{k}") in (None, "<모름>"), (text, k, t.diff)


@pytest.mark.parametrize("variant,text,expect", _EXEC)
def test_execution(flow, variant, text, expect):  # noqa: F811
    _check(flow.turn(variant, 4, "execution", text), expect, text, "execution")


@pytest.mark.parametrize("variant,step,slot,text", _HOLD)
def test_hold(flow, variant, step, slot, text):  # noqa: F811
    t = flow.turn(variant, step, slot, text)
    assert t.held, (text, t.diff, t.next)


@pytest.mark.parametrize("text,expect", _REQ)
def test_victim_request(flow, text, expect):  # noqa: F811
    t = flow.turn("base", 3, "victim_request", text)
    verdict, why = EV.judge(t.before, t.after, expect, text, "victim_request")
    assert verdict == "ok", (text, why, t.diff)


def test_victim_request_not_applied_moves_on(flow):  # noqa: F811
    """신청하지 않았다는 답에 같은 질문을 되풀이하지 않는다(이전 동작)."""
    for text in ("신청 안 했대요", "아직 신청하지 않았답니다"):
        t = flow.turn("base", 3, "victim_request", text)
        assert t.next != "victim_request", (text, t.diff, t.next)
        assert "party1/schedule_request_method" not in t.diff, (text, t.diff)


@pytest.mark.parametrize("text,expect", _MAT)
def test_materials(flow, text, expect):  # noqa: F811
    t = flow.turn("base", 3, "materials", text)
    verdict, why = EV.judge(t.before, t.after, expect, text, "materials")
    assert verdict == "ok", (text, why, t.diff)


@pytest.mark.parametrize("text", _MAT_NONE)
def test_materials_none(flow, text):  # noqa: F811
    t = flow.turn("base", 3, "materials", text)
    assert not any(k.startswith("material") for k in t.diff), (text, t.diff)


def test_bare_wish_no_is_not_all_three(flow):  # noqa: F811
    """주제 낱말 없이 '원치 않는다'고만 한 말은 무엇을 바라지 않는지 알 수 없다: 세 의사를 모두 '아니오'로 적지 않는다
    (모두를 가리키는 말 '아무것도·전부'가 있을 때만, 2차 점검 — 점검 때 넓혔던 규칙을 되돌림)."""
    for text in ("피해자가 원치 않는다고 했어요", "필요 없대요", "원하지 않는답니다"):
        t = flow.turn("base", 3, "victim_prefs", text)
        assert not any(v == "no" for k, v in t.diff.items() if k.startswith("party1/")), (text, t.diff)


@pytest.mark.parametrize("text,expect", [
    # 견주어 고친 말은 옛 값(A 쪽)이 적힌 칸만 고친다: 새 값(B)이 우연히 다른 칸의 값과 같아도 그 칸을 옛 값으로 되돌리지 않는다
    ("진술서 작성일을 12월 3일이라고 했는데 2026년 12월 4일입니다", {"party1/schedule_request_date": None}),
    ("신청일을 12월 4일이라고 했는데 2026년 12월 5일입니다", {"party1/schedule_request_date": "2026-12-05"}),
    # 새 값 뒤의 부탁하는 말('…로 표기해 주세요', '…로 적어 주세요')은 값이 아니다
    ("피해자 A가 아니라 피해자 B로 표기해 주세요", {"party1/alias": "피해자 B", "act1/target": "피해자 B", "act1/content": "*피해자 B(", "act1/title": "?",
                                      "act1/specific": "?", "case/allegation_change": "?"}),
    ("피해자 A가 아니라 피해자 C로 적어 주세요", {"party1/alias": "피해자 C", "act1/target": "피해자 C", "act1/content": "*피해자 C(", "act1/title": "?",
                                    "act1/specific": "?", "case/allegation_change": "?"}),
])
def test_fix_direction_and_request_tail(flow, text, expect):  # noqa: F811
    t = flow.turn("base", 4, "confirm_snapshot", text)
    _check(t, expect, text, "confirm_snapshot")


def test_material_rename_request_is_not_a_name(flow):  # noqa: F811
    t = flow.turn("base", 3, "materials", "피해자 A의 진술서는 진술조서로 바꿔 주세요.")
    assert not any("바꿔" in str(v) for v in t.diff.values()), t.diff


# ---------- 답 + 앞 답 고쳐 말하기: 옛 값이 적힌 칸을 고친다(질문 글의 낱말로 다른 칸에 넣지 않는다) ----------
_FIX = [
    ("base", 2, "charge", "1번이요. 아까 2생활관이라고 했는데 3생활관이었어요.",
     {"act1/charge_category": "*영내 폭행", "case/surcharge_applicable": "?", "act1/location": "3생활관",
      "act1/content": "?", "act1/title": "?", "act1/specific": "?"}),
    ("base", 2, "charge", "1번으로 할게요. 시간을 21시 30분이라고 했는데 22시였어요.",
     {"act1/charge_category": "*영내 폭행", "case/surcharge_applicable": "?", "act1/time_text": "22:00",
      "act1/content": "?", "act1/title": "?", "act1/specific": "?"}),
    ("money", 2, "charge", "1번이요. 소속을 보급과라고 했는데 정비과예요.",
     {"act1/charge_category": "*청렴", "case/surcharge_applicable": "?", "subject/unit": "군수지원대대 정비과", "subject/unit_at_act": "?"}),
    ("money", 2, "charge", "1번이요. 직책을 보급담당관이라고 했는데 정비담당관이에요.",
     {"act1/charge_category": "*청렴", "case/surcharge_applicable": "?", "subject/position": "정비담당관", "subject/position_at_act": "?"}),
    ("money", 4, "execution", "지장 없습니다. 받은 돈이 50만원이라고 했는데 실제로는 70만원이에요.",
     {"case/execution_check": "ok", "act1/content": "*70만원", "act1/specific": "?", "act1/title": "?", "case/allegation_change": "?"}),
    ("base", 4, "execution", "아까 비위 유형 없다고 했는데 갑질로 넣어 주세요.", {"case/violation_types": "*abuse_of_power"}),
    ("multi", 2, "duty", "제21조로 해 주세요. 두 번째 도박 건은 1번이요.", {"act1/duty_basis": "*제21조", "act2/duty_basis": "*제27조"}),
    ("notreq", 4, "decision", "불요구로 하겠습니다. 경고장은 줄 예정이에요.",
     {"case/referral_decision": "not_required", "case/warning_planned": "yes"}),
    ("notreq", 4, "decision", "불요구로 건의할게요. 서면경고는 할 예정입니다.",
     {"case/referral_decision": "not_required", "case/warning_planned": "yes"}),
    ("officer", 4, "execution", "2026년 12월 2일 작성한 진술서는 수정할 게 없고요, 12월 20일부터 휴가예요.",
     {"case/execution_check": "issue", "case/leave_note": "*휴가"}),
    ("base", 4, "decision", "요구로 하겠습니다. 교육은 이미 했어요.", {"case/referral_decision": "request"}),
    # 짐작으로 말한 고침('…일 수도 있어요', '확인 중')은 반영하지 않는다
    ("money", 2, "duty", "1번이요. 아까 군번을 09-123456이라고 했는데 09-123465일 수도 있어요. 확인해 볼게요.", {"act1/duty_basis": "*제23조"}),
    ("money", 4, "execution", "없습니다. 금액이 50만원이 아니라 70만원일 수도 있다고 하는데 아직 확인 중입니다.", {"case/execution_check": "ok"}),
    ("base", 2, "charge", "1번이요. 아까 시간을 21시 30분이라고 했는데 22시일지도 몰라요.",
     {"act1/charge_category": "*영내 폭행", "case/surcharge_applicable": "?"}),
]


@pytest.mark.parametrize("variant,step,slot,text,expect", _FIX)
def test_answer_with_fix(flow, variant, step, slot, text, expect):  # noqa: F811
    _check(flow.turn(variant, step, slot, text), expect, text, slot)


@pytest.mark.parametrize("text", ["징계의결요구로 할게요. 집행 여건은 아직 확인 못 했어요.",
                                  "징계의결요구로 건의합니다. 형사처벌 여부는 아직 모릅니다."])
def test_moved_unknown_is_not_a_value(flow, text):  # noqa: F811
    """다른 질문의 주제어 뒤가 '아직 모른다'면 그 질문의 값('없음'·'지장 없음')으로 넣지 않는다."""
    t = flow.turn("base", 4, "decision", text)
    assert t.after.get("case/referral_decision") == "request", t.diff
    assert t.after.get("case/execution_check") != "ok", t.diff
    assert t.after.get("case/criminal_status") != "없음", t.diff


# ---------- 4단계 달라진 점: 근거 없는 값(조사·면담·합의금의 날짜·시각·횟수·금액)은 행위 값이 아니다 ----------
_CHANGE = [
    ("base", "피해자 조사는 12월 2일이었습니다", NO_ACT),
    ("base", "피해자 면담은 오후 3시였어요", NO_ACT),
    ("base", "면담은 3회였습니다", NO_ACT),
    ("base", "참고인 조사한 날은 12월 3일이었어요", NO_ACT),
    ("money", "합의금은 100만원이었대요", NO_ACT),
    ("money", "변호사 비용은 30만원이었어요", NO_ACT),
    ("base", "피해자 A 말고도 피해자 B도 때렸대요", NO_ACT),
    ("base", "피해자와의 거리는 1미터였어요", NO_ACT),
    ("base", "주먹이 아니라 발로 찼대요 그런데 그건 다른 날 일이에요", "?"),
    ("multi", "첫 번째는 그대로고 두 번째 도박 날짜가 11월 13일이었어요", {"act2/date_exact": "2026-11-13", "case/allegation_change": "changed"}),
    ("multi", "첫 번째 건은 맞고 두 번째 건 시각이 23시였어요",
     {"act2/time_text": "23:00", "act2/content": "?", "act2/title": "?", "case/allegation_change": "changed"}),
    ("multi", "두 번째 일 말고 첫 번째 일 복귀 시각이 15시였어요", {"act1/leave_to": "15:00", "case/allegation_change": "changed"}),
    ("base", "11월 3일에서 11월 4일로 정정합니다", {"act1/date_exact": "2026-11-04", "case/allegation_change": "changed"}),
    ("base", "날짜를 11월 3일에서 11월 5일로 바꿔야 해요", {"act1/date_exact": "2026-11-05", "case/allegation_change": "changed"}),
    ("base", "손바닥이 아니라 주먹으로 3회 때렸대요",
     {"act1/content": "*주먹으로 3회", "act1/specific": "*주먹으로 3회", "act1/title": "?", "act1/count_text": "?", "case/allegation_change": "changed"}),
    ("base", "2생활관이 아니라 3생활관이고 시간은 22시였어요",
     {"act1/location": "3생활관", "act1/time_text": "22:00", "act1/content": "?", "act1/title": "?", "case/allegation_change": "changed"}),
    ("base", "2생활관이 아니라 행정반이었고 횟수는 3회였어요",
     {"act1/location": "행정반", "act1/content": "?", "act1/title": "?", "act1/specific": "?", "act1/count_text": "?", "case/allegation_change": "changed"}),
    ("base", "생활관이 아니라 흡연장이었다고 합니다",
     {"act1/location": "흡연장", "act1/content": "?", "act1/title": "?", "case/allegation_change": "changed"}),
    ("base", "시간은 22시 반이었어요", {"act1/time_text": "22:30", "act1/content": "?", "act1/title": "?", "case/allegation_change": "changed"}),
    ("base", "조사 결과 시각은 23시 반이었어요", {"act1/time_text": "23:30", "act1/content": "?", "act1/title": "?", "case/allegation_change": "changed"}),
    ("base", "21시 반이 아니라 22시였어요", {"act1/time_text": "22:00", "act1/content": "?", "act1/title": "?", "case/allegation_change": "changed"}),
    ("base", "계급이 상병이 아니라 병장이었어요", {"subject/rank": "병장", "subject/rank_at_act": "?", "case/allegation_change": "?"}),
]


@pytest.mark.parametrize("variant,text,expect", _CHANGE)
def test_change(flow, variant, text, expect):  # noqa: F811
    t = flow.turn(variant, 4, "change", text)
    if expect == "?":
        return
    _check(t, expect, text, "change")
    if expect == NO_ACT:
        assert t.after.get("case/allegation_change") != "none", (text, t.diff)


# ---------- 질문 글의 낱말: 명사만(꼴로 가림), 서술어·보기 답은 칸을 가리키는 말이 아니다 ----------
@pytest.mark.parametrize("text,has,lacks", [
    ("징계사실조사결과보고의 증거요지에 포함할 핵심 자료를 2가지 가량만 알려 주세요. 자료 이름만 적고 파일은 넣지 않아요.",
     {"증거요지", "핵심", "자료", "이름", "파일"}, {"포함할", "알려", "주세요", "적고", "넣지", "않아요"}),
    ("비위가 있던 때에도 같은 소속·직책이었나요? 바뀌었다면 그때 소속·직책을 알려 주세요.",
     {"그때", "소속", "직책"}, {"같은", "있던", "바뀌었다면", "직책이었나요"}),
    ("조사결과 보고의 ‘건의’란에 담당자 의견으로 무엇을 건의할까요?", {"건의", "담당자", "의견"}, {"건의할까요"}),
    ("찾아오는 방법이 따로 있나요? 없으면 ‘없어요’라고 해 주세요.", {"방법"}, {"없어요", "주세요", "찾아오는", "없으면"}),
    ("징계번호가 있나요? (예: 제2026-12호) 아직 없으면 “아직 없음”이라고 해 주세요.", {"징계번호"}, {"이라고", "아직", "없음", "주세요"}),
])
def test_question_words_are_nouns(text, has, lacks):
    got = engine_read._question_words(text)
    assert has <= got, (has - got, got)
    assert not (lacks & got), (lacks & got, got)


# ---------- 주제어의 꾸밈말: 질문 글에 명사구로 나온 낱말('핵심 자료', '담당자 의견', '그때 소속·직책') ----------
@pytest.mark.parametrize("variant,step,slot,text,expect", [
    ("base", 3, "victim_prefs", "핵심 자료로는 당직사관 근무상황보고서 하나만 올릴 예정입니다.",
     {"material/count": "1", "material1/name": "*근무상황보고서"}),
    ("base", 4, "change", "담당자 건의 의견은 징계의결요구로 올릴 생각입니다.", {"case/referral_decision": "request"}),
    ("base", 1, "service_number", "25-71234567이고, 그때도 지금이랑 소속 직책 똑같았어요",
     {"subject/service_number": "25-71234567", "subject/unit_at_act": "?", "subject/rank_at_act": "?", "subject/position_at_act": "?"}),
])
def test_topic_modifier_from_question_text(flow, variant, step, slot, text, expect):  # noqa: F811
    t = flow.turn(variant, step, slot, text)
    _check(t, expect, text, slot)
    if slot == "service_number":
        assert t.after.get("subject/unit_at_act"), t.diff


# ---------- 다른 일의 의무 조항: 따옴표로 묶어 말한 규범 문장은 그대로 적는다 ----------
def test_quoted_duty_sentence_for_the_other_act(flow):  # noqa: F811
    text = ("첫 번째는 ‘군인의 지위 및 복무에 관한 기본법 제26조에 따르면 군인은 사적 제재를 하여서는 아니 된다.’, "
            "두 번째는 ‘같은 법 제25조, 제29조에 따르면 군인은 허가 없이 근무지를 이탈하여서는 아니 된다.’로 해 주세요.")
    t = flow.turn("multi", 2, "duty", text)
    assert "사적 제재" in (t.after.get("act1/duty_basis") or ""), t.diff
    assert "근무지를 이탈" in (t.after.get("act2/duty_basis") or ""), t.diff


# ---------- 모름: 이미 아는 사실을 받는 마디는 그 칸의 값이 아니다 ----------
def test_affirming_clause_then_unknown(flow):  # noqa: F811
    t = flow.turn("base", 3, "victim_request", "신청한 건 맞는데 언제 어떻게 했는지는 인수인계를 못 받아서 모르겠어요")
    assert t.diff.get("party1/schedule_request_date") in ("<모름>", "unknown"), t.diff
    assert t.diff.get("party1/schedule_request_method") in ("<모름>", "unknown"), t.diff


# ---------- 3차 점검: 감사 때 넣은 규칙 자체가 좁거나 넓었던 곳 ----------
# 'A와 …한 B'가 한 자료인 것은 꾸미는 서술어가 '와/과' 말을 받는 것(일치하다·같다·주고받다·대조하다 …)일 때뿐이다.
# 그 밖의 서술어('촬영한·녹음한·받은·출력한')는 B만 꾸미므로 A와 B는 두 자료다(감사 전 동작).
_MAT_PAIR = [
    ("진술서와 촬영한 영상이요", ["진술서", "영상"]),
    ("진술서랑 녹음한 파일이요", ["진술서", "파일"]),
    ("근무일지와 출력한 출입 기록이요", ["근무일지", "출입 기록"]),
    ("확인서하고 새로 받은 진술서요", ["확인서", "진술서"]),
]
_MAT_ONE = [
    "근무일지와 관련된 진술서요",
    "진술서와 같은 내용의 녹취록이요",
    "출입 기록과 서로 일치하는 CCTV 영상이요",
    "진술서와 비교한 근무일지요",
]


@pytest.mark.parametrize("text,names", _MAT_PAIR)
def test_material_pair_with_plain_modifier(flow, text, names):  # noqa: F811
    t = flow.turn("base", 3, "materials", text)
    got = [v for k, v in sorted(t.after.items()) if re.fullmatch(r"material\d+/name", k)]
    assert len(got) == 2 and all(n in g for n, g in zip(names, got)), (text, got, t.diff)


@pytest.mark.parametrize("text", _MAT_ONE)
def test_material_with_comitative_modifier_is_one(flow, text):  # noqa: F811
    t = flow.turn("base", 3, "materials", text)
    got = [v for k, v in sorted(t.after.items()) if re.fullmatch(r"material\d+/name", k)]
    assert len(got) == 1, (text, got, t.diff)


# '할 수 없다'는 서술은 낱말 한 꼴('어렵대요')이 아니라 활용꼴 전체로 읽고, 까닭·조건으로 쓴 말('어려워서 …')은 뒤 서술어가 뜻을 정한다.
# 진술 의사 칸의 뜻은 '진술'이다: 진술하겠다고 한 말을 출석·참석이 어렵다는 말로 뒤집지 않는다.
_VICTIM_HARD = [
    ("출석은 어려워요", "no"),
    ("참석은 힘듭니다", "no"),
    ("출석이 어려울 것 같대요", "no"),
    ("출석은 힘든 상황이래요", "no"),
    ("출석은 곤란하다고 합니다", "no"),
    ("출석은 어렵지 않대요", "yes"),
    ("참석은 무리 없답니다", "yes"),
    ("진술은 하고 싶은데 출석은 어렵대요", "yes"),
    ("진술은 원하지만 출석이 어렵대요", "yes"),
    ("출석이 어려워서 서면으로 진술하겠답니다", "yes"),
    ("출석 없이 서면 진술을 원한대요", "yes"),
    ("진술은 안 하고 참석만 한대요", "no"),
    ("출석은 하는데 진술은 안 한대요", "no"),
    ("출석해서 진술하는 건 어렵대요", "no"),
    ("출석해서 진술하겠대요", "yes"),
]


@pytest.mark.parametrize("text,want", _VICTIM_HARD)
def test_victim_statement_hard(flow, text, want):  # noqa: F811
    t = flow.turn("base", 3, "victim_prefs", text)
    assert t.after.get("party1/statement_intent") == want, (text, t.diff)


def test_fix_names_another_field(flow):  # noqa: F811
    """'○○은 A에서 B로 바꿔 주세요'의 ○○이 다른 칸을 가리키면, 옛 값 A가 우연히 같은 칸('없음')을 고치지 않는다."""
    t = flow.turn("base", 4, "confirm_snapshot", "집행 여건은 없음에서 휴가 예정으로 바꿔 주세요. 12월 22일부터입니다")
    assert "case/criminal_status" not in t.diff, t.diff
    # 가리킨 칸이 맞으면 예전처럼 고친다
    t = flow.turn("base", 4, "confirm_snapshot", "형사처벌은 없음에서 벌금 100만원으로 바꿔 주세요")
    assert t.diff.get("case/criminal_status") == "벌금 100만원", t.diff   # 옛 값 '없음에서'는 새 값이 아니다


@pytest.mark.parametrize("variant,step,slot,text,path,want", [
    ("base", 4, "confirm_snapshot", "장소는 2생활관에서 흡연장으로 바꿔 주세요", "act1/location", "흡연장"),
    ("base", 2, "charge", "장소를 2생활관에서 3생활관으로 바꿔 줘", "act1/location", "3생활관"),
    # A가 지금 값이 아니면 'A에서 B'는 한 값이다
    ("base", 4, "confirm_snapshot", "장소는 본부에서 떨어진 창고로 바꿔 주세요", "act1/location", "본부에서 떨어진 창고"),
])
def test_edit_from_old_to_new(flow, variant, step, slot, text, path, want):  # noqa: F811
    t = flow.turn(variant, step, slot, text)
    assert t.diff.get(path) == want, (text, t.diff)


@pytest.mark.parametrize("text,names", [
    ("진술서 두 건인데 피해자랑 동료 겁니다", ["진술서 두 건"]),            # 뒤 마디는 앞 자료를 풀이한 말
    ("음.. 진술서하고요, 그리고 녹취 파일이요", ["진술서", "녹취 파일"]),    # 쉼표 앞에 남은 이음말은 이름이 아니다
    ("피해자 진술서 받았고요 목격자 것도 받았어요", ["피해자 진술서", "목격자 것"]),  # '것'을 받았다는 말은 자료다
])
def test_material_gloss_and_dangling_join(flow, text, names):  # noqa: F811
    t = flow.turn("base", 3, "materials", text)
    got = [v for k, v in sorted(t.after.items()) if re.fullmatch(r"material\d+/name", k)]
    assert got == names, (text, got, t.diff)


# 양보·배경으로 이어 쓴 '어렵다'('힘들지만 하겠다고 합니다')는 뒤 마디의 서술어가 뜻을 정한다. 뒤 마디가 다른 것을 말하면 그대로다.
@pytest.mark.parametrize("text,want", [
    ("고지했고 진술은 힘들지만 하겠다고 합니다", "yes"),
    ("알렸고 출석은 어려운데 그래도 하겠답니다", "yes"),
    ("알렸고 출석은 어렵지만 결과는 알려 달래요", "no"),
    ("알렸고 참석이 힘드니까 결과만 알려 달래요", "no"),
])
def test_victim_hard_then_main_clause(flow, text, want):  # noqa: F811
    t = flow.turn("base", 3, "victim_prefs", text)
    assert t.after.get("party1/statement_intent") == want, (text, t.diff)


def test_material_comitative_with_subject_and_doc_not_person(flow):  # noqa: F811
    """'A와 내용이 겹치는 B'도 한 자료다(서술어 앞의 주어 한 낱말). 서류 이름('경위서')을 사람 이름으로 보고 뒤 서류 이름을 붙이지 않는다."""
    t = flow.turn("base", 3, "materials", "경위서와 내용이 겹치는 진술서")
    got = [v for k, v in sorted(t.after.items()) if re.fullmatch(r"material\d+/name", k)]
    assert got == ["경위서와 내용이 겹치는 진술서"], got
    t = flow.turn("base", 3, "materials", "경위서와 새로 받은 진술서")
    got = [v for k, v in sorted(t.after.items()) if re.fullmatch(r"material\d+/name", k)]
    assert got == ["경위서", "새로 받은 진술서"], got


def test_edit_from_old_rank(flow):  # noqa: F811
    """'계급은 A에서 B로 바꿔 줘': 줄임말('상병')과 정식 명칭('상등병')은 같은 계급이다."""
    t = flow.turn("base", 4, "confirm_snapshot", "계급은 상병에서 병장으로 바꿔 주세요")
    assert t.diff.get("subject/rank") == "병장", t.diff


# 말머리 '○○ 결과'는 뒤에 서술어 없이 곧 다른 주제 낱말이 올 때만이다. '결과'가 제 서술어를 가지면 결과 통보를 말한 것이다.
@pytest.mark.parametrize("text,expect", [
    ("징계 결과 문자로 알려 달래요", {"result": "yes"}),
    ("처분 결과 꼭 통보해 달랍니다", {"result": "yes"}),
    ("징계 결과 나오면 알려 달래요", {"result": "yes"}),
    ("진술은 안 하고 징계 결과 서면으로 받고 싶대요", {"statement": "no", "result": "yes"}),
    ("징계 결과 서면 통보와 진술 기회 다 원한대요", {"result": "yes", "statement": "yes"}),
    ("확인 결과 진술은 안 하겠대요", {"statement": "no"}),
    ("면담 결과 일정 안내만 받겠대요", {"schedule": "yes"}),
    ("조사 결과 본인은 출석하겠답니다", {"statement": "yes"}),
])
def test_adverbial_result_only_before_another_topic(text, expect):
    from app.dialogue import early as EY  # noqa: PLC0415
    got = early_victim.victim_prefs(text)
    assert {k: v for k, v in got.items() if k != "rights"} == expect, (text, got)


# ---------- 자료 목록: 2차 점검 때 넣은 마디 읽기가 넓게 잡던 곳(3차 점검) ----------
# 서류 이름 속 낱말('진술 거부 확인서', '아직 서명 전인 확인서 초안')은 못 받았다는 서술어가 아니다. 'A 말고 B도'·'A 외에 B'·'A뿐 아니라 B'는
# 둘 다 자료다. 앞 자료를 가리켜 덧붙인 말('그걸 넣으려고 합니다', '둘 다 원본입니다')은 자료가 아니다.
_MAT3 = [
    ("진술 거부 확인서와 계좌 거래 내역이요", ["진술 거부 확인서", "계좌 거래 내역"]),
    ("출석 불응 확인서, 업체 대표 진술서입니다", ["출석 불응 확인서", "업체 대표 진술서"]),
    ("서명 거부 사유서랑 CCTV 영상을 넣겠습니다", ["서명 거부 사유서", "CCTV 영상"]),
    ("진술서와 거절 문자 캡처본이요", ["진술서", "거절 문자 캡처본"]),
    ("진술서와 아직 서명 전인 확인서 초안이요", ["진술서", "아직 서명 전인 확인서 초안"]),
    ("진술서 외에 계좌 내역도 있습니다", ["진술서", "계좌 내역"]),
    ("진술서 말고 계좌 내역도 있어요", ["진술서", "계좌 내역"]),
    ("진술서 말고도 계좌 내역이 있습니다", ["진술서", "계좌 내역"]),
    ("진술서뿐 아니라 계좌 내역도 넣겠습니다", ["진술서", "계좌 내역"]),
    ("진술서와 계약서를 받아 뒀는데 그걸 넣으려고 합니다", ["진술서", "계약서"]),
    ("진술서와 계약서인데요 둘 다 원본입니다", ["진술서", "계약서"]),
    ("진술서는 업체 대표한테 받았고 계좌 내역은 은행에서 받았습니다", ["진술서", "계좌 내역"]),
    ("진술서, 계좌 내역 이 정도 넣으면 되겠죠", ["진술서", "계좌 내역"]),
    ("증거는 진술서가 있고 계좌 내역도 있어요", ["진술서", "계좌 내역"]),
    ("하나는 진술서, 다른 하나는 계좌 거래 내역이에요", ["진술서", "계좌 거래 내역"]),
    ("아마 진술서랑 계좌 내역이 될 것 같습니다", ["진술서", "계좌 내역"]),
    ("진술서 그리고 아직 원본은 아니지만 계좌 내역 사본", ["진술서", "계좌 내역 사본"]),
    # 그대로여야 하는 것: 'A 말고 B'(도 없이)는 B, 못 받은 자료는 뺀다
    ("진술서 말고 진술조서입니다", ["진술조서"]),
    ("피해자 진술서는 받았는데 가해자 진술서는 거부했습니다", ["피해자 진술서"]),
    ("진술서는 받았는데 녹취록은 아직입니다", ["진술서"]),
]


@pytest.mark.parametrize("text,names", _MAT3)
def test_materials_third_pass(flow, text, names):  # noqa: F811
    t = flow.turn("officer", 3, "materials", text)
    got = [v for k, v in sorted(t.after.items()) if re.fullmatch(r"material\d+/name", k)]
    assert got == names, (text, got)


# 3차 점검(계속): 직접 쓴 문장으로 감사 전 코드와 견주어 찾은 것
_MAT3B = [
    ("진술 거부 확인서를 받았습니다", ["진술 거부 확인서"]),
    ("진술서는 은행에서 받았어요", ["진술서"]),
    ("받은 건 진술서랑 확인서입니다", ["진술서", "확인서"]),
    ("첫째는 피해자 진술서, 둘째는 CCTV 영상입니다", ["피해자 진술서", "CCTV 영상"]),
    ("진술서는 아닌데 확인서를 받았어요", ["확인서"]),
    ("진술서인데 원본은 아닌데요", ["진술서"]),
    ("진술서랑 확인서인데 확인서는 서명이 없어요", ["진술서", "확인서"]),
    ("진술서뿐입니다", ["진술서"]),
    ("진술서뿐 아니라 영상까지 있습니다", ["진술서", "영상"]),
    ("출석 거부 사실 확인서 하나뿐이에요", ["출석 거부 사실 확인서"]),
    ("진술서는 받았고 나머지는 거부해서 못 받았습니다", ["진술서"]),
    ("진술서 외에는 CCTV 영상이 있습니다", ["진술서", "CCTV 영상"]),
    ("그 외에 계좌 내역도 있습니다", ["계좌 내역"]),
    ("진술서 외에 진술 거부 확인서도 있습니다", ["진술서", "진술 거부 확인서"]),
    ("CCTV 영상 캡처를 넣겠습니다", ["CCTV 영상 캡처"]),
    ("피해자 A가 쓴 그 진술서요", ["피해자 A가 쓴 그 진술서"]),
    ("아직 결재 안 된 조사 보고서 초안이요", ["아직 결재 안 된 조사 보고서 초안"]),
    ("경찰서에서 받은 수사 결과 통보서요", ["경찰서에서 받은 수사 결과 통보서"]),
]
# 자료 이름을 읽을 수 없는 말: 저장하지 않는다(받은 자료가 있다는 말이면 다시 묻는다)
_MAT3_NONE = ["녹취록 말고는 다 받았습니다", "그걸 넣으려고 합니다", "가해자는 진술을 거부한 상태입니다",
              "아직 못 받은 진술서도 있어요", "진술서, 확인서는 아직 못 받았어요"]


@pytest.mark.parametrize("text,names", _MAT3B)
def test_materials_third_pass_probe(flow, text, names):  # noqa: F811
    t = flow.turn("officer", 3, "materials", text)
    got = [v for k, v in sorted(t.after.items()) if re.fullmatch(r"material\d+/name", k)]
    assert got == names, (text, got)


@pytest.mark.parametrize("text", _MAT3_NONE)
def test_materials_third_pass_no_name(flow, text):  # noqa: F811
    t = flow.turn("officer", 3, "materials", text)
    assert not [k for k in t.diff if re.fullmatch(r"material\d+/name", k)], (text, t.diff)


_MAT3C = [
    ("첫째는 업체 대표 진술서고 둘째는 계좌 거래 내역입니다", ["업체 대표 진술서", "계좌 거래 내역"]),
    ("하나는 확인서고요 다른 하나는 CCTV 영상이에요", ["확인서", "CCTV 영상"]),
    ("현재까지는 진술서와 계좌 내역만 확보된 상태입니다", ["진술서", "계좌 내역"]),
    ("지금은 진술서만 있습니다", ["진술서"]),
    ("오늘 받은 진술서요", ["오늘 받은 진술서"]),
    ("검토 보고 문서하고 진술서요", ["검토 보고 문서", "진술서"]),
]


@pytest.mark.parametrize("text,names", _MAT3C)
def test_materials_copular_pairs_and_time_lead(flow, text, names):  # noqa: F811
    t = flow.turn("officer", 3, "materials", text)
    got = [v for k, v in sorted(t.after.items()) if re.fullmatch(r"material\d+/name", k)]
    assert got == names, (text, got)


@pytest.mark.parametrize("text", ["진술서고 뭐고 아직 없어요", "진술서고 확인서고 다 없어요"])
def test_materials_listed_with_shared_negative(flow, text):  # noqa: F811
    """주제어 없이 '…고 …고'로 늘어놓은 말은 끝 서술어가 모두에 걸린다: 자료 이름으로 넣지 않는다."""
    t = flow.turn("officer", 3, "materials", text)
    assert not [k for k in t.diff if re.fullmatch(r"material\d+/name", k)], (text, t.diff)


# 3차 점검: 값을 말한 마디가 있어도, 문장 끝의 '(이유)라서 아직 모르겠다'가 제 주제어 없이 맺으면 문장 전체가 모른다는 말이다
# (1차 점검의 '값을 말한 마디가 있으면 모름이 아니다'가 넓었던 곳). 끝 마디에 제 주제어가 있으면 그 주제만 모른다.
_UNDECIDED_WHOLE = [
    "일정 안내는 필요 없다고 했다는데 직접 들은 게 아니라 아직 모르겠어요",
    "출석 진술은 원하지 않는다고 했는데 마음이 바뀔 수도 있어서 아직 모르겠어요",
    "결과 통보는 받겠다고 했다는데 본인 말이 자꾸 바뀌어서 아직 모르겠습니다",
]
_UNDECIDED_PART = [
    ("진술은 안 하겠다고 했고 나머지는 아직 못 물어봤어요", {"party1/statement_intent": "no"}),
    ("일정 안내 신청은 한다고 했는데 결과 통보까지 원하는지는 아직 못 물어봤습니다", {"party1/schedule_notice": "yes"}),
    ("결과 통보는 받겠다고 했는데 진술은 본인이 바빠서 아직 모르겠대요", {"party1/result_notice": "yes"}),
]


@pytest.mark.parametrize("text", _UNDECIDED_WHOLE)
def test_final_bare_undecided_covers_sentence(flow, text):  # noqa: F811
    t = flow.turn("base", 3, "victim_prefs", text)
    for k in ("statement_intent", "schedule_notice", "result_notice"):
        assert t.after.get(f"party1/{k}") in (None, "<모름>"), (text, k, t.diff)
    assert t.next != "victim_prefs", (text, t.next)


@pytest.mark.parametrize("text,expect", _UNDECIDED_PART)
def test_final_undecided_with_own_topic_is_partial(flow, text, expect):  # noqa: F811
    t = flow.turn("base", 3, "victim_prefs", text)
    for k, v in expect.items():
        assert t.after.get(k) == v, (text, k, t.diff)


def test_material_then_other_not_yet_keeps_material(flow):  # noqa: F811
    t = flow.turn("officer", 3, "materials", "진술서는 받았는데 나머지는 연락이 안 돼서 아직 모르겠어요")
    assert t.after.get("material1/name") == "진술서", t.diff


# 3차 점검: 안긴 물음('진술할지', '받을지는', '원하는지')은 그 뜻을 정했다는 말이 아니다 — 뒤 서술어가 모른다·정한다·알려 준다면 '모름',
# 조각이 안긴 물음으로 끝나면 뒤 조각의 서술어를 따른다. (1차 점검 뒤 '고지는 했는데 진술할지 … 아직 못 정했대요'의 진술 의사를
# 'yes'로 적던 회귀: 감사 전에는 문장 전체를 모름으로 두었다)
_EMBEDDED_Q = [
    ("고지는 했는데 진술할지 일정 안내 받을지 아직 못 정했대요",
     {"party1/rights_notified": "yes", "party1/statement_intent": "<모름>", "party1/schedule_notice": "<모름>"}),
    ("권리는 알렸는데 출석해서 진술할지 결과 통보를 받을지 아직 모르겠답니다",
     {"party1/rights_notified": "yes", "party1/statement_intent": "<모름>", "party1/result_notice": "<모름>"}),
    ("고지했는데 진술할지는 다음 주에 정한대요", {"party1/rights_notified": "yes", "party1/statement_intent": "<모름>"}),
    ("고지했고 결과 통보를 받을지는 내일 알려 준대요", {"party1/rights_notified": "yes", "party1/result_notice": "<모름>"}),
    ("알리긴 했는데 진술은 부모님과 상의해 보고 정한대요", {"party1/statement_intent": "<모름>"}),
    # 안긴 물음 뒤에 뜻을 말했으면 그 뜻이다
    ("진술할지 물어봤는데 하겠대요", {"party1/statement_intent": "yes"}),
    ("고지했고 진술할지 물어보니 안 하겠다고 합니다", {"party1/statement_intent": "no"}),
    ("진술하지 않겠대요", {"party1/statement_intent": "no"}),
    ("고지했고 진술은 하겠다고 정했대요", {"party1/statement_intent": "yes"}),
]


@pytest.mark.parametrize("text,expect", _EMBEDDED_Q)
def test_victim_embedded_question_is_not_a_wish(flow, text, expect):  # noqa: F811
    t = flow.turn("base", 3, "victim_prefs", text)
    for k, v in expect.items():
        assert (t.after.get(k) or "<모름>") == v if v == "<모름>" else t.after.get(k) == v, (text, k, t.diff)


# 3차 점검: 피해자가 아직 답하지 않았다는 말('답이 없어요', '대답을 안 했어요', '밝히지 않았습니다', '정해진 게 없습니다')은
# 바라지 않는다는 뜻이 아니다 — 답하는 동사·답의 명사를 부정한 꼴은 '아직 모른다'다(바람 자체의 부정 '안 하겠대요'와 다르다).
_NO_REPLY = [
    "고지는 했는데 진술이랑 일정 안내를 원하는지 아직 답이 없어요",
    "권리는 알렸습니다. 진술 의사나 일정 안내 신청 여부는 아직 회신이 없습니다",
    "고지는 마쳤는데 진술도 일정 안내도 아직 정해진 게 없습니다",
    "안내는 했는데 진술이든 일정 안내든 아직 아무 말이 없어요",
    "고지했는데 피해자가 진술 의사와 일정 안내 신청 여부를 아직 밝히지 않았습니다",
    "권리는 알렸는데 진술과 일정 안내에 대해서는 아직 대답을 안 했어요",
    "알렸는데 진술하고 싶은지 일정 안내 받고 싶은지 아직 말을 안 해요",
    "알렸는데 출석해서 진술하는 것과 일정 안내 받는 것 모두 아직 결정을 못 했답니다",
]
# 바람 자체를 부정한 말은 그대로 '바라지 않음'이다
_WISH_NO_STILL = [
    ("고지했고 진술은 안 하겠대요", {"party1/statement_intent": "no"}),
    ("알렸는데 일정 안내는 필요 없다고 합니다", {"party1/schedule_notice": "no"}),
    ("고지했고 진술도 일정 안내도 원하지 않는답니다", {"party1/statement_intent": "no", "party1/schedule_notice": "no"}),
    ("고지했는데 답이 왔어요. 진술은 안 한답니다", {"party1/statement_intent": "no"}),
]


@pytest.mark.parametrize("text", _NO_REPLY)
def test_victim_no_reply_yet_is_unknown(flow, text):  # noqa: F811
    t = flow.turn("base", 3, "victim_prefs", text)
    for k in ("statement_intent", "schedule_notice"):
        assert t.after.get(f"party1/{k}") in (None, "<모름>"), (text, k, t.diff)
    assert t.after.get("party1/rights_notified") == "yes", (text, t.diff)


@pytest.mark.parametrize("text,expect", _WISH_NO_STILL)
def test_victim_wish_negated_is_still_no(flow, text, expect):  # noqa: F811
    t = flow.turn("base", 3, "victim_prefs", text)
    for k, v in expect.items():
        assert t.after.get(k) == v, (text, k, t.diff)


# 3차 점검: 짐작으로 말한 '값'만 고침에서 뺀다. 고쳐야겠다는 말 자체를 누그러뜨린 마디('고쳐야 할 것 같아요', '아닌 것 같아요')는
# 값이 없는 말이라 뒤 마디의 새 값으로 고친다(감사 때 넣은 '짐작 고침' 규칙이 넓었던 곳 — 감사 전에는 고쳤다).
_HEDGED_ADMIT = [
    "집행 여건은 없다고 했지만 고쳐야 할 것 같아요. 12월 22일부터 휴가랍니다",
    "집행 여건 없다고 했는데 아닌 것 같아요. 12월 22일부터 휴가가 있습니다",
    "집행 여건은 없다고 했는데 잘못 말한 것 같습니다. 12월 22일부터 정기휴가가 잡혀 있습니다",
]


@pytest.mark.parametrize("text", _HEDGED_ADMIT)
def test_hedged_admission_still_fixes(flow, text):  # noqa: F811
    t = flow.turn("base", 4, "confirm_snapshot", text)
    assert t.after.get("case/execution_check") == "issue", (text, t.diff)
    assert "12월 22일" in (t.after.get("case/leave_note") or t.after.get("case/schedule_note") or ""), (text, t.diff)


def test_conjectured_value_is_not_applied(flow):  # noqa: F811
    t = flow.turn("base", 4, "confirm_snapshot", "집행 여건을 없다고 했는데 12월 22일부터 휴가가 있을 수도 있답니다")
    assert "case/execution_check" not in t.diff and "case/leave_note" not in t.diff, t.diff


# 3차 점검: 짐작으로 말해 넣지 않은 고침은 말없이 버리지 않고 알린다(넣지 않았다는 것과 확인되면 다시 말해 달라는 것)
_GUESS_NOTICE = [
    ("money", 4, "execution", "없습니다. 금액을 50만원이라고 했는데 70만원일 수도 있습니다"),
    ("base", 2, "charge", "1번이요. 아까 시간을 21시 30분이라고 했는데 22시일지도 몰라요."),
    ("base", 4, "confirm_snapshot", "집행 여건을 없다고 했는데 12월 22일부터 휴가가 있을 수도 있답니다"),
]


@pytest.mark.parametrize("variant,step,slot,text", _GUESS_NOTICE)
def test_guessed_fix_is_announced(flow, variant, step, slot, text):  # noqa: F811
    t = flow.turn(variant, step, slot, text)
    said = " ".join(str((m.get("payload") or {}).get("text") or "") for m in t.msgs if m.get("role") == "assistant")
    assert "넣지 않았어요" in said and "확인되면" in said, said


# 3차 점검: 자료를 말하지 않은 문장(서류 낱말 없이 '…ㄹ게요'·'…것 같아요'로 끝남)은 자료 이름이 아니다
_MAT_CHATTER = [
    ("진술서요. 다시 볼게요", ["진술서"]),
    ("진술서요. 건명은 잘못 고른 것 같아요", ["진술서"]),
    ("CCTV 영상입니다. 나머지는 내일 정리할게요", ["CCTV 영상"]),
    ("진술서요. 아까 건명을 잘못 고른 것 같아요. 다시 볼게요", ["진술서"]),
]


@pytest.mark.parametrize("text,names", _MAT_CHATTER)
def test_material_sentence_without_material(flow, text, names):  # noqa: F811
    t = flow.turn("base", 3, "materials", text)
    got = [v for k, v in sorted(t.after.items()) if k.startswith("material") and k.endswith("/name")]
    assert got == names, (text, t.diff)


# 3차 점검: 누그러뜨린 끝맺음('…인 것 같습니다', '…인 듯합니다')은 단정을 부드럽게 한 말이다 — 가능성('…일 수도')과 달리 고쳐 넣는다.
# 감사 때 이것까지 짐작으로 보아 고침을 버렸고, 달라진 점 질문에서는 '변경 없음'으로 적었다(감사 전에는 고쳤다).
_SOFT_FIX = [
    ("money", 4, "execution", "없습니다. 금액을 50만원이라고 했는데 70만원인 것 같습니다", "act1/content", "70만원"),
    ("base", 2, "charge", "1번이요. 아까 군번을 09-123456이라고 했는데 09-123465인 것 같습니다", "subject/service_number", "09-123465"),
    ("base", 2, "charge", "1번이요. 아까 계급을 상병이라고 했는데 병장으로 고쳐야 할 것 같아요", "subject/rank", "병장"),
    ("money", 4, "change", "조사해 보니 금액이 70만원인 것 같습니다", "act1/content", "70만원"),
    ("money", 4, "change", "금액이 50만원이 아니라 70만원인 듯합니다", "act1/content", "70만원"),
    ("base", 4, "change", "장소가 2생활관이 아니라 3생활관이었던 것 같아요", "act1/location", "3생활관"),
]


@pytest.mark.parametrize("variant,step,slot,text,key,want", _SOFT_FIX)
def test_softened_fix_is_applied(flow, variant, step, slot, text, key, want):  # noqa: F811
    t = flow.turn(variant, step, slot, text)
    assert want in (t.after.get(key) or ""), (text, t.diff)
    assert t.after.get("case/allegation_change") != "none" or slot != "change", (text, t.diff)


@pytest.mark.parametrize("text", ["금액이 70만원일 수도 있습니다", "조사해 보니 금액이 70만원일 수도 있다고 합니다"])
def test_possible_change_is_not_recorded_as_none(flow, text):  # noqa: F811
    t = flow.turn("money", 4, "change", text)
    assert "70만원" not in (t.after.get("act1/content") or ""), t.diff
    assert t.after.get("case/allegation_change") != "none", t.diff


# 3차 점검: 안긴 물음에 이음 조사가 붙은 꼴('진술할지와 …받을지는 아직 결정 못 했답니다')도 희망이 아니라 아직 모름이다
_EMBED_JOINED = [
    ("권리는 알려 줬고 진술할지와 개최일시 안내 받을지는 아직 결정 못 했답니다", {"statement": "unknown", "schedule": "unknown"}),
    ("고지했습니다. 진술할지랑 결과 통보 받을지는 아직 못 정했대요", {"statement": "unknown", "result": "unknown"}),
    ("고지는 했고 진술할지나 일정 안내를 받을지는 좀 더 생각해 본답니다", {"statement": "unknown", "schedule": "unknown"}),
]


@pytest.mark.parametrize("text,want", _EMBED_JOINED)
def test_victim_embedded_question_with_joining_particle(text, want):
    from app.dialogue import early as EY  # noqa: PLC0415
    got = early_victim.victim_prefs(text)
    assert {k: got.get(k) for k in want} == want, (text, got)
    assert got.get("rights") == "yes", (text, got)


# 3차 점검: '생각해 보다·고민하다·못 정하다'는 활용꼴 전체로 읽는다('생각해 본답니다', '고민한대요', '못 정한 상태')
@pytest.mark.parametrize("text", [
    "고지했고 진술은 생각해 본답니다",
    "고지했고 진술은 좀 더 생각해 봐야겠답니다",
    "고지했고 진술은 고민한대요",
    "고지했고 진술은 아직 못 정한 상태랍니다",
])
def test_victim_thinking_it_over_in_any_conjugation(text):
    from app.dialogue import early as EY  # noqa: PLC0415
    got = early_victim.victim_prefs(text)
    assert got.get("statement") == "unknown" and got.get("rights") == "yes", (text, got)


# 3차 점검(감사 전부터 있던 결함): 권리를 알렸다는 말의 내용('진술할 수 있다고 알려 줬다', '일정 안내에 대해 고지했다')은
# 피해자의 희망이 아니다 — 권리 고지로만 읽는다. 희망은 그 뒤에 따로 말한 것만.
_TOLD_CONTENT = [
    ("진술할 수 있다고 알려 줬어요", {"rights": "yes"}),
    ("출석해서 진술할 수 있고 개최일시 안내도 신청할 수 있다고 알려 줬는데, 결과 통보는 아직 못 정했대요", {"rights": "yes", "result": "unknown"}),
    ("진술권이랑 일정 안내 신청할 수 있다는 건 고지했는데 본인 의사는 아직 못 들었습니다", {"rights": "yes"}),
    ("진술할 수 있다는 것과 개최일시 안내를 신청할 수 있다는 점은 설명했고, 원하는지는 아직 답이 없어요", {"rights": "yes"}),
    ("출석 진술과 일정 안내에 대해서는 고지했지만 신청 여부는 아직 미정입니다", {"rights": "yes"}),
    ("진술 기회와 개최 일정 안내를 받을 수 있다고 안내는 했는데 어떻게 할지는 아직 모르겠대요", {"rights": "yes"}),
    ("진술권과 일정 안내 신청권을 고지했습니다", {"rights": "yes"}),
    ("진술할 수 있다고는 아직 안 알려 줬어요", {"rights": "no"}),
]
# 희망을 전한 말은 그대로 희망이다(알려 '왔다'·'하겠다고'·'원한다고')
_TOLD_WISH = [
    ("출석해서 진술할 수 있다고 고지했고 진술하겠답니다. 일정 안내도 신청한대요", {"rights": "yes", "statement": "yes", "schedule": "yes"}),
    ("고지했더니 진술하겠다고 알려 왔어요", {"rights": "yes", "statement": "yes"}),
    ("권리는 알려 줬고 진술은 원한다고 했어요", {"rights": "yes", "statement": "yes"}),
    ("진술할 수 있다고 알려 줬는데 진술은 안 하겠대요", {"rights": "yes", "statement": "no"}),
]


@pytest.mark.parametrize("text,want", _TOLD_CONTENT + _TOLD_WISH)
def test_victim_rights_content_is_not_a_wish(text, want):
    from app.dialogue import early as EY  # noqa: PLC0415
    got = early_victim.victim_prefs(text)
    assert {k: v for k, v in got.items() if v != "unknown" or k in want} == want, (text, got)


# 3차 점검: 문장 전체가 '아직 모름'으로 읽혀도, 담당자가 권리를 알렸다는 사실은 피해자의 답을 모르는 것과 별개다
@pytest.mark.parametrize("text", ["다 알렸는데 답이 아직 안 왔습니다", "고지는 했는데 아직 모르겠어요", "권리는 알려 줬는데 아직 답을 못 받았습니다"])
def test_victim_told_fact_survives_unknown_answer(flow, text):  # noqa: F811
    t = flow.turn("base", 3, "victim_prefs", text)
    assert t.after.get("party1/rights_notified") == "yes", (text, t.diff)
    assert t.after.get("party1/statement_intent") == "<모름>" and t.next != "victim_prefs", (text, t.diff)


def test_victim_unknown_without_told_fact_keeps_rights_empty(flow):  # noqa: F811
    t = flow.turn("base", 3, "victim_prefs", "아직 모르겠어요")
    assert "party1/rights_notified" not in t.diff, t.diff
