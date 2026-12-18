"""AI 설명 평가 기록(ai_feedback)은 사건을 삭제하면 함께 지운다(2026-12-17 사용자 결정). 다른 사건의 기록과 해석 메모는 남는다."""
from __future__ import annotations

import os
import shutil

from app.repositories import db as D
from app.retrieval import notes
from tests.test_dialogue_review import _new
from tests.test_qa_highlight import _cited

NOTE = "출석통지서는 개최일 3일 전까지 도달해야 하며 부득이하면 단축할 수 있다."


def _case_with_feedback(api, text: str, save_note: bool = False):
    c = _new(api)
    ans, _ = _cited(api, c)
    r = api.post(f"/v1/cases/{c['id']}/messages/{ans['id']}/feedback", {"verdict": "wrong", "note": text, "save_note": save_note})
    assert r.status_code == 200, r.text
    return api.get(f"/v1/cases/{c['id']}").json()["data"], r.json()["data"]


def _feedback_notes(api) -> set:
    return {f["note"] for f in api.get("/v1/ai-review").json()["data"]["feedback"]}


def test_single_deletion_removes_only_that_cases_feedback(api):
    a, saved = _case_with_feedback(api, NOTE, save_note=True)
    _case_with_feedback(api, "남아야 하는 다른 사건의 판정")
    assert _feedback_notes(api) == {NOTE, "남아야 하는 다른 사건의 판정"}
    pv = api.post(f"/v1/cases/{a['id']}/deletion-preview", {}, mutate=False).json()["data"]
    r = api.post(f"/v1/cases/{a['id']}/delete", {"preview_token": pv["preview_token"], "expected_revision": a["revision"],
                                                 "confirm_text": pv["confirm_text"]})
    assert r.status_code == 200, r.text
    assert _feedback_notes(api) == {"남아야 하는 다른 사건의 판정"}
    # 사용자가 따로 저장한 해석 메모는 사건 기록이 아니라 공통 자료라 그대로 둔다
    assert any(n["id"] == saved["note"]["id"] for n in api.get("/v1/ai-review").json()["data"]["notes"])


def test_batch_deletion_removes_feedback(api):
    a, _ = _case_with_feedback(api, "첫째 사건 판정")
    b, _ = _case_with_feedback(api, "둘째 사건 판정")
    _case_with_feedback(api, "고르지 않은 사건 판정")
    pv = api.post("/v1/case-deletions/preview", {"case_ids": [a["id"], b["id"]]}, mutate=False).json()["data"]
    r = api.post("/v1/case-deletions", {"case_ids": [a["id"], b["id"]], "preview_token": pv["preview_token"],
                                        "confirm_text": pv["confirm_text"], "expected_revisions": {a["id"]: a["revision"], b["id"]: b["revision"]}})
    assert r.status_code == 200, r.text
    assert _feedback_notes(api) == {"고르지 않은 사건 판정"}


def test_migration_keeps_live_feedback_and_removes_orphans(tmp_path, monkeypatch):
    """예전 판(0007)에서 쓰던 저장소: 있는 사건의 기록은 모든 칸 그대로, 이미 삭제한 사건의 기록은 정리한다."""
    old = tmp_path / "old"
    old.mkdir()
    for f in D.MIGRATIONS_DIR.glob("000[1-7]_*.sql"):
        shutil.copy(f, old / f.name)
    key, path = os.urandom(32), tmp_path / "v.db"
    with monkeypatch.context() as m:
        m.setattr(D, "MIGRATIONS_DIR", old)
        db = D.Database(path, key)
        assert db.schema_version == 7
        db.x("INSERT INTO cases(id, internal_number, created_at, updated_at) VALUES ('live', 'N-1', 't', 't')")
        notes.add_feedback(db, "live", "m1", "질문", "설명", "right", None, ["A:제1조"])
        notes.add_feedback(db, "gone", "m2", "삭제한 사건 질문", "설명", "wrong", "메모", [])
        before = [tuple(r) for r in db.q("SELECT * FROM ai_feedback WHERE case_id = 'live'")]
        db.close()
    db = D.Database(path, key)
    try:
        assert db.schema_version >= 8
        assert [tuple(r) for r in db.q("SELECT * FROM ai_feedback")] == before
        assert db.q("PRAGMA foreign_key_check") == []
        db.x("DELETE FROM cases WHERE id = 'live'")
        assert db.q("SELECT * FROM ai_feedback") == []
    finally:
        db.close()
