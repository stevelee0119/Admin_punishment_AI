"""법적 규칙 8개의 판정 기준(2026-12-31 작성, 군 법무관 검토 대기 — 엔진은 검토 전에는 이 판정을 화면에 내지 않는다).

기대값은 조문 원문에서 손으로 계산했다(국가법령정보센터 시행 중 원문과 대조). 조문만으로 하나로 정해지지 않는 경우는 '확인 필요'여야 한다.
"""
from datetime import date

import pytest

from app.rules import engine, legal

NAMES = {"R01_LIMITATION", "R01_JURISDICTION", "R02_SURCHARGE", "R05_NOTICE_PERIOD", "R05W_PERIOD", "R06_QUORUM", "R07_LEGALITY", "R09_EXECUTION"}


def _k(d):
    return {k: {"value": v, "knowledge_state": "known"} for k, v in d.items() if v is not None}


def _act(day=None, end=None, **f):
    if end:
        f |= {"date_mode": "range", "date_start": day, "date_end": end}
    elif day:
        f |= {"date_mode": "exact", "date_exact": day}
    return {"id": "a", "fields": _k(f)}


def _case(acts=(), rank=None, members=(), **cf):
    return {"case_fields": _k(cf), "acts": list(acts), "parties": [], "votes": [], "subject": _k({"rank": rank}),
            "members": [{"id": str(i), "fields": _k(m)} for i, m in enumerate(members)]}


@pytest.fixture(autouse=True)
def today(monkeypatch):
    monkeypatch.setattr(legal, "_today", lambda: date(2026, 12, 31))


def _run(rule_id, case, **ctx):
    return next(r for r in engine.REGISTRY if r.rule_id == rule_id).evaluate(case, ctx)


def _legal():
    return [r for r in engine.REGISTRY if r.category == "legal"]


def test_all_eight_wait_for_legal_review():
    assert {r.rule_id for r in _legal()} == NAMES
    assert all(r.review_state == "under_review" and r.source_ids for r in _legal())


def test_unreviewed_rule_shows_its_calculation_but_never_judges():
    late = _case(hearing_datetime="2026-12-10 14:00", attend_received_at="2026-12-07 09:00")
    rule = next(r for r in _legal() if r.rule_id == "R05_NOTICE_PERIOD")
    out = rule.evaluate(late, {})
    assert out.status == "fail"
    status, text = engine.shown(rule, out)
    assert status == "needs_confirmation" and text.startswith("법무 검토 전 계산(참고)") and "2026. 12. 6." in text
    # 판정이 아닌 결과(확인 필요, 절차 갈래에 따른 해당 없음)는 그대로
    out = rule.evaluate(_case(), {})
    assert engine.shown(rule, out) == (out.status, out.message)
    period = next(r for r in _legal() if r.rule_id == "R05W_PERIOD")
    assert engine.shown(period, period.evaluate(_case(), {}))[0] == "not_applicable"
    # '법에 따라 해당 없음'도 판정이다: 검토 전에는 내지 않는다
    for rule_id, case in (("R07_LEGALITY", _case(decision_disposition="근신")),
                          ("R02_SURCHARGE", _case([_act("2026-11-10", content="욕설하였다")], surcharge_applicable="no"))):
        rule = next(r for r in _legal() if r.rule_id == rule_id)
        out = rule.evaluate(case, {})
        assert out.status == "not_applicable" and engine.shown(rule, out)[0] == "needs_confirmation"


def test_review_switch_turns_judging_on(api):
    """법무관 검토 뒤 review_state만 바꾸면 판정이 켜진다(지금은 꺼져 있음)."""
    import dataclasses

    from tests.conftest import new_case
    c = new_case(api)
    r = api.patch(f"/v1/cases/{c['id']}/facts", {"expected_revision": c["revision"], "changes": [{"path": "/subject/rank", "value": "상등병"}]})
    assert r.status_code == 200, r.text
    api.patch("/v1/settings", {"values": {"authority.title": "2중대장"}})

    def status():
        ev = api.post(f"/v1/cases/{c['id']}/evaluate", {"purpose": "transition"}, mutate=False).json()["data"]
        return next(x for x in ev["results"] if x["rule_id"] == "R01_JURISDICTION"), ev
    row, ev = status()
    assert row["status"] == "needs_confirmation" and row["review_state"] == "under_review" and "2중대장" in row["message"]
    assert not [x for x in ev["results"] if x["category"] == "legal" and x["status"] in ("pass", "fail")]
    old = engine.REGISTRY[:]
    try:
        engine.REGISTRY[:] = [dataclasses.replace(x, review_state="reviewed") if x.rule_id == "R01_JURISDICTION" else x for x in old]
        row, _ev = status()
        assert row["status"] == "pass" and not row["message"].startswith("법무 검토 전")
    finally:
        engine.REGISTRY[:] = old


