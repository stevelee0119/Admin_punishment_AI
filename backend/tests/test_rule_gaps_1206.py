"""규칙만으로 읽지 못하던 흔한 답 꼴(2026-12-06, 전체 흐름 평가 개발 세트에서 찾은 일반 결함).

문장 목록이 아니라 꼴로 고친다:
- '모르다'의 활용형(모릅니다·몰랐어요·모른다·모를)은 모두 '모름' 답. '나중에'는 지난 사실 서술('나중에 받았어요')이면 모름이 아니다.
- 건의: '요구' 뒤에 조사가 끼어도 부정('요구는 하지 않을게요')이면 불요구.
- 비위 당시 소속·직책: '같아요'와 함께 따로 말한 값('그때는 일병이었고')은 그 값으로, 나머지만 지금 값.
- 의무 조항: '제' 없이 조 번호만 말해도('26조', '기본법 25조') 조문으로 읽는다(의무 규정 범위 밖 번호는 짐작하지 않음).
- 처분 기간을 고유어로 말해도('근신 열흘', '감봉 한 달') 숫자 기간으로 읽는다.
"""
from __future__ import annotations

import pytest

from app.dialogue import duty as D
from app.dialogue import engine as E
from app.dialogue import late as L
from app.dialogue import questions as QS
from app.dialogue import cells
from app.dialogue import engine_read
from app.dialogue import engine_slots
from app.dialogue import read_act
from app.dialogue import read_base
from app.dialogue import read_fix
from app.inference import extract_dates
from app.inference import extract_fields
from tests.test_dialogue_engine import _case, _db, fake_extractor
from tests.test_dialogue_review import _new


def _items(its):
    return {i["path"]: (i.get("value") if i.get("state", "known") == "known" else f'<{i.get("state")}>') for i in its}


# ---- 모름 ----
@pytest.mark.parametrize("text", ["왜 그랬는지는 아직 모릅니다", "그건 몰랐어요", "본인도 모른다고 합니다", "아직은 모를 것 같아요",
                                  "나중에 알려 드릴게요", "나중에", "나중에 확인해서 말씀드릴게요", "잘 모르겠어요", "모름"])
def test_unknown_forms(text):
    assert read_base._is_unknown(text), text  # noqa: SLF001


@pytest.mark.parametrize("text", ["처음에 수령을 거부했다가 나중에 받았어요", "나중에 사과했다고 합니다", "그 자리에서는 부인하다가 나중에 인정했습니다"])
def test_later_fact_is_not_unknown(text):
    assert not read_base._is_unknown(text), text  # noqa: SLF001


# ---- 건의: 부정 ----
@pytest.mark.parametrize("text", ["징계의결요구는 하지 않을게요", "요구는 안 하려고요", "의결 요구를 하지 않는 것으로 건의합니다", "요구까지는 하지 않겠습니다",
                                  "징계의결 불요구로 건의합니다", "요구하지 않기로 했어요"])
def test_referral_negated_is_not_required(api, text):
    c = _new(api)
    its, *_ = QS.answer("decision", cells.Question("decision", ""), _case(api, c), text, {}, fake_extractor)  # noqa: SLF001
    assert _items(its).get("/case/referral_decision") == "not_required", (text, its)


@pytest.mark.parametrize("text", ["징계의결을 요구하는 것으로 건의할게요", "요구로 하겠습니다", "징계위원회에 넘기기로 했어요"])
def test_referral_request_still_read(api, text):
    c = _new(api)
    its, *_ = QS.answer("decision", cells.Question("decision", ""), _case(api, c), text, {}, fake_extractor)  # noqa: SLF001
    assert _items(its).get("/case/referral_decision") == "request", (text, its)


