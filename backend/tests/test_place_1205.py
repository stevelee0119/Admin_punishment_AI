"""5~10단계 칸별 답 모양 검사·AI 자리 고르기(2026-12-05 사용자 결정 a안: 바로 반영 + 알림 + 되돌리기). 가상 값만."""
from __future__ import annotations

from app.dialogue import engine as E
from app.dialogue import place as P
from app.dialogue import engine_text
from app.dialogue import read_base
from tests.test_dialogue_engine import _case, _db, fake_extractor
from tests.test_dialogue_s5_10 import cf, q, start


def say(api, c, text, step, placer=None):
    return E.handle(_db(api), _case(api, c), step, text, fake_extractor, None, placer=placer)


def fake_placer(values):
    calls = []

    def f(text, question, keys):
        calls.append(keys)
        return {"values": [{"field": k, "quote": v} for k, v in values]}
    f.calls = calls
    return f


def notices(m):
    return [x["payload"]["text"] for x in m if x["type"] == "notice"]


# ---- 모양 검사 ----
def test_shape_rejects_dates_questions_chatter():
    assert P.why_not("committee_name", "2026년 12월 1일에 요구했어요") == "datetime"
    assert P.why_not("committee_name", "위원회 이름은 어떻게 정하는 거") == "question"
    assert P.why_not("authority_title", "2026년 12월 10일 14시, 대대 본부 회의실") == "datetime"
    assert P.why_not("hearing_place", "정문에서 왼쪽 두 번째 건물") == "directions"
    assert P.why_not("hearing_place", "오후에") == "datetime"
    assert P.why_not("recipient_report", "잠깐만") == "chatter"
    assert P.why_not("fact_admission", "본인이 출석했고 변호인은 없었음") == "other"
    for k, v in (("committee_name", "대대 징계위원회"), ("committee_name", "3대대"), ("authority_title", "본부근무대장"),
                 ("hearing_place", "본관 2층 회의실"), ("hearing_directions", "정문 들어와서 오른쪽 첫 건물 2층"),
                 ("recipient_report", "직근 상급부대 법무실"), ("fact_admission", "모두 인정했음"),
                 ("result_summary", "근신 10일 처분을 했고 피해자에게 결과를 통보했음")):
        assert P.fits(k, v), (k, v)


def test_misfit_not_stored_without_ai(api):
    c = start(api, 5)
    m = say(api, c, "2026년 12월 1일에 요구했어요", 5)
    assert not cf(api, c, "committee_name") and not cf(api, c, "referral_date")
    assert "넣지 않았어요" in q(m)["text"] and q(m)["slot"] == "committee"


def test_chatter_waits(api):
    c = start(api, 5)
    m = say(api, c, "잠깐만요, 서류 좀 찾아볼게요", 5)
    assert not cf(api, c, "committee_name") and q(m)["text"].startswith("네, 확인하시고")


# ---- AI 자리 고르기 ----
def test_ai_places_date_into_referral_and_reasks_committee(api):
    c = start(api, 5)
    pl = fake_placer([("의결요구일", "2026년 12월 1일")])
    m = say(api, c, "2026년 12월 1일에 요구했어요", 5, pl)
    assert cf(api, c, "referral_date")["value"] == "2026-12-01" and not cf(api, c, "committee_name")
    assert any("의결요구일로 넣었어요" in t and "취소해 주세요" in t for t in notices(m))
    assert q(m)["slot"] == "committee"
    assert {"referral_date", "committee_name", "hearing_place"} <= set(pl.calls[0])  # 이 단계 빈 칸 목록을 넘긴다
    E.handle(_db(api), _case(api, c), 5, "취소해 주세요", fake_extractor, None)  # 되돌리기
    assert not cf(api, c, "referral_date").get("value")


def test_ai_places_datetime_and_place(api):
    c = start(api, 5)
    say(api, c, "대대 징계위원회요", 5)
    pl = fake_placer([("위원회 개최 일시", "2026년 12월 10일 14시"), ("위원회 장소", "대대 본부 회의실")])
    say(api, c, "2026년 12월 10일 14시, 대대 본부 회의실", 5, pl)
    assert cf(api, c, "hearing_datetime")["value"] == "2026-12-10 14:00"
    assert cf(api, c, "hearing_place")["value"] == "대대 본부 회의실" and not cf(api, c, "authority_title")


def test_ai_quote_must_be_in_text_and_have_year(api):
    c = start(api, 5)
    m = say(api, c, "2026년 12월 1일에 요구했어요", 5, fake_placer([("의결요구일", "2026년 12월 2일")]))  # 원문에 없는 구절
    assert not cf(api, c, "referral_date")
    m = say(api, c, "12월 1일 회의실에서 열려요", 5, fake_placer([("위원회 개최 일시", "12월 1일")]))
    assert not cf(api, c, "hearing_datetime") and "몇 년도였나요?" in q(m)["text"]


