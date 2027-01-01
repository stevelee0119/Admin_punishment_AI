"""말 해석기(P3, 2026-12-06): 의도 판별·사건 정보 고르기·자리 고르기를 AI 호출 한 번으로.

- AI는 말을 조각으로 나눠 '몇 번 자리 / Q(프로그램에 묻는 말) / X(딴말)'만 표시한다. 조각은 원문 그대로여야 한다.
- 값의 해석·검증·저장 여부는 코드가 정한다: 지금 질문의 답은 그 질문의 규칙으로, 다른 빈 칸은 place.verify·sift(근거),
  곧 물을 질문은 그 질문의 규칙으로, 이미 입력된 값은 고쳐 말하는 표지와 이름표 낱말이 있을 때만.
- 해석기가 없으면(reader=None) 예전 동작 그대로. 해석기가 실패하면(None) 저장하지 않는 쪽으로.
가상 값만. 실제 모델 품질은 scripts/probe_interpret.py·eval_dialogue.py로 잰다.
"""
from __future__ import annotations

import pytest

from app.dialogue import copy as C
from app.dialogue import engine as E
from app.dialogue import interpret as R
from app.dialogue import morph as MO
from app.dialogue import cells
from app.dialogue import engine_base
from app.dialogue import engine_interp
from app.dialogue import turn_send
from app.dialogue import targets as targets_mod
from tests.test_dialogue_engine import _case, _db, fake_extractor
from tests.test_dialogue_review import _new
from tests.test_dialogue_s5_10 import cf, q, start


def ref_of(t, targets) -> str:
    """AI가 칸을 가리키는 글: 명칭 지시문(2026-12-25 v8 요소 n)이면 칸 이름, 아니면 번호."""
    return R.names_of(targets)[t.no] if MO.on("n") else str(t.no)


@pytest.fixture
def numbered(monkeypatch):
    """번호로 칸을 가리키는 지시문 형식(명칭 지시문을 끈 구성)으로 시험한다. 이름 형식은 test_morph_1225.py."""
    monkeypatch.setattr(MO, "_ONLY", {"k", "q", "g"})


@pytest.fixture(params=["morph", "no_morph"])
def mode(request, monkeypatch):
    """형태소 요소를 켠 구성(기본, 2026-12-25 채택)과 끈 구성(분석기가 없을 때와 같음) 둘 다에서 시험한다."""
    if request.param == "no_morph":
        monkeypatch.setattr(MO, "_OFF", True)
    return request.param


def fake_reader(spec, fail=False):
    """spec: [(자리, 구절)] — 자리는 'Q'·'X'·'now'(지금 질문) 또는 칸 이름의 일부."""
    calls = []

    def f(text, targets, turns):
        calls.append({"text": text, "targets": targets, "turns": turns})
        if fail:
            return None
        parts = []
        for to, quote in spec:
            if to in ("Q", "X"):
                no = to
            elif to == "now":
                no = next((ref_of(t, targets) for t in targets if t.kind == "now"), None)
            else:
                no = next((ref_of(t, targets) for t in targets if to in t.label and t.kind != "now"), None)
            if no:
                parts.append({"to": no, "quote": quote})
        return R.parse({"parts": parts, "keywords": []}, text, targets)
    f.calls = calls
    return f


def say(api, c, text, step, reader=None, read_all=False):
    return E.handle(_db(api), _case(api, c), step, text, fake_extractor, None, reader=reader, read_all=read_all)


def notices(m):
    return [x["payload"]["text"] for x in m if x["type"] == "notice"]


# ---- 출력 검사(parse) ----
def _targets():
    return [targets_mod.Target(1, "now", "언제 요구했나요?", "referral_date"), targets_mod.Target(2, "open", "위원회 장소", "hearing_place"),
            targets_mod.Target(3, "filled", "징계권자 직위", "authority_title", "현재 값: 대대장")]


