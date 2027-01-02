"""P2(2026-12-06): 값 종류가 겹치는 칸은 근거 없이 넣지 않는다.

AI가 '지금 묻지 않은 칸'에 값을 배정했을 때, 그 단계에 같은 종류 값을 받을 수 있는 칸이 둘 이상이면 근거가 있어야 바로 넣는다.
- 근거: 그 칸 이름표에만 있는 낱말이 말에 있음(cue) / 그 칸다운 모양(shape) / 같은 질문의 다른 칸이 근거 있게 함께 배정됨(with) /
  시각까지 말한 값인데 그 단계에서 시각을 받는 칸이 하나뿐(timed — 날짜 칸에 시각까지 답하면 일시 칸으로 옮기는 2026-12-05 결정 유지)
- 날짜만 있는 값은 같은 종류 칸이 하나뿐이어도 단서가 있어야 한다(어느 칸의 날짜도 아닐 수 있다).
- 근거가 없으면 저장하지 않고 '…인가요?'로 되묻는다. '네'면 넣고, '아니요'면 버리고, 다른 말이면 새 말로 받는다.
- 규칙이 지금 칸에 값을 넣었는데 말에 다른 빈 칸의 이름표 낱말이 있으면 AI에게 자리를 확인한다(다른 칸 정보가 지금 칸에 들어가는 것 방지).
칸 이름표·종류·단계는 place.FIELDS와 domain.fields에서 읽는다(문장 목록 없음). 가상 값만.
"""
from __future__ import annotations

import pytest

from app.dialogue import engine as E
from app.dialogue import place as P
from app.dialogue import questions as QS
from app.dialogue import cells
from app.dialogue import turn_send
from tests.test_dialogue_engine import _case, _db, fake_extractor, new_case
from tests.test_dialogue_s5_10 import _patch, cf, q, start
from tests.test_place_1205 import fake_placer, notices, say


# ---- 근거 판정(place.grounds) ----
@pytest.mark.parametrize("k,val,text,step,want", [
    # 그 칸 이름표에만 있는 낱말
    ("action_date", "2026-12-16", "징계권자는 2026년 12월 16일에 확인했어요", 7, "cue"),
    ("notice_received_at", "2026-12-03 10:00", "고지서는 2026년 12월 3일 10시에 직접 줬어요", 5, "cue"),
    ("attend_received_at", "2026-12-03 10:00", "출석통지서는 2026년 12월 3일 10시에 줬어요", 5, "cue"),
    ("hearing_datetime", "2026-12-15 14:00", "위원회는 2026년 12월 15일 14시에 열려요", 5, "cue"),
    ("recipient_report", "연대 법무실", "결과보고는 연대 법무실로 보낼게요", 10, "cue"),
    ("authority_title", "대대장", "징계권자는 대대장이에요", 5, "cue"),
    ("referral_date", "2026-12-01", "2026년 12월 1일에 요구했어요", 5, "cue"),
    ("report_date", "2026-12-20", "최종 보고는 2026년 12월 20일에 해요", 10, "cue"),
    # 시각까지 말한 값 + 그 단계에서 시각을 받는 칸이 하나뿐
    ("delivered_at", "2026-12-15 09:00", "2026년 12월 15일 9시에 직접 줬어요", 8, "timed"),
    ("hearing_held_at", "2026-12-10 14:00", "2026년 12월 10일 14시였어요", 6, "timed"),
    # 그 칸다운 모양
    ("hearing_place", "대대 본부 회의실", "대대 본부 회의실에서 열려요", 5, "shape"),
    ("hearing_directions", "정문에서 왼쪽 두 번째 건물", "정문에서 왼쪽 두 번째 건물이에요", 5, "shape"),
    ("participation", "변호인과 함께 나왔어요", "변호인과 함께 나왔어요", 6, "shape"),
    ("committee_name", "대대 징계위원회", "대대 징계위원회요", 5, "cue"),  # 항목 이름 '관할 징계위원회'
    ("committee_name", "징계위원회", "3대대 징계위원회에서 해요", 5, "cue"),
])
def test_grounds_found(k, val, text, step, want):
    assert P.grounds(k, val, text, step) == want


