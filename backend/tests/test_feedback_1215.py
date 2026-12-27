"""2026-12-15 사용자 점검·외부 감사 재현 결함(규칙만, 가상 데이터)."""
from __future__ import annotations

import pytest

from tests.flow24 import flow  # noqa: F401


@pytest.mark.parametrize("text,pos", [
    ("육군본부 인사참모부 인사기획과 인성/리더십장교 중령 이진석", "인성/리더십장교"),
    ("육군본부 인사참모부 인사기획과 인성·리더십장교 중령 이진석", "인성·리더십장교"),
    ("법무실 징계/행정심판과장 중령 김가상이에요", "징계/행정심판과장"),
])
def test_position_joined_with_slash_is_one_position(flow, text, pos):  # noqa: F811
    """직책 이름 속 '/'·'·'로 이은 말은 한 직책이다('리더십장교'만 읽히던 결함)."""
    t = flow.turn("base", 1, "subject", text)
    assert t.diff["subject/position"] == pos
    assert t.diff["subject/rank"] == "중령"


def test_position_answer_with_slash(flow):  # noqa: F811
    t = flow.turn("base", 1, "position", "인성/리더십장교예요")
    assert t.diff["subject/position"] == "인성/리더십장교"


# ---- 외부 감사(2026-12-15) 재현 결함: AI 자리 고르기 값도 규칙 경로와 같은 모양으로 ----
from app.dialogue import engine as E  # noqa: E402
from app.dialogue import place as P  # noqa: E402
from app.dialogue import engine_public  # noqa: E402
from app.dialogue import engine_text  # noqa: E402
from app.dialogue import turn_send  # noqa: E402


def _pick(field: str, quote: str, said: str, key: str):
    return P.verify({"values": [{"field": field, "quote": quote}]}, said, [key]).items


@pytest.mark.parametrize("field,quote,said,key,want", [
    ("명령 통보처", "인사계로 통보해요", "인사계로 통보해요", "recipient_order", "인사계"),
    ("명령 통보처", "인사계", "인사계요.", "recipient_order", "인사계"),
    ("결과보고 받는 곳", "직근 상급부대인 연대 법무실", "직근 상급부대인 연대 법무실로 결과보고서를 올려야 되거든요", "recipient_report", "직근 상급부대인 연대 법무실"),
    ("결과 요약", "집행 의뢰까지 마쳤고 피해자 통보도 끝냈어요", "집행 의뢰까지 마쳤고 피해자 통보도 끝냈어요", "result_summary",
     "집행 의뢰까지 마쳤고 피해자 통보도 끝냈음"),
    ("혐의사실 인정 여부", "변명 없이 전부 사실대로 받아들였어요", "변명 없이 전부 사실대로 받아들였어요", "fact_admission",
     "징계심의대상자는 변명 없이 전부 사실대로 받아들였음."),
    ("출석·진술 상황", "대상자 혼자 들어와서 직접 소명했어요", "대상자 혼자 들어와서 직접 소명했어요", "participation",
     "대상자 혼자 들어와서 직접 소명했음"),
])
def test_ai_placed_value_gets_rule_shape(field, quote, said, key, want):
    assert _pick(field, quote, said, key) == [(key, want)]


def test_ai_does_not_take_a_procedure_as_report_recipient():
    """남은 절차 답의 '군기교육대 입교'는 결과보고 받는 곳이 아니다(원문에서 받는 곳으로 쓰이지 않음)."""
    said = "다음 주 월요일에 군기교육대 입교시키는 거랑 상급부대 보고만 남아 있거든요"
    assert _pick("결과보고 받는 곳", "군기교육대 입교", said, "recipient_report") == []


@pytest.mark.parametrize("text,want", [
    ("피해자 통보도 끝냈어요", "피해자 통보도 끝냈음"), ("집행 의뢰까지 마쳤어요", "집행 의뢰까지 마쳤음"),
    ("전화로 먼저 알렸습니다", "전화로 먼저 알렸음"), ("보고만 남았어요", "보고만 남았음"), ("인사계로 통보해요", "인사계로 통보함"),
])
def test_formal_past_endings(text, want):
    assert engine_text.formal(text) == want