def test_parse_keeps_only_verbatim_quotes_and_listed_targets(numbered):
    text = "2026년 12월 1일에 요구했고 장소는 본부 회의실이에요"
    raw = {"parts": [{"to": "1", "quote": "2026년 12월 1일에 요구했고"}, {"to": "2", "quote": "본부 회의실"},
                     {"to": "2", "quote": "대회의실"},            # 원문에 없는 구절
                     {"to": "9", "quote": "본부 회의실"},          # 목록에 없는 번호
                     {"to": "Q", "quote": "장소는"}, {"to": "x", "quote": "요구했고"}],
           "keywords": ["요구", "없는말"]}
    rd = R.parse(raw, text, _targets())
    assert [(p.to, p.quote) for p in rd.parts] == [("1", "2026년 12월 1일에 요구했고"), ("2", "본부 회의실"), ("Q", "장소는"), ("X", "요구했고")]
    assert [p.target.kind for p in rd.answers] == ["now"] and [p.target.key for p in rd.others] == ["hearing_place"]
    assert rd.keywords == ["요구"]
    assert R.parse({"parts": "x"}, text, _targets()) is None and R.parse("x", text, _targets()) is None


def test_parse_allows_spacing_difference_only(numbered):
    rd = R.parse({"parts": [{"to": "2", "quote": "본부회의실"}]}, "장소는 본부 회의실이에요", _targets())
    assert rd.parts[0].quote == "본부 회의실"  # 말에 적힌 그대로


def test_route_and_placement_shapes(numbered):
    text = "2026년 12월 1일에 요구했고 장소는 본부 회의실이에요"
    rd = R.parse({"parts": [{"to": "1", "quote": "2026년 12월 1일에 요구했고"}, {"to": "2", "quote": "본부 회의실"}]}, text, _targets())
    r = R.route_of(rd, ["소속"])
    assert r.intent == "answer" and r.values == [("위원회 장소", "본부 회의실")]
    assert R.raw_placement(rd) == {"values": [{"field": "위원회 장소", "quote": "본부 회의실"}]}
    assert R.route_of(R.Reading(), ["소속"]) is None and R.route_of(None, ["소속"]) is None
    only_x = R.parse({"parts": [{"to": "X", "quote": "장소는"}]}, text, _targets())
    assert R.only_chat(only_x) and R.route_of(only_x, []) is None
    assert R.in_order(["본부 회의실", "2026년 12월 1일"], text) == "2026년 12월 1일 본부 회의실"


# ---- 이 턴의 자리 목록 ----
def test_targets_come_from_existing_tables(api, numbered):
    c = start(api, 5)
    case = _case(api, c)
    st = engine_base._state(_db(api), c["id"], 5)  # noqa: SLF001
    cur = turn_send._current(case, 5, st)  # noqa: SLF001
    ts = targets_mod.targets_for(case, 5, st, cur)
    assert ts[0].kind == "now" and ts[0].key == cur.slot == "committee"
    asked = {t.key for t in ts if t.kind == "asked"}
    opens = {t.key for t in ts if t.kind == "open"}
    assert asked == {"committee_name", "authority_title"} and "referral_date" in opens and "hearing_place" in opens
    assert [t.no for t in ts] == list(range(1, len(ts) + 1))
    user = R.build_user("말", ts)
    assert user.index("[칸 목록]") < user.index("[담당자의 말]") and "(지금 질문)" in user


def test_upcoming_does_not_touch_case(api):
    c = _new(api, subject=False)
    case = _case(api, c)
    st = engine_base._state(_db(api), c["id"], 1)  # noqa: SLF001
    cur = turn_send._current(case, 1, st)  # noqa: SLF001
    before = _case(api, c)["revision"]
    nxt = targets_mod.upcoming(case, 1, st, cur)
    assert nxt and all(isinstance(x, cells.Question) for x in nxt) and nxt[0].slot != cur.slot
    assert _case(api, c)["revision"] == before and engine_base._state(_db(api), c["id"], 1) == st  # noqa: SLF001