@pytest.mark.parametrize("k,val,text,step", [
    ("order_date", "2026-12-20", "2026년 12월 20일에 입교해요", 9),             # 9단계 날짜 칸: 명령 발령일·입소 예정일
    ("order_date", "2026-12-21", "2026년 12월 21일 입소 예정이에요", 9),          # 다른 칸(입소 예정일)의 낱말은 근거가 아니다
    ("hearing_datetime", "2026-12-10 14:00", "2026년 12월 10일 14시예요", 5),     # 5단계 일시 칸 넷
    ("victim_notice_at", "2026-12-05 10:00", "개최 일시는 2026년 12월 5일 10시예요", 5),  # '개최'·'일시'는 다른 일시 칸 이름표에도 있다
    ("action_date", "2026-12-16", "2026년 12월 16일에 했어요", 7),               # 7단계 날짜 칸 셋
    ("recipient_report", "연대 법무실", "연대 법무실이요", 10),
    ("report_date", "2026-12-22", "2026년 12월 22일이요", 10),                   # 날짜 칸이 하나뿐이어도 날짜만으로는 근거가 아니다
    ("referral_date", "2026-12-01", "2026년 12월 1일이요", 5),
    ("recipient_order", "교육대", "의뢰 공문은 교육대로 보낼게요", 9),
    ("authority_title", "대대장", "대대장이에요", 5),
])
def test_no_grounds_when_kinds_overlap(k, val, text, step):
    assert P.grounds(k, val, text, step) is None


def test_every_timed_field_is_listed():
    """같은 종류 칸(rivals)은 domain.fields에서 센다. 자리 고르기 대상(FIELDS)의 종류가 그 자료형과 맞아야 한다."""
    from app.domain.fields import FIELDS as SPEC
    for k, (_lab, kind, step) in P.FIELDS.items():
        spec = SPEC[f"case/{k}"]
        assert spec.step == step, k
        assert spec.type == {"date": "date", "datetime": "datetime", "delivery": "datetime"}.get(kind, "text"), k
    timed = {s.key for s in SPEC.values() if s.scope == "case" and s.step >= 5 and s.type == "datetime"}
    assert timed <= set(P.FIELDS)  # 시각까지 받는 칸은 모두 자리 고르기 대상에 있다


def test_slot_table_matches_the_questions():
    """칸 → 묻는 질문(SLOT_OF)이 실제 질문 처리와 맞는지: 그 질문에 '모르겠어요'라고 하면 그 칸(또는 그 칸의 전달 상태)이 모름이 된다."""
    empty = {"case_fields": {}, "members": [], "parties": [], "acts": []}
    assert set(P.SLOT_OF) == set(P.FIELDS)
    for k, slots in P.SLOT_OF.items():
        for s in slots:
            assert QS.of(s).late, (k, s)
            items, _flags = QS.unknown_items(cells.Question(s, ""), empty, {})
            if items:
                keys = {i["path"].split("/")[-1] for i in items}
                assert k in keys or P._STATUS.get(k) in keys, (k, s, keys)
    assert P.asked("hearing") == {"hearing_datetime", "hearing_place"} and P.asked("committee") == {"committee_name", "authority_title"}


# ---- 배정 가르기(place.sift) ----
def _pl(*entries):
    return P._pack([(k, v, P.FIELDS[k][0], qt) for k, v, qt in entries])


def test_sift_keeps_asked_field_and_holds_ungrounded():
    p = _pl(("recipient_order", "인사과", "인사과"), ("order_date", "2026-12-20", "2026년 12월 20일"))
    keep, held = P.sift(p, "인사과요, 2026년 12월 20일", 9, {"recipient_order"})
    assert keep.items == [("recipient_order", "인사과")] and held.items == [("order_date", "2026-12-20")]
    assert held.placed == [("명령 발령일", "2026년 12월 20일")]


