"""HWPX 저장 파일 이름('YYMMDD 문서명(계급 성명).hwpx')과 '한글로 열기' 사본(2026-12-02 사용자 요청)."""
from __future__ import annotations

from datetime import date

from tests.conftest import new_case


def _patch(api, c, changes):
    r = api.patch(f"/v1/cases/{c['id']}/facts", {"expected_revision": c["revision"], "changes": changes})
    assert r.status_code == 200, r.text
    return r.json()["data"]


def _draft(api, c, type_id="D09"):
    r = api.post(f"/v1/cases/{c['id']}/documents", {"type_id": type_id, "expected_revision": c["revision"]})
    assert r.status_code == 201, r.text
    return r.json()["data"]


def test_export_name_uses_date_title_and_subject(api, tmp_path):
    c = new_case(api)
    c = _patch(api, c, [{"path": "/subject/rank", "value": "상병"}, {"path": "/subject/name", "value": "이창민"}])
    v = _draft(api, c)
    day = date.today().strftime("%y%m%d")
    n = api.get(f"/v1/internal/document-versions/{v['id']}/export-name").json()["data"]["file_name"]
    assert n == f"{day} 징계혐의사실조사결과보고(상등병 이창민).hwpx"  # 병 줄임말은 정식 명칭으로 저장(2026-12-05)
    e1 = api.post(f"/v1/document-versions/{v['id']}/export", {}).json()["data"]
    e2 = api.post(f"/v1/document-versions/{v['id']}/export", {}).json()["data"]
    assert e1["file_name"] == n and e2["file_name"] == n[:-5] + "(2).hwpx"  # 덮어쓰지 않음
    assert (tmp_path / "dev-exports" / n).exists()


def test_export_name_falls_back_to_internal_number(api):
    c = new_case(api)
    v = _draft(api, c)
    n = api.get(f"/v1/internal/document-versions/{v['id']}/export-name").json()["data"]["file_name"]
    assert n.endswith(f"({c['internal_number']}).hwpx")


def test_export_to_file_chosen_in_save_dialog(api, tmp_path):
    c = new_case(api)
    v = _draft(api, c)
    dest = tmp_path / "한글 폴더"
    dest.mkdir()
    target = dest / "내가 고친 이름.hwpx"
    bad = api.post("/v1/internal/capabilities", {"kind": "export_file", "path": str(dest / "x.txt")}, mutate=False)
    assert bad.status_code == 400
    cap = api.post("/v1/internal/capabilities", {"kind": "export_file", "path": str(target)}, mutate=False).json()["data"]
    e = api.post(f"/v1/document-versions/{v['id']}/export", {"capability_id": cap["capability_id"]}).json()["data"]
    assert e["file_name"] == "내가 고친 이름.hwpx" and target.read_bytes()[:2] == b"PK"


def test_open_copy_writes_new_file_each_time(api, tmp_path):
    c = new_case(api)
    v = _draft(api, c)
    a = api.post(f"/v1/document-versions/{v['id']}/open-copy", {}).json()["data"]
    b = api.post(f"/v1/document-versions/{v['id']}/open-copy", {}).json()["data"]
    assert a["file_name"] != b["file_name"]  # 앞서 연 파일이 한글에서 열려 있어도 새 이름으로
    assert (tmp_path / "hangul-open" / a["file_name"]).exists() and (tmp_path / "hangul-open" / b["file_name"]).exists()
    assert "암호화" in a["notice"]
