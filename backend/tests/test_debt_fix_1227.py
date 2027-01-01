"""질문 단위 재편 1단계의 작은 결함(2026-12-27): 기록 없이 넘기던 실패를 운영 로그에 남긴다.

기능이 조용히 줄어드는 실패(의미 검색·근거 재정렬·지시문 보관·예열·추천 미리 계산)는 예전처럼 넘어가되 로그에 '어디서 + 오류 종류'를
한 번 남긴다. 오류 문장은 남기지 않는다(문장에 사건 내용·AI 출력이 섞일 수 있음, 12-17 결정).
"""
from __future__ import annotations

import logging

import pytest

from app import logs
from app.retrieval import answer


@pytest.fixture()
def seen(caplog):
    logs._seen.clear()  # noqa: SLF001
    caplog.set_level(logging.INFO, logger="da")
    return caplog


def test_once_logs_kind_only_and_only_once(seen):
    secret = "피해자 A의 진술 내용"
    for _ in range(3):
        logs.once("의미 검색 실패(낱말 검색으로 답함)", ValueError(secret))
    logs.once("의미 검색 실패(낱말 검색으로 답함)", KeyError(secret))  # 종류가 다르면 한 번 더
    lines = [r.getMessage() for r in seen.records]
    assert lines == ["의미 검색 실패(낱말 검색으로 답함): ValueError", "의미 검색 실패(낱말 검색으로 답함): KeyError"]
    assert all(r.levelno == logging.WARNING and r.exc_info is None for r in seen.records)
    assert secret not in seen.text


def test_once_info_level_for_cleanup(seen):
    logs.once("지난 요청 기록 정리 실패", OSError("x"), level=logging.INFO)
    assert [(r.levelno, r.getMessage()) for r in seen.records] == [(logging.INFO, "지난 요청 기록 정리 실패: OSError")]


def test_failed_semantic_search_and_rerank_still_answer_and_leave_a_line(api, seen, monkeypatch):
    """의미 검색·재정렬이 오류를 내도 낱말 검색 결과로 답하고(예전 동작), 로그에 종류가 남는다."""
    ov = api.c.app.state.da.require(api.session)

    def boom(*_a, **_k):
        raise RuntimeError("질문 글이 섞인 오류 문장")

    plain = answer.find_sources(ov.db, "징계위원회는 몇 명으로 구성하나요")
    got = answer.find_sources(ov.db, "징계위원회는 몇 명으로 구성하나요", semantic=boom, rerank=boom)
    assert [s["id"] for s in got] == [s["id"] for s in plain] and got
    msgs = [r.getMessage() for r in seen.records]
    assert "의미 검색 실패(낱말 검색으로 답함): RuntimeError" in msgs and "근거 재정렬 실패(원래 순서로 답함): RuntimeError" in msgs
    assert "질문 글" not in seen.text


def test_env_helpers(monkeypatch):
    from app import config  # noqa: PLC0415
    monkeypatch.delenv("DA_X_TEST", raising=False)
    assert config.env_str("DA_X_TEST") == "" and config.env_str("DA_X_TEST", "기본") == "기본"
    assert config.env_flag("DA_X_TEST") is False and config.env_flag("DA_X_TEST", True) is True
    monkeypatch.setenv("DA_X_TEST", "1")
    assert config.env_str("DA_X_TEST") == "1" and config.env_flag("DA_X_TEST") is True
    monkeypatch.setenv("DA_X_TEST", "0")
    assert config.env_flag("DA_X_TEST", True) is False  # 적었으면 기본값이 아니라 적은 값
    monkeypatch.setenv("DA_USE_MOCK", "1")
    assert config.is_mock_mode()
    monkeypatch.setenv("DA_USE_MOCK", "true")  # '1'만 켬(예전과 같음)
    assert not config.is_mock_mode()


def test_settings_switches_read_env_like_before(monkeypatch, tmp_path):
    """켜고 끄는 설정은 환경 변수가 없으면 기본값, '1'이면 켬, 다른 값이면 끔(고치기 전과 같은 뜻)."""
    from app import config  # noqa: PLC0415
    monkeypatch.setenv("DA_USE_MOCK", "1")
    monkeypatch.setenv("DA_PROFILE", "development")
    monkeypatch.setenv("DA_DATA_DIR", str(tmp_path))
    names = {"DA_STRUCTURE": "structure", "DA_POLISH": "polish", "DA_RECOMMEND": "recommend", "DA_KINDS": "kinds",
             "DA_WHERE": "where", "DA_CHANGE": "change"}
    for env in (*names, "DA_OPERATOR", "DA_MODEL_MANIFEST"):
        monkeypatch.delenv(env, raising=False)
    s = config.load_settings()
    assert all(getattr(s, attr) == getattr(config.Settings, attr) for attr in names.values())
    assert s.operator_flag is False and s.model_manifest is None and s.data_dir == tmp_path
    for env, attr in names.items():
        monkeypatch.setenv(env, "0")
        assert getattr(config.load_settings(), attr) is False
        monkeypatch.setenv(env, "1")
        assert getattr(config.load_settings(), attr) is True
    monkeypatch.setenv("DA_OPERATOR", "1")
    assert config.load_settings().operator_flag is True


def test_content_toks_drops_symbols_keeps_numbers_when_asked():
    from app.dialogue import morph  # noqa: PLC0415
    if not morph.available():
        pytest.skip("형태소 분석기 없음")
    text = "제26조(2026. 12. 3.)를 적용했어요!"
    full = [(t.form, t.tag) for t in morph.toks(text)]
    kept = [(t.form, t.tag) for t in morph.content_toks(text)]
    bare = [(t.form, t.tag) for t in morph.content_toks(text, keep_num_lat=False)]
    assert kept == [x for x in full if not x[1].startswith("S") or x[1] in ("SN", "SL")]
    assert bare == [x for x in full if not x[1].startswith("S")]
    assert any(tag == "SN" for _f, tag in kept) and not any(tag.startswith("S") for _f, tag in bare)


def test_dialogue_deps_give_no_ai_function_without_a_real_model():
    """AI 연결 함수 묶음: 개발 Mock(실제 모델 아님)에서는 모두 None — 엔진은 규칙으로 처리한다. 실제 모델이면 설정이 켠 것만."""
    from types import SimpleNamespace  # noqa: PLC0415

    from app.api.routes_dialogue import _DialogueDeps  # noqa: PLC0415
    from app.config import Settings  # noqa: PLC0415
    from app.inference.mock import MockInferenceAdapter  # noqa: PLC0415

    class Real:
        def status(self):
            return SimpleNamespace(available=True, kind="llm")

        def complete_json(self, *_a, **_k):
            return {}

    ctx = SimpleNamespace(adapter=MockInferenceAdapter(), settings=Settings(profile="development", data_dir=None))
    deps = _DialogueDeps(ctx)
    makers = (deps.router, deps.placer, deps.structurer, deps.kinder, deps.locator, deps.changer, deps.recommender, deps.polisher, deps.reader)
    assert all(make() is None for make in makers)
    ctx.adapter = Real()
    assert all(make() is not None for make in makers)
    assert deps.recommender() is deps.recommender()  # 같은 모델이면 미리 계산 보관소도 하나
    ctx.settings = Settings(profile="development", data_dir=None, polish=False, interpret="off", where=False)
    assert deps.polisher() is None and deps.reader() is None and deps.locator() is None and deps.router() is not None
