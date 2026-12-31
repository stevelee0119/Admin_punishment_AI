"""법적 규칙 8개의 판정(2026-12-31 군 법무관 검토 답변 반영 — `docs/법무검토_답변_2026-12-31.md`).

기대값은 조문 원문과 법무 검토 답변에서 손으로 계산했다. 조문·답변만으로 하나로 정해지지 않는 경우는 '확인 필요'여야 한다.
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


def test_all_eight_are_reviewed():
    assert {r.rule_id for r in _legal()} == NAMES
    assert all(r.review_state == "reviewed" and r.source_ids for r in _legal())


def test_unreviewed_rule_would_show_its_calculation_but_never_judge():
    """검토 전 규칙을 다루는 길은 남아 있다(새 법적 규칙을 더할 때): 판정을 내지 않고 계산만 참고로 보인다."""
    import dataclasses
    late = _case(hearing_datetime="2026-12-10 14:00", attend_received_at="2026-12-07 09:00")
    rule = next(r for r in _legal() if r.rule_id == "R05_NOTICE_PERIOD")
    out = rule.evaluate(late, {})
    assert out.status == "fail" and engine.shown(rule, out) == ("fail", out.message)
    draft = dataclasses.replace(rule, review_state="under_review")
    status, text = engine.shown(draft, out)
    assert status == "needs_confirmation" and text.startswith("법무 검토 전 계산(참고)") and "2026. 12. 6." in text
    surcharge = dataclasses.replace(next(r for r in _legal() if r.rule_id == "R02_SURCHARGE"), review_state="under_review")
    out = surcharge.evaluate(_case([_act("2026-11-10", content="욕설하였다")], surcharge_applicable="no"), {})
    assert out.status == "not_applicable" and engine.shown(surcharge, out)[0] == "needs_confirmation"


def test_reviewed_rules_judge_through_the_api(api):
    from tests.conftest import new_case
    c = new_case(api)
    r = api.patch(f"/v1/cases/{c['id']}/facts", {"expected_revision": c["revision"], "changes": [{"path": "/subject/rank", "value": "중사"}]})
    assert r.status_code == 200, r.text

    def row():
        ev = api.post(f"/v1/cases/{c['id']}/evaluate", {"purpose": "transition"}, mutate=False).json()["data"]
        return next(x for x in ev["results"] if x["rule_id"] == "R01_JURISDICTION")
    api.patch("/v1/settings", {"values": {"authority.title": "제7연대장"}})
    got = row()
    assert got["status"] == "pass" and got["review_state"] == "reviewed" and "제7연대장" in got["message"]
    api.patch("/v1/settings", {"values": {"authority.title": "2중대장"}})
    assert row()["status"] == "fail"


def test_failed_blocking_rule_is_an_open_item():
    """미충족인 차단 규칙(시효·징계권자)은 지난 단계의 '확인 N' 표시에 나온다(단계 이동을 막지는 않는다)."""
    case = {**_case(rank="중사"), "status": "active"}
    assert "징계권자" in engine.open_items(case, 1, {"authority_title": "2중대장"})
    assert "징계권자" not in engine.open_items(case, 1, {"authority_title": "제7연대장"})


# ---- 시효(군인사법 제60조의3, 법률 제20538호 부칙 제3조, 민법 제160조) ----
@pytest.mark.parametrize("day, years, last", [
    (date(2023, 3, 5), 3, date(2026, 3, 5)),
    (date(2021, 2, 28), 3, date(2024, 2, 28)),  # 법무 검토 Q1-1: 발생일과 같은 날까지(윤년이어도 2. 29.가 아님)
    (date(2024, 2, 28), 3, date(2027, 2, 28)),
    (date(2022, 12, 31), 5, date(2027, 12, 31)),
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


def test_demand_day_is_the_day_the_authority_signed():
    # 법무 검토 Q1-2: 요구한 날 = 징계사실조사결과보고서에 '징계의결요구'로 결재한 날(위원회 접수일이 아님)
    out = _run("R01_LIMITATION", _case([_act("2026-11-10", charge_category=OTHER)]))
    assert out.status == "pass" and "결재한 날" in out.message and "접수" not in out.message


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
    ("중사", "제1군단장", "needs_confirmation"),    # 조문·검토 답변에 이름이 없는 직위는 읽지 않는다
    ("대위", "육군교육사령관", "pass"),             # 법무 검토 Q2-2: 사령관·학교장은 장성급 지휘관
    ("대위", "육군보병학교장", "pass"),
    ("준장", "특수전사령관", "fail"),               # 장성에 대한 징계권은 장관·합참의장·참모총장
    ("대위", "부사령관", "needs_confirmation"),
    ("대위", "군수지원단장", "needs_confirmation"),  # 단장·대장은 개별 판단
    ("중사", "제7보급대장", "needs_confirmation"),  # '이에 준하는 부대의 장'인지 모름
    ("중사", "부대대장", "needs_confirmation"),     # 지휘관이 아님
    (None, "제1대대장", "needs_confirmation"),
    ("중사", None, "needs_confirmation"),
])
def test_jurisdiction(rank, title, status):
    out = _run("R01_JURISDICTION", _case(rank=rank), authority_title=title)
    assert out.status == status, out.message


def test_general_grade_reading_is_flagged():
    out = _run("R01_JURISDICTION", _case(rank="대위"), authority_title="육군보병학교장")
    assert "장성급" in out.message and "법무 검토" in out.message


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


def test_late_notice_may_be_cured_by_attending_without_objection():
    # 법무 검토 Q4-3: 3일 미보장에 동의했거나 이의 없이 출석해 진술하면 통지 하자는 치유된 것으로 본다.
    # '이의 없이'는 기록에 없으므로 출석 기록이 있으면 미충족이라 하지 않고 확인을 부탁한다.
    late = {"hearing_datetime": "2026-12-10 14:00", "attend_received_at": "2026-12-08 09:00"}
    out = _run("R05_NOTICE_PERIOD", _case(**late))
    assert out.status == "fail" and "동의" in out.message and "치유" in out.message
    out = _run("R05_NOTICE_PERIOD", _case(**late, participation="징계심의대상자 본인이 출석하였음."))
    assert out.status == "needs_confirmation" and "치유" in out.message and "2015두54759" in out.message
    out = _run("R05_NOTICE_PERIOD", _case(**late, participation="징계심의대상자는 출석하지 않았음."))
    assert out.status == "fail"


# ---- 의견제출기한(행정절차법 제21조제3항, 법무 검토 Q5-1: 도달한 날부터 센다) ----
@pytest.mark.parametrize("received, deadline, status", [
    ("2026-12-01", "2026-12-11", "pass"),
    ("2026-12-01", "2026-12-10", "fail"),
    ("2026-12-03", "2026-12-11", "fail"),                # 통지일(12. 1.)부터는 10일이지만 도달일부터는 8일
    ("2026-12-03", "2026-12-13", "pass"),
    (None, "2026-12-11", "needs_confirmation"),          # 도달일을 모름: 12. 1.까지 도달해야 충족
    (None, "2026-12-10", "fail"),                        # 통지일부터 세어도 모자라면 도달일이 언제든 모자람
    (None, None, "needs_confirmation"),
    ("2026-11-30", "2026-12-11", "needs_confirmation"),  # 도달일이 통지일보다 앞: 날짜 확인
])
def test_opinion_period(received, deadline, status):
    c = _case(referral_decision="not_required", authority_referral="warning", prenotice_date="2026-12-01",
              prenotice_received_date=received, opinion_deadline=deadline)
    out = _run("R05W_PERIOD", c)
    assert out.status == status, out.message
    if received is None and deadline == "2026-12-11":
        assert "2026. 12. 1." in out.message and "도달" in out.message


# ---- 위원회(징계령 제5조·제14조) ----
def _m(spec):
    """'장O 위O 부X': 첫 글자 = 위원장(장교)·위원(장교)·부사관·준사관·모름, 뒤 = 출석/불참/미정, '제' = 제척."""
    kind = {"장": ("위원장", "장교"), "위": ("위원", "장교"), "부": ("위원", "부사관"), "준": ("위원", "준사관"), "모": ("위원", None)}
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
    # 법무 검토 Q6-4: 제척·기피·회피 위원은 전체 위원 수에서 뺀다 — 6명 중 1명 제척이면 5명의 과반수(3명)
    ("상등병", "장O 부O 위O 위X 위X 위X제", "pass"),
    ("상등병", "장O 부O 위X 위X 위X제", "fail"),         # 4명 중 2명: 4명 이하 구성은 3명 이상
    # 법무 검토 Q6-1: 준사관도 하급자 사건의 위원이 될 수 있다
    ("중사", "장O 준O 부O", "pass"),
    ("상등병", "장O 준O 부O", "pass"),
    ("대위", "장O 위O 준O", "needs_confirmation"),       # 장교 사건의 준사관 위원: 선임인지 확인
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


def test_same_gender_members_must_attend():
    # 법무 검토 Q6-6: 피해자와 같은 성별의 위원은 임명만으로는 모자라고 의결에 참석해야 요건이 충족된다
    act = _act("2026-11-10", charge_category=SEX, content="여성 하사 피해자 A를 추행하였다")
    ms = [{**m, "gender": g} for m, g in zip(_m("장O 위O 위X 부O 위O"), "남여여남남")]
    out = _run("R06_QUORUM", _case([act], rank="상등병", members=ms))    # 여성 2명 임명(5명의 1/3 충족), 1명 불참
    assert out.status == "needs_confirmation" and "참석" in out.message
    ms[2]["attendance"] = "출석"
    assert _run("R06_QUORUM", _case([act], rank="상등병", members=ms)).status == "pass"


# ---- 적법성심사(군인사법 제59조의2) ----
@pytest.mark.parametrize("cf, status", [
    ({}, "needs_confirmation"),
    ({"decision_disposition": "근신"}, "not_applicable"),
    ({"decision_disposition": "군기교육"}, "needs_confirmation"),
    ({"decision_disposition": "군기교육", "legality_requested_date": "2026-12-12"}, "needs_confirmation"),
    ({"decision_disposition": "군기교육", "legality_reply": "적법 의견"}, "pass"),
    ({"decision_disposition": "군기교육", "authority_action": "확인"}, "fail"),
    # 법무 검토 Q7-2: 군기교육 의결은 심사 대상이고, 회신을 받은 뒤 감경하는 데는 별도 심사가 필요 없다
    ({"decision_disposition": "군기교육", "authority_action": "감경", "final_disposition": "근신", "legality_reply": "적법 의견"}, "pass"),
    ({"decision_disposition": "군기교육", "authority_action": "감경", "final_disposition": "근신"}, "needs_confirmation"),
    ({"decision_disposition": "군기교육", "legality_review": "not_applicable"}, "fail"),
    # 법무 검토 Q7-3: 강등 의결을 감경해 군기교육이 된 경우는 심사 대상이 아니다(위원회가 군기교육을 의결한 경우만)
    ({"decision_disposition": "강등", "authority_action": "감경", "final_disposition": "군기교육"}, "not_applicable"),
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


@pytest.mark.parametrize("rank, kind, period, extra, words", [
    # 법무 검토 Q8-4: 처분을 한 날 = 처분서를 교부한 날, 그날을 첫날로 센다
    ("중사", "근신", "10일", {"delivered_at": "2026-12-20 10:00"}, ["2026. 12. 20.", "2026. 12. 29."]),
    ("중사", "감봉", "2개월", {"delivered_at": "2026-12-20 10:00"}, ["2027. 2. 19."]),
    ("중사", "정직", "2개월", {"delivered_at": "2026-12-31 10:00"}, ["2027. 2. 28."]),   # 해당일이 없으면 그 달 말일
    ("상등병", "군기교육", "5일", {"delivered_at": "2026-12-20 10:00", "edu_planned_date": "2026-12-22"}, ["2026. 12. 26.", "입소 예정일"]),
])
def test_period_end_day(rank, kind, period, extra, words):
    out = _run("R09_EXECUTION", _case(rank=rank, final_disposition=kind, final_period=period, legality_reply="적법", **extra))
    assert out.status == "pass", out.message
    for w in words:
        assert w in out.message, out.message


def test_period_end_day_needs_the_start_day():
    out = _run("R09_EXECUTION", _case(rank="중사", final_disposition="근신", final_period="10일"))
    assert out.status == "pass" and "교부한 날" in out.message and "2026" not in out.message
    out = _run("R09_EXECUTION", _case(rank="상등병", final_disposition="군기교육", final_period="5일", delivered_at="2026-12-20 10:00"))
    assert out.status == "pass" and "시작일부터" in out.message and "2026" not in out.message   # 군기교육은 교부일이 아니라 시작일


@pytest.mark.parametrize("cf, status", [
    ({"approval_reply": "승인함"}, "pass"),
    ({"approval_reply": "불승인"}, "needs_confirmation"),
    ({"approval_needed": "no"}, "pass"),   # 징계권자가 임용권자보다 상급자 등(제58조제3항 단서) — 담당자가 답한 값
    ({}, "needs_confirmation"),
])
def test_demotion_approval(cf, status):
    assert _run("R09_EXECUTION", _case(rank="상등병", final_disposition="강등", **cf)).status == status