# ---- 시효(군인사법 제60조의3, 법률 제20538호 부칙 제3조, 민법 제160조) ----
@pytest.mark.parametrize("day, years, last", [
    (date(2023, 3, 5), 3, date(2026, 3, 5)),
    (date(2021, 2, 28), 3, date(2024, 2, 29)),  # 기산일 3. 1. → 3년 뒤 3. 1.의 전날
    (date(2024, 2, 28), 3, date(2027, 2, 28)),  # 기산일 2. 29.에 해당하는 날이 없으면 그 달 말일
    (date(2024, 2, 29), 3, date(2027, 2, 28)),
])
def test_limitation_last_day(day, years, last):
    assert legal.years_last_day(day, years) == last


OTHER, SEX, MONEY = "품위유지의무위반(음주운전)", "품위유지의무위반(성폭력등)", "청렴의무위반(법 제56조의2제1항제1호에 해당하는 비위)"
BROAD = "품위유지의무위반(그 밖의 비행사실)"  # 세부 항목이 '기타·그 밖의'인 건명은 유형이 정해지지 않는다


@pytest.mark.parametrize("day, demand, charge, status, words", [
    ("2026-11-10", None, None, "pass", ["2029. 11. 10."]),               # 어느 유형이든 3년 안
    ("2023-12-31", None, None, "pass", ["2026. 12. 31."]),               # 마지막 날(오늘)
    ("2023-06-01", None, OTHER, "fail", ["2026. 6. 1."]),
    ("2023-06-01", None, None, "needs_confirmation", ["5년", "2028. 6. 1."]),  # 유형을 아직 모름
    ("2023-06-01", "2026-05-31", OTHER, "pass", []),                     # 이미 한 요구는 요구일로 본다
    ("2023-06-01", None, MONEY, "needs_confirmation", ["5년", "2028. 6. 1."]),
    ("2021-06-01", None, MONEY, "fail", []),                             # 5년도 지남
    ("2023-06-01", None, SEX, "fail", ["2024. 12. 3.", "종전"]),          # 개정 전 사유는 성 비위도 3년
    ("2024-12-02", "2028-01-10", SEX, "fail", []),
    ("2024-12-03", "2028-01-10", SEX, "needs_confirmation", ["10년", "2034. 12. 3."]),
    ("2024-12-03", "2035-01-10", SEX, "fail", []),
    ("2023-06-01", None, BROAD, "needs_confirmation", ["5년"]),          # 건명만으로는 제56조의2 사유가 아닌지 알 수 없음
    ("2021-06-01", None, BROAD, "fail", []),
    ("2024-01-10", None, OTHER, "pass", ["2027. 1. 10.", "10일 남았"]),   # 임박하면 남은 날을 알린다
])
def test_limitation(day, demand, charge, status, words):
    out = _run("R01_LIMITATION", _case([_act(day, charge_category=charge)], referral_date=demand))
    assert out.status == status, out.message
    for w in words:
        assert w in out.message, out.message


def test_limitation_of_a_period_is_judged_only_when_both_ends_agree():
    # 기간으로 적힌 일: 계속된 일련의 행위면 마지막 날 기준(85누841)이지만, 그런 행위인지는 담당자가 본다
    run = lambda a, b: _run("R01_LIMITATION", _case([_act(a, b, charge_category=OTHER)]))  # noqa: E731
    assert run("2024-03-01", "2024-06-01").status == "pass"                    # 첫날 기준으로도 3년 안
    out = run("2022-01-01", "2024-06-01")
    assert out.status == "needs_confirmation" and "2027. 6. 1." in out.message and "일련의 행위" in out.message
    assert run("2022-01-01", "2023-06-01").status == "fail"                    # 마지막 날 기준으로도 지남