# ---- 비위 당시 ----
def test_at_act_same_except_stated_rank(api):
    c = _new(api, subject=True)
    case = _case(api, c)
    got = _items(read_act._at_act_items(case, "그때는 일병이었고 소속이랑 직책은 같아요"))  # noqa: SLF001
    assert got["/subject/rank_at_act"] in ("일병", "일등병") and got["/subject/unit_at_act"] == "제3보병대대 1중대" and got["/subject/position_at_act"] == "운전병"


def test_at_act_same_except_stated_position(api):
    c = _new(api, subject=True)
    got = _items(read_act._at_act_items(_case(api, c), "소속은 같은데 그때는 행정병이었어요"))  # noqa: SLF001
    assert got["/subject/position_at_act"] == "행정병" and got["/subject/unit_at_act"] == "제3보병대대 1중대"


@pytest.mark.parametrize("text", ["네, 같아요.", "지금이랑 똑같아요", "같습니다"])
def test_at_act_plain_same_unchanged(api, text):
    c = _new(api, subject=True)
    got = _items(read_act._at_act_items(_case(api, c), text))  # noqa: SLF001
    assert got == {"/subject/unit_at_act": "제3보병대대 1중대", "/subject/rank_at_act": "상등병", "/subject/position_at_act": "운전병"}


# ---- 의무 조항: '제' 없는 조 번호 ----
@pytest.mark.parametrize("text,loc", [("26조로 해 주세요", "제26조"), ("기본법 25조", "제25조"), ("군인복무기본법 23조 1항", "제23조"), ("27조 1항 1호", "제27조"), ("법 제25조", "제25조")])
def test_citation_without_je(api, text, loc):
    c = _new(api)
    assert D.citation_text(text) is not None, text
    out = D.from_citation(_db(api), text, None) or ""
    cho = D.citation_choices(_db(api), text, None)
    assert loc in out or cho, (text, out)


@pytest.mark.parametrize("text", ["3조로 나눠서 근무했습니다", "2조 인원이 먼저 갔어요", "군인은 상관의 명령에 복종하여야 한다"])
def test_non_citations_left_alone(api, text):
    assert D.citation_text(text) is None or D.from_citation(_db(api), text, None) is None


# ---- 처분 기간을 고유어로 ----
@pytest.mark.parametrize("text,want", [("군기교육 열흘 3표 근신 열흘 2표", [("군기교육", "10일", "3"), ("근신", "10일", "2")]),
                                       ("근신 보름 2표, 감봉 한 달 1표", [("근신", "15일", "2"), ("감봉", "1개월", "1")]),
                                       ("근신 10일 3표", [("근신", "10일", "3")])])
def test_spoken_periods_in_votes(api, text, want):
    c = _new(api)
    its, *_ = QS.answer("vote", cells.Question("vote", ""), _case(api, c), text, {})
    got = _items(its)
    for i, (d, p, n) in enumerate(want, start=1):
        assert got[f"/votes/+{i}/disposition"] == d and got[f"/votes/+{i}/period"] == p and got[f"/votes/+{i}/count"] == n, (text, got)


def test_spoken_period_words_not_touched_elsewhere():
    assert L.spoken_period("하루 종일 근무함") == "하루 종일 근무함"  # 처분 이름 뒤가 아니면 그대로
    assert L.spoken_period("근신 열흘") == "근신 10일" and L.spoken_period("감봉 두 달") == "감봉 2개월"


# ---- '같은 소속·직책이었나요?'에 그렇다고만 답함 ----
@pytest.mark.parametrize("text", ["네", "넵", "ㅇㅇ 동일함", "그대로예요", "변동 없습니다", "맞아요", "예 동일합니다"])
def test_at_act_yes_means_same(api, text):
    c = _new(api, subject=True)
    got = _items(read_act._at_act_items(_case(api, c), text))  # noqa: SLF001
    assert got == {"/subject/unit_at_act": "제3보병대대 1중대", "/subject/rank_at_act": "상등병", "/subject/position_at_act": "운전병"}, (text, got)