def test_sift_sibling_of_same_question_rides_along():
    p = _pl(("hearing_datetime", "2026-12-10 14:00", "2026년 12월 10일 14시"), ("hearing_place", "대대 본부 회의실", "대대 본부 회의실"))
    keep, held = P.sift(p, "2026년 12월 10일 14시, 대대 본부 회의실", 5, {"authority_title"})
    assert dict(keep.items) == {"hearing_datetime": "2026-12-10 14:00", "hearing_place": "대대 본부 회의실"} and not held.items
    # 같은 질문의 칸이 아니면 함께 넘어가지 않는다
    p = _pl(("hearing_datetime", "2026-12-10 14:00", "2026년 12월 10일 14시"), ("hearing_directions", "정문에서 왼쪽 건물", "정문에서 왼쪽 건물"))
    keep, held = P.sift(p, "2026년 12월 10일 14시, 정문에서 왼쪽 건물", 5, set())
    assert [k for k, _ in keep.items] == ["hearing_directions"] and [k for k, _ in held.items] == ["hearing_datetime"]


def test_sift_delivery_status_follows_its_field():
    p = _pl(("notice_received_at", "2026-12-03 10:00", "2026년 12월 3일 10시"))
    keep, held = P.sift(p, "2026년 12월 3일 10시에 줬어요", 5, set())
    assert not keep.items and held.items == [("notice_doc_status", "delivered"), ("notice_received_at", "2026-12-03 10:00")]
    keep, held = P.sift(p, "고지서는 2026년 12월 3일 10시에 줬어요", 5, set())
    assert keep.items == [("notice_doc_status", "delivered"), ("notice_received_at", "2026-12-03 10:00")] and not held.items


# ---- 다른 칸 이름표 낱말(place.other_cue) ----
def _open_case(*known):
    return {"case_fields": {k: {"value": "x", "knowledge_state": "known"} for k in known}}


def test_other_cue_reads_labels_of_open_fields_only():
    q10 = "징계(원심)사건기록 ‘비고’란에 넣을 결과 요약을 알려 주세요. 피해자 연락처나 위원별 표결은 넣지 않아요."
    assert "recipient_report" in P.other_cue("결과보고는 연대 법무실로 보낼게요", q10, _open_case(), 10, {"result_summary"})
    # 지금 칸 이름표의 낱말('결과')·질문에 나온 낱말은 다른 칸 단서가 아니다
    assert not P.other_cue("근신 10일 처분을 했고 피해자에게 결과를 통보했어요", q10, _open_case(), 10, {"result_summary"})
    # 이미 채운 칸은 대상이 아니다
    assert not P.other_cue("결과보고는 연대 법무실로 보낼게요", q10, _open_case("recipient_report", "report_date"), 10, {"result_summary"})
    q5 = "어느 징계위원회에 의결을 요구하나요? 징계권자 직위도 알려 주세요."
    assert not P.other_cue("대대 징계위원회요, 징계권자는 대대장이에요.", q5, _open_case(), 5, {"committee_name", "authority_title"})
    # 날짜 칸의 단서는 말에 날짜가 있을 때만
    q7 = "군기교육은 적법성심사를 요청해야 해요(훈령 제42조①). 군인권지키미에 언제 요청했는지 알려 주세요."
    assert P.other_cue("징계권자는 2026년 12월 16일에 확인했어요", q7, _open_case(), 7, set()) == ["action_date"]
    assert not P.other_cue("징계권자한테 물어보고 요청할게요", q7, _open_case(), 7, set())


# ---- 대화: 근거 없는 배정은 되묻는다 ----
def _s9(api):
    c = new_case(api)
    _patch(api, c, [{"path": "/case/final_disposition", "value": "군기교육"}, {"path": "/case/final_period", "value": "10일"}])
    start(api, 9, c)
    return c


