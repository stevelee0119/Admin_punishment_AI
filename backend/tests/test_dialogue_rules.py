"""대화 엔진 2: 일시(연도·월·일·시간) 규칙과 가치판단 표현 구체화 판정. 가상 문장만."""
from __future__ import annotations

from app.dialogue import concrete, when
from app.inference import extract as X
from app.inference import extract_dates


def test_year_missing_is_asked_not_guessed():
    w = when.parse("11월 3일 저녁 9시 반쯤이요.")
    assert w.dates == [] and "year" in w.missing and w.time_text == "21:30"


def test_full_datetime():
    w = when.parse("2026년 11월 20일 새벽 2시에 위병소 근무 중에 허락 없이 PX 앞 자판기에 갔다가 2시 30분쯤 돌아왔어요.")
    assert w.dates == ["2026-11-20"] and w.time_text == "02:00~02:30" and w.missing == []


def test_time_missing_is_asked():
    w = when.parse("2026년 11월 3일이요.")
    assert w.dates == ["2026-11-03"] and w.missing == ["time"]


def test_time_unknown():
    assert when.parse("2026년 11월 20일인데 시간은 모르겠어요.").time_text == "시간불상"


def test_second_date_uses_first_year():
    assert when.parse("2026년 11월 3일, 7일, 10일 세 번이었어요").dates == ["2026-11-03", "2026-11-07", "2026-11-10"]


def test_clock_formats():
    assert when.parse("2026. 11. 3. 21:30경").time_text == "21:30"
    assert when.parse("2026년 11월 3일 오후 2시").time_text == "14:00"
    assert when.parse("2026년 11월 3일 밤 11시 15분").time_text == "23:15"


def test_ask_texts():
    assert when.ask(["year"]) == "몇 년도였나요?"
    assert "시간 모름" in when.ask(["time"])


def test_extract_no_longer_guesses_year():
    hits = extract_dates.find_dates("11월 3일 생활관에서", known_only=False)
    assert hits and hits[0].inferred_year and hits[0].value is None
    assert extract_dates.find_dates("11월 3일 생활관에서") == []


def test_value_words_need_concrete():
    assert concrete.category("후임한테 폭언을 했어요") == "speech"
    assert concrete.category("“이 새끼야 똑바로 안 해?”라고 소리를 질렀대요") is None
    assert concrete.category("위병 근무 때 근무지를 이탈했어요") == "duty"
    assert concrete.category("동기를 폭행했어요") == "violence"
    assert concrete.category("주먹으로 어깨를 2회 때렸어요") is None
    assert concrete.category("PX에서 과자를 샀어요") is None
    assert "바보 멍청이" in concrete.prompt("speech")
    assert "주먹으로 왼쪽 어깨를 2회 때렸다" in concrete.prompt("violence")
