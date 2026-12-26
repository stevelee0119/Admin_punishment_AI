"""2026-12-26 성능 개선 실험 브랜치(exp/perf-improvements-1226) 단위 시험.

대상:
- services/system.py: 삭제된 '입력 카드' 안내 문구 제거 및 현행 'AI 사용' 토글 안내
- retrieval/idle.py: 여유 메모리 부족 시 조기 유휴 해제(LOW_RAM_GB / LOW_RAM_IDLE_SECONDS)
- retrieval/guide.py: 선택적 Cross-Encoder 재정렬 및 점수 하한(min_rerank) 필터링·실패 폴백
- inference/explainer.py: 문장 단위 검증 스트리밍(on_sentence) — 안전 문장만 선전달, 위험 문장 차단
- inference/llm.py: stream=True 경로의 on_token 콜백 전달
- dialogue/style.py: 관형어미(ETM)+추상명사('후임을 때린 사실') '사실하였다' 비문 방지
- dialogue/engine_read.py: Kiwi 명사구 경계 기반 긴 장소명(3어절 이상) 확장
"""
from __future__ import annotations

import threading
import time
from pathlib import Path
from unittest.mock import MagicMock

from app.dialogue import engine_read as ER
from app.dialogue import style as ST
from app.inference import explainer as EX
from app.inference import llm as LLM
from app.retrieval import guide as G
from app.retrieval import idle as IDLE
from app.services import system as SYS


