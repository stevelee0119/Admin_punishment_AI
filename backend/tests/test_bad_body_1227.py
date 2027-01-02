"""변경 요청 본문에 틀린 종류의 값이 와도 서버 오류(500)가 나지 않는다(2026-12-27 질문 단위 재편 1단계).

2026-12-15에 8개 경로에 값 종류 검사를 넣었지만 손으로 고른 경로였다. 이 시험은 변경 경로를 모두 훑는다:
경로 함수가 읽는 본문 열쇠마다(본문을 통째로 서비스에 넘기는 경로는 앱 전체에서 쓰는 열쇠를 모두) 수·목록·객체·null을 넣는다.
화면은 늘 맞는 꼴로 보내므로 사용자가 겪는 일은 아니지만, 500은 '처리 중 오류'로 보이고 원인을 가린다 — 400으로 틀린 칸을 알려야 한다.
"""
from __future__ import annotations

import inspect
import re
import uuid

from fastapi.routing import APIRoute

from .conftest import PASSWORD, new_case

WRONG = (5, [1], {"a": 1}, None, -1.5)
# 먼저 걸리는 값 검사를 지나가게 채우는 바른 값: 없으면 그 뒤의 코드가 시험되지 않는다(2027-01-02, 평가의 note가 이 까닭으로 빠져 있었다)
PASSES = {"/v1/cases/{case_id}/messages/{message_id}/feedback": {"verdict": "right"}}
_GET = re.compile(r'\bb\.get\(\s*"(\w+)"|\bb\["(\w+)"\]')
_WHOLE = re.compile(r"[(,]\s*b\s*[,)]")  # 본문을 통째로 서비스에 넘김: f(db, case_id, b)
_NOT_FORWARD = re.compile(r"\b(?:ctx\.idem\w*|(?:schemas\.)?check)\([^\n]*")  # 요청 기록·값 종류 검사에 넘기는 것은 서비스가 읽는 것이 아니다
_SKIP = re.compile(r"/v1/auth/lock$")  # 잠그면 뒤 요청이 모두 401이 된다(본문도 읽지 않음)


def _routes(app):
    return [r for r in app.routes if isinstance(r, APIRoute) and r.methods & {"POST", "PUT", "PATCH", "DELETE"} and not _SKIP.search(r.path)]


def _keys(route) -> tuple[set[str], bool]:
    src = inspect.getsource(route.endpoint)
    return {a or b for a, b in _GET.findall(src)} - {"expected_revision"}, bool(_WHOLE.search(_NOT_FORWARD.sub("", src)))


def test_wrong_typed_body_values_never_cause_server_error(api):
    app = api.c.app
    routes = _routes(app)
    assert len(routes) >= 50  # 경로를 못 찾으면 시험이 비어 통과한다
    every = set().union(*(_keys(r)[0] for r in routes)) | {"action", "reason", "date", "to_step", "note", "title"}
    client = type(api.c)(app, base_url="http://127.0.0.1", raise_server_exceptions=False)  # 서버 오류를 응답 코드로 받는다
    bad: list[str] = []
    sent = 0
    made = api.post("/v1/backups")
    assert made.status_code == 201, made.text
    backup_id = made.json()["data"]["backup_id"]
    for r in routes:
        own, whole = _keys(r)
        keys = sorted(every if whole else own)
        if not keys:
            continue
        case = new_case(api)
        api.post(f"/v1/cases/{case['id']}/dialogue/start", {"step": 1})
        msgs = api.get(f"/v1/cases/{case['id']}/messages").json()["data"]
        url = r.path.replace("{case_id}", case["id"]).replace("{message_id}", msgs[0]["id"] if msgs else "x1")
        if "{version_id}" in url:  # 없는 id면 404에서 끝나 속 코드를 지나가지 않는다 — 실제 문서 판으로
            v = api.post(f"/v1/cases/{case['id']}/documents", {"type_id": "D09", "expected_revision": case["revision"]})
            assert v.status_code == 201, v.text
            url = url.replace("{version_id}", v.json()["data"]["id"])
        if "{backup_id}" in url:
            url = url.replace("{backup_id}", backup_id)
        url = re.sub(r"\{[^}]+\}", "x1", url)
        method = next(iter(r.methods & {"POST", "PUT", "PATCH", "DELETE"}))
        for k in keys:
            for v in WRONG:
                rev = api.get(f"/v1/cases/{case['id']}").json()
                body = {**PASSES.get(r.path, {}), k: v, "expected_revision": (rev.get("data") or {}).get("revision", 1)}
                res = client.request(method, url, json=body, headers=api._h(str(uuid.uuid4()), True))  # noqa: SLF001
                sent += 1
                if res.status_code >= 500:
                    bad.append(f"{method} {r.path} {k}={v!r} → {res.status_code}")
                assert PASSWORD not in res.text
    assert sent > 700
    assert not bad, "\n".join(bad[:40])


