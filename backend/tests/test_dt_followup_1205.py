"""5~10단계 일시 되묻기: 앞서 들은 부분에 추가 답을 합친다(빠진 것은 채우고 겹치면 새 값). 사용자 요청 2026-12-05. 가상 값만."""
from __future__ import annotations

from app.dialogue import late
from app.dialogue import late_when
from tests.test_dialogue_s5_10 import cf, q, start
from tests.test_place_1205 import fake_placer, notices, say


def _to_hearing(api):
    c = start(api, 5)
    for t in ("대대 징계위원회요", "대대장", "2026년 12월 1일"):
        m = say(api, c, t, 5)
    assert q(m)["slot"] == "hearing"
    return c


def test_dt_parts_reads_each_part():
    assert late_when.dt_parts("12. 3. 14:00") == {"y": None, "md": "12-03", "hm": "14:00"}
    assert late_when.dt_parts("2026") == {"y": 2026, "md": None, "hm": None}
    assert late_when.dt_parts("2026. 12. 3. 14:00") == {"y": 2026, "md": "12-03", "hm": "14:00"}
    assert late_when.dt_parts("본관 1210호") == {"y": None, "md": None, "hm": None}
    assert late_when._without_dt("12. 3. 14:00, 대대 본부 회의실") == "대대 본부 회의실"


def test_year_followup_completes_dot_date(api):
    c = _to_hearing(api)
    m = say(api, c, "12. 3. 14:00", 5)
    assert q(m)["text"] == "몇 년도였나요?" and not cf(api, c, "hearing_place")
    say(api, c, "2026", 5)
    assert cf(api, c, "hearing_datetime")["value"] == "2026-12-03 14:00"


def test_followup_overrides_overlap(api):
    c = _to_hearing(api)
    say(api, c, "12. 3. 14:00", 5)
    say(api, c, "2026년 12월 4일", 5)  # 날짜가 겹치면 새로 말한 날짜, 시각은 앞 답 유지
    assert cf(api, c, "hearing_datetime")["value"] == "2026-12-04 14:00"


def test_time_followup_and_new_date(api):
    c = _to_hearing(api)
    m = say(api, c, "2026년 12월 3일, 대대 본부 회의실", 5)
    assert "몇 시" in q(m)["text"] and cf(api, c, "hearing_place")["value"] == "대대 본부 회의실"
    say(api, c, "12월 5일 오후 2시", 5)
    assert cf(api, c, "hearing_datetime")["value"] == "2026-12-05 14:00"


def test_time_only_then_date(api):
    c = _to_hearing(api)
    m = say(api, c, "14시요", 5)
    assert q(m)["slot"] == "hearing" and not cf(api, c, "hearing_datetime")
    say(api, c, "2026년 12월 3일", 5)
    assert cf(api, c, "hearing_datetime")["value"] == "2026-12-03 14:00"


def test_ai_placed_partial_date_completed_by_followup(api):
    c = start(api, 5)  # 위원회 이름 질문에 다른 칸 일시를 연도 없이 말함
    pl = fake_placer([("위원회 개최 일시", "12. 3. 14:00")])
    m = say(api, c, "12. 3. 14:00에 열려요", 5, pl)
    assert not cf(api, c, "hearing_datetime") and "몇 년도였나요?" in q(m)["text"]
    m = say(api, c, "2026년", 5)
    assert cf(api, c, "hearing_datetime")["value"] == "2026-12-03 14:00"
    assert any("위원회 개최 일시로 넣었어요" in t for t in notices(m))


# ---- 출석통지서 도달 기한(군인 징계령 제9조①) 안내·경고 ----
def _notes(m):
    return [x["payload"] for x in m if x["type"] == "notice"]


def _fix_now(monkeypatch, y, mo, d, h=9):
    from datetime import datetime
    monkeypatch.setattr(late_when, "_now", lambda: datetime(y, mo, d, h, 0))


def test_hearing_datetime_gives_deadline(api, monkeypatch):
    _fix_now(monkeypatch, 2026, 11, 20)
    c = _to_hearing(api)
    m = say(api, c, "2026. 12. 3. 14:00, 대대 본부 회의실", 5)
    n = [p for p in _notes(m) if "도달" in p["text"]]
    assert n and "2026. 11. 30. 14:00 이전까지" in n[0]["text"] and n[0]["level"] == "info"
    assert {s["id"] for s in n[0]["sources"]} >= {"DEC_MDD:제9조"}


