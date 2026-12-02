"""법령·서식 화면(2026-12-02 사용자 요청): 자료 이름을 누르면 오른쪽에서 전문·원본 서식을 바로 본다."""
import pytest

from app.domain.errors import ApiError
from app.retrieval import knowledge


def test_form_layout_draws_hwpx_original():
    r = knowledge.form_layout("ADM_3084:별지1")
    assert r["reason"] is None and r["layout"]["blocks"]


def test_form_layout_without_hwpx_gives_reason():
    r = knowledge.form_layout("RUL_MDD:별지제1호서식")
    assert r["layout"] is None and "HWPX" in r["reason"]


def test_form_layout_unknown_form():
    with pytest.raises(ApiError):
        knowledge.form_layout("ADM_3084:별지999")


# ---- 2026-12-02 사용자 의견: 근거 법령만 목록에, 공포된 법령은 '검토 전' 대신 종류, 서식·별표 PDF 원본 보기 ----
import base64  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402

from app.resources import content_root  # noqa: E402


def test_documents_listed_flag_hides_reference_materials(api):
    docs = {d["doc_id"]: d for d in api.get("/v1/knowledge/documents").json()["data"]}
    for hidden in ("REF_MPM2022", "STAT_DISMISSAL", "LAW_RTA", "FORM_TEXT"):
        assert docs[hidden]["listed"] is False, hidden  # 자료는 설치되어 있으나(도로교통법은 음주운전 의무 문장에 씀) 목록에서 숨김
    for shown in ("LAW_MPA", "LAW_MSB", "DEC_MDD", "RUL_MDD", "ADM_3084"):
        assert docs[shown]["listed"] is True and docs[shown]["reference"] is False, shown
    assert docs["LAW_MPA"]["label"] == "법률" and docs["DEC_MDD"]["label"] == "대통령령"
    assert docs["RUL_MDD"]["label"] == "국방부령" and docs["ADM_3084"]["label"] == "국방부훈령"
    assert docs["REF_MPM_YEGYU225"]["label"] == "참고자료" and docs["REF_MPM2022"]["label"] == "참고자료"
    assert not any("검토" in d["label"] for d in docs.values())


def test_browse_search_excludes_reference_materials(api):
    allr = api.get("/v1/knowledge/search", q="징계위원회").json()["data"]
    assert any(x["doc_id"] == "REF_MPM2022" for x in allr)  # 기본 검색(내부 용도)은 그대로
    br = api.get("/v1/knowledge/search", q="징계위원회", scope="browse").json()["data"]
    assert br and not any(x["doc_id"] in knowledge.SEARCH_HIDDEN for x in br)
    assert not any(x["doc_id"] == "LAW_RTA" for x in api.get("/v1/knowledge/search", q="술에 취한", scope="browse").json()["data"])


def test_form_pdf_endpoint_returns_verified_original(api):
    r = api.get("/v1/knowledge/forms/RUL_MDD:별지제1호서식/pdf")
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    data = base64.b64decode(d["data_base64"])
    assert data.startswith(b"%PDF-") and len(data) == d["size"]
    man = json.loads((content_root() / "raw/forms/manifest.json").read_text("utf-8"))
    want = next(f for f in man["forms"] if f["id"] == "RUL_MDD:별지제1호서식")["files"]["pdf"]["sha256"]
    assert hashlib.sha256(data).hexdigest() == want == d["sha256"]


def test_form_pdf_unknown_or_missing(api):
    assert api.get("/v1/knowledge/forms/RUL_MDD:별지999/pdf").status_code == 404
    r = api.get("/v1/knowledge/forms/ADM_2795:별지1/pdf")  # 원본 파일이 없는 서식
    assert r.status_code == 404 and r.json()["error"]["code"] == "FORM_PDF_MISSING"


def _fake_manifest(monkeypatch, tmp_path, info):
    root = tmp_path / "content"
    (root / "raw/forms").mkdir(parents=True)
    (root / "raw/forms/manifest.json").write_text(json.dumps({"forms": [{"id": "X:별지1", "files": {"pdf": info}}]}), "utf-8")
    monkeypatch.setattr(knowledge, "content_root", lambda: root)
    return root


def test_form_pdf_rejects_path_outside_content(monkeypatch, tmp_path):
    secret = tmp_path / "secret.pdf"
    secret.write_bytes(b"%PDF-1.4 secret")
    _fake_manifest(monkeypatch, tmp_path, {"path": "packages/content/../secret.pdf", "sha256": hashlib.sha256(secret.read_bytes()).hexdigest()})
    with pytest.raises(ApiError) as e:
        knowledge.form_pdf("X:별지1")
    assert e.value.status == 404


def test_form_pdf_rejects_changed_file(monkeypatch, tmp_path):
    root = _fake_manifest(monkeypatch, tmp_path, {"path": "packages/content/raw/forms/a.pdf", "sha256": "0" * 64})
    (root / "raw/forms/a.pdf").write_bytes(b"%PDF-1.4 changed")
    with pytest.raises(ApiError) as e:
        knowledge.form_pdf("X:별지1")
    assert e.value.status == 409


def test_form_layout_without_hwpx_points_to_pdf():
    r = knowledge.form_layout("RUL_MDD:별표1")
    assert r["layout"] is None and r["has_pdf"] is True


def test_attachments_list_originals(api):
    att = {a["id"]: a for a in api.get("/v1/knowledge/forms").json()["data"]["attachments"]}
    assert att["RUL_MDD:별지제1호서식"]["originals"] == ["pdf"]
    assert att["ADM_3084:별표1"]["originals"] == ["hwpx", "pdf"]
    assert att["ADM_2795:별지1"]["originals"] == []