def test_ungrounded_placement_is_asked_then_yes_stores(api):
    c = _s9(api)
    pl = fake_placer([("명령 발령일", "2026년 12월 20일")])
    m = say(api, c, "2026년 12월 20일에 입교해요", 9, pl)
    assert not cf(api, c, "order_date").get("value") and not cf(api, c, "recipient_order").get("value")
    ask = q(m)
    assert ask["slot"] == "confirm_place" and "‘2026년 12월 20일’" in ask["text"] and "명령 발령일" in ask["text"]
    assert not any("넣었어요" in t for t in notices(m))
    m = say(api, c, "네", 9)
    assert cf(api, c, "order_date")["value"] == "2026-12-20"
    assert any("명령 발령일로 넣었어요" in t and "취소해 주세요" in t for t in notices(m))
    assert q(m)["slot"] == "order"  # 원래 질문으로 돌아간다
    E.handle(_db(api), _case(api, c), 9, "취소해 주세요", fake_extractor, None)
    assert not cf(api, c, "order_date").get("value")


def test_ungrounded_placement_no_drops_it(api):
    c = _s9(api)
    say(api, c, "2026년 12월 20일에 입교해요", 9, fake_placer([("명령 발령일", "2026년 12월 20일")]))
    m = say(api, c, "아니요", 9)
    assert not cf(api, c, "order_date").get("value") and not cf(api, c, "recipient_order").get("value")
    assert any("넣지 않았어요" in t for t in notices(m)) and q(m)["slot"] == "order"
    m = say(api, c, "네", 9)  # 되묻기는 끝났다: '네'가 값으로 들어가지도, 앞의 날짜가 뒤늦게 들어가지도 않는다
    assert not cf(api, c, "order_date").get("value")


def test_other_reply_is_taken_as_a_new_answer(api):
    c = _s9(api)
    say(api, c, "2026년 12월 20일에 입교해요", 9, fake_placer([("명령 발령일", "2026년 12월 20일")]))
    m = say(api, c, "인사과로 통보해요", 9)
    assert cf(api, c, "recipient_order")["value"] == "인사과" and not cf(api, c, "order_date").get("value")
    assert q(m)["slot"] != "confirm_place"


def test_grounded_placement_is_stored_at_once(api):
    c = _s9(api)
    m = say(api, c, "명령 발령일은 2026년 12월 19일이에요", 9, fake_placer([("명령 발령일", "2026년 12월 19일")]))
    assert cf(api, c, "order_date")["value"] == "2026-12-19" and q(m)["slot"] == "order"
    assert any("명령 발령일로 넣었어요" in t for t in notices(m))


def test_incomplete_date_still_asks_only_the_missing_part(api):
    """연도·시각이 빠져 되묻는 길은 그대로다(빠진 부분을 답하는 것이 곧 확인)."""
    c = start(api, 5)
    m = say(api, c, "12. 3. 14:00에 열려요", 5, fake_placer([("위원회 개최 일시", "12. 3. 14:00")]))
    assert "몇 년도였나요?" in q(m)["text"] and "위원회 개최 일시인 것 같아요" in q(m)["text"]
    say(api, c, "2026년", 5)
    assert cf(api, c, "hearing_datetime")["value"] == "2026-12-03 14:00"


def test_complete_datetime_without_grounds_is_asked_at_step5(api):
    c = start(api, 5)
    m = say(api, c, "2026년 12월 10일 14시예요", 5, fake_placer([("위원회 개최 일시", "2026년 12월 10일 14시")]))
    assert not cf(api, c, "hearing_datetime").get("value") and q(m)["slot"] == "confirm_place"
    m = say(api, c, "네 맞아요", 5)
    assert cf(api, c, "hearing_datetime")["value"] == "2026-12-10 14:00" and q(m)["slot"] == "committee"


# ---- 대화: 지금 칸에 들어갈 뻔한 다른 칸 정보 ----
def _s10(api):
    c = new_case(api)
    _patch(api, c, [{"path": "/case/final_disposition", "value": "근신"}])
    start(api, 10, c)
    return c


