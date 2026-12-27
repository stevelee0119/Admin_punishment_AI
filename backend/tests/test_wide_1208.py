"""AI가 규칙에 더해 읽는 방식('wide', 2026-12-08 'AI 적극 활용' 구조 변경).

- 겉모양이 뚜렷이 단순한 답(짧은 긍정·부정, 번호 고르기, 낱말 하나)만 AI 없이 규칙으로 읽고, 그 밖의 말은 AI 해석기도 함께 읽는다.
- AI는 규칙을 대신하지 않는다: 주제어 규칙·고쳐 말하기 규칙이 먼저 읽고, AI는 규칙이 읽지 못한 것을 더한다.
- 새 표시 'U'(지금 질문에 대해 아직 모름·미정): 지금 질문의 규칙이 값을 읽지 못하고 모른다는 꼴이 확인되면 '모름',
  꼴이 확인되지 않으면 저장하지 않고 기다린다.
- 새 자리 'prev'(앞에서 이미 답한 질문): 고쳐 말하는 표지가 있고 그 질문의 규칙이 읽을 때만 고친다.
가상 값만. 실제 모델 품질은 scripts/eval_dialogue.py --interpret wide 로 잰다.
"""
from __future__ import annotations

import pytest

from app.dialogue import engine as E
from app.dialogue import interpret as R
from app.dialogue import engine_interp
from app.dialogue import targets as targets_mod
from tests.flow24 import EV, flow  # noqa: F401
from tests.test_dialogue_engine import fake_extractor
from tests.test_interpret_1206 import mode, ref_of  # noqa: F401


def reader_of(spec):
    """spec: [(자리, 구절)] — 'Q'·'X'·'U'·'now' 또는 (종류, 이름표 일부) 꼴의 자리."""
    calls = []

    def f(text, targets, turns):
        calls.append(targets)
        parts = []
        for to, quote in spec:
            if to in ("Q", "X", "U"):
                no = to
            elif to == "now":
                no = next((ref_of(t, targets) for t in targets if t.kind == "now"), None)
            else:
                kind, lab = to
                no = next((ref_of(t, targets) for t in targets if t.kind == kind and lab in t.label), None)
            if no:
                parts.append({"to": no, "quote": quote})
        return R.parse({"parts": parts, "keywords": []}, text, targets)
    f.calls = calls
    return f


def turn(flow, variant, step, slot, text, reader, wide=True):  # noqa: F811
    cid, _q = flow.at(variant, step, slot)
    db = flow.api.c.app.state.da.require(flow.api.session).db
    before = EV.flatten(flow.case(cid))
    msgs = E.handle(db, flow.case(cid), step, text, fake_extractor, None, reader=reader, read_wide=wide)
    after = EV.flatten(flow.case(cid))
    return {k: v for k, v in after.items() if before.get(k) != v}, msgs


def test_plain_answers_skip_the_reader():
    assert engine_interp._plain_answer("네") and engine_interp._plain_answer("아니요") and engine_interp._plain_answer("1번이요") and engine_interp._plain_answer("징계의결요구")
    assert not engine_interp._plain_answer("1번이요. 그런데 건명은 아직 못 정했습니다")
    assert not engine_interp._plain_answer("과장님 보고 드린 뒤에 정하겠습니다")


def test_parse_accepts_unknown_mark():
    ts = [targets_mod.Target(1, "now", "무엇을 건의할까요?", "decision")]
    rd = R.parse({"parts": [{"to": "U", "quote": "아직 결정을 못 했습니다"}]}, "아직 결정을 못 했습니다. 보고 뒤에 정하겠습니다", ts)
    assert rd and [p.to for p in rd.unknowns] == ["U"] and R.only_unknown(rd)


def test_wide_calls_reader_for_non_simple_answers_only(flow, mode):  # noqa: F811
    """단순한 답은 AI 없이. 단순하지 않은 말은 AI도 읽는다 — 다만 형태소 사전 판단(2026-12-25)이 있으면
    진술로 끝나고 규칙이 선택지를 읽어 낸 말은 AI를 부르지 않는다(저장 결과는 같다)."""
    rd = reader_of([])
    turn(flow, "base", 4, "decision", "징계의결요구", rd)
    assert not rd.calls
    diff, _m = turn(flow, "base", 4, "decision", "징계의결요구로 건의하려고 하는데 중대장님과 얘기 끝났습니다", rd)
    assert len(rd.calls) == (0 if mode == "morph" else 1)
    assert diff.get("case/referral_decision") == "request"
    rd3 = reader_of([])
    turn(flow, "base", 4, "decision", "징계의결요구로 건의하려는데 이렇게 해도 되는 건지 모르겠네요", rd3)
    assert len(rd3.calls) == 1  # 진술로 끝나지 않은 말은 어느 구성에서도 AI가 읽는다


