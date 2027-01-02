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

    def q1(self, *_a, **_k):
        return None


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


def test_known_misreading_in_note_withholds():
    """검토된 해석 메모의 '알려진 오독 표현'(NOTE-0002: 피해자 진술 3일 전 신청)을 쓰면 검증이 필요한 설명으로 돌린다."""
    srcs = [{"id": "ADM_3084:제27조", "doc_id": "ADM_3084", "document_name": "훈령", "article_locator": "제27조", "title": "피해자의 진술권",
             "quotes": ["① 징계위원회는 피해자의 신청이 있는 때에는 징계위원회 개최일 3일 전에 피해자에게 징계위원회 개최일시를 안내하여야 한다."]}]
    srcs = srcs + notes.for_sources(_FakeDb(), srcs)
    bad = X.check("피해 병사는 징계위원회 개최일 3일 전에 징계위원회에 신청해야 합니다. [1]", srcs)
    assert bad["state"] == "withheld" and any("검토된 해석과 다름" in u for u in bad["unsupported"])
    good = X.check("피해자가 신청하면 위원회가 개최일 3일 전에 피해자에게 개최일시를 안내해야 합니다. [1]", srcs)
    assert good["state"] == "ok"


def test_note_0004_0005_misreadings():
    """사용자 확인 NOTE-0004(제2항 각 호는 가중사유 아님)·NOTE-0005(항고서 제출처는 항고심사권자)."""
    s20 = [{"id": "DEC_MDD:제20조", "doc_id": "DEC_MDD", "document_name": "군인 징계령", "article_locator": "제20조", "title": "징계감경",
            "quotes": ["②징계권자는 제1항에도 불구하고 징계사유가 다음 각 호의 어느 하나에 해당하는 경우에는 징계를 감경할 수 없다."]}]
    s20 = s20 + notes.for_sources(_FakeDb(), s20)
    assert X.check("징계사유가 특정 가중사유에 해당하면 감경할 수 없습니다. [1]", s20)["state"] == "withheld"
    assert X.check("성범죄 등 제2항 각 호의 징계사유에는 감경할 수 없습니다. [1]", s20)["state"] == "ok"
    s26 = [{"id": "DEC_MDD:제26조", "doc_id": "DEC_MDD", "document_name": "군인 징계령", "article_locator": "제26조", "title": "항고의 제기 등",
            "quotes": ["①항고를 제기할 때에는 항고심사권자에게 항고서에 징계처분서 사본을 첨부하여 제출하여야 한다."]}]
    s26 = s26 + notes.for_sources(_FakeDb(), s26)
    assert X.check("항고서는 항고심사권자(항고심사위원회)에게 제출해야 합니다. [1]", s26)["state"] == "withheld"
    assert X.check("항고서는 항고심사권자에게 제출해야 합니다. [1]", s26)["state"] == "ok"


def test_note_0007_0008_execution_and_appeal(api):
    """사용자 확인 2026-12-05: 처분서 교부로 집행(NOTE-0007), 항고해도 집행정지 효과 없음(NOTE-0008)."""
    from app.retrieval import answer as A
    db = api.c.app.state.da.require(api.session).db
    for q in ("항고 중에 징계를 집행해도 되나요?", "항고하면 집행정지 되나요?"):
        ids = [n["id"] for n in notes.for_sources(db, A.find_sources(db, q))]
        assert ids == ["NOTE-0007", "NOTE-0008"], (q, ids)
    # 항고와 무관한 집행 방법 질문에는 항고 메모를 붙이지 않는다
    assert [n["id"] for n in notes.for_sources(db, A.find_sources(db, "근신은 언제부터 어떻게 집행하나요?"))] == ["NOTE-0007"]
    s22 = [{"id": "DEC_MDD:제22조", "doc_id": "DEC_MDD", "document_name": "군인 징계령", "article_locator": "제22조", "title": "징계처분의 집행",
            "quotes": ["징계권자가 징계처분의 결정을 했을 때에는 본인에게 지체 없이 징계처분서를 교부해야 한다."]}]
    s22 = s22 + notes.for_sources(db, s22)
    assert X.check("항고를 제기하면 집행이 정지된다. [1]", s22)["state"] == "withheld"
    assert X.check("항고를 하더라도 집행정지 효과가 없습니다. [3]", s22)["state"] == "ok"