def test_other_field_info_is_not_stored_in_the_asked_field(api):
    """주제어가 없는 말('연대 법무실로 결과보고를…')은 AI가 근거(이름표 낱말)와 함께 다른 칸을 골라야 옮긴다."""
    c = _s10(api)
    pl = fake_placer([("결과보고 받는 곳", "연대 법무실")])
    m = say(api, c, "연대 법무실로 결과보고를 보낼게요", 10, pl)
    assert cf(api, c, "recipient_report")["value"] == "연대 법무실" and not cf(api, c, "result_summary").get("value")
    assert any("결과보고 받는 곳으로 넣었어요" in t for t in notices(m)) and q(m)["slot"] == "result_summary"
    assert len(pl.calls) == 1


def test_topic_named_other_field_needs_no_ai(api):
    """'결과보고는 …'처럼 주제어로 곧 물을 질문을 가리킨 말은 AI를 부르지 않고 그 질문의 규칙으로 읽는다(2026-12-06 주제어 규칙).
    결과(받는 곳·알림·지금 질문 유지)는 AI가 고를 때와 같다."""
    c = _s10(api)
    pl = fake_placer([("결과보고 받는 곳", "연대 법무실")])
    m = say(api, c, "결과보고는 연대 법무실로 보낼게요", 10, pl)
    assert cf(api, c, "recipient_report")["value"] == "연대 법무실" and not cf(api, c, "result_summary").get("value")
    assert any("결과보고 받는 곳으로 넣었어요" in t for t in notices(m)) and q(m)["slot"] == "result_summary"
    assert not pl.calls


def test_asked_field_wins_when_ai_agrees_or_is_silent(api):
    for values in ([("결과 요약", "연대 법무실로 결과보고를 보낼게요")], []):
        c = _s10(api)
        say(api, c, "연대 법무실로 결과보고를 보낼게요", 10, fake_placer(values))
        assert "법무실" in cf(api, c, "result_summary")["value"] and not cf(api, c, "recipient_report").get("value")


def test_asked_value_kept_and_grounded_other_added(api):
    c = _s10(api)
    pl = fake_placer([("결과 요약", "근신 10일 처분을 했고"), ("결과보고 받는 곳", "연대 법무실")])
    say(api, c, "근신 10일 처분을 했고 결과보고는 연대 법무실로 보냈어요", 10, pl)
    assert "근신 10일" in cf(api, c, "result_summary")["value"] and cf(api, c, "recipient_report")["value"] == "연대 법무실"


def test_without_ai_the_rule_answer_is_unchanged(api):
    """AI가 없고 다른 질문을 가리키는 주제어도 없으면 지금 묻는 칸의 규칙이 읽는다."""
    c = _s10(api)
    say(api, c, "연대 법무실로 결과보고를 보낼게요", 10)
    assert "법무실" in cf(api, c, "result_summary")["value"]


def test_without_ai_topic_names_the_other_question(api):
    """AI가 없어도 주제어('결과보고는')가 곧 물을 질문의 칸 이름이면 그 칸에 넣고 지금 질문을 다시 묻는다."""
    c = _s10(api)
    m = say(api, c, "결과보고는 연대 법무실로 보낼게요", 10)
    assert cf(api, c, "recipient_report")["value"] == "연대 법무실" and not cf(api, c, "result_summary").get("value")
    assert q(m)["slot"] == "result_summary"


def test_plain_answer_does_not_call_ai(api):
    c = _s10(api)
    pl = fake_placer([("결과보고 받는 곳", "피해자")])
    say(api, c, "근신 10일 처분을 했고 피해자에게 결과를 통보했어요", 10, pl)
    assert not pl.calls and "근신 10일" in cf(api, c, "result_summary")["value"]


