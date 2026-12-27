"""교재 검색(retrieval/guide.py)과 답변 경로 연결(2026-12-09 사용자 요청: 500쪽 교재를 RAG로)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from app.dialogue import copy as C
from app.retrieval import answer as A, guide as G, knowledge
from app.dialogue import turn_send as turn_send_mod
from app.retrieval import passages
from tests.guide_fixture import sample
from tests.test_dialogue_engine import _db

ROOT = Path(__file__).resolve().parents[2]
NAME = "가상 징계업무 교재"


@pytest.fixture()
def db(api, tmp_path):
    """가상 교재 HWPX → 패키지 → 설치(프로그램이 쓰는 길 그대로)."""
    out = tmp_path / "pkg"
    r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts/build_guide_package.py"), str(sample(tmp_path / "g.hwpx")), "--name", NAME,
                        "--out", str(out)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    d = _db(api)
    assert knowledge.install_package(d, out)["installed"]
    return d


class FakeSem:
    """글에 든 낱말로 유사도를 정하는 가짜 의미 검색(문턱·순위 시험용)."""

    def __init__(self, table: dict[str, float], default: float = 0.5):
        self.table, self.default = table, default

    def score_texts(self, question, texts):
        return [max((v for k, v in self.table.items() if k in t), default=self.default) for t in texts]

    def __call__(self, question, rows):  # 법령 쪽 의미 검색(여기서는 쓰지 않는다)
        return {}


def _guide(db):
    return [r for r in G.rows(db) if r["doc_id"] == "REF_GUIDE"]


def test_units_keep_text_and_stay_small(db):
    us = G.all_units(G.rows(db))
    assert us and all(len(t) <= G.UNIT_MAX for _r, _a, _b, t in us)
    for r in _guide(db):  # 나눈 문단을 이으면 원문 글자가 모두 있다(빈칸만 다를 수 있음)
        joined = "".join("".join(G.paragraphs(r)).split())
        assert joined == "".join((r["text"] or "").split())


def test_guide_answers_alone_with_heading_and_label(db):
    q = "위원이 피해자와 친족이면 제척되나요?"
    got = G.find(db, q, alone=True)
    assert got and got[0]["doc_id"] == "REF_GUIDE" and got[0]["reference"] is True
    assert "제척과 기피" in got[0]["article_locator"] and "제2장 징계위원회" in got[0]["article_locator"]
    assert NAME in got[0]["reference_label"] and "근거 법령 아님" in got[0]["reference_label"]
    assert any("제척된다" in x for x in got[0]["quotes"])
    text = next(r["text"] for r in _guide(db) if r["id"] == got[0]["id"])
    for quote in got[0]["quotes"]:  # 발췌는 원문 그대로(줄 단위)
        assert all(line in text for line in quote.rstrip("…").split("\n"))


def test_handbook_never_answers_alone_but_guide_does(db):
    # 편람(국가공무원 대상)은 단독으로 답하지 않는다는 결정(2026-12-02)은 그대로다
    assert all(x["doc_id"] != passages.REFERENCE_DOC for x in G.find(db, "직위해제는 무엇인가요?", alone=True))
    assert A.find_sources(db, "직위해제는 무엇인가요?") == []


def test_unrelated_question_gets_nothing(db):
    assert G.find(db, "주차장 이용 요금은 얼마인가요?", alone=True) == []
    assert G.find(db, "음…?", alone=True) == []


def test_semantic_gate_and_word_floor(db):
    us = G.all_units(_guide(db))
    q = "위원회 구성은 몇 명인가요?"
    low = FakeSem({}, default=G.SEM_GATE - 0.05)
    assert G.rank(q, us, low) == []  # 뜻이 멀면 낱말이 겹쳐도 보이지 않는다
    high = FakeSem({"징계시효": 0.95}, default=G.SEM_GATE - 0.05)
    assert G.rank(q, us, high) == []  # 뜻은 가깝다는데 질문 낱말이 하나도 없는 대목은 보이지 않는다
    both = FakeSem({"위원장 1명": 0.9, "제척": 0.9}, default=0.5)
    top = G.rank(q, us, both)
    assert top and "위원장 1명" in us[top[0][1]][3]  # 유사도가 같으면 질문 낱말을 더 담은 대목이 앞


def test_semantic_failure_falls_back_to_words(db):
    class Broken:
        def score_texts(self, question, texts):
            raise RuntimeError("no model")

    assert G.find(db, "위원이 피해자와 친족이면 제척되나요?", Broken(), alone=True)


def test_find_sources_appends_one_reference_after_law(db):
    src = A.find_sources(db, "징계위원회는 몇 명으로 구성되나요?")
    legal = [x for x in src if not x.get("reference")]
    refs = [x for x in src if x.get("reference")]
    assert legal and src[: len(legal)] == legal and len(refs) <= G.K_WITH_LAW
    assert A.find_sources(db, "징계위원회는 몇 명으로 구성되나요?", reference=False) == legal


def test_engine_says_reference_only(api, db, monkeypatch):
    from app.dialogue import turn_send  # noqa: PLC0415

    ref = G.find(db, "위원이 피해자와 친족이면 제척되나요?", alone=True)
    monkeypatch.setattr(A, "find_sources", lambda *a, **k: ref)
    case = {"id": "c1", "acts": []}
    sent = {}
    monkeypatch.setattr(turn_send, "_msg", lambda _db, _c, _s, role, kind, payload, rid: sent.update(payload) or payload)
    monkeypatch.setattr(turn_send, "_prev_question", lambda *_a: None)
    turn_send_mod._answer_msg(db, case, 5, "위원 친족 제척?", "r1", can_summarize=True)  # noqa: SLF001
    assert sent["status"] == "cited" and sent["text"] == C.REFERENCE_ONLY and sent["reference_only"] is True
    assert sent["highlight"] == "pending"  # 교재 글로도 AI 설명을 만든다(2026-12-09 사용자 결정, test_guide_explain_1209)


def test_handbook_is_dropped_once_a_guide_is_installed(api, db):
    """교재를 넣으면 편람은 검색 대상에서 빠진다(2026-12-09 사용자 결정). 교재가 없는 저장소는 예전처럼 편람을 쓴다."""
    assert {r["doc_id"] for r in G.rows(db)} == {"REF_GUIDE"}
    src = A.find_sources(db, "징계위원회는 몇 명으로 구성되나요?")
    assert all(x["doc_id"] != passages.REFERENCE_DOC for x in src)
    db.x("DELETE FROM source_articles WHERE doc_id = 'REF_GUIDE'")
    assert {r["doc_id"] for r in G.rows(db)} == {passages.REFERENCE_DOC}