@pytest.mark.parametrize("text", ["아니요, 그때는 2중대 행정병이었어요", "아뇨 본부중대였습니다"])
def test_at_act_no_with_values_reads_values(api, text):
    c = _new(api, subject=True)
    got = _items(read_act._at_act_items(_case(api, c), text))  # noqa: SLF001
    assert got.get("/subject/unit_at_act") not in (None, "제3보병대대 1중대", text), (text, got)


# ---- 전해 들은 말 ----
@pytest.mark.parametrize("text", ["결과만 알려달래요", "일정은 알려 달라고 했어요", "결과는 알려 달랍니다"])
def test_reported_request_is_a_statement(text):
    from app.dialogue import intent as I
    assert not I.is_ambiguous(text) and not I.likely_question(text), text


@pytest.mark.parametrize("text", ["결과를 알려 줘", "절차를 알려 주세요", "기한이 언제인지 알려 달라"])
def test_request_to_program_still_asking(text):
    from app.dialogue import intent as I
    assert I.is_ambiguous(text), text


@pytest.mark.parametrize("text,want", [("진행한대요", "proceed"), ("그대로 진행한답니다", "proceed"), ("진행하기로 했어요", "proceed"),
                                       ("진행 안 한대요", "not_proceed"), ("진행하지 않는답니다", "not_proceed"), ("일단 보류한대요", "not_proceed")])
def test_proceed_reported(api, text, want):
    c = _new(api)
    its, *_ = QS.answer("proceed", cells.Question("proceed", ""), _case(api, c), text, {}, fake_extractor)  # noqa: SLF001
    assert _items(its).get("/case/proceed_decision") == want, (text, its)


@pytest.mark.parametrize("text", ["진행할지는 아직 모르겠어요", "진행 여부는 미정입니다"])
def test_proceed_undecided_not_stored_as_proceed(api, text):
    c = _new(api)
    its, *_ = QS.answer("proceed", cells.Question("proceed", ""), _case(api, c), text, {}, fake_extractor)  # noqa: SLF001
    assert _items(its).get("/case/proceed_decision") != "proceed", (text, its)


@pytest.mark.parametrize("text", ["안 바뀌었어요", "바뀐 건 없습니다", "달라진 게 없어요"])
def test_at_act_unchanged_means_same(api, text):
    c = _new(api, subject=True)
    got = _items(read_act._at_act_items(_case(api, c), text))  # noqa: SLF001
    assert got.get("/subject/unit_at_act") == "제3보병대대 1중대" and got.get("/subject/position_at_act") == "운전병", (text, got)


@pytest.mark.parametrize("text", ["ㅇㅇ 맞음", "넵", "네 맞아요", "맞습니다"])
def test_decision_proposal_confirmed_by_short_agreement(api, text):
    c = _new(api)
    st = {"proposal": {"disposition": "근신", "period": "10일"}}
    its, *_ = QS.answer("decision_result", cells.Question("decision_result", ""), _case(api, c), text, st)
    got = _items(its)
    assert got.get("/case/decision_disposition") == "근신" and got.get("/case/decision_period") == "10일", (text, got)


@pytest.mark.parametrize("text", ["아니요", "아닙니다 다시 볼게요"])
def test_decision_proposal_not_confirmed_by_no(api, text):
    c = _new(api)
    st = {"proposal": {"disposition": "근신", "period": "10일"}}
    its, *_ = QS.answer("decision_result", cells.Question("decision_result", ""), _case(api, c), text, st)
    assert "/case/decision_disposition" not in _items(its)


# ---- 행위 문장 속 동기: 앞 마디가 서술로 끝난 뒤(쉼표)의 '…다는 이유로'는 통째로 동기 ----
def _circ(clause):
    its, _ = read_act._act_items(clause)  # noqa: SLF001
    return next((i["value"] for i in its if i["path"].endswith("/circumstance")), None)