def test_limitation_reports_the_worst_act():
    out = _run("R01_LIMITATION", _case([_act("2026-11-10", charge_category=OTHER), _act("2023-06-01", charge_category=OTHER)]))
    assert out.status == "fail" and "두 번째" in out.message


@pytest.mark.parametrize("extra", [
    {"acts": [_act(charge_category=OTHER)]},                                             # 일자 모름
    {"acts": [_act("2023-06-01", charge_category=OTHER)], "notice_kind": "수사기관"},     # 제3항 특례가 있을 수 있음
    {"acts": [_act("2023-12-20", charge_category=OTHER)]},                                # 말일이 막 지남: 휴일이었는지 확인
    {"acts": [_act("2023-06-01", charge_category="청렴의무위반(기타)", content="군수품을 훔쳤다")]},  # 제56조의2①2호(절도)일 수 있음
])
def test_limitation_leaves_open_questions_open(extra):
    assert _run("R01_LIMITATION", _case(**extra)).status == "needs_confirmation"


def test_limitation_not_asked_when_no_demand():
    assert _run("R01_LIMITATION", _case([_act("2020-01-01")], referral_decision="not_required", authority_referral="warning")).status == "not_applicable"


# ---- 징계권자(군인사법 제58조제1항) ----
@pytest.mark.parametrize("rank, title, status", [
    ("상등병", "제1대대 2중대장", "pass"),
    ("상등병", "본부중대장", "pass"),
    ("중사", "2중대장", "fail"),
    ("중사", "제1대대장", "needs_confirmation"),   # 경징계만
    ("중사", "제7연대장", "pass"),
    ("대위", "제1대대장", "fail"),
    ("대위", "제7연대장", "needs_confirmation"),
    ("중령(진)", "제12보병사단장", "pass"),
    ("준장", "제12보병사단장", "fail"),
    ("준장", "육군참모총장", "pass"),
    ("중사", "제1군단장", "needs_confirmation"),    # 조문에 이름이 없는 직위는 읽지 않는다
    ("중사", "제7보급대장", "needs_confirmation"),  # '이에 준하는 부대의 장'인지 모름
    ("중사", "부대대장", "needs_confirmation"),     # 지휘관이 아님
    (None, "제1대대장", "needs_confirmation"),
    ("중사", None, "needs_confirmation"),
])
def test_jurisdiction(rank, title, status):
    out = _run("R01_JURISDICTION", _case(rank=rank), authority_title=title)
    assert out.status == status, out.message


def test_minor_only_authority_cannot_impose_major():
    run = lambda **cf: _run("R01_JURISDICTION", _case(rank="중사", **cf), authority_title="제1대대장").status  # noqa: E731
    assert run(decision_disposition="정직") == "fail"
    assert run(decision_disposition="감봉") == "pass"
    assert run(decision_disposition="정직", final_disposition="감봉") == "pass"  # 감경
    # 5단계에서 말한 징계권자 직위가 설정보다 먼저다
    assert _run("R01_JURISDICTION", _case(rank="중사", authority_title="제7연대장"), authority_title="2중대장").status == "pass"


# ---- 징계부가금(제56조의2) ----
@pytest.mark.parametrize("flag, content, status", [
    ("yes", "업체에서 금품을 받았다", "needs_confirmation"),
    ("no", "후임병에게 욕설하였다", "not_applicable"),
    ("no", "군수품을 훔쳤다", "needs_confirmation"),
    (None, "후임병에게 욕설하였다", "needs_confirmation"),
])
def test_surcharge(flag, content, status):
    assert _run("R02_SURCHARGE", _case([_act("2026-11-10", content=content)], surcharge_applicable=flag)).status == status


