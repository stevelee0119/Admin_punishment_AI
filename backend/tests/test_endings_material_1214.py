"""말끝 갈래 한곳 정의(shape.REMARK·RECALL·SEEK)와 자료 이름의 날짜 뒤 꾸밈말(2026-12-14)."""
from __future__ import annotations

import re

import pytest

from app.dialogue import change as CG, engine as E, shape as SH, style as ST


@pytest.mark.parametrize("tail", ["거든요", "잖아요", "더라고요", "더라구요", "더군요"])
def test_every_remark_ending_is_treated_alike(tail):
    """같은 갈래의 말끝은 어느 모듈에서든 똑같이 다룬다(예전에는 '-거든요·-더라고요'만 처리하던 곳이 있었음)."""
    assert re.fullmatch(SH.REMARK_YO, tail)
    assert ST.past("후임의 어깨를 때렸" + tail) == "후임의 어깨를 때렸다"
    assert engine_text.formal("소속 중대장 입회하에 전달했" + tail) == "소속 중대장 입회하에 전달했음"
    assert engine_text.record_sentence("선처해 달라고 했" + tail, "징계심의대상자") == "징계심의대상자는 선처해 달라고 함."
    assert change_words._SPEECH.search("그건 제가 확인했" + tail)


def test_endings_are_defined_once():
    import pathlib
    root = pathlib.Path(E.__file__).parent
    for f in root.glob("*.py"):
        if f.name == "shape.py":
            continue
        code = "\n".join(l for l in f.read_text(encoding="utf-8").splitlines() if not l.strip().startswith("#"))
        for word in ("거든", "잖아", "더라구", "더군"):
            assert not re.search(r're\.compile\([^)]*' + word, code), (f.name, word)


@pytest.mark.parametrize("said,name", [
    ("2026. 12. 1. 작성한 진술서", "진술서"),
    ("2026년 12월 1일 작성한 진술서", "진술서"),
    ("2026. 12. 2. 발급받은 계좌 거래 내역", "계좌 거래 내역"),
    ("2026년 11월 30일 촬영한 CCTV 영상", "CCTV 영상"),
    ("2026. 12. 1. 받은 진술서", "진술서"),
    ("피해자 진술서(2026. 12. 1. 작성)", "피해자 진술서"),
    ("2026. 12. 1. 피해자 진술서", "피해자 진술서"),
    ("2026. 12. 1. 이서현 진술서", "이서현의 진술서"),
])
def test_word_modifying_the_document_after_a_date_is_not_its_name(said, name):
    got = engine_slots.material_entries(said)
    assert got and got[0][0] == name, got


@pytest.mark.parametrize("said,want", [
    ("후임 어깨를 두 번 세게 때렸", "후임 어깨를 두 번 세게 때렸다"),   # 끝맺음이 잘린 과거형: '때렸하였다'가 아님
    ("오늘 다 끝냈", "오늘 다 끝냈다"),
    ("후임에게 욕햇음", "후임에게 욕하였다"),                          # 키보드 오타(ㅆ → ㅅ)
    ("보고서를 늦게 제출하겟습니다", "보고서를 늦게 제출하겠다"),
    ("행정반에서 근무한 후임", "행정반에서 근무한 후임"),
])
def test_past_closes_cut_or_mistyped_endings(said, want):
    assert ST.past(said) == want


def test_bare_predicate_never_glues_to_a_past_verb():
    assert ST.bare_predicate("후임 어깨를 두 번 세게 때렸", "함") == "후임 어깨를 두 번 세게 때렸음"


# ---- 진술란 AI 나누기는 규칙이 답으로 받은 말에만(봉인 세트 H027 회귀, 2026-12-14 릴리스 비교) ----
from app.dialogue import place as P  # noqa: E402
from app.dialogue import engine_slots  # noqa: E402
from app.dialogue import engine_text  # noqa: E402
from app.dialogue import change_words  # noqa: E402
from tests.flow24 import EV, flow  # noqa: E402,F401
from tests.test_dialogue_engine import fake_extractor  # noqa: E402


def _record_turn(flow, text, raw):  # noqa: F811
    db = flow.api.c.app.state.da.require(flow.api.session).db
    cid, _q = flow.at("base", 6, "record")
    before = EV.flatten(flow.case(cid))
    E.handle(db, flow.case(cid), 6, text, fake_extractor, None, placer=lambda t, q, keys: raw)
    after = EV.flatten(flow.case(cid))
    return {k: v for k, v in after.items() if before.get(k) != v}


def test_ai_does_not_split_a_question_into_the_record(flow):  # noqa: F811
    lab = {k: P.FIELDS[k][0] for k in P.RECORD_KEYS}
    text = "주요 문답이랑 최후 진술은 어디까지 적어야 하나요?"
    raw = {"values": [{"field": lab["main_qa"], "quote": "주요 문답이랑"}, {"field": lab["final_statement"], "quote": "최후 진술은 어디까지 적어야 하나요"}]}
    diff = _record_turn(flow, text, raw)
    assert not any(k in diff for k in ("case/main_qa", "case/final_statement", "case/deliberation")), diff


def test_ai_still_splits_an_accepted_record_answer(flow):  # noqa: F811
    lab = {k: P.FIELDS[k][0] for k in P.RECORD_KEYS}
    text = "술을 마셔서 기억이 안 난다고 답했어요. 다시는 안 그러겠다고 했어요."
    raw = {"values": [{"field": lab["main_qa"], "quote": "술을 마셔서 기억이 안 난다고 답했어요"},
                      {"field": lab["final_statement"], "quote": "다시는 안 그러겠다고 했어요"}]}
    diff = _record_turn(flow, text, raw)
    assert diff.get("case/main_qa") == "술을 마셔서 기억이 안 난다고 답함." and diff.get("case/final_statement") == "다시는 안 그러겠다고 함.", diff


# ---- 징계의결불요구 이유는 사유서(D32)에만(2026-12-14 사용자 결정) ----
def test_nonreferral_reason_goes_only_to_the_reason_statement():
    from app.dialogue import copy as Cp
    from app.documents import catalog_b2 as B, catalog_forms as F
    case = {"subject": {}, "acts": [], "materials": [], "awards": [], "parties": [],
            "case_fields": {k: {"value": v, "knowledge_state": "known"} for k, v in
                            {"referral_decision": "not_required", "warning_planned": "yes", "not_required_reason": "사안이 경미"}.items()}}
    _, fields, missing = B.fact_report(case)
    assert fields["suggestion"] == "징계의결불요구(서면경고)" and not any(i["path"] == "/case/not_required_reason" for i in missing)
    body, _, _ = F.nonreferral_reason(case)
    assert any("사안이 경미" in line for line in body["body"])
    assert Cp.ASK["not_required_reason"].endswith("징계의결불요구 사유서 작성에 반영돼요.")
