"""Antigravity 커밋 91b21f2(improve/ai-rule-exception-polish)에서 검증 뒤 받아들인 부분의 시험(2026-12-14).
원래 시험 파일 test_ai_exception_polish_1214.py 중 받아들인 동작만 옮겼다. 받아들이지 않은 것(가정 질문의 서술 끝맺음 확장,
서수 고르기 규칙, 2~10단계 서술 AI 다시 쓰기, 문장 정리 새 낱말 한도 완화, 4단계 재정리)은 기록 문서에 까닭을 적었다."""
from __future__ import annotations

from app.dialogue import late as L, place as P, questions as QS, style as ST
from app.dialogue import engine_text
from app.dialogue.questions import step2
from app.dialogue import read_base


def test_colloquial_tail_endings_are_record_style():
    assert ST.bare_predicate("서면경고로 충분하다고 봤거든요", "함") == "서면경고로 충분하다고 봤거든요"
    assert ST.bare_predicate("도박 자금으로 다 써버렸거든요", "하였다") == "도박 자금으로 다 써버렸거든요"
    assert engine_text.formal("서면경고로 충분하다고 봤거든요") == "서면경고로 충분하다고 봤음"
    assert engine_text.formal("소속 중대장 입회하에 전달했거든요") == "소속 중대장 입회하에 전달했음"
    assert engine_text.formal("오시면 되거든요") == "오시면 됨"
    assert engine_text.formal("다시는 안 그러겠다고 하더라고요") == "다시는 안 그러겠다고 함"
    assert engine_text.clean("오시면 되거든요") == "오시면 되거든요"
    assert engine_text.record_sentence("선처해 달라고 했거든요", "징계심의대상자") == "징계심의대상자는 선처해 달라고 함."


def test_reported_question_and_leading_filler_are_not_misfits():
    assert P.why_not("main_qa", "위원장이 왜 때렸냐고 물으니까 순간 감정을 못 참았다고 답함.") is None
    assert P.why_not("result_summary", "음 군기교육 10일 처분 내려서 집행 의뢰까지 마쳤고 피해자 통보도 끝냈음") is None
    assert P.why_not("result_summary", "음 글쎄요") == "chatter"


def test_acting_authority_title():
    assert P.why_not("authority_title", "정비대대장 직무대리") is None
    assert L.committee_parts("제3보병대대 징계위원회고 정비대대장 직무대리가 징계권자예요") == ("제3보병대대 징계위원회", "정비대대장 직무대리")


def test_ai_confirmed_statement_value_is_kept():
    kept, bad = P.drop_misfits([{"path": "/case/fact_admission", "value": "모든 경위를 순순히 시인함"}], answered=True)
    assert len(kept) == 1 and not bad
    kept, bad = P.drop_misfits([{"path": "/case/participation", "value": "대상자 혼자 들어와서 직접 소명했음"}], answered=True)
    assert len(kept) == 1 and not bad


def test_record_is_split_at_field_labels():
    case = {"case_fields": {}, "subject": {}, "members": [], "acts": []}
    text = ("위원장이 왜 때렸냐고 물으니까 순간 감정을 못 참았다고 답했고요, 최후 진술에서는 피해자에게 미안하고 깊이 반성한다고 했으며, "
            "위원회 논의에서는 초범이고 합의한 점을 참작하자는 의견이 있었거든요")
    items, _c, _f, flags = QS.answer("record", None, case, text, {})
    by = {it["path"]: it["value"] for it in items}
    assert "record" in flags
    assert by["/case/main_qa"] == "위원장이 왜 때렸냐고 물으니까 순간 감정을 못 참았다고 답함."
    assert by["/case/final_statement"].startswith("최후 진술에서는 피해자에게")
    assert by["/case/deliberation"].endswith("의견이 있었음.")
    # 이름표가 없으면 예전처럼 주요 문답
    items, *_ = QS.answer("record", None, case, "술을 마셔서 기억이 안 난다고 답했어요.", {})
    assert [(i["path"], i["value"]) for i in items] == [("/case/main_qa", "술을 마셔서 기억이 안 난다고 답함.")]


def test_question_with_hypothesis_and_existence_ending_stays_question():
    """받아들이지 않은 변경의 회귀 고정: 물음표 없이 '만약 …면 … 있어요'로 묻는 말은 질문(사건 정보를 바꾸지 않음)."""
    for t in ("만약 출석을 안 하면 불이익이 있어요", "만약 위원이 3명 미만이면 의결이 무효예요"):
        assert read_base._split_question(t)[0] is not None, t


def test_ordinal_referring_to_act_or_material_is_not_a_pick():
    """받아들이지 않은 변경의 회귀 고정: 일·자료를 가리키는 서수는 추천 번호가 아니다(서수 고르기는 AI가 고르고 코드가 검증)."""
    for t in ("두 번째는 근무지 이탈이에요", "두 번째 진술서는 12월 3일에 썼어요", "두 번째도 같은 걸로 해 주세요"):
        assert step2._picks(t) == set(), t
