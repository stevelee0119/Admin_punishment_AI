"""답과 앞 답 고쳐 말하기가 섞인 말(2026-12-07, 제안 3 '고쳐 말하기 한 경로') — 한 턴씩 사건 전체를 전후 비교한다.

문장 목록이 아니라 꼴로 고친다(가상 문장, AI 없음). 고쳐 말한 마디를 떼어 어느 칸인지 가린다:
 ① 옛 값이 마디에 그대로 있다(인적사항·사건·자료·관련자 칸) ② 행위 칸 값의 종류를 가리키는 낱말이 있다(혐의사실 해석기)
 ③ 고쳤다고 밝힌 말('…없다고 했는데') 뒤 또는 주제어('의무 조항은 …로 바꿔 주세요') 뒤의 말을, 그 칸 이름이 든 앞 질문의
    규칙으로 다시 읽는다(그 규칙이 읽어 내는 질문만). 가릴 수 없으면 떼지 않는다(예전처럼 '어떤 내용을 어떻게 고칠까요?').
아래 문장은 개발 세트(split=dev)의 문장이다. 고치기 전에는 모두 놓치거나 잘못 저장했다.
"""
from __future__ import annotations

import pytest

from app.dialogue import edit as ED
from app.dialogue import engine_slots
from app.dialogue import read_fix
from app.dialogue import fix_resolve
from tests.flow24 import EV, flow  # noqa: F401

_CASES = [
    ("base", 2, "charge", 1, "1번으로요. 그리고 의무조항은 2번으로 바꿔 주세요",
     {"act1/charge_category": "품위유지의무위반(영내 폭행·가혹행위)", "case/surcharge_applicable": "no", "act1/duty_basis": "*제27조"}),
    ("base", 3, "material_dates", 1, "둘 다 2026년 12월 2일이에요. 아 그리고 두 번째 자료는 진술서가 아니라 진술조서예요",
     {"material1/made_date": "2026-12-02", "material2/made_date": "2026-12-02", "material2/name": "*진술조서"}),
    ("multi", 2, "duty", 2, "1번이요. 그리고 도박 금액은 30만 원이 아니라 50만 원으로 확인됐어요.",
     {"act2/duty_basis": "*제27조|제4호", "act2/amount": "*50만", "act2/content": "?", "act2/specific": "?", "act2/title": "?"}),
    ("money", 2, "duty", 1, "1번으로 하고, 군번을 잘못 불렀어요. 09-123456이 아니라 09-123465입니다.",
     {"act1/duty_basis": "*제23조", "subject/service_number": "09-123465"}),
    ("base", 2, "charge", 1, "건명은 1번이요. 그런데 앞에서 고른 의무 조항은 제26조 말고 제27조 제1항 제4호로 바꿔 주세요.",
     {"act1/charge_category": "품위유지의무위반(영내 폭행·가혹행위)", "case/surcharge_applicable": "no", "act1/duty_basis": "*제27조|제4호"}),
    ("base", 4, "execution", 1, "지장 없어요. 근데 아까 형사처벌 없다고 한 거 정정할게요. 어제 군검찰에서 벌금 50만 원으로 약식기소했답니다.",
     {"case/execution_check": "ok", "case/criminal_status": "*벌금"}),
    ("money", 4, "execution", 1, "12월 15일부터 한 달간 타 부대 파견이 잡혀 있습니다. 그리고 확인서 유형 아까 해당 없다고 했는데 부정청탁으로 넣어 주세요.",
     {"case/execution_check": "issue", "case/leave_note|case/schedule_note": "*파견", "case/violation_types": "[\"solicitation\"]"}),
    ("base", 2, "duty", 1, "아까 김가상 상병 군번을 25-71234567로 알려 드렸는데 오타가 났네요. 25-71234599로 수정하고, 의무 조항은 1번으로 넣을게요.",
     {"subject/service_number": "25-71234599", "act1/duty_basis": "*제26조"}),
    ("multi", 2, "duty", 1, "위병소에서 매점 갔다가 복귀한 시각이 14시 40분이 아니라 CCTV 보니까 14시 55분이었네요. 그것부터 고쳐 주시고 의무 조항은 제21조로 해 주세요.",
     {"act1/leave_to": "14:55", "act1/duty_basis": "*제21조", "act1/content": "?", "act1/specific": "?", "act1/title": "?"}),
    ("multi", 2, "charge", 1, "사건 공문 번호가 아까 2026-31이 아니라 2026-39로 잘못 들어갔어요. 번호부터 고쳐 주시고 첫 번째 일 건명은 1번으로 합니다.",
     {"case/official_number": "*2026-39", "act1/charge_category": "근무지이탈금지의무위반"}),
    ("base", 3, "material_dates", 1, "아까 두 번째 자료 이름을 목격자 일병 이가상 진술서라고 했는데 일병 서가상 진술서로 이름이 잘못 들어갔어요. 서가상 진술서로 바꿔 주시고 작성일은 두 건 다 2026년 11월 9일입니다.",
     {"material2/name": "*서가상|진술서", "material1/made_date": "2026-11-09", "material2/made_date": "2026-11-09"}),
    ("multi", 3, "material_dates", 1, "두 번째 도박 금액이 아까 30만 원이 아니라 통장 찍어 보니 45만 원이었어요. 금액 수정 부탁드리고 오가상 진술서는 2026년 11월 15일에 썼습니다.",
     {"act2/amount": "*45만", "act2/content": "?", "act2/specific": "?", "act2/title": "?", "material2/made_date": "2026-11-15"}),
    ("base", 4, "change", 1, "조사 결과 사실관계가 달라진 건 없습니다. 다만 아까 피해자 개최일시 안내 신청일을 2026년 12월 4일로 잘못 적었는데 12월 3일로 고쳐 주세요.",
     {"case/allegation_change": "none", "party1/schedule_request_date": "2026-12-03"}),
    ("multi", 4, "decision", 1, "방금 조사 결과 달라진 점 없다고 잘못 답했네요. 두 번째 도박 시각이 22시가 아니라 23시 30분이었어요. 그거 수정해 주시고 건의는 징계의결요구로 하겠습니다.",
     {"case/allegation_change": "changed", "act2/time_text": "23:30", "act2/content": "?", "act2/specific": "?", "act2/title": "?", "case/referral_decision": "request"}),
    ("officer", 3, "materials", 1, "수사기관에서 통보받은 날짜가 2026년 11월 25일이 아니라 11월 24일이었네요. 일자 정정 부탁드리고, 증거자료는 군사경찰 수사개시통보서랑 피해자 B 확인서 두 개 넣겠습니다.",
     {"case/notice_date": "2026-11-24", "material/count": "2", "material1/name": "*수사개시통보서", "material2/name": "*피해자 B|확인서"}),
    ("officer", 4, "execution", 1, "방금 확인서 질문에서 형사처벌 진행 없다고 잘못 말씀드렸는데 군사경찰에서 불구속 수사 중입니다. 그리고 집행 여건은 2026년 12월 14일부터 2주간 합동참모본부 파견 명령이 나 있어요.",
     {"case/criminal_status": "*수사", "case/execution_check": "issue", "case/leave_note|case/schedule_note": "*파견"}),
]


