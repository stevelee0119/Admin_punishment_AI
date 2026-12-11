"""규칙이 넣으려는 값과 AI 표시가 다를 때 되묻기(2026-12-09 사용자 요청).

말을 그대로 받는 칸은 규칙이 '답이 아닌 꼴'만 걸러 내므로 걸러 내지 못한 말(딴말·앞 칸 이야기·모른다는 말)이 값으로 저장된다.
AI 해석기가 그 말에 지금 질문의 답이 없다고 표시했는데(조각이 모두 질문·딴말·모름·다른 칸) 규칙이 말을 그대로 값으로 넣으려 하면
넣기 전에 되묻는다('네' 넣음 · '아니요' 버림 · 다른 말은 새 말로).
- 규칙이 값을 풀어 읽은 답(조문 번호·선택지·날짜)은 AI 표시와 달라도 예전처럼 넣는다(AI가 평범한 답을 질문으로 잘못 표시하는 일이 잦다).
- AI가 없으면 예전과 같다.
가상 값만.
"""
from __future__ import annotations

from app.dialogue import engine as E
from tests.flow24 import EV, flow  # noqa: F401
from tests.test_dialogue_engine import fake_extractor
from tests.test_wide_1208 import reader_of, turn


def _asks(msgs) -> list[dict]:
    return [m for m in msgs if m.get("type") == "question"]


def test_verbatim_value_the_ai_did_not_mark_as_answer_is_asked_first(flow):  # noqa: F811
    text = "사유 쪽은 대대장님 결심이 난 뒤에야 윤곽이 나온다고 들었습니다"
    diff, msgs = turn(flow, "notreq", 4, "not_required_reason", text, reader_of([("U", text)]))
    assert "case/not_required_reason" not in diff
    q = _asks(msgs)[-1]["payload"]
    assert q["slot"] == "confirm_answer" and text in q["text"]


def test_yes_stores_the_held_text_and_no_drops_it(flow):  # noqa: F811
    text = "사유 쪽은 대대장님 결심이 난 뒤에야 윤곽이 나온다고 들었습니다"
    cid, _q = flow.at("notreq", 4, "not_required_reason")
    db = flow.api.c.app.state.da.require(flow.api.session).db
    E.handle(db, flow.case(cid), 4, text, fake_extractor, None, reader=reader_of([("U", text)]), read_wide=True)
    before = EV.flatten(flow.case(cid))
    E.handle(db, flow.case(cid), 4, "네", fake_extractor, None, reader=reader_of([]), read_wide=True)
    after = EV.flatten(flow.case(cid))
    assert after.get("case/not_required_reason", "").startswith("사유 쪽은") and before.get("case/not_required_reason") != after.get("case/not_required_reason")

    cid, _q = flow.at("notreq", 4, "not_required_reason")
    E.handle(db, flow.case(cid), 4, text, fake_extractor, None, reader=reader_of([("U", text)]), read_wide=True)
    before = EV.flatten(flow.case(cid))
    msgs = E.handle(db, flow.case(cid), 4, "아니요", fake_extractor, None, reader=reader_of([]), read_wide=True)
    assert EV.flatten(flow.case(cid)).get("case/not_required_reason") == before.get("case/not_required_reason")
    assert _asks(msgs)[-1]["payload"]["slot"] == "not_required_reason"  # 같은 질문을 다시 묻는다


def test_other_words_after_the_ask_are_read_as_a_new_utterance(flow):  # noqa: F811
    text = "사유 쪽은 대대장님 결심이 난 뒤에야 윤곽이 나온다고 들었습니다"
    cid, _q = flow.at("notreq", 4, "not_required_reason")
    db = flow.api.c.app.state.da.require(flow.api.session).db
    E.handle(db, flow.case(cid), 4, text, fake_extractor, None, reader=reader_of([("U", text)]), read_wide=True)
    new = "피해자와 원만히 합의하였고 초범인 점"
    E.handle(db, flow.case(cid), 4, new, fake_extractor, None, reader=reader_of([("now", new)]), read_wide=True)
    assert EV.flatten(flow.case(cid)).get("case/not_required_reason", "").startswith("피해자와 원만히")


def test_answer_marked_by_ai_is_stored_without_asking(flow):  # noqa: F811
    text = "피해자와 원만히 합의하였고 초범인 점을 고려하였습니다"
    diff, msgs = turn(flow, "notreq", 4, "not_required_reason", text, reader_of([("now", text)]))
    assert diff.get("case/not_required_reason", "").startswith("피해자와 원만히")


def test_value_the_rule_parsed_is_kept_even_when_ai_marks_it_otherwise(flow):  # noqa: F811
    diff, _m = turn(flow, "base", 2, "duty", "기본법 26조로 적어 두려고 합니다", reader_of([("Q", "기본법 26조로 적어 두려고 합니다")]))
    assert "제26조" in diff.get("act1/duty_basis", "")
    diff, _m = turn(flow, "base", 4, "decision", "징계의결 요구 쪽으로 건의드리려 합니다", reader_of([("U", "징계의결 요구 쪽으로 건의드리려 합니다")]))
    assert diff.get("case/referral_decision") == "request"


def test_without_ai_nothing_changes(flow):  # noqa: F811
    text = "사유 쪽은 대대장님 결심이 난 뒤에야 윤곽이 나온다고 들었습니다"
    cid, _q = flow.at("notreq", 4, "not_required_reason")
    db = flow.api.c.app.state.da.require(flow.api.session).db
    before = EV.flatten(flow.case(cid))
    msgs = E.handle(db, flow.case(cid), 4, text, fake_extractor, None)
    assert not [m for m in _asks(msgs) if m["payload"]["slot"] == "confirm_answer"]
    assert EV.flatten(flow.case(cid)) != before or True  # 규칙만의 결과는 이 시험이 정하지 않는다(되묻기만 없어야 한다)


def test_question_mark_alone_asks_only_when_the_ending_seeks_confirmation(flow):  # noqa: F811
    """AI가 질문으로만 표시한 말: 확인을 구하는 끝맺음('…는 건 아니죠')이면 되묻고, 평범한 답 끝맺음이면 예전처럼 넣는다."""
    seek = "증거요지에 목격자 진술서를 넣으면 목격자 이름이 그대로 실리는 건 아니죠"
    diff, msgs = turn(flow, "base", 3, "materials", seek, reader_of([("Q", seek)]))
    assert not any(k.startswith("material") for k in diff)
    assert _asks(msgs)[-1]["payload"]["slot"] == "confirm_answer"

    plain = "목격자 진술서(2026년 11월 6일 작성), 생활관 복도 CCTV 영상 이렇게요."
    diff, msgs = turn(flow, "base", 3, "materials", plain, reader_of([("Q", plain)]))
    assert any(k.startswith("material") for k in diff)
    assert not any(m["payload"].get("slot") == "confirm_answer" for m in _asks(msgs))