def test_unknown_mark_with_unknown_form_stores_unknown(flow):  # noqa: F811
    text = "아직 조문을 못 골랐습니다. 감찰 쪽 의견을 받아야 해서 지금은 모르겠어요"
    diff, _m = turn(flow, "base", 2, "duty", text, reader_of([("U", text)]))
    assert diff.get("act1/duty_basis") == "<모름>"


def test_unknown_mark_without_unknown_form_is_held_not_stored(flow):  # noqa: F811
    text = "어떤 자료를 넣을지는 조사 끝나고 정할게요."
    diff, msgs = turn(flow, "base", 3, "materials", text, reader_of([("U", text)]))
    assert not diff
    q = EV._last_question(msgs)  # noqa: SLF001
    assert q and q["slot"] == "materials"


def test_unknown_mark_does_not_override_a_value_the_rule_reads(flow):  # noqa: F811
    text = "징계의결요구로 건의하겠습니다"
    diff, _m = turn(flow, "base", 4, "decision", text, reader_of([("U", text)]))
    assert diff.get("case/referral_decision") == "request"


def test_prev_targets_are_listed_only_when_the_utterance_corrects_something(flow):  # noqa: F811
    """앞서 답한 질문 자리는 고쳐 말하는 표지가 있을 때만 칸 목록에 넣는다(표지가 없으면 코드가 그 조각을 받지 않는다)."""
    rd = reader_of([])
    turn(flow, "base", 2, "charge", "건명은 1번이고요, 의무 조항은 아까 고른 26조 말고 제27조 제1항 제4호로 다시 바꿔 주세요. 인사과에서 그렇게 하라네요.", rd)
    prev = [t for t in rd.calls[0] if t.kind == "prev"]
    assert any("의무" in t.label for t in prev) and all(t.hint for t in prev)
    rd2 = reader_of([])
    turn(flow, "base", 2, "charge", "건명은 1번이고요, 인사과에서 그렇게 하라네요", rd2)
    # 고쳐 말하는 표지가 없는 진술: 형태소 사전 판단이 있으면 AI를 부르지 않고, 불러도 앞 질문 자리는 목록에 없다
    assert not [t for c in rd2.calls for t in c if t.kind == "prev"]


def test_prev_targets_are_not_listed_without_a_cue_when_ai_is_called(flow, monkeypatch):  # noqa: F811
    from app.dialogue import morph as MO  # noqa: PLC0415
    monkeypatch.setattr(MO, "_OFF", True)  # 분석기가 없는 구성: 이 말에도 AI를 부른다
    rd2 = reader_of([])
    turn(flow, "base", 2, "charge", "건명은 1번이고요, 인사과에서 그렇게 하라네요", rd2)
    assert rd2.calls and not [t for t in rd2.calls[0] if t.kind == "prev"]


def test_parse_keeps_a_lone_unknown_mark_whose_quote_is_not_verbatim():
    ts = [targets_mod.Target(1, "now", "무엇을 건의할까요?", "decision")]
    text = "아직 결정을 못 했습니다. 보고 뒤에 정하겠습니다"
    rd = R.parse({"parts": [{"to": "U", "quote": "아직 결정 못함"}]}, text, ts)
    assert rd and R.only_unknown(rd) and rd.parts[0].quote == text
    # 칸 번호 표시는 예전처럼 원문에 없는 구절이면 버린다
    assert not R.parse({"parts": [{"to": "1", "quote": "징계의결요구"}]}, text, ts).parts