@pytest.mark.parametrize("variant,step,slot,nth,text,expect", _CASES, ids=[c[4][:24] for c in _CASES])
def test_answer_with_correction(flow, variant, step, slot, nth, text, expect):  # noqa: F811
    t = flow.turn(variant, step, slot, text, nth)
    verdict, why = EV.judge(t.before, t.after, expect, text, slot)
    assert verdict == "ok", (text, why, t.diff)


def test_correction_without_value_still_asks(flow):  # noqa: F811
    """값 없이 고친다고만 하면 예전처럼 무엇을 어떻게 고칠지 묻는다(아무것도 바꾸지 않음)."""
    t = flow.turn("base", 4, "decision", "아까 답한 거 잘못됐어요. 고쳐 주세요.")
    assert not {k: v for k, v in t.diff.items() if not k.endswith("_at")}, t.diff
    assert t.next == "correction", t.next


# ---- 번호 고르기: 'A 말고 B'의 A는 뺀 번호다 ----
@pytest.mark.parametrize("text,want", [
    ("2번 말고 1번이요", "품위유지의무위반(영내 폭행·가혹행위)"),
    ("1번이 아니라 2번이요", "품위유지의무위반(그 밖의 비행사실)"),
    ("1번이요", "품위유지의무위반(영내 폭행·가혹행위)"),
    ("1", "품위유지의무위반(영내 폭행·가혹행위)"),
])
def test_charge_pick_skips_rejected_number(flow, text, want):  # noqa: F811
    t = flow.turn("base", 2, "charge", text)
    assert t.diff.get("act1/charge_category") == want, (text, t.diff)


@pytest.mark.parametrize("text,n", [("2번 말고 1번이요", 1), ("1번이 아니라 2번", 2), ("1번이요", 1), ("일번으로 할게요", 1),
                                    ("두 번째 일은 1번", 1), ("번호 없어요", None)])
def test_first_pick(text, n):
    assert engine_slots._first_pick(text) == n  # noqa: SLF001


# ---- 말로 고치기는 한 마디일 때만: 새 값이 문장을 넘으면 고치기 명령이 아니다 ----
def test_edit_value_does_not_cross_sentences():
    assert ED.parse("건명은 1번이요. 그런데 앞에서 고른 의무 조항은 제26조 말고 제27조 제1항 제4호로 바꿔 주세요.", 2) is None
    cmd = ED.parse("장소를 3생활관으로 바꿔 줘", 1)
    assert cmd and cmd.kind == "set" and cmd.key == "location" and cmd.value == "3생활관"


@pytest.mark.parametrize("w,text,ok", [("의무", "의무조항은", True), ("의무", "의무대 진료기록", False), ("의무", "청렴의무위반", False),
                                       ("건명", "건명은", False)])
def test_compound_head(w, text, ok):
    assert fix_resolve._compound_head(w, text) is ok  # noqa: SLF001


# ---- 자료 목록: 진술서 밖의 서류·증거 이름 뒤 이음말도 자료를 나눈다(받침에 맞는 이음말만) ----
@pytest.mark.parametrize("text,names", [
    ("군사경찰 수사개시통보서랑 피해자 B 확인서 두 개", ["군사경찰 수사개시통보서", "피해자 B 확인서"]),
    ("근무일지와 CCTV 캡처본이랑 진술서", ["근무일지", "CCTV 캡처본", "진술서"]),
    ("CCTV 영상과 당직 근무일지", ["CCTV 영상", "당직 근무일지"]),
    ("교육 자료와 사진", ["교육 자료", "사진"]),
    # 나누지 않는 말
    ("인사과와 협의한 공문", ["인사과와 협의한 공문"]),
    ("본부와 협조", ["본부와 협조"]),
    ("피해자 A 진술서 3건", ["피해자 A 진술서 3건"]),
    ("진술서, 진료기록, 근무일지 세 가지예요", ["진술서", "진료기록", "근무일지"]),
])
def test_material_entries_doc_joiner(text, names):
    assert [n for n, _d in engine_slots.material_entries(text)] == names