# ---- 엔진 연결 ----
def test_chatter_is_not_stored(api):
    c = start(api, 5)
    rev = _case(api, c)["revision"]
    rd = fake_reader([("X", "음 그 서류를 어디에 뒀더라")])
    m = say(api, c, "음 그 서류를 어디에 뒀더라", 5, rd, read_all=True)
    assert len(rd.calls) == 1 and _case(api, c)["revision"] == rev
    assert q(m)["slot"] == "committee" and q(m)["text"].startswith(C.HOLD)


def test_wait_request_is_never_stored_even_without_ai(api):
    """기다려 달라는 말은 어느 질문에서도 저장하지 않는다(규칙, AI 없이)."""
    from app.dialogue import place as P
    for t in ("잠깐만요", "ㅇㅋ 잠시만요", "서류 찾아보고 올게요", "과장님께 여쭤보고 오겠습니다", "확인해서 다시 올게요"):
        assert P.asks_wait(t), t
    for t in ("잠깐만요, 12월 1일이에요", "인사과로 보낼게요", "나중에 알려 드릴게요", "교육대로 올게요", "12월 3일에 다녀왔어요"):
        assert not P.asks_wait(t), t
    c = start(api, 5)
    rev = _case(api, c)["revision"]
    m = say(api, c, "담당자랑 통화하고 올게요", 5)
    assert _case(api, c)["revision"] == rev and q(m)["slot"] == "committee" and q(m)["text"].startswith(C.HOLD)
    c1 = _new(api)  # 1단계(행위 질문)
    rev1 = _case(api, c1)["revision"]
    m = say(api, c1, "ㅇㅋ 잠시만요", 1)
    assert _case(api, c1)["revision"] == rev1 and not _case(api, c1)["acts"] and q(m)["text"].startswith(C.HOLD)


def test_question_only_is_answered_not_stored(api, mode):
    """의문 부호 없는 질문: 형태소 판정이 있으면 규칙 경로가 AI 없이 질문으로 답하고, 없으면 AI 표시(Q)로 답한다. 어느 쪽도 저장하지 않는다."""
    c = start(api, 5)
    rev = _case(api, c)["revision"]
    rd = fake_reader([("Q", "위원 명단은 같이 보내는 게 원칙인가")])
    m = say(api, c, "위원 명단은 같이 보내는 게 원칙인가", 5, rd, read_all=True)
    assert len(rd.calls) == (0 if mode == "morph" else 1) and _case(api, c)["revision"] == rev
    assert any(x["type"] in ("answer", "answer_highlight") or x["payload"].get("sources") is not None for x in m[1:])
    assert q(m)["slot"] == "committee"


def test_answer_and_other_open_field_in_one_turn(api, mode):
    """한 답의 여러 정보: 형태소 절 분리가 있으면 규칙이 마디마다 읽어 AI를 부르지 않고, 없으면 AI가 자리를 표시한다. 저장 결과는 같다."""
    c = start(api, 5)
    say(api, c, "대대 징계위원회요, 징계권자는 대대장이에요.", 5)
    text = "2026년 12월 1일에 요구했고 위원회는 2026년 12월 15일 14시에 대대 본부 회의실에서 열려요"
    rd = fake_reader([("now", "2026년 12월 1일에 요구했고"), ("개최 일시", "2026년 12월 15일 14시"), ("위원회 장소", "대대 본부 회의실")])
    m = say(api, c, text, 5, rd)
    assert len(rd.calls) == (0 if mode == "morph" else 1)
    assert cf(api, c, "referral_date")["value"] == "2026-12-01"
    assert cf(api, c, "hearing_datetime")["value"] == "2026-12-15 14:00" and "회의실" in cf(api, c, "hearing_place")["value"]
    assert any("위원회 개최 일시" in t and "취소해 주세요" in t for t in notices(m))
    assert q(m)["slot"] == "directions"  # 들은 것은 다시 묻지 않는다


