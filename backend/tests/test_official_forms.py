"""공식 서식(국방부 훈령 별지) 채움 시험."""
from __future__ import annotations

import io
import zipfile

import defusedxml.ElementTree as DET

from app.documents import service as doc_svc
from tests.test_b2 import _add, _advance, _case_with_act, _patch

HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"


def _section_text(api, version_id, tmp_path):
    e = api.post(f"/v1/document-versions/{version_id}/export", {}).json()["data"]
    data = (tmp_path / "dev-exports" / e["file_name"]).read_bytes()
    z = zipfile.ZipFile(io.BytesIO(data))
    root = DET.fromstring(z.read("Contents/section0.xml"))
    cells = {}
    for tc in root.iter(HP + "tc"):
        cells.setdefault("all", []).append("".join(t.text or "" for t in tc.iter(HP + "t")))
    paras = ["".join(t.text or "" for t in p.iter(HP + "t")) for p in root.iter(HP + "p")]
    return cells["all"], paras


def test_d34_suspension_notice_fills_official_form(api, tmp_path):
    _, c = _case_with_act(api)
    docs = {d["type_id"]: d for d in api.get(f"/v1/cases/{c['id']}/steps/1").json()["data"]["documents"]}
    assert docs["D34"]["available"] is False
    c = _patch(api, c, [{"path": "/case/notice_kind", "value": "수사기관"}, {"path": "/case/notice_agency", "value": "가상 군사경찰대"},
                        {"path": "/case/notice_date", "value": "2026-11-20"}, {"path": "/case/notice_case_no", "value": "2026-가상-001"},
                        {"path": "/case/proceed_decision", "value": "not_proceed"}])
    v = api.post(f"/v1/cases/{c['id']}/documents", {"type_id": "D34", "expected_revision": c["revision"]})
    assert v.status_code == 201, v.text
    assert v.json()["data"]["missing"] == []
    cells, paras = _section_text(api, v.json()["data"]["id"], tmp_path)
    for want in ("제1대대", "병장", "가상대상자", "가상 군사경찰대", "2026. 11. 20.", "2026-가상-001"):
        assert want in cells, want
    assert any("제59조의3제3항" in p for p in paras)  # 원본 고정 문구 보존


def test_d09_investigation_report_fills_official_form(api, tmp_path):
    _, c = _case_with_act(api)
    for _ in range(3):
        _, c = _advance(api, c)
    mid, c = _add(api, c, "material")
    c = _patch(api, c, [{"path": f"/materials/{mid}/name", "value": "생활관 근무일지 사본"}, {"path": "/case/award_status", "value": "none"},
                        {"path": "/case/investigation_opinion", "value": "입력한 사실 기준 의견(가상)"},
                        {"path": "/case/referral_decision", "value": "not_required"}, {"path": "/case/not_required_reason", "value": "가상 이유"}])
    v = api.post(f"/v1/cases/{c['id']}/documents", {"type_id": "D09", "expected_revision": c["revision"]}).json()["data"]
    cells, paras = _section_text(api, v["id"], tmp_path)
    assert "가상대상자" in cells and "제1대대" in cells and "공용물품 무단 사용" in cells
    assert any("생활관 근무일지 사본" in p for p in paras)
    assert any("건    의 : 불요구 (이유: 가상 이유)" in p for p in paras)  # 훈령 제20조④: 불요구 이유 명시
    assert any("징계권자가 직접 기재" in p for p in paras)
    assert any("사실조사 결과보고임" in p for p in paras)
    pv = api.get(f"/v1/document-versions/{v['id']}/preview").json()["data"]
    assert pv["origin"] == "official_public" and "__ops__" not in str(pv)
    # 법무 검토 전 공식 서식은 작성 완료 불가
    comp = api.post(f"/v1/document-versions/{v['id']}/complete", {"expected_revision": c["revision"], "acknowledged": True})
    assert comp.status_code == 422


def test_all_official_mappings_resolve():
    assert doc_svc.CATALOG["D09"].public_form == "ADM_3084:별지1"


def _d34_bytes(api):
    from app.documents import catalog_b2 as B2  # noqa: F401
    from app.documents import official
    from app.documents.service import CATALOG, _template_bytes
    _, c = _case_with_act(api)
    _patch(api, c, [{"path": "/case/notice_kind", "value": "수사기관"}, {"path": "/case/notice_agency", "value": "가상 군사경찰대"},
                    {"path": "/case/notice_date", "value": "2026-11-20"}, {"path": "/case/notice_case_no", "value": "2026-가상-001"},
                    {"path": "/case/proceed_decision", "value": "not_proceed"}])
    full = api.get(f"/v1/cases/{c['id']}").json()["data"]
    vals, _ = CATALOG["D34"].build_values(full)
    return official.render(_template_bytes(CATALOG["D34"]), vals["__ops__"])


def test_written_paragraph_drops_saved_line_breaks(api):
    from app.documents import layout
    d = layout.extract(_d34_bytes(api))
    paras = [b for b in layout.walk(d) if b["type"] == "p"]
    filled = [b for b in paras if any("가상 군사경찰대" in r["text"] for r in b["runs"])]
    assert filled and all(b["lines"] is None for b in filled)
    untouched = [b for b in paras if any("제59조의3제3항" in r["text"] for r in b["runs"])]
    assert untouched and untouched[0]["lines"]


def test_written_paragraph_keeps_linebreak():
    from pathlib import Path
    from app.documents import hwpx, layout, official
    src = (Path(__file__).resolve().parents[2] / "packages/content/raw/forms/ADM_3084/별지5의2.hwpx").read_bytes()
    out = official.render(src, official.Ops(cells=[("통보기관", "right", "가\n나")]))
    d = layout.extract(out)
    assert any(r["text"] == "가\n나" for b in layout.walk(d) if b["type"] == "p" for r in b["runs"])
    assert b"lineBreak" in hwpx.read_package(out)["Contents/section0.xml"]
