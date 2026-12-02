"""AI 설명 사용자 검증·검토된 해석 메모(2026-12-02 사용자 요청)."""
from app.inference import explainer as X
from app.retrieval import notes


def test_package_note_attached_to_reduction_article():
    srcs = [{"id": "DEC_MDD:제20조", "doc_id": "DEC_MDD", "quotes": ["..."]}]
    out = notes.for_sources(_FakeDb(), srcs)
    assert out and out[0]["doc_id"] == "NOTE" and "감경할 수 없다" in out[0]["quotes"][0]


def test_no_note_for_unrelated_article():
    assert notes.for_sources(_FakeDb(), [{"id": "ADM_3084:제25조", "doc_id": "ADM_3084", "quotes": ["..."]}]) == []


def test_note_grounds_negative_claim():
    srcs = [{"id": "DEC_MDD:제20조", "doc_id": "DEC_MDD", "document_name": "군인 징계령", "article_locator": "제20조", "title": "징계감경",
             "quotes": ["다만, 그 징계처분 전의 공적은 징계감경 대상 공적에서 제외한다."]}]
    plain = X.check("처분 전의 공적으로는 감경할 수 없습니다. [1]", srcs)
    assert plain["state"] == "withheld" and plain["text"]  # 메모 없이는 근거 밖 단정으로 보류(글은 검증용으로 남김)
    with_note = X.check("처분 전의 공적으로는 감경할 수 없습니다. [2]", srcs + notes.for_sources(_FakeDb(), srcs))
    assert with_note["state"] == "ok"


class _FakeDb:
    def q(self, *_a, **_k):
        return []


def test_feedback_endpoint_saves_note_and_attaches_next_time(api):
    """틀림 판정 + 바른 해석 저장 → 설정 목록에 보이고, 같은 조문을 찾는 다음 질문에 '검토된 해석'으로 붙는다."""
    from tests.test_dialogue_review import _new
    from tests.test_qa_highlight import _cited
    c = _new(api)
    ans, _u = _cited(api, c)
    assert api.post(f"/v1/cases/{c['id']}/messages/{ans['id']}/highlight", {}).status_code == 200
    bad = api.post(f"/v1/cases/{c['id']}/messages/{ans['id']}/feedback", {"verdict": "maybe"})
    assert bad.status_code == 400
    r = api.post(f"/v1/cases/{c['id']}/messages/{ans['id']}/feedback",
                 {"verdict": "wrong", "note": "출석통지서는 개최일 3일 전까지 도달해야 하며 부득이하면 단축할 수 있다.", "save_note": True})
    assert r.status_code == 200, r.json()
    nid = r.json()["data"]["note"]["id"]
    rv = api.get("/v1/ai-review").json()["data"]
    assert any(f["verdict"] == "wrong" for f in rv["feedback"]) and any(n["id"] == nid for n in rv["notes"])
    arts = rv["notes"][0]["article_ids"]
    assert arts and all(not a.startswith("NOTE") for a in arts)
    off = api.post(f"/v1/ai-review/notes/{nid}/active", {"active": False})
    assert off.status_code == 200 and not next(n for n in api.get("/v1/ai-review").json()["data"]["notes"] if n["id"] == nid)["active"]