def test_other_field_only_leaves_current_question_open(api):
    c = start(api, 5)
    say(api, c, "대대 징계위원회요, 징계권자는 대대장이에요.", 5)
    rd = fake_reader([("개최 일시", "2026년 12월 15일 14시"), ("위원회 장소", "대대 본부 회의실")])
    m = say(api, c, "위원회는 2026년 12월 15일 14시에 대대 본부 회의실에서 열려요", 5, rd)
    assert cf(api, c, "hearing_datetime")["value"] == "2026-12-15 14:00"
    assert not cf(api, c, "referral_date").get("value")  # 의결요구일로 넣지 않는다
    assert q(m)["slot"] == "referral_date"


def test_ungrounded_other_field_does_not_override_the_rule(api):
    """AI가 지금 질문의 답을 다른 칸으로 잘못 골라도(근거 없음) 규칙이 읽은 지금 칸 값이 남는다."""
    c = start(api, 5)
    say(api, c, "대대 징계위원회요, 징계권자는 대대장이에요.", 5)
    rd = fake_reader([("개최 일시", "2026년 12월 1일")])
    m = say(api, c, "2026년 12월 1일이요", 5, rd, read_all=True)
    assert cf(api, c, "referral_date")["value"] == "2026-12-01" and not cf(api, c, "hearing_datetime").get("value")
    assert q(m)["slot"] == "hearing"


def test_correction_inside_an_answer(api):
    c = start(api, 5)
    say(api, c, "대대 징계위원회요, 징계권자는 대대장이에요.", 5)
    say(api, c, "2026년 12월 1일에 요구했어요.", 5)
    say(api, c, "2026년 12월 10일 14시, 대대 본부 회의실이요.", 5)
    text = "본관 2층으로 오시면 돼요. 아 위원회 장소는 대대 본부 회의실이 아니라 대대 본부 소회의실로 바뀌었어요"
    rd = fake_reader([("now", "본관 2층으로 오시면 돼요"), ("위원회 장소", "대대 본부 소회의실")])
    say(api, c, text, 5, rd)
    assert "소회의실" in cf(api, c, "hearing_place")["value"]
    assert "본관 2층" in cf(api, c, "hearing_directions")["value"] and "소회의실" not in cf(api, c, "hearing_directions")["value"]


def test_time_only_correction_keeps_the_date(api):
    c = start(api, 5)
    say(api, c, "대대 징계위원회요, 징계권자는 대대장이에요.", 5)
    say(api, c, "2026년 12월 1일에 요구했어요.", 5)
    say(api, c, "2026년 12월 10일 14시, 대대 본부 회의실이요.", 5)
    rd = fake_reader([("now", "없어요"), ("개최 일시", "14시 30분")])
    say(api, c, "없어요. 그리고 개최 일시는 14시가 아니라 14시 30분이에요", 5, rd)
    assert cf(api, c, "hearing_datetime")["value"] == "2026-12-10 14:30"


def test_filled_value_is_not_changed_without_correction_words(api):
    c = start(api, 5)
    say(api, c, "대대 징계위원회요, 징계권자는 대대장이에요.", 5)
    say(api, c, "2026년 12월 1일에 요구했어요.", 5)
    say(api, c, "2026년 12월 10일 14시, 대대 본부 회의실이요.", 5)
    rd = fake_reader([("위원회 장소", "본관 2층")])
    say(api, c, "본관 2층으로 오시면 돼요", 5, rd, read_all=True)
    assert cf(api, c, "hearing_place")["value"] == "대대 본부 회의실"  # 고쳐 말하는 표지가 없으면 바꾸지 않는다
    assert "본관 2층" in cf(api, c, "hearing_directions")["value"]


def test_label_piece_in_early_step(api):
    c = _new(api)  # 인적사항까지 답한 1단계
    case = _case(api, c)
    rank0 = case["subject"]["rank"]["value"]
    cur = turn_send._current(case, 1, engine_base._state(_db(api), c["id"], 1))  # noqa: SLF001
    rd = fake_reader([("계급", "병장")])
    m = say(api, c, "아 그리고 계급은 상등병이 아니라 병장이었네요", 1, rd)
    assert _case(api, c)["subject"]["rank"]["value"] == "병장" != rank0
    assert q(m)["slot"] == cur.slot  # 지금 질문은 그대로 다시 묻는다