def test_blank_reading_behaves_like_no_ai(flow):  # noqa: F811
    """넓게 읽기로 부른 AI가 쓸 조각을 내지 못하면 AI가 없을 때와 같은 결과여야 한다(되묻기로 빠지지 않는다)."""
    for step, slot, text in [(4, "decision", "징계의결요구로 건의하려고 하는데 중대장님과 얘기 끝났습니다"),
                             (3, "materials", "피해자 A 진술서랑 CCTV 영상 넣는 걸로 해"),
                             (2, "charge", "2번으로 하는 게 맞다고 봐")]:
        a, _m = turn(flow, "base", step, slot, text, None, wide=False)
        b, _m = turn(flow, "base", step, slot, text, reader_of([]), wide=True)
        assert a == b, (text, a, b)


def test_unplaced_remainder_stays_with_the_current_question(flow):  # noqa: F811
    """답으로 표시한 부분 밖의 말을 어느 자리에도 넣지 못하면 통째로 지금 질문의 규칙이 읽는다(AI가 없을 때보다 덜 읽지 않게)."""
    text = "둘 다 같은 날 받았대요. 2026년 11월 6일이요"
    a, _m = turn(flow, "base", 3, "material_dates", text, None, wide=False)
    spec = [("now", "2026년 11월 6일"), (("next", ""), "2026년 11월 6일")]
    b, _m = turn(flow, "base", 3, "material_dates", text, reader_of(spec), wide=True)
    assert a and a == b


def test_unknown_mark_does_not_drop_a_value_said_in_another_sentence(flow):  # noqa: F811
    """값을 말한 문장과 '나머지는 나중에 정하겠다'는 문장이 함께 있으면, AI가 통째로 '모름'이라 해도 규칙이 읽는 값은 남는다."""
    text = "피해자 A 진술서는 넣겠습니다. 나머지는 조사 끝나고 정할게요."
    a, _m = turn(flow, "base", 3, "materials", text, None, wide=False)
    b, _m = turn(flow, "base", 3, "materials", text, reader_of([("U", text)]), wide=True)
    assert a == b and any("진술서" in str(v) for v in b.values())


def test_prev_piece_fixes_an_earlier_answer_only_with_a_correction_cue(flow):  # noqa: F811
    text = "건명은 1번이고요, 의무 조항은 아까 고른 26조 말고 제27조 제1항 제4호로 다시 바꿔 주세요. 인사과에서 그렇게 하라네요."
    spec = [("now", "건명은 1번이고요"), (("prev", "의무"), "의무 조항은 아까 고른 26조 말고 제27조 제1항 제4호로 다시 바꿔 주세요")]
    diff, _m = turn(flow, "base", 2, "charge", text, reader_of(spec))
    assert "제27조" in (diff.get("act1/duty_basis") or "") and diff.get("act1/charge_category")
    # 고쳐 말하는 표지가 없으면 AI가 앞 질문으로 표시해도 고치지 않는다
    text2 = "건명은 1번이고요, 제27조 제1항 제4호가 맞다고 봅니다."
    diff2, _m = turn(flow, "base", 2, "charge", text2, reader_of([("now", "건명은 1번이고요"), (("prev", "의무"), "제27조 제1항 제4호가 맞다고 봅니다")]))
    assert "act1/duty_basis" not in diff2


def test_surcharge_aside_does_not_swallow_the_answer(flow):  # noqa: F811
    """답에 덧붙인 징계부가금 말은 그 문장만 떼어 고치고, 나머지는 지금 질문의 답으로 읽는다(AI 없이)."""
    diff, _m = turn(flow, "base", 2, "charge", "2번으로 할게요. 징계부가금은 해당 없는 건입니다.", None, wide=False)
    assert diff.get("act1/charge_category") == "품위유지의무위반(그 밖의 비행사실)"
    assert diff.get("case/surcharge_applicable") == "no"
    # 징계부가금만 말하면 예전처럼 그 값만 고치고 지금 질문을 다시 묻는다
    diff2, msgs = turn(flow, "base", 2, "charge", "징계부가금은 해당 없는 건입니다.", None, wide=False)
    assert diff2 == {"case/surcharge_applicable": "no"} and EV._last_question(msgs)["slot"] == "charge"  # noqa: SLF001