@pytest.mark.parametrize("clause,want", [
    ("2생활관에서 피해자 A(후임 일병)의 뺨을 손바닥으로 2회 때렸는데, 청소를 안 했다는 이유로 그랬대요.", "청소를 안 했다는 이유로"),
    ("행정반에서 후임의 어깨를 밀쳤고, 보고를 늦게 했다는 이유로 그랬다고 합니다.", "보고를 늦게 했다는 이유로"),
])
def test_motive_clause_after_comma_keeps_its_object(clause, want):
    assert _circ(clause) == want, _circ(clause)


def test_motive_inside_action_clause_still_drops_action_words():
    """한 마디 안의 동기('…중령에게 똑바로 하라는 이유로 …때렸다')는 예전처럼 행위의 상대·목적어를 뺀다(회귀 방지)."""
    c = _circ("후임으로 인수인계 중이던 이진석 중령에게 똑바로 하라는 이유로 엉덩이를 한대 때렸다")
    assert c == "똑바로 하라는 이유로", c


# ---- 피해자 의사: '진술서'는 서류 이름이지 진술하겠다는 뜻이 아니다 ----
def _prefs(api, text):
    c = _new(api)
    case = _case(api, c)
    case["parties"] = [{"id": "p1", "fields": {"relation": {"value": "피해자", "knowledge_state": "known"}}}]
    its, *_ = QS.answer("victim_prefs", cells.Question("victim_prefs", ""), case, text, {}, fake_extractor)  # noqa: SLF001
    return _items(its)


@pytest.mark.parametrize("text", ["증거자료는 피해자 B 진술서 하나만 넣을게요", "진술조서는 어제 받았습니다"])
def test_statement_document_is_not_statement_intent(api, text):
    assert "/parties/p1/statement_intent" not in _prefs(api, text), text


@pytest.mark.parametrize("text,want", [("진술은 안 한대요. 일정 안내도 필요없고 결과만 알려달래요", "no"), ("위원회에 나와서 진술하고 싶대요", "yes"),
                                       ("진술은 하지 않겠답니다", "no")])
def test_statement_intent_reported(api, text, want):
    assert _prefs(api, text).get("/parties/p1/statement_intent") == want, text


def test_victim_prefs_reported_all_three(api):
    got = _prefs(api, "진술은 안 한대요. 일정 안내도 필요없고 결과만 알려달래요")
    assert got.get("/parties/p1/schedule_notice") == "no" and got.get("/parties/p1/result_notice") == "yes", got


# ---- 신청 일자: 날짜 속 마침표에서 문장을 자르지 않는다 ----
@pytest.mark.parametrize("text,date,method", [("2026.12.4 서면 신청", "2026-12-04", "서면"), ("2026. 12. 4. 문자로 신청했어요", "2026-12-04", "문자"),
                                              ("어제 연락이 왔어요. 2026년 12월 4일에 서면으로 신청했습니다.", "2026-12-04", "서면")])
def test_request_date_with_dots(text, date, method):
    v = {"id": "p1", "fields": {}}
    got = _items(engine_read._victim_request_items(v, text))  # noqa: SLF001
    assert got.get("/parties/p1/schedule_request_date") == date and got.get("/parties/p1/schedule_request_method") == method, (text, got)


