"""1단계 마무리의 혐의사실 문장 정리 두 단계 흐름(2026-12-11 사용자 요청).

마지막 질문(수사기관·감사원 통보)에 답하면 '정리하고 있어요' 알림만 보내고(단계 정리 메시지 없음),
화면의 /polish 요청이 AI 정리(검사 통과분)를 반영한 뒤 단계 정리 메시지를 붙인다. 우측 미리보기는 바뀐 곳을 노랗게(ai) 표시한다.
API가 polish_later를 켜지 않으면(예전 경로·시험) 한 번에 처리한다. 가상 값만.
"""
from __future__ import annotations

import pytest

from app.dialogue import copy as C
from app.dialogue import engine as E
from app.dialogue import polish as PL
from app.documents import aimark
from app.dialogue import turn_finish
from tests.flow24 import EV, flow  # noqa: F401
from tests.test_dialogue_engine import fake_extractor

GOOD = lambda s: s.replace("2생활관에서", "2생활관 안에서")  # noqa: E731


def _payload_texts(msgs):
    return [str((m.get("payload") or {}).get("text", "")) for m in msgs]


def _last(flow, polisher, later=True):  # noqa: F811
    cid, _q = flow.at("base", 1, "notice")
    db = flow.api.c.app.state.da.require(flow.api.session).db
    msgs = E.handle(db, flow.case(cid), 1, "없어요.", fake_extractor, None, polisher=polisher, polish_later=later)
    return cid, db, msgs


def test_notice_comes_first_then_polish_then_step_done(flow):  # noqa: F811
    cid, db, msgs = _last(flow, GOOD)
    note = [m for m in msgs if (m.get("payload") or {}).get("polish") == "pending"]
    assert note and note[0]["payload"]["text"] == C.POLISHING
    assert not any(m["type"] == "step_done" for m in msgs)            # 정리가 끝나기 전에는 단계 정리 메시지가 없다
    assert "polished" not in flow.case(cid)["acts"][0]["fields"]
    more = turn_finish.polish_now(db, flow.case(cid), 1, note[0]["id"], None, GOOD)
    assert [m["type"] for m in more][-1] == "step_done"
    assert any("AI가 다듬었어요" in t for t in _payload_texts(more))
    assert flow.case(cid)["acts"][0]["fields"]["polished"]["value"]
    assert turn_finish.polish_now(db, flow.case(cid), 1, note[0]["id"], None, GOOD) == []   # 두 번 불러도 한 번만


def test_polish_that_fails_the_check_still_finishes_the_step(flow):  # noqa: F811
    bad = lambda s: s.replace("2회", "3회")  # noqa: E731  사실이 바뀜 → 검사에 걸림
    cid, db, msgs = _last(flow, bad)
    note = next(m for m in msgs if (m.get("payload") or {}).get("polish") == "pending")
    more = turn_finish.polish_now(db, flow.case(cid), 1, note["id"], None, bad)
    assert C.POLISH_NONE in _payload_texts(more) and more[-1]["type"] == "step_done"
    assert "polished" not in flow.case(cid)["acts"][0]["fields"]


def test_without_ai_or_without_later_it_is_one_step(flow):  # noqa: F811
    _cid, _db, msgs = _last(flow, None)                         # AI 없음: 알림 없이 바로 단계 정리
    assert not any((m.get("payload") or {}).get("polish") for m in msgs) and msgs[-1]["type"] == "step_done"


def test_polish_on_other_message_is_refused(flow):  # noqa: F811
    cid, db, msgs = _last(flow, None)
    with pytest.raises(Exception):
        turn_finish.polish_now(db, flow.case(cid), 1, msgs[-1]["id"], None, GOOD)


def test_changed_spans_marks_only_changed_words():
    assert PL.changed_spans("징계혐의자는 후임에게 강요를 하였다.", "징계혐의자는 후임에게 강요하였다.") == [(12, 18)]
    a = "가 나 다"
    assert PL.changed_spans(a, a) == []


def test_aimark_splits_runs_at_span_edges():
    lay = {"blocks": [{"type": "p", "runs": [{"text": "1. 징계혐의자는 후임에게 강요하였다.", "font": "", "size": 1000}]}]}
    aimark.mark(lay, [("징계혐의자는 후임에게 강요하였다.", [(12, 18)])])
    runs = lay["blocks"][0]["runs"]
    assert "".join(r["text"] for r in runs) == "1. 징계혐의자는 후임에게 강요하였다."
    assert [r["text"] for r in runs if r.get("ai")] == ["강요하였다."]


def test_preview_marks_polished_part(flow):  # noqa: F811
    cid, db, msgs = _last(flow, GOOD)
    note = next(m for m in msgs if (m.get("payload") or {}).get("polish") == "pending")
    turn_finish.polish_now(db, flow.case(cid), 1, note["id"], None, GOOD)
    d = flow.api.get(f"/v1/cases/{cid}/documents/D09A/layout")
    assert d["ai_marked"] is True

    def runs(bs):
        for b in bs:
            if b["type"] == "p":
                yield from b["runs"]
            else:
                for c in b["cells"]:
                    yield from runs(c["blocks"])
    assert any(r.get("ai") and "안에서" in r["text"] for r in runs(d["layout"]["blocks"]))


def test_no_change_is_reported_as_perfect_and_rejected_edit_as_kept(flow):  # noqa: F811
    # 2026-12-14 사용자 요청: 고칠 곳이 없으면 화면이 캐릭터로 알린다 — AI가 모든 문장을 그대로 둔 경우만 'perfect',
    # 검사에 걸려 처음 문장을 둔 경우는 'kept'(완벽하다고 말하지 않음), 다듬었으면 'changed'
    same = lambda s: s  # noqa: E731
    cid, db, msgs = _last(flow, same)
    note = next(m for m in msgs if (m.get("payload") or {}).get("polish") == "pending")
    more = turn_finish.polish_now(db, flow.case(cid), 1, note["id"], None, same)
    assert more[0]["payload"]["polish_result"] == "perfect" and C.POLISH_PERFECT in _payload_texts(more)
    bad = lambda s: s.replace("2회", "3회")  # noqa: E731
    cid, db, msgs = _last(flow, bad)
    note = next(m for m in msgs if (m.get("payload") or {}).get("polish") == "pending")
    more = turn_finish.polish_now(db, flow.case(cid), 1, note["id"], None, bad)
    assert more[0]["payload"]["polish_result"] == "kept" and "완벽" not in _payload_texts(more)[0]
    cid, db, msgs = _last(flow, GOOD)
    note = next(m for m in msgs if (m.get("payload") or {}).get("polish") == "pending")
    more = turn_finish.polish_now(db, flow.case(cid), 1, note["id"], None, GOOD)
    assert more[0]["payload"]["polish_result"] == "changed"