def test_reader_failure_falls_back_to_rules(api, mode):
    """해석에 실패하면(None) 해석기가 없을 때와 같은 결과여야 한다(형태소 절 분리가 있으면 규칙이 다 읽어 해석기를 부르지도 않는다)."""
    text = "대대 징계위원회고 의결요구일은 2026년 12월 1일이에요"
    c0 = start(api, 5)
    say(api, c0, text, 5)
    c = start(api, 5)
    rd = fake_reader([], fail=True)
    m = say(api, c, text, 5, rd)
    assert len(rd.calls) == (0 if mode == "morph" else 1) and q(m) is not None
    assert {k: v.get("value") for k, v in _case(api, c)["case_fields"].items()} == {k: v.get("value") for k, v in _case(api, c0)["case_fields"].items()}


def test_reader_called_at_most_once_per_turn(api):
    c = start(api, 5)
    say(api, c, "대대 징계위원회요, 징계권자는 대대장이에요.", 5)
    rd = fake_reader([("개최 일시", "2026년 12월 10일 14시")])
    say(api, c, "2026년 12월 10일 14시예요", 5, rd, read_all=True)
    assert len(rd.calls) == 1
    rd2 = fake_reader([])  # 조각이 없으면(분명하지 않음) 예전 길로 가되 다시 부르지 않는다
    say(api, c, "글쎄 그게 좀 애매한데", 5, rd2, read_all=True)
    assert len(rd2.calls) == 1


def test_without_reader_nothing_changes(api):
    c = start(api, 5)
    m = say(api, c, "대대 징계위원회요, 징계권자는 대대장이에요.", 5)
    assert cf(api, c, "committee_name")["value"] == "대대 징계위원회" and q(m)["slot"] == "referral_date"


def test_read_wanted_by_form_not_by_sentence(api):
    c = start(api, 5)
    case = _case(api, c)
    st = engine_base._state(_db(api), c["id"], 5)  # noqa: SLF001
    cur = turn_send._current(case, 5, st)  # noqa: SLF001
    want = lambda t: engine_interp._read_wanted(case, 5, st, cur, t)  # noqa: E731, SLF001
    assert want("서류 좀 찾아보고 올게요") and want("잠깐만요")                    # 딴말·스스로 할 일을 말하는 끝맺음
    assert want("대대 징계위원회요. 아 요구일은 3일이 아니라 4일이에요")            # 답 속의 고쳐 말하기
    assert want("대대 징계위원회고 의결요구일은 2026년 12월 1일이에요")             # 다른 빈 칸의 이름표 낱말
    assert not want("대대 징계위원회요, 징계권자는 대대장이에요.")                  # 지금 질문의 답
    assert not want("3대대 징계위원회입니다")


# ---- 딴말 표시보다 지금 질문의 규칙이 먼저(2026-12-06, 실제 모델 평가 개발 세트 D068·D080) ----
# AI가 '…할게요'로 끝나는 답을 딴말(X)로 표시해도, 지금 질문의 규칙이 그 말에서 값을 읽으면(끝맺음을 값에 넣지 않고) 답으로 받는다.
def _to_decision(api):
    from tests.test_dialogue_s5_10 import new_case
    c = new_case(api)
    engine_base._save(_db(api), c["id"], 4, {"flags": []})  # noqa: SLF001
    m = []
    for _ in range(4):
        st = engine_base._state(_db(api), c["id"], 4)  # noqa: SLF001
        cur = turn_send._current(_case(api, c), 4, st)  # noqa: SLF001
        if cur is None or cur.slot == "decision":
            break
        m = E.handle(_db(api), _case(api, c), 4, "변경 없어요", fake_extractor, None)
    assert turn_send._current(_case(api, c), 4, engine_base._state(_db(api), c["id"], 4)).slot == "decision"  # noqa: SLF001
    return c