def test_hearing_within_three_days_of_now_warns(api, monkeypatch):
    _fix_now(monkeypatch, 2026, 12, 1)
    c = _to_hearing(api)
    m = say(api, c, "2026. 12. 3. 14:00, 대대 본부 회의실", 5)
    n = [p for p in _notes(m) if "위반 소지" in p["text"]]
    assert n and n[0]["level"] == "warning" and "3일이 남지 않았어요" in n[0]["text"]
    assert n[0]["procedural"] and n[0]["highlight"] == ["군인 징계령 제9조제1항 위반 소지가 있어요."] and n[0]["highlight"][0] in n[0]["text"]  # 화면 형광 표시


def test_late_delivery_warns(api, monkeypatch):
    _fix_now(monkeypatch, 2026, 11, 20)
    c = _to_hearing(api)
    say(api, c, "2026. 12. 3. 14:00, 대대 본부 회의실", 5)
    for _ in range(4):  # 찾아오는 방법 등 사이 질문을 지나 전달 질문까지
        m = say(api, c, "없어요", 5)
        if "전달" in q(m)["text"] or "받" in q(m)["text"]:
            break
    m = say(api, c, "둘 다 2026년 12월 3일 10시에 직접 줬어요", 5)
    assert cf(api, c, "attend_received_at")["value"] == "2026-12-03 10:00"
    n = [p for p in _notes(m) if "위반 소지" in p["text"]]
    assert n and n[0]["level"] == "warning" and "출석통지서·요구 고지서를 받은 일시(2026. 12. 3. 10:00)가" in n[0]["text"] and "2026. 11. 30. 14:00" in n[0]["text"]
    assert n[0]["highlight"] == ["군인 징계령 제9조제1항(개최일 3일 전 도달) 위반 소지가 있어요."] and n[0]["highlight"][0] in n[0]["text"]


# ---- 6단계 제척: 일상어(친척)·조문 원문 되묻기(훈령 제30조, 사용자 요청 2026-12-05) ----
from tests.test_dialogue_s5_10 import MEMBERS, mem  # noqa: E402


def _s6(api):
    c = start(api, 6)
    m = say(api, c, MEMBERS, 6)
    assert q(m)["slot"] == "recusal"
    return c


def test_relative_word_is_kinship_recusal(api):
    c = _s6(api)
    m = say(api, c, "인사과장(위원 중 1명)이 징계심의대상자의 친척이야.", 6)
    rec = {x["position"]: x["recusal"] for x in mem(api, c)}
    assert rec["인사과장"] == "제척" and rec["작전과장"] == "해당 없음"
    note = next(x["payload"] for x in m if x["type"] == "notice" and "제30조제1항제1호" in x["payload"]["text"])
    assert "민법 제777조" in note["text"] and "8촌 이내의 혈족" in note["text"]
    assert {s["id"] for s in note["sources"]} >= {"ADM_3084:제30조"}
    # 절차 문제 안내는 경고 상자 + 핵심 형광 표시(2026-12-05 사용자 요청)
    assert note["procedural"] and all(h in note["text"] for h in note["highlight"])
    assert note["highlight"][0].strip().startswith("인사과장") and "제30조제1항제1호" in note["highlight"][0]
    assert "이 위원은 해당 안건의 심의·의결에서 빠져야 해요" in note["highlight"]


def test_unclear_answer_shows_article_and_asks_ho(api):
    c = _s6(api)
    m = say(api, c, "인사과장이 대상자랑 좀 얽혀 있어요", 6)
    n = next(x["payload"] for x in m if x["type"] == "notice" and "제30조 원문" in x["payload"]["text"])
    assert {s["id"] for s in n["sources"]} >= {"ADM_3084:제30조"}
    assert q(m)["slot"] == "recusal" and "1호" in q(m)["text"]
    m = say(api, c, "2호에 해당해요", 6)  # 위원은 앞 답(인사과장)에서
    rec = {x["position"]: x["recusal"] for x in mem(api, c)}
    assert rec["인사과장"] == "제척" and rec["주임원사"] == "해당 없음"
    assert any("제30조제1항제2호" in x["payload"]["text"] for x in m if x["type"] == "notice")
    assert q(m)["slot"] != "recusal"


def test_unclear_then_none(api):
    c = _s6(api)
    say(api, c, "위원 중 한 명이 좀 걸려요", 6)
    m = say(api, c, "해당 없어요", 6)
    assert all(x["recusal"] == "해당 없음" for x in mem(api, c)) and q(m)["slot"] != "recusal"