def test_unknown_mark_holds_a_decide_later_answer_even_if_the_rule_reads_a_value(flow):  # noqa: F811
    text = "어떤 자료를 넣을지는 조사 끝나고 정할게요."
    diff, _m = turn(flow, "base", 3, "materials", text, reader_of([("U", text)]))
    assert not diff
    # 모른다는 꼴이 함께 있으면 기다리지 않고 '모름'으로 적는다(규칙이 뒤 문장에서 값을 읽어도)
    text2 = "어떤 자료를 넣을지 아직 못 정했습니다. 조사 끝나고 정할게요."
    diff2, _m = turn(flow, "base", 3, "materials", text2, reader_of([("U", text2)]))
    assert not any(k.endswith("/name") for k in diff2)
    assert engine_interp._decides_later(text) and not engine_interp._decides_later("징계의결요구로 건의하겠습니다")


def test_without_reader_wide_changes_nothing(flow):  # noqa: F811
    text = "징계의결요구로 건의하겠습니다"
    a, _m = turn(flow, "base", 4, "decision", text, None, wide=True)
    b, _m = turn(flow, "base", 4, "decision", text, None, wide=False)
    assert a == b


def test_unconfirmed_unknown_mark_behaves_like_no_ai(flow):  # noqa: F811
    """AI가 값을 말한 답을 통째로 '모름'으로 표시했는데 모른다는 꼴이 없으면 AI가 없을 때와 같아야 한다
    (2026-12-08 회귀 평가 K3-043: 규칙은 자료 두 건을 읽는데 AI 표시 때문에 되물었다)."""
    text = "계좌 거래 내역, 한가상 상사 문답서 두 가지요."
    a, _m = turn(flow, "money", 3, "materials", text, None, wide=False)
    b, _m = turn(flow, "money", 3, "materials", text, reader_of([("U", text)]), wide=True)
    assert a and a == b


def test_old_placement_is_used_when_the_reading_places_nothing_else(flow):  # noqa: F811
    """넓게 읽기에서 해석기가 다른 칸 값을 얻지 못하면 예전 자리 고르기를 한 번 더 쓴다(예전 방식보다 덜 읽지 않게).
    2026-12-08 회귀 평가 D141: 처분일 질문에 전달 일시를 함께 말한 답 — 해석기는 통째로 지금 질문의 답으로만 표시했다."""
    from app.dialogue import place as P
    text = "2026년 12월 18일이고 같은 날 오전 9시에 처분서 직접 줬어요"
    lab = P.FIELDS["delivered_at"][0]
    placer = lambda t, q, keys: {"values": [{"field": lab, "quote": "같은 날 오전 9시"}]}  # noqa: E731
    cid, _q = flow.at("base", 8, "disposition_date")
    db = flow.api.c.app.state.da.require(flow.api.session).db

    def run(reader, wide):
        cid, _q = flow.at("base", 8, "disposition_date")
        before = EV.flatten(flow.case(cid))
        E.handle(db, flow.case(cid), 8, text, fake_extractor, None, placer=placer, reader=reader, read_wide=wide)
        after = EV.flatten(flow.case(cid))
        return {k: v for k, v in after.items() if before.get(k) != v}
    old = run(None, False)
    new = run(reader_of([("now", text), (("asked", ""), "2026년 12월 18일")]), True)
    assert old.get("case/delivered_at") and old == new


def test_same_date_in_date_slot_and_datetime_slot_keeps_only_the_datetime(flow):  # noqa: F811
    """날짜만 받는 칸에 시각까지 말한 답: AI가 같은 날짜를 지금 칸(날짜)과 다른 칸(일시)에 함께 고르면 일시 칸만 남긴다
    (2026-12-05 규칙 place._drop_shadowed — 해석기 길에서도 같아야 한다). 2026-12-08 회귀 평가 U-26: 해석기 길은 두 칸에 다 넣었다."""
    from app.dialogue import place as P
    text = "2026년 12월 15일 9시에 직접 줬어요"
    d, dt = P.FIELDS["disposition_date"][0], P.FIELDS["delivered_at"][0]
    placer = lambda t, q, keys: {"values": [{"field": d, "quote": "2026년 12월 15일"}, {"field": dt, "quote": "2026년 12월 15일 9시"}]}  # noqa: E731
    db = flow.api.c.app.state.da.require(flow.api.session).db

    def run(reader, wide):
        cid, _q = flow.at("base", 8, "disposition_date")
        before = EV.flatten(flow.case(cid))
        E.handle(db, flow.case(cid), 8, text, fake_extractor, None, placer=placer, reader=reader, read_wide=wide)
        after = EV.flatten(flow.case(cid))
        return {k: v for k, v in after.items() if before.get(k) != v}
    old = run(None, False)
    new = run(reader_of([("now", text), (("asked", ""), "2026년 12월 15일"), (("open", dt), "2026년 12월 15일 9시")]), True)
    assert old.get("case/delivered_at") and "case/disposition_date" not in old
    assert new == old