def test_rule_answer_wins_over_chat_mark(api):
    for text, want in (("징계의결요구는 하지 않을게요", "not_required"), ("요구로 갈게요", "request"), ("징계의결요구로 건의하겠습니다", "request")):
        c = _to_decision(api)
        rd = fake_reader([("X", text)])
        m = say(api, c, text, 4, rd, read_all=True)
        assert cf(api, c, "referral_decision").get("value") == want, (text, cf(api, c, "referral_decision"))
        assert not (q(m) or {}).get("text", "").startswith(C.HOLD), text


def test_chat_mark_stands_when_rule_reads_nothing(api):
    """규칙이 값을 읽지 못하는 말('확인해 보고 말씀드릴게요')은 딴말 표시 그대로 저장하지 않고 기다린다."""
    c = _to_decision(api)
    rev = _case(api, c)["revision"]
    text = "과장님 의견 듣고 말씀드릴게요"
    m = say(api, c, text, 4, fake_reader([("X", text)]), read_all=True)
    assert _case(api, c)["revision"] == rev and q(m)["slot"] == "decision" and q(m)["text"].startswith(C.HOLD)


def test_chat_mark_stands_on_verbatim_field(api):
    """말을 그대로 받는 칸은 규칙이 무엇이든 '읽는다': 값에 끝맺음이 남으면 읽은 것으로 보지 않는다(딴말 표시 유지)."""
    c = start(api, 5)
    rev = _case(api, c)["revision"]
    text = "법무실에 물어보고 정할게요"
    m = say(api, c, text, 5, fake_reader([("X", text)]), read_all=True)
    assert _case(api, c)["revision"] == rev and q(m)["slot"] == "committee" and q(m)["text"].startswith(C.HOLD)


# ---- AI가 '답'으로 표시해도 물음말이 든 말은 말을 그대로 받는 칸에 넣지 않는다(2026-12-06, 예측 못한 말 U-02) ----
def test_answer_mark_does_not_store_a_question_word_sentence(api):
    """'위원회 이름은 어떻게 정하는 거예요'를 AI가 지금 질문의 답으로 표시해도 위원회 이름으로 저장하지 않는다(AI가 없을 때와 같다).
    2026-12-06 뒤에는 의문사 + 현재형 끝맺음 꼴을 규칙이 먼저 질문으로 읽는다(intent.asks_now) — 해석기에 보이지 않아도 결과는 같다."""
    for text in ("위원회 이름은 어떻게 정하는 거예요", "징계위원회는 누가 정하는 거예요", "이건 어디에 적는 거예요"):
        c = start(api, 5)
        rev = _case(api, c)["revision"]
        rd = fake_reader([("now", text)])
        say(api, c, text, 5, rd)
        assert _case(api, c)["revision"] == rev, text
        assert not cf(api, c, "committee_name"), text


def test_answer_mark_on_a_question_word_sentence_shown_to_the_reader(api):
    """규칙이 질문으로 확신하지 못해 해석기에 보인 말: AI가 답으로 표시해도 물음말이 든 값(말 전체)과
    물음말이 든 마디에서 떼어 낸 값('징계위원회')은 넣지 않는다."""
    for text in ("위원회 이름은 어떻게 정해요", "징계위원회는 누가 정해요"):
        c = start(api, 5)
        rev = _case(api, c)["revision"]
        rd = fake_reader([("now", text)])
        say(api, c, text, 5, rd)
        assert rd.calls, text  # 해석기에 보였고(답으로 표시), 그래도 넣지 않는다
        assert _case(api, c)["revision"] == rev, text
        assert not cf(api, c, "committee_name"), text


def test_answer_mark_still_accepts_an_ending_only_question_shape(api):
    """끝맺음만 묻는 꼴인 답('…로 오시면 돼요')은 AI가 답으로 표시하면 받는다(기존 동작 유지)."""
    from app.dialogue import place as P
    keep, bad = P.drop_misfits([{"path": "/case/hearing_directions", "value": "본관 2층으로 오시면 돼요", "knowledge_state": "known"}], True)
    assert keep and not bad
    keep, bad = P.drop_misfits([{"path": "/case/hearing_directions", "value": "어떻게 가는 거예요", "knowledge_state": "known"}], True)
    assert bad and not keep
    keep, bad = P.drop_misfits([{"path": "/case/committee_name", "value": "위원회 이름은 어떻게 정하는 거", "knowledge_state": "known"}], True)
    assert bad and not keep