# ---- 출석통지(징계령 제9조제1항) ----
@pytest.mark.parametrize("cf, status", [
    ({}, "needs_confirmation"),
    ({"hearing_datetime": "2026-12-10 14:00"}, "needs_confirmation"),
    ({"hearing_datetime": "2026-12-10 14:00", "attend_received_at": "2026-12-06 23:59"}, "pass"),
    ({"hearing_datetime": "2026-12-10 14:00", "attend_received_at": "2026-12-07 00:00"}, "fail"),
    ({"hearing_datetime": "2026-12-10 14:00", "attend_received_at": "2026-12-07 09:00", "notice_special": "훈련 일정"}, "needs_confirmation"),
    # 3일 기준은 출석통지서에만 있다: 요구 고지서가 늦은 것은 이 조문 위반이 아니다
    ({"hearing_datetime": "2026-12-10 14:00", "attend_received_at": "2026-12-05 09:00", "notice_received_at": "2026-12-08 09:00"}, "pass"),
    ({"hearing_datetime": "2026-12-10 14:00", "attend_doc_status": "undeliverable"}, "needs_confirmation"),
])
def test_notice_period(cf, status):
    assert _run("R05_NOTICE_PERIOD", _case(**cf)).status == status


# ---- 의견제출기한(행정절차법 제21조제3항) ----
@pytest.mark.parametrize("deadline, status", [("2026-12-11", "pass"), ("2026-12-10", "fail"), (None, "needs_confirmation")])
def test_opinion_period(deadline, status):
    c = _case(referral_decision="not_required", authority_referral="warning", prenotice_date="2026-12-01", opinion_deadline=deadline)
    assert _run("R05W_PERIOD", c).status == status


# ---- 위원회(징계령 제5조·제14조) ----
def _m(spec):
    """'장O 위O 부X': 첫 글자 = 위원장(장교)·위원(장교)·부사관·모름, 뒤 = 출석/불참/미정."""
    kind = {"장": ("위원장", "장교"), "위": ("위원", "장교"), "부": ("위원", "부사관"), "모": ("위원", None)}
    out = []
    for x in spec.split():
        role, typ = kind[x[0]]
        out.append({"role": role, "member_type": typ, "attendance": {"O": "출석", "X": "불참", "?": None}[x[1]],
                    "recusal": "제척" if x[2:] == "제" else None})
    return out


@pytest.mark.parametrize("rank, members, status", [
    ("상등병", "장O 위O 부O", "pass"),
    ("상등병", "장O 위O", "fail"),                       # 3명 미만
    ("상등병", " ".join(["장O"] + ["부O"] * 7), "fail"),  # 7명 초과
    ("상등병", "장O 위O 부X", "fail"),                   # 4명 이하 구성은 3명 이상 출석, 부사관도 없음
    ("상등병", "장O 위X 부O 위O", "pass"),
    ("상등병", "장O 위X 부O 위X 위X", "fail"),           # 5명 중 2명
    ("상등병", "장X 위O 부O 위O 위O", "pass"),           # 위원장 불참은 차상위 서열자가 대행(제6조제2항)
    ("상등병", "장O 위O 위O", "fail"),                   # 부사관 위원 없음
    ("상등병", "장O 모O 모O", "needs_confirmation"),     # 신분을 모름
    ("상등병", "장? 위? 부?", "needs_confirmation"),     # 출석 전
    ("대위", "장O 위O 위O", "pass"),
    ("대위", "장O 위O 부O", "fail"),                     # 장교 사건 위원은 장교
    ("상등병", "장O 위O 부O 위O제", "needs_confirmation"),  # 제척된 위원이 출석으로 남음
    ("상등병", "장O 위O 위X제", "fail"),                 # 제척 뒤 2명
])
def test_quorum(rank, members, status):
    out = _run("R06_QUORUM", _case(rank=rank, members=_m(members)))
    assert out.status == status, out.message


def test_quorum_shows_gender_shortfall_for_sexual_case():
    ms = [{**m, "gender": "남"} for m in _m("장O 위O 부O")]
    out = _run("R06_QUORUM", _case([_act("2026-11-10", charge_category=SEX, content="여성 하사 피해자 A를 추행하였다")], rank="상등병", members=ms))
    assert out.status == "needs_confirmation" and "제5조제3항" in out.message
    ms[1]["gender"] = "여"
    case = _case([_act("2026-11-10", charge_category=SEX, content="여성 하사 피해자 A를 추행하였다")], rank="상등병", members=ms)
    assert _run("R06_QUORUM", case).status == "pass"