def test_ai_place_delivery_sets_status(api):
    c = start(api, 5)
    for t in ("대대 징계위원회요, 징계권자는 대대장이에요.", "2026년 12월 1일이요", "2026년 12월 10일 14시, 대대 본부 회의실이요."):
        say(api, c, t, 5)
    say(api, c, "고지서는 2026년 12월 3일 10시에 직접 줬어요", 5, fake_placer([("고지서 전달 일시", "2026년 12월 3일 10시")]))
    assert not cf(api, c, "hearing_directions")
    assert cf(api, c, "notice_doc_status")["value"] == "delivered" and cf(api, c, "notice_received_at")["value"] == "2026-12-03 10:00"


def test_date_slot_with_time_moves_to_delivery(api):
    c = start(api, 8)
    say(api, c, "2026년 12월 15일 9시에 직접 줬어요", 8, fake_placer([("처분서 전달 일시", "2026년 12월 15일 9시")]))
    assert not cf(api, c, "disposition_date") and cf(api, c, "delivered_at")["value"] == "2026-12-15 09:00"


def test_date_slot_with_time_kept_when_ai_agrees(api):
    c = start(api, 8)
    say(api, c, "2026년 12월 15일 9시에 결재했어요", 8, fake_placer([("처분일", "2026년 12월 15일")]))
    assert cf(api, c, "disposition_date")["value"] == "2026-12-15"


def test_question_in_slot_answered_not_stored(api):
    c = start(api, 5)
    m = say(api, c, "위원회 이름은 어떻게 정하는 거예요", 5, fake_placer([]))
    assert not cf(api, c, "committee_name") and any(x["type"] == "answer" for x in m)


def test_normal_answer_does_not_call_ai(api):
    c = start(api, 5)
    pl = fake_placer([("의결요구일", "2026년 12월 1일")])
    say(api, c, "대대 징계위원회요, 징계권자는 대대장이에요.", 5, pl)
    assert not pl.calls and cf(api, c, "committee_name")["value"] == "대대 징계위원회"


def test_verify_label_hint_and_shadowed_date():
    keys = ["disposition_date", "delivered_at"]
    t = "2026년 12월 15일 9시에 직접 줬어요"
    p = P.verify({"values": [{"field": "처분일 (날짜)", "quote": "2026년 12월 15일"},
                             {"field": "처분서 전달 일시 (날짜와 시간)", "quote": "2026년 12월 15일 9시"}]}, t, keys)
    assert dict(p.items) == {"delivery_status": "delivered", "delivered_at": "2026-12-15 09:00"}


def test_verify_place_strips_ending_and_rejects_relative_date():
    p = P.verify({"values": [{"field": "위원회 장소", "quote": "대대 본부 회의실에서 열려"}]}, "대대 본부 회의실에서 열려요", ["hearing_place"])
    assert p.items == [("hearing_place", "대대 본부 회의실")]
    assert P.why_not("hearing_place", "다음 주 화요일") == "datetime"
    assert P.why_not("hearing_place", "장소는 영내여야 하나") == "question"


def test_delivery_field_must_match_named_document():
    keys = ["notice_received_at", "attend_received_at"]
    t = "고지서는 2026년 12월 3일 10시에 직접 줬어요"
    p = P.verify({"values": [{"field": "출석통지서 전달 일시", "quote": "2026년 12월 3일 10시"}]}, t, keys)
    assert not p.items
    p = P.verify({"values": [{"field": "고지서 전달 일시", "quote": "2026년 12월 3일 10시"}]}, t, keys)
    assert dict(p.items) == {"notice_doc_status": "delivered", "notice_received_at": "2026-12-03 10:00"}


# ---- 가정 표현·입력 정규화(2026-12-05, ACASia_LAW korean_nlp·adversarial_engine 참고) ----
def test_hypothetical_tail_not_stored(api):
    c = start(api, 5)
    for t in ("징계권자가 연대장이라면 연대 징계위원회겠네요", "설령 대대장이 징계권자더라도 위원회는 연대에서 해요"):
        m = say(api, c, t, 5)
        assert not cf(api, c, "committee_name") and not cf(api, c, "authority_title")
        assert any(x["type"] == "answer" for x in m)


def test_zero_width_and_fullwidth_normalized(api):
    c = start(api, 5)
    say(api, c, "대대 징계위원회요, 징계권자는 대대장이에요.", 5)
    m = say(api, c, "２０２６년 １２월​ １일이요", 5)
    assert cf(api, c, "referral_date")["value"] == "2026-12-01"
    assert m[0]["payload"]["text"] == "２０２６년 １２월​ １일이요"  # 화면에는 원문 그대로
    assert read_base.normalize_input("ㅋㅋ ＡＩ") == "ㅋㅋ AI"


def test_conditional_question_not_stored_and_formal_negation():
    assert P.why_not("hearing_directions", "찾아오는 방법을 안 적으면 문제가 되나") == "question"
    assert engine_text.formal("인정하지 않은 건 아니에요") == "인정하지 않은 건 아님"
