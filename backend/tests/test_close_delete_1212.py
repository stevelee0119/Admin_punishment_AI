"""10단계 사건 종결 = 삭제 전 문서 일괄 내려받기(2026-12-12 사용자 결정): 사건 문서 전체를 단계별 폴더로 zip 하나에."""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

from tests.test_b2 import _case_with_act


def test_export_all_writes_one_zip_with_step_folders(api):
    _, c = _case_with_act(api)
    r = api.post(f"/v1/cases/{c['id']}/documents/export-all", {})
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["file_name"].endswith("문서 전체.zip") and d["count"] >= 1 and d["skipped"] == []
    with zipfile.ZipFile(Path(d["path"])) as z:
        names = z.namelist()
        assert len(names) == d["count"]
        assert all(n.endswith(".hwpx") and n[:2].isdigit() and n[2:5] == "단계/" for n in names)
        assert any(n.startswith("01단계/") for n in names)
        for n in names:  # 각 파일이 HWPX(zip) 꼴
            assert zipfile.is_zipfile(io.BytesIO(z.read(n)))
    # 다시 내려받으면 덮어쓰지 않고 새 이름
    r2 = api.post(f"/v1/cases/{c['id']}/documents/export-all", {})
    assert r2.json()["data"]["file_name"] != d["file_name"]


def test_export_all_uses_current_hangul_or_completed_version_bytes(api):
    _, c = _case_with_act(api)
    v = api.post(f"/v1/cases/{c['id']}/documents", {"type_id": "D09A", "expected_revision": c["revision"]}).json()["data"]
    exp = api.post(f"/v1/document-versions/{v['id']}/export", {}).json()["data"]
    d = api.post(f"/v1/cases/{c['id']}/documents/export-all", {}).json()["data"]
    with zipfile.ZipFile(Path(d["path"])) as z:
        name = next(n for n in z.namelist() if "징계혐의사실" in n)
        assert z.read(name) == Path(exp["path"]).read_bytes()  # 지금 판과 같은 파일


def test_case_deleted_after_close(api):
    """종결 = 삭제: 화면은 일괄 삭제 미리보기·실행을 한 사건으로 부른다."""
    _, c = _case_with_act(api)
    p = api.post("/v1/case-deletions/preview", {"case_ids": [c["id"]]}).json()["data"]
    r = api.post("/v1/case-deletions", {"case_ids": [c["id"]], "preview_token": p["preview_token"], "confirm_text": p["confirm_text"],
                                        "expected_revisions": {c["id"]: c["revision"]}})
    assert r.status_code == 200, r.text
    assert api.get(f"/v1/cases/{c['id']}").status_code == 404