# ---- 적법성심사(군인사법 제59조의2) ----
@pytest.mark.parametrize("cf, status", [
    ({}, "needs_confirmation"),
    ({"decision_disposition": "근신"}, "not_applicable"),
    ({"decision_disposition": "군기교육"}, "needs_confirmation"),
    ({"decision_disposition": "군기교육", "legality_requested_date": "2026-12-12"}, "needs_confirmation"),
    ({"decision_disposition": "군기교육", "legality_reply": "적법 의견"}, "pass"),
    ({"decision_disposition": "군기교육", "authority_action": "확인"}, "fail"),
    # 의결은 군기교육인데 다른 처분으로 감경: 훈령 제42조는 '의결한 경우' 요청하게 하지만 법은 군기교육처분만 말한다
    ({"decision_disposition": "군기교육", "authority_action": "감경", "final_disposition": "근신"}, "needs_confirmation"),
    ({"decision_disposition": "군기교육", "legality_review": "not_applicable"}, "fail"),
    # 강등을 한 단계 감경해 군기교육이 된 경우
    ({"decision_disposition": "강등", "authority_action": "감경", "final_disposition": "군기교육"}, "needs_confirmation"),
    ({"decision_disposition": "강등", "authority_action": "감경", "final_disposition": "군기교육", "legality_reply": "적법"}, "pass"),
])
def test_legality(cf, status):
    assert _run("R07_LEGALITY", _case(**cf)).status == status


# ---- 처분 종류·기간(군인사법 제57조, 징계령 제24조) ----
@pytest.mark.parametrize("rank, kind, period, status", [
    ("상등병", "근신", "15일", "pass"), ("상등병", "근신", "16일", "fail"),
    ("중사", "근신", "10일", "pass"), ("중사", "근신", "15일", "fail"),
    ("중사", "정직", "3월", "pass"), ("중사", "정직", "4개월", "fail"), ("중사", "감봉", "1개월", "pass"),
    ("상등병", "군기교육", "15일", "pass"), ("상등병", "군기교육", "20일", "fail"),
    ("상등병", "휴가단축", "6일", "fail"),
    ("상등병", "휴가단축", "5일", "needs_confirmation"),  # 복무기간 총 15일은 사건 정보에 없음
    ("상등병", "정직", "1월", "fail"), ("중사", "군기교육", "5일", "fail"),  # 신분에 없는 처분
    ("하사", "강등", None, "fail"), ("소위", "강등", None, "fail"),          # 부사관 → 병, 장교 → 준사관 불가
    ("이등병", "강등", None, "fail"),
    ("상등병", "강등", None, "needs_confirmation"),       # 승인 전(제58조제3항제4호)
    ("중사", "강등", None, "pass"),                       # 부사관 강등은 승인 대상에 없다(제3호는 파면·해임)
    ("중사", "해임", None, "needs_confirmation"), ("대위", "강등", None, "needs_confirmation"),
    ("중사", "견책", None, "pass"), ("중사", "불문", None, "not_applicable"),
    ("중사", "정직", None, "needs_confirmation"), ("중사", "정직", "30일", "needs_confirmation"),
    (None, "근신", "12일", "needs_confirmation"),
])
def test_disposition_range(rank, kind, period, status):
    out = _run("R09_EXECUTION", _case(rank=rank, decision_disposition=kind, decision_period=period))
    assert out.status == status, out.message


def test_period_rule_says_when_it_starts_but_makes_no_dates():
    out = _run("R09_EXECUTION", _case(rank="상등병", final_disposition="군기교육", final_period="5일", disposition_date="2026-12-20"))
    assert out.status == "pass" and "시작일부터" in out.message and "2026" not in out.message


@pytest.mark.parametrize("cf, status", [
    ({"approval_reply": "승인함"}, "pass"),
    ({"approval_reply": "불승인"}, "needs_confirmation"),
    ({"approval_needed": "no"}, "pass"),   # 징계권자가 임용권자보다 상급자 등(제58조제3항 단서) — 담당자가 답한 값
    ({}, "needs_confirmation"),
])
def test_demotion_approval(cf, status):
    assert _run("R09_EXECUTION", _case(rank="상등병", final_disposition="강등", **cf)).status == status