def test_system_min_spec_message_updated(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(SYS, "_ram_gb", lambda: 8.0)
    res = SYS.check(tmp_path, {"available": True})
    assert not res["meets_minimum"]
    assert "입력 카드" not in res["message"]
    assert "AI 사용" in res["message"]


def test_idle_low_ram_shortens_wait():
    assert IDLE._effective_idle(300.0, avail_fn=lambda: 8.0) == 300.0
    assert IDLE._effective_idle(300.0, avail_fn=lambda: 1.5) == IDLE.LOW_RAM_IDLE_SECONDS
    assert IDLE._effective_idle(10.0, avail_fn=lambda: 1.5) == 10.0
    assert IDLE._effective_idle(300.0, avail_fn=lambda: None) == 300.0


def test_idle_release_fires_early_under_memory_pressure():
    released = threading.Event()
    lock = threading.Lock()
    avail = {"gb": 0.5}
    rel = IDLE.IdleRelease(lock, 60.0, released.set, avail_fn=lambda: avail["gb"])
    # 실제 타이머 시간을 줄이기 위해 LOW_RAM_IDLE_SECONDS를 일시 조정하지 않고 _wait_seconds 동작만 직접 확인
    assert rel._wait_seconds() == IDLE.LOW_RAM_IDLE_SECONDS
    avail["gb"] = 8.0
    assert rel._wait_seconds() == 60.0
    assert IDLE.available_ram_gb() is None or IDLE.available_ram_gb() >= 0.0


def test_guide_rerank_and_min_score_and_fallback():
    items = [
        {"document_name": "교재", "article_locator": "1장", "title": "", "quotes": ["관련 없는 일반 설명입니다."]},
        {"document_name": "교재", "article_locator": "2장", "title": "", "quotes": ["징계시효는 3년입니다."]},
        {"document_name": "교재", "article_locator": "3장", "title": "", "quotes": ["별도 절차 안내입니다."]},
    ]

    class FakeRerank:
        top_n = 5
        doc_chars = 1000

        def _precise(self, _q, docs):
            return [-1.2, 2.8, 0.1]

    out = G._rerank_candidates("징계시효", items, FakeRerank())
    assert [x["article_locator"] for x in out] == ["2장", "3장", "1장"]
    assert out[0]["rerank_score"] == 2.8

    filtered = G._rerank_candidates("징계시효", items, FakeRerank(), min_rerank=0.0)
    assert [x["article_locator"] for x in filtered] == ["2장", "3장"]

    class BrokenRerank:
        _precise = staticmethod(lambda _q, _d: (_ for _ in ()).throw(RuntimeError("boom")))

    same = G._rerank_candidates("징계시효", items, BrokenRerank())
    assert [x["article_locator"] for x in same] == ["1장", "2장", "3장"]


def test_explainer_sentence_streaming_passes_safe_and_halts_on_risk():
    sources = [{"document_name": "군인 징계령", "article_locator": "제9조", "title": "통지",
                "quotes": ["출석통지서는 개최 3일 전까지 도달하여야 한다."]}]
    emitted: list[str] = []

    def fake_stream(_s, _u, _c, on_token):
        for ch in [
            "출석통지서는 개최 3일 전까지 ",
            "도달하여야 합니다 [1]. ",
            "어기면 무조건 5일 이내에 ",
            "취소됩니다 [1]. ",
            "추가 문장은 나오면 안 됩니다 [1].",
        ]:
            on_token(ch)
        return ("출석통지서는 개최 3일 전까지 도달하여야 합니다 [1]. "
                "어기면 무조건 5일 이내에 취소됩니다 [1]. "
                "추가 문장은 나오면 안 됩니다 [1].")

    ex = EX.Explainer(fake_stream, cancellable=True, streamable=True)
    res = ex.explain("통지 기한", sources, on_sentence=emitted.append)
    assert len(emitted) == 1
    assert "3일 전까지 도달하여야 합니다 [1]." in emitted[0]
    assert res["state"] == "withheld"
    assert any("5일" in x for x in res["outside_numbers"])


def test_llm_chat_stream_on_token_callback():
    mock_llm = MagicMock()
    mock_llm.create_chat_completion.return_value = iter([
        {"choices": [{"delta": {"content": "안녕"}, "finish_reason": None}]},
        {"choices": [{"delta": {"content": "하세요."}, "finish_reason": "stop"}]},
    ])
    tokens: list[str] = []
    ch = LLM._chat(mock_llm, "sys", "usr", 32, on_token=tokens.append)
    assert tokens == ["안녕", "하세요."]
    assert ch["message"]["content"] == "안녕하세요."
    assert ch["finish_reason"] == "stop"


def test_style_bare_predicate_guards_adnominal_fact_noun():
    res = ST.bare_predicate("피해자 A에게 후임을 때린 사실", "하였다")
    assert "사실하였다" not in res
    assert res == "피해자 A에게 후임을 때린 사실"


def test_loc_expands_long_unit_name_with_morph():
    got = ER._loc("2026. 12. 4. 14시에 육군본부 인사기획과 제1대회의실에서 말다툼함")
    assert got is not None
    assert "제1대회의실" in got
    assert "인사기획과" in got
    assert "육군본부" in got


def test_interpret_short_label_normalizes_long_questions():
    from app.dialogue import interpret as R
    t_field = R.Target(no=2, kind="open", label="징계위원회는 어디에서 열리나요?", key="hearing_place")
    assert len(R.short_label(t_field)) <= 16
    assert "?" not in R.short_label(t_field)
    t_plain = R.Target(no=3, kind="open", label="피해자에게 결과는 언제 알려 주세요?", key="")
    assert "언제" not in R.short_label(t_plain)
    assert len(R.short_label(t_plain)) <= 16


def test_answer_references_passes_rerank_when_enabled(monkeypatch):
    from unittest.mock import patch
    from app.retrieval import answer as A
    fake_rr = object()
    monkeypatch.setenv("DA_GUIDE_RERANK", "1")
    monkeypatch.setenv("DA_GUIDE_MIN_RERANK", "0.25")
    with patch("app.retrieval.guide.find", return_value=[]) as mock_find:
        A._references(None, "질문", None, alone=True, rerank=fake_rr)
        assert mock_find.call_args.kwargs["rerank"] is fake_rr
        assert mock_find.call_args.kwargs["min_rerank"] == 0.25
    monkeypatch.setenv("DA_GUIDE_RERANK", "0")
    with patch("app.retrieval.guide.find", return_value=[]) as mock_find:
        A._references(None, "질문", None, alone=True, rerank=fake_rr)
        assert mock_find.call_args.kwargs["rerank"] is None

