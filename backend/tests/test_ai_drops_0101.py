"""AI 결과를 버린 까닭을 종류만 남긴다(2027-01-01 리팩토링 1단계). 사건 내용·담당자 말은 로그에 들어가지 않는다."""
import logging

import pytest

from app.dialogue import change, choose, intent, interpret, kinds, place, polish, qa, recommend, structure, trace, where

SECRET = "가상일병홍길순"


def boom(*_a, **_k):
    raise ValueError(SECRET)


@pytest.fixture
def drops(caplog):
    caplog.set_level(logging.INFO, logger="da")
    logging.getLogger("da").propagate = True
    return lambda: [r.getMessage() for r in caplog.records if "AI 결과 버림" in r.getMessage()]


class Ai:
    def __init__(self, out=None):
        self.out = out

    def complete_json(self, *_a, **_k):
        if self.out is None:
            boom()
        return self.out


@pytest.mark.parametrize("name, call", [
    ("change", lambda: change.ask_with(boom, [], SECRET)),
    ("choose", lambda: choose.ask_with(boom, "q", ["a"], SECRET)),
    ("intent", lambda: intent.route_with(boom, SECRET, "q", [])),
    ("interpret", lambda: interpret.read_with(boom, SECRET, [])),
    ("kinds", lambda: kinds.ask_with(boom, SECRET)),
    ("place", lambda: place.ask_with(boom, SECRET, "q", [])),
    ("polish", lambda: polish.ask_with(boom, SECRET)),
    ("qa", lambda: qa.select(Ai(), SECRET, [{"label": "1", "text": "글이다.", "document_name": "법", "article_locator": "제1조"}])),
    ("recommend", lambda: recommend.ai_charges(SECRET, None, None, Ai())),
    ("structure", lambda: structure.ask_with(boom, SECRET)),
    ("where", lambda: where.ask_with(boom, SECRET)),
])
def test_failed_call_is_named_without_case_text(drops, monkeypatch, name, call):
    monkeypatch.setattr(interpret, "build_user", lambda *a: "")
    monkeypatch.setattr(qa, "fit", lambda a, q, s, *r: s)
    call()
    assert drops() == [f"AI 결과 버림 [{name}] 호출 실패"]


def test_rejected_answers_say_which_check_stopped_them(drops):
    assert choose.check({"choice": 9, "quote": "첫째"}, ["a", "b"], "첫째로 할게요") is None
    assert choose.check({"choice": 1, "quote": "없는 말"}, ["a", "b"], "첫째로 할게요") is None
    assert choose.check({"choice": 0}, ["a", "b"], "첫째로 할게요") is None  # 고르지 않았다는 답은 버린 것이 아니다
    assert where.choose({"장소": "없는 곳"}, "행정반에서 때림") == (False, None)
    assert recommend.ai_charges("행위", None, None, Ai({"건명": ["지어낸 건명"]})) == []
    assert structure.apply("때렸다", {"비위": True, "날짜": ["행위"], "끝": []}) is None
    assert polish.polish("징계혐의자는 때렸다.", lambda s: "병장은 때렸다.")[1]
    assert drops() == [f"AI 결과 버림 [{t}] {w}" for t, w in (("choose", "목록 밖"), ("choose", "원문에 없음"), ("where", "원문에 없음"),
                                                              ("recommend", "목록 밖"), ("structure", "검사에 걸림"), ("polish", "검사에 걸림"))]


def test_unknown_reason_is_not_written_as_is(drops):
    trace.dropped("polish", f"인용({SECRET})")
    assert drops() == ["AI 결과 버림 [polish] 기타"]