def test_named_routes_answer_400_and_keep_valid_requests(api):
    """12-27 점검에서 500이 나던 세 경로: 틀린 종류는 400 BAD_REQUEST, 맞는 요청은 전과 같다. 응답에 넣은 값을 되돌려 주지 않는다."""
    case = new_case(api)
    for path, key in (("/v1/auth/unlock", "password"), ("/v1/auth/questions", "current_password"),
                      (f"/v1/cases/{case['id']}/lifecycle", "action")):
        for v in ([1], {"a": 1}, 5):
            r = api.post(path, {key: v, "expected_revision": case["revision"]})
            assert r.status_code == 400 and r.json()["error"]["code"] == "BAD_REQUEST", (path, v, r.text)
            assert r.json()["error"]["field_errors"][0]["path"] == f"/{key}"
    assert api.post("/v1/auth/unlock", {"password": "틀린 비밀번호"}, mutate=False).status_code == 401
    again = api.post("/v1/auth/unlock", {"password": PASSWORD}, mutate=False)
    assert again.status_code == 200
    api.session = again.json()["data"]["session"]  # 다시 열면 새 세션
    r = api.post(f"/v1/cases/{case['id']}/lifecycle", {"action": "없는 동작", "expected_revision": case["revision"]})
    assert r.status_code == 400 and r.json()["error"]["code"] == "BAD_ACTION"
    r = api.post(f"/v1/cases/{case['id']}/lifecycle", {"action": "waiting", "reason": "회신 대기(시험)", "expected_revision": case["revision"]})
    assert r.status_code == 200 and r.json()["data"]["lifecycle"] == "waiting", r.text


def test_feedback_note_of_a_wrong_kind_is_named(api):
    case = new_case(api)
    url = f"/v1/cases/{case['id']}/messages/x1/feedback"
    for key, v in (("note", 5), ("note", [1]), ("note_title", {"a": 1}), ("verdict", [1])):
        r = api.post(url, {"verdict": "right", key: v})
        assert r.status_code == 400 and r.json()["error"]["code"] == "BAD_REQUEST", (key, v, r.text)
        assert r.json()["error"]["field_errors"][0]["path"] == f"/{key}"
    assert api.post(url, {"verdict": "글쎄요"}).json()["error"]["code"] == "BAD_VERDICT"
    short = api.post(url, {"verdict": "wrong", "note": "짧음", "save_note": True})
    assert short.json()["error"]["code"] == "NOTE_TOO_SHORT"


def test_undo_with_a_wrong_step_changes_nothing(api):
    """단계 번호가 틀려 거절할 요청이면 되돌리지도 않는다(422라고 답하고 이미 되돌려 놓던 것)."""
    cid = new_case(api)["id"]
    api.post(f"/v1/cases/{cid}/dialogue/start", {"step": 1})
    revision = lambda: api.get(f"/v1/cases/{cid}").json()["data"]["revision"]  # noqa: E731
    said = api.post(f"/v1/cases/{cid}/dialogue/messages",
                    {"step": 1, "text": "제3보병대대 1중대 상병 김가상이에요.", "expected_revision": revision()}).json()["data"]
    url, before = f"/v1/cases/{cid}/messages/{said[0]['id']}/undo", revision()
    r = api.post(url, {"step": "x", "expected_revision": before})
    assert r.status_code == 422 and revision() == before
    assert api.post(url, {"step": 1, "expected_revision": before}).status_code == 200 and revision() > before