def test_date_for_another_field_at_step7(api):
    """적법성심사 요청일 질문에 '징계권자는 …에 확인했어요': 요청일로 넣지 않고 징계권자 조치일로 넣는다."""
    c = new_case(api)
    _patch(api, c, [{"path": "/case/decision_disposition", "value": "군기교육"}, {"path": "/case/decision_period", "value": "10일"}])
    start(api, 7, c)
    assert turn_send._current(_case(api, c), 7, {}).slot == "legality"
    pl = fake_placer([("징계권자 조치일", "2026년 12월 16일")])
    m = say(api, c, "징계권자는 2026년 12월 16일에 확인했어요", 7, pl)
    assert cf(api, c, "action_date")["value"] == "2026-12-16"
    assert not cf(api, c, "legality_requested_date").get("value") and not cf(api, c, "legality_review").get("value")
    assert q(m)["slot"] == "legality"
    # AI가 없어도 주제어('징계권자는')가 곧 물을 질문(징계권자 조치)을 가리키므로 같은 결과다(2026-12-06 주제어 규칙.
    # 그 전에는 적법성심사 요청일로 잘못 읽었다)
    c2 = new_case(api)
    _patch(api, c2, [{"path": "/case/decision_disposition", "value": "군기교육"}, {"path": "/case/decision_period", "value": "10일"}])
    start(api, 7, c2)
    m2 = say(api, c2, "징계권자는 2026년 12월 16일에 확인했어요", 7)
    assert cf(api, c2, "action_date")["value"] == "2026-12-16" and cf(api, c2, "authority_action")["value"] == "확인"
    assert not cf(api, c2, "legality_requested_date").get("value") and q(m2)["slot"] == "legality"
    # 주제어가 없으면 AI 없이는 예전 그대로 지금 질문(요청일)의 답으로 읽는다
    c3 = new_case(api)
    _patch(api, c3, [{"path": "/case/decision_disposition", "value": "군기교육"}, {"path": "/case/decision_period", "value": "10일"}])
    start(api, 7, c3)
    say(api, c3, "2026년 12월 16일에 했어요", 7)
    assert cf(api, c3, "legality_requested_date")["value"] == "2026-12-16"


# ---- '같은 날'·'당일': 같은 말에서 말한 날짜를 가리킨다(2026-12-06, 개발 세트 D141) ----
def test_same_day_reference_uses_the_date_said_in_the_same_utterance():
    """시각만 말한 조각이 '같은 날'로 앞 날짜를 가리키면 그 날짜로 읽는다(짐작이 아니라 말에 적힌 날짜).
    말에 날짜가 둘 이상이거나 가리키는 말이 없으면 예전처럼 넣지 않는다(연도·날짜를 묻는다)."""
    from app.dialogue import place as P
    said = "2026년 12월 18일이고 같은 날 오전 9시에 처분서 직접 줬어요"
    pl = P.verify({"values": [{"field": "처분서 전달 일시", "quote": "같은 날 오전 9시에 처분서 직접 줬어요"}]}, said, ["delivered_at"])
    assert dict(pl.items) == {"delivery_status": "delivered", "delivered_at": "2026-12-18 09:00"}, pl
    said = "2026년 12월 18일 처분, 당일 14시에 전달했습니다"
    pl = P.verify({"values": [{"field": "처분서 전달 일시", "quote": "당일 14시에 전달했습니다"}]}, said, ["delivered_at"])
    assert dict(pl.items).get("delivered_at") == "2026-12-18 14:00", pl
    # 날짜가 둘이면 어느 날인지 알 수 없다
    said = "2026년 12월 17일 의결, 2026년 12월 18일 처분이고 같은 날 오전 9시에 처분서 직접 줬어요"
    pl = P.verify({"values": [{"field": "처분서 전달 일시", "quote": "같은 날 오전 9시에 처분서 직접 줬어요"}]}, said, ["delivered_at"])
    assert not pl.items and pl.need_year, pl
    # 가리키는 말이 없으면 날짜를 가져오지 않는다
    said = "2026년 12월 18일이고 오전 9시에 처분서 직접 줬어요"
    pl = P.verify({"values": [{"field": "처분서 전달 일시", "quote": "오전 9시에 처분서 직접 줬어요"}]}, said, ["delivered_at"])
    assert not pl.items and pl.need_year, pl