# ---- 받는 곳: '보내다·올리다·알리다'의 활용꼴(보낼게요·보냈어요·올렸습니다) ----
@pytest.mark.parametrize("slot,path,text,want", [
    ("recipient_report", "/case/recipient_report", "연대 법무실로 보낼게요", "연대 법무실"),
    ("recipient_report", "/case/recipient_report", "직근 상급부대 법무실로 보냈어요", "직근 상급부대 법무실"),
    ("recipient_report", "/case/recipient_report", "사단 법무참모부에 올렸습니다", "사단 법무참모부"),
    ("recipient_report", "/case/recipient_report", "연대 법무실로 보내요", "연대 법무실"),          # 예전부터 읽던 꼴
    ("recipient_report", "/case/recipient_report", "연대 법무실", "연대 법무실"),                     # 이름만
    ("order", "/case/recipient_order", "인사과로 보냈어요", "인사과"),
    ("order", "/case/recipient_order", "인사과에 알릴 거예요", "인사과"),
    ("order", "/case/recipient_order", "인사과로 통보해요", "인사과"),                               # 예전부터 읽던 꼴
    ("edu_recipient", "/case/recipient_edu", "사단 인사처로 보낼 예정입니다", "사단 인사처"),
    ("edu_recipient", "/case/recipient_edu", "사단 인사처로 의뢰해요", "사단 인사처"),                # 예전부터 읽던 꼴
])
def test_recipient_with_conjugated_send_verbs(api, slot, path, text, want):
    c = _new(api)
    its, *_ = QS.answer(slot, cells.Question(slot, ""), _case(api, c), text, {})
    assert _items(its).get(path) == want, (text, its)


# ---- 날짜: 연도를 월·일 바로 뒤에 말한 꼴('11월 25일 2026년에 …') ----
# 연도를 짐작하는 것이 아니라 바로 뒤에 적힌 연도를 읽는다. 떨어져 있거나('…받았고 2026년 예산…') '2026년도'·다음 날짜의 연도면 읽지 않는다.
@pytest.mark.parametrize(("text", "want"), [
    ("11월 25일 2026년에 군사경찰대에서 수사개시 통보서 받았습니다", ["2026-11-25"]),
    ("11. 25. 2026년에 받았어요", ["2026-11-25"]),
    ("12월 3일, 2026년입니다", ["2026-12-03"]),
    ("2026년 11월 25일에 받았습니다", ["2026-11-25"]),
    ("11월 25일에 받았고 2026년 예산과는 무관합니다", []),
    ("11월 25일 2026년도 사건입니다", []),
    ("11월 25일 2026년 12월 1일 두 번입니다", ["2026-12-01"]),
])
def test_year_right_after_month_day(text, want):
    from app.inference import extract as X
    assert [h.value for h in extract_dates.find_dates(text)] == want, text


def test_notice_date_with_trailing_year():
    from app.inference import extract as X
    text = "11월 25일 2026년에 군사경찰대에서 수사개시 통보서 받았습니다"
    got = {x.path: x.value for x in X.rule_extract(text, extract_fields.SPECS["s01_notice"], {})}
    assert got.get("/case/notice_date") == "2026-11-25", got


# ---- 2차(2026-12-06, 실제 모델 평가 뒤): 규칙이 놓치거나 잘못 넣던 꼴 ----
def _late(slot, text, cf=None):
    case = {"subject": {}, "case_fields": {k: {"value": v, "knowledge_state": "known"} for k, v in (cf or {}).items()},
            "acts": [], "parties": [], "materials": [], "members": [], "settings": {}}
    its, _c, fol, _fl = QS.answer(slot, cells.Question(slot, ""), case, text, {})
    return _items(its), fol


@pytest.mark.parametrize(("text", "com", "auth"), [
    ("제3보병대대 징계위원회에 요구하고 징계권자는 대대장님입니다.", "제3보병대대 징계위원회", "대대장"),   # 직위 뒤 '님'
    ("3보병대대 징계위원회, 징계권자 대대장", "3보병대대 징계위원회", "대대장"),                             # 조사 없이
    ("징계권자는 3대대장님이세요", None, "3대대장"),
    ("징계권자: 사단장", None, "사단장"),
    ("본부근무대장님이 징계권자입니다", None, "본부근무대장"),
    ("3대대 징계위원회이고 징계권자는 3대대장이에요", "3대대 징계위원회", "3대대장"),                          # 예전부터 읽던 꼴
    ("본부근무대장이 징계권자입니다", None, "본부근무대장"),
])
def test_authority_title_forms(text, com, auth):
    assert L.committee_parts(text) == (com, auth), text