# ---- 의무·허용을 묻는 끝맺음('…여야 하나', '…어도 되나')은 AI가 답이라 표시해도 값으로 넣지 않는다 ----
@pytest.mark.parametrize("slot,said", [
    ("hearing_place", "시간은 평일 일과 중이어야 하나"),
    ("hearing_place", "출석 장소는 부대 안이어야 되나"),
    ("committee_name", "위원회 이름은 정식 명칭이어야 하나"),
    ("hearing_directions", "약도는 꼭 붙여야 하나"),
    ("hearing_place", "날짜는 주말이어도 되나요"),
    ("hearing_place", "회의실이 없으면 식당에서 열어도 될까"),
])
def test_obligation_question_endings_are_not_values_even_when_ai_says_answer(slot, said):
    from app.dialogue import place as P
    keep, bad = P.drop_misfits([{"path": f"/case/{slot}", "value": said}], True, said)
    assert keep == [] and bad and bad[0][2] == "question"


def test_answer_marked_endings_that_only_look_open_are_still_kept():
    from app.dialogue import place as P
    said = "정문에서 왼쪽 건물 2층으로 오시면 돼요"
    keep, _bad = P.drop_misfits([{"path": "/case/hearing_directions", "value": said}], True, said)
    assert keep


@pytest.mark.parametrize("slot,value,said", [
    ("hearing_place", "부대 안", "출석 장소는 부대 안이어야 되나"),
    ("hearing_place", "부대 안이어야 되나", "출석 장소는 부대 안이어야 되나"),
    ("committee_name", "연대 징계위원회", "연대 징계위원회로 해도 될까요"),
])
def test_value_taken_from_a_clause_that_ends_as_a_question_is_dropped(slot, value, said):
    from app.dialogue import place as P
    for answered in (False, True):
        keep, bad = P.drop_misfits([{"path": f"/case/{slot}", "value": value}], answered, said)
        assert keep == [] and bad[0][2] == "question"


def test_value_from_a_plain_clause_is_kept_when_another_clause_asks():
    from app.dialogue import place as P
    said = "장소는 대대 본부 회의실이에요, 시간은 일과 중이어야 하나"
    keep, _ = P.drop_misfits([{"path": "/case/hearing_place", "value": "대대 본부 회의실"}], False, said)
    assert keep


def test_ai_placement_of_a_value_from_a_question_clause_is_not_stored():
    from app.dialogue import place as P
    raw = {"values": [{"field": "위원회 장소", "quote": "부대 안"}]}
    assert P.verify(raw, "출석 장소는 부대 안이어야 되나", ["hearing_place"]).items == []
    assert P.verify(raw, "장소는 어디든 부대 안이면 되는 건가요?", ["hearing_place"]).items == []
    ok = P.verify({"values": [{"field": "위원회 장소", "quote": "대대 본부 회의실"}]}, "대대 본부 회의실에서 엽니다", ["hearing_place"])
    assert ok.items == [("hearing_place", "대대 본부 회의실")]


@pytest.mark.parametrize("text", ["장소는 실내여야 되나", "장소는 꼭 회의실이어야 하나"])
def test_label_statement_that_ends_as_a_question_is_not_stored(flow, text):  # noqa: F811
    """'장소는 …여야 되나'는 '항목은 값' 꼴이 아니라 묻는 말이다. AI가 다른 칸 조각으로 표시해도 넣지 않는다(AI가 없을 때와 같게)."""
    from app.dialogue import place as P
    db = flow.api.c.app.state.da.require(flow.api.session).db
    for reader in (None, reader_of([(("asked", P.FIELDS["hearing_datetime"][0]), text)])):
        cid, _q = flow.at("base", 5, "hearing")
        before = EV.flatten(flow.case(cid))
        E.handle(db, flow.case(cid), 5, text, fake_extractor, None, placer=lambda t, q, keys: {}, reader=reader, read_wide=reader is not None)
        assert EV.flatten(flow.case(cid)) == before