# ---- 기본 방식(2026-12-08 사용자 결정): 넓게 읽기('wide') ----
def test_interpreter_default_is_wide_and_can_be_turned_off_by_setting():
    """2026-12-06에는 'off'가 기본이었다. 2026-12-08 실제 모델 실측(규칙만 대비 나빠진 사례 0건) 뒤 사용자 결정으로
    기본을 'wide'로 바꿨다. `DA_INTERPRET=off`·`rules`·`always`로 바꿀 수 있고, 모르는 값은 기본으로 돌아간다."""
    from app import config as CF
    assert CF.Settings.interpret == "wide"
    assert CF._interpret_mode(None) == "wide" and CF._interpret_mode("") == "wide" and CF._interpret_mode("bogus") == "wide"  # noqa: SLF001
    assert CF._interpret_mode("off") == "off" and CF._interpret_mode("wide") == "wide"  # noqa: SLF001
    assert CF._interpret_mode("rules") == "rules" and CF._interpret_mode("always") == "always"  # noqa: SLF001


# ---- AI가 아무 표시도 하지 않은 말(2027-01-01 Windows 실측) ----
SHEET = "소속: 제3보병대대 1중대\n계급: 하사\n성명: 김가상\n직책: 통신반장\n군번: 22-12345"


@pytest.mark.parametrize("marked", [
    [("now", "소속: 제3보병대대 1중대"), ("군번", "22-12345")],
    [("now", "소속: 제3보병대대 1중대"), ("소속·직책이었나요", "직책: 통신반장"), ("군번", "22-12345")],  # 다른 질문으로 표시했지만 근거가 없어 넣지 않는 줄
    [("now", "소속: 제3보병대대 1중대"), ("now", "성명: 김가상"), ("군번", "군번: 22-12345")],
])
def test_words_the_reader_left_unmarked_are_not_dropped(api, marked):
    """AI가 '소속' 줄만 답으로, '군번' 줄은 군번으로 표시하고 나머지 줄은 표시하지 않음: 지금 질문의 규칙이 읽는 값은 AI가 없을 때와 같이 넣는다."""
    from app.inference import extract as X  # noqa: PLC0415
    from tests.test_dialogue_review import _new as new  # noqa: PLC0415
    c = new(api, subject=False)
    E.handle(_db(api), _case(api, c), 1, SHEET, lambda t, _c, spec: X.rule_extract(t, X.SPECS[spec], {}), None, reader=fake_reader(marked))
    sub = _case(api, c)["subject"]
    assert [cells.val(sub, k) for k in ("unit", "rank", "name", "position", "service_number")] == [
        "제3보병대대 1중대", "하사", "김가상", "통신반장", "22-12345"]


def test_a_clause_whose_value_moved_leaves_no_fragment(api):
    """'명령은 …에 냈어요'의 날짜를 명령 발령일로 보냈으면 남은 '명령은 에 냈어요'는 값이 아니다(2027-01-01 Windows 실측 D149: 통보 메모로 저장됨)."""
    from tests.test_dialogue_s5_10 import new_case  # noqa: PLC0415
    c = new_case(api)
    assert turn_send._current(_case(api, c), 9, engine_base._state(_db(api), c["id"], 9)).slot == "order"  # noqa: SLF001
    E.handle(_db(api), _case(api, c), 9, "인사과로 통보하고 명령은 2026년 12월 19일에 냈어요", None, None,
             reader=fake_reader([("명령 통보처", "인사과로 통보하고"), ("명령 발령일", "2026년 12월 19일")]))
    assert cf(api, c, "recipient_order")["value"] == "인사과" and cf(api, c, "order_date")["value"] == "2026-12-19"
    assert not cf(api, c, "order_request_note")
