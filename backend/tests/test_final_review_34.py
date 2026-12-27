"""계획 3·4 최종 검토 반영: 되돌리기 검사·말로 취소 오인·검토된 구법 용어 확장. 가상 값만."""
from __future__ import annotations

import dataclasses

from app.retrieval import knowledge as K
from app.retrieval import terms
from app.dialogue import engine_base
from app.dialogue import engine_text
from tests.test_dialogue_engine import _case, _db
from tests.test_dialogue_review import _new, f, say


def test_undo_refused_when_manual_edit_after_act_creation(api):
    c = _new(api)
    m = say(api, c, "허가 없이 30분간 자리를 비웠어요.")
    uid = m[0]["id"]
    act = _case(api, c)["acts"][0]["id"]
    cc = _case(api, c)
    r = api.patch(f"/v1/cases/{c['id']}/facts", {"expected_revision": cc["revision"], "changes": [{"path": f"/acts/{act}/location", "value": "가상 행정반"}]})
    assert r.status_code == 200, r.text
    cc = _case(api, c)
    r = api.post(f"/v1/cases/{c['id']}/messages/{uid}/undo", {"expected_revision": cc["revision"]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "UNDO_HAS_LATER"


def test_past_tense_cancel_is_not_undo():
    for t in ("취소됐어요", "취소했어요.", "취소되었습니다", "되돌리지마", "징계가 취소됐대요"):
        assert not engine_base._CANCEL.match(engine_text._bare(t)), t
    for t in ("취소해 주세요", "방금 거 취소해 주세요", "되돌려 주세요", "취소해줘", "취소할게요"):
        assert engine_base._CANCEL.match(engine_text._bare(t)), t


def test_reviewed_term_expansion_safe(api, monkeypatch):
    monkeypatch.setattr(terms, "TERMS", [dataclasses.replace(t, review_state="reviewed") for t in terms.TERMS])
    db = _db(api)
    assert K.search(db, "영 창")  # 띄어 쓴 구법 용어도 확장(무한 재귀 없음)
    K.search(db, "가" * 98 + "영창")  # 100자 검색어가 바뀐 뒤 길어져도 오류 없음