@pytest.mark.parametrize("text,want", [
    ("정문으로 들어와서 2층 소회의실로 오시면 되거든요", "정문으로 들어와서 2층 소회의실로 오시면 됨"),
    ("본관 2층이거든요", "본관 2층"), ("본관 2층이에요", "본관 2층"),
])
def test_directions_remark_endings(text, want):
    from app.dialogue import late as L
    assert L.shape("hearing_directions", text) == want


def test_record_split_with_left_out_clause_is_refused():
    said = ("위원장이 왜 때렸냐고 물으니까 순간 감정을 못 참았다고 답했고요, 최후 진술에서는 피해자한테 진심으로 미안하다고 했으며, "
            "위원회에서는 초범이고 합의한 점을 참작하자는 논의가 있었거든요")
    two = ["위원장이 왜 때렸냐고 물으니까 순간 감정을 못 참았다고 답했고요", "최후 진술에서는 피해자한테 진심으로 미안하다고 했으며"]
    assert engine_public._left_out(said, two)
    assert not engine_public._left_out(said, two + ["위원회에서는 초범이고 합의한 점을 참작하자는 논의가 있었거든요"])


def test_rule_path_result_summary_uses_same_shape(flow):  # noqa: F811
    t = flow.turn("base", 10, "result_summary", "군기교육 10일 처분 내려서 집행 의뢰까지 마쳤고 피해자 통보도 끝냈어요")
    assert t.diff["case/result_summary"] == "군기교육 10일 처분 내려서 집행 의뢰까지 마쳤고 피해자 통보도 끝냈음"


def test_step4_end_repolishes_stale_polish(flow):  # noqa: F811
    """1단계에서 AI가 다듬은 문장은 사실이 바뀌면 쓰이지 않는다(polished_from ≠ 지금 규칙 문장). 4단계 마무리 때 그런 일만 다시 다듬는다
    (외부 감사 P1: AI가 고친 '달라진 점'이 다듬은 글에 반영되지 않아 규칙 문장으로 돌아감). 다듬은 적 없는 일은 다시 부르지 않는다."""
    from app.dialogue import apply as A
    from app.services import allegation as AL
    from tests.test_dialogue_engine import fake_extractor
    cid, _q = flow.at("base", 4, "decision")
    db = flow.api.c.app.state.da.require(flow.api.session).db
    case = flow.case(cid)
    act = case["acts"][0]
    rule = AL.rule_sentence(case, act)
    old = rule.replace("2생활관에서", "1생활관에서")  # 예전 사실로 다듬은 글(사실이 바뀌어 쓰이지 않음)
    note = turn_send._msg(db, case, 4, "assistant", "notice", {"text": "시험 준비"}, None)
    A.apply_values(db, case, [engine_text._it(f"/acts/{act['id']}/polished", old.replace("1생활관에서", "1생활관 안에서")),
                              engine_text._it(f"/acts/{act['id']}/polished_from", old)], note["id"])
    calls = []

    def polisher(s):
        calls.append(s)
        return s.replace("2생활관에서", "2생활관 안에서")

    for ans in ("징계의결요구로 건의할게요.", "해당하는 거 없어요. 형사처벌이나 변상도 없어요.", "없어요."):
        E.handle(db, flow.case(cid), 4, ans, fake_extractor, None, polisher=polisher)
    after = flow.case(cid)
    assert len(calls) == 1 and calls[0] == rule
    assert "2생활관 안에서" in AL.compose_act(after, after["acts"][0])


def test_step4_end_does_not_call_ai_without_stale_polish(flow):  # noqa: F811
    from tests.test_dialogue_engine import fake_extractor
    cid, _q = flow.at("base", 4, "decision")
    db = flow.api.c.app.state.da.require(flow.api.session).db
    calls = []
    for ans in ("징계의결요구로 건의할게요.", "해당하는 거 없어요. 형사처벌이나 변상도 없어요.", "없어요."):
        E.handle(db, flow.case(cid), 4, ans, fake_extractor, None, polisher=lambda s: calls.append(s) or s)
    assert calls == []