def test_authority_word_is_not_read_from_other_words():
    """'징계권자' 뒤에 직위가 아닌 말이 오면 읽지 않는다."""
    for text in ("징계권자 확인 중입니다", "징계권자는 아직 몰라요", "징계권자 결재 받았어요"):
        assert L.committee_parts(text)[1] is None, text


@pytest.mark.parametrize("text", ["2026-12-15 14시 대대 본부 회의실", "2026-12-15 14:00 대대 본부 회의실", "2026년 12월 15일 14시 대대 본부 회의실",
                                  "2026. 12. 15. 14:00 대대 본부 회의실"])
def test_hearing_place_after_any_date_form(text):
    got, _fol = _late("hearing", text)
    assert got.get("/case/hearing_datetime") == "2026-12-15 14:00" and got.get("/case/hearing_place") == "대대 본부 회의실", (text, got)


def test_order_note_does_not_take_the_rest_of_the_verb_or_a_date():
    """통보처 뒤에 남은 말이 서술어의 나머지('하고 …')이거나 날짜를 말한 마디면 메모로 넣지 않는다. 명령(발령)을 말한 날짜는 명령 발령일."""
    got, _ = _late("order", "인사과로 통보하고 명령은 2026년 12월 19일에 냈어요")
    assert got == {"/case/recipient_order": "인사과", "/case/order_date": "2026-12-19"}, got
    got, _ = _late("order", "인사과로 통보했고 2026년 12월 19일에 발령됐어요")
    assert got == {"/case/recipient_order": "인사과", "/case/order_date": "2026-12-19"}, got
    got, _ = _late("order", "인사과로 통보하고 2026년 12월 19일에 교육대에 입소해요")   # 명령을 말한 날짜가 아니다
    assert got == {"/case/recipient_order": "인사과"}, got
    got, _ = _late("order", "인사과로 통보해요")
    assert got == {"/case/recipient_order": "인사과"}, got
    got, _ = _late("order", "인사과로 통보해요. 전역 예정자라 빨리 처리해 달라고 했습니다")              # 메모는 예전처럼
    assert got["/case/recipient_order"] == "인사과" and "전역 예정자" in got["/case/order_request_note"], got


def test_edu_place_does_not_include_a_particle_word_and_doc_topic_names_recipient():
    """'의뢰 공문은 교육대로 보낼게요': 공문을 보내는 곳(의뢰 수신처)을 말한 것이다. 기관 이름에 앞 낱말('공문은')을 붙이지 않는다."""
    got, _ = _late("edu", "2026년 12월 21일 입소 예정이고 의뢰 공문은 교육대로 보낼게요")
    assert got == {"/case/edu_planned_date": "2026-12-21", "/case/recipient_edu": "교육대"}, got
    got, _ = _late("edu", "2027년 1월 5일 사단 군기교육대 입소 예정이고 공문은 사단 인사처로 보낼게요")
    assert got == {"/case/edu_planned_date": "2027-01-05", "/case/edu_place": "사단 군기교육대", "/case/recipient_edu": "사단 인사처"}, got
    got, _ = _late("edu", "2027년 1월 5일, 사단 군기교육대로 의뢰해요")                                   # 예전부터 읽던 꼴(기관)
    assert got == {"/case/edu_planned_date": "2027-01-05", "/case/edu_place": "사단 군기교육대"}, got
    got, _ = _late("edu", "2027년 1월 5일 사단 군기교육대 입소 예정이에요")
    assert got == {"/case/edu_planned_date": "2027-01-05", "/case/edu_place": "사단 군기교육대"}, got
    got, _ = _late("edu", "입소일은 2027년 1월 5일이고 기관은 군단 군기교육대예요")
    assert got.get("/case/edu_place") == "군단 군기교육대", got


