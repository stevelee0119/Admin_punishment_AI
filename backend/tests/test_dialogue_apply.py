"""대화 엔진 3: 확인 없이 바로 반영, 다시 말한 값으로 고치기, 되돌리기(사용자 결정 2026-11-30). 가상 문장만."""
from __future__ import annotations

from app.dialogue import apply as A
from app.inference.base import Candidate
from app.services.evidence import _valid_candidate
from tests.test_b2 import _case_with_act


def _db(api):
    return api.c.app.state.da.require(api.session).db


def _cand(text, path, value):
    i = text.index(value)
    return Candidate(path, value, value, i, i + len(value))


def _apply(api, c, cands, text, mid):
    """턴이 하는 대로: 원문 근거 검증(evidence._valid_candidate)을 통과한 후보만 반영한다."""
    return A.apply_values(_db(api), c, [{"path": x.path, "value": x.value, "knowledge_state": "known"} for x in cands if _valid_candidate(text, x)], mid)


def _get(api, c):
    return api.get(f"/v1/cases/{c['id']}").json()["data"]


def test_apply_now_writes_without_confirmation(api):
    _, c = _case_with_act(api)
    text = "직책은 운전병이고 군번은 26-70000001이에요."
    r = _apply(api, c, [_cand(text, "/subject/position", "운전병"), _cand(text, "/subject/service_number", "26-70000001")], text, "m-1")
    c2 = _get(api, c)
    assert c2["subject"]["position"]["value"] == "운전병" and c2["subject"]["service_number"]["knowledge_state"] == "known"
    assert {ch["path"]: (ch["old"], ch["new"]) for ch in r.changes}["/subject/position"] == (None, "운전병")
    assert r.revision == c2["revision"] == c["revision"] + 1


def test_reentered_value_overwrites_and_reports_old(api):
    _, c = _case_with_act(api)
    text = "소속은 제2대대예요."
    r = _apply(api, c, [_cand(text, "/subject/unit", "제2대대")], text, "m-2")
    assert r.changes[0]["old"] == "제1대대" and r.changes[0]["new"] == "제2대대"
    assert _get(api, c)["subject"]["unit"]["value"] == "제2대대"


def test_invalid_candidate_is_dropped(api):
    _, c = _case_with_act(api)
    text = "직책은 운전병이에요."
    bad = Candidate("/subject/position", "정비병", "정비병", 0, 3)  # 원문에 없는 값
    r = _apply(api, c, [bad], text, "m-3")
    assert r.changes == [] and "position" not in _get(api, c)["subject"]


def test_new_act_is_created(api):
    _, c = _case_with_act(api)
    text = "2026년 11월 20일 위병소에서 근무지를 이탈했어요."
    r = _apply(api, c, [_cand(text, "/acts/+1/location", "위병소")], text, "m-4")
    c2 = _get(api, c)
    assert len(c2["acts"]) == 2 and r.created and c2["acts"][1]["fields"]["location"]["value"] == "위병소"


def test_correction_request_detected():
    assert A.is_correction_request("소속 고칠게요")
    assert A.is_correction_request("아 그거 틀렸어요")
    assert A.is_correction_request("수정할게요")
    assert not A.is_correction_request("소속은 제2대대예요")


def test_undo_restores_previous_values(api):
    _, c = _case_with_act(api)
    text = "소속은 제2대대이고 직책은 운전병이에요."
    r = _apply(api, c, [_cand(text, "/subject/unit", "제2대대"), _cand(text, "/subject/position", "운전병")], text, "m-5")
    res = api.post(f"/v1/cases/{c['id']}/messages/m-5/undo", {"expected_revision": r.revision})
    assert res.status_code == 200, res.text
    c2 = _get(api, c)
    assert c2["subject"]["unit"]["value"] == "제1대대" and "position" not in c2["subject"]


def test_undo_refused_when_field_changed_later(api):
    _, c = _case_with_act(api)
    t1, t2 = "소속은 제2대대예요.", "소속은 제3대대예요."
    _apply(api, c, [_cand(t1, "/subject/unit", "제2대대")], t1, "m-6")
    r2 = _apply(api, _get(api, c), [_cand(t2, "/subject/unit", "제3대대")], t2, "m-7")
    res = api.post(f"/v1/cases/{c['id']}/messages/m-6/undo", {"expected_revision": r2.revision})
    assert res.status_code == 409 and res.json()["error"]["code"] == "UNDO_STALE"


def test_undo_archives_created_act(api):
    _, c = _case_with_act(api)
    text = "2026년 11월 20일 위병소에서 근무지를 이탈했어요."
    r = _apply(api, c, [_cand(text, "/acts/+1/location", "위병소")], text, "m-8")
    res = api.post(f"/v1/cases/{c['id']}/messages/m-8/undo", {"expected_revision": r.revision})
    assert res.status_code == 200, res.text
    assert len(_get(api, c)["acts"]) == 1