def test_report_recipient_with_a_date_in_between():
    got, _ = _late("recipient_report", "연대 법무실로 2026년 12월 22일에 보고할 예정입니다")
    assert got == {"/case/recipient_report": "연대 법무실", "/case/report_date": "2026-12-22"}, got
    got, _ = _late("recipient_report", "직근 상급부대 법무실로 보내요")
    assert got == {"/case/recipient_report": "직근 상급부대 법무실"}, got
    got, _ = _late("recipient_report", "사단 법무참모부")
    assert got == {"/case/recipient_report": "사단 법무참모부"}, got


@pytest.mark.parametrize(("text", "names"), [
    ("피해자 A 진술서랑 목격자 이가상 일병 진술서 두 개요", ["피해자 A 진술서", "목격자 이가상 일병 진술서"]),
    ("피해자 A 진술서와 목격자 이가상 일병 진술서", ["피해자 A 진술서", "목격자 이가상 일병 진술서"]),
    ("피해자 A 진술서하고 CCTV 영상이요", ["피해자 A 진술서", "CCTV 영상"]),
    ("피해자 A 진술조서, 근무일지 총 2건입니다", ["피해자 A 진술조서", "근무일지"]),
    ("피해자 A 진술서, 목격자 이가상 일병 진술서", ["피해자 A 진술서", "목격자 이가상 일병 진술서"]),          # 예전부터 읽던 꼴
    ("강한솔 소령, 한정훈 주무관의 진술서", ["강한솔 소령 진술서", "한정훈 주무관 진술서"]),
    ("이서현과 이지현의 진술서", ["이서현의 진술서", "이지현의 진술서"]),
    ("피해자 A 진술서 3건", ["피해자 A 진술서 3건"]),                                                  # 한 자료의 건수는 이름에 그대로
    ("CCTV 영상 2개", ["CCTV 영상 2개"]),
])
def test_material_list_conjunctions_and_trailing_count(text, names):
    assert [n for n, _d in engine_slots.material_entries(text)] == names, text


@pytest.mark.parametrize("text", ["감경하면 처분서는 감경한 걸로 쓰는 건지", "의결서를 다시 써야 하는 건지요", "그러면 통지를 다시 하는 건지"])
def test_contracted_indirect_question_is_not_a_plain_answer(text):
    """'…는 건지'(것인지)로 끝나는 말은 답으로 확신하지 않는다: AI가 있으면 AI에게, 없으면 '질문인가요, 답인가요?'로 되묻는다."""
    from app.dialogue import intent as I
    assert I.is_ambiguous(text) and I.likely_question(text), text


def test_contracted_indirect_question_does_not_change_the_case(api):
    from tests.test_dialogue_s5_10 import cf, start
    c = start(api, 7)
    rev = _case(api, c)["revision"]
    m = E.handle(_db(api), _case(api, c), 7, "감경하면 처분서는 감경한 걸로 쓰는 건지", fake_extractor, None)
    assert _case(api, c)["revision"] == rev and not cf(api, c, "authority_action"), m


def test_fix_sentence_after_a_label_answer(api):
    """'직책은 운전병이요. 아 그리고 계급 상병 아니고 병장이었네요': 첫 문장이 '항목은 값' 꼴이어도 뒤 문장의 고쳐 말하기를 읽는다."""
    c = _new(api, subject=True)
    case = _case(api, c)
    assert cells.val(case["subject"], "rank") == "상등병"
    st = {"flags": []}
    cur = cells.Question("service_number", "군번을 알면 알려 주세요.")
    rest, its = read_fix._inline_fixes(case, 1, st, cur, "군번은 25-71234567이요. 아 그리고 계급 상병 아니고 병장이었네요")  # noqa: SLF001
    assert _items(its) == {"/subject/rank": "병장"} and rest == "군번은 25-71234567이요.", (rest, its)
    m = E.handle(_db(api), case, 1, "군번은 25-71234567이요. 아 그리고 계급 상병 아니고 병장이었네요", fake_extractor, None)
    after = _case(api, c)
    assert cells.val(after["subject"], "rank") == "병장" and cells.val(after["subject"], "service_number") == "25-71234567", m
