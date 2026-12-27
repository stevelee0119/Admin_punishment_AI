"""공식 서식(국방부 훈령 별지) 채움 시험."""
from __future__ import annotations

import io
import zipfile

import defusedxml.ElementTree as DET

from app.documents import service as doc_svc
from app.documents import package
from app.documents import official_xml
from app.documents import templates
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
    assert "가상대상자" in cells and "제1대대" in cells
    assert "공용물품 무단 사용" not in cells  # 징계건명은 고른 건명만(행위 내용으로 대신하지 않음, 2026-12-02)
    assert any("생활관 근무일지 사본" in p for p in paras)
    assert any("상벌발췌확인서" in p for p in paras)  # 정상자료 고정(2026-12-02)
    # 불요구 이유는 징계의결불요구 사유서(D32)에만 적는다(2026-12-14 사용자 결정) — 건의란은 건의 값만
    assert any("건    의 : 징계의결불요구" in p for p in paras)
    assert not any("가상 이유" in p for p in paras)
    # 서식에 없는 덧붙임(조사 의견)은 넣지 않고, 징계권자의 조치란은 공란(2026-12-03 사용자 결정: 서식 문구 '요구'도 지움)
    assert not any("조사 의견" in p or "입력한 사실 기준 의견" in p for p in paras)
    assert any("".join(p.split()).endswith("징계권자의조치:") for p in paras)
    assert any("사실조사 결과보고임" in p for p in paras)
    # 개요에는 사실을 넣지 않는다. 본문의 '※ 붙임 : 「징계혐의사실」 참조'(서식 고정 문구)를 그대로 둔다.
    assert any("※ 붙임 : 「징계혐의사실」 참조" in p for p in paras)
    assert not any("노트북" in p for p in paras)
    pv = api.get(f"/v1/document-versions/{v['id']}/preview").json()["data"]
    assert pv["origin"] == "official_public" and "__ops__" not in str(pv)
    # 법무 검토 전 공식 서식은 작성 완료 불가
    comp = api.post(f"/v1/document-versions/{v['id']}/complete", {"expected_revision": c["revision"], "acknowledged": True})
    assert comp.status_code == 422


def test_all_official_mappings_resolve():
    assert templates.CATALOG["D09"].public_form == "ADM_3084:별지1"


def _d34_bytes(api):
    from app.documents import official
    from app.documents.templates import CATALOG, _template_bytes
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
    from app.documents import layout, official
    src = (Path(__file__).resolve().parents[2] / "packages/content/raw/forms/ADM_3084/별지5의2.hwpx").read_bytes()
    out = official.render(src, official_xml.Ops(cells=[("통보기관", "right", "가\n나")]))
    d = layout.extract(out)
    assert any(r["text"] == "가\n나" for b in layout.walk(d) if b["type"] == "p" for r in b["runs"])
    assert b"lineBreak" in package.read_package(out)["Contents/section0.xml"]


def test_missing_values_leave_blank_not_marker(api, tmp_path):
    """빠진 값은 서식에 '[미입력…]'·'(부여 전)' 같은 표시 없이 빈칸으로 두고, 화면용 빠진 항목 목록에만 올린다."""
    _, c = _case_with_act(api)
    # 붙임(D09A·D21S)의 혐의사실 문장은 문장 엔진(services/allegation)이 만든 그대로이므로 여기서 보지 않는다.
    for tid in ("D09", "D35", "D12", "D13", "D17", "D21", "D22", "D23", "D38"):
        r = api.get(f"/v1/cases/{c['id']}/documents/{tid}/layout")
        assert r.status_code == 200, (tid, r.text)
        d = r.json()["data"]
        from app.documents.layout import walk
        text = "".join(run["text"] for b in walk(d["layout"]) if b["type"] == "p" for run in b["runs"])
        for marker in ("[미입력", "[확인 필요", "(부여 전)", "[추가 작성 필요", "None"):
            assert marker not in text, (tid, marker)
    d = api.get(f"/v1/cases/{c['id']}/documents/D09/layout").json()["data"]
    assert {m["label"] for m in d["missing"]} >= {"군번", "직책"}
    from app.documents.layout import walk
    blanks = [cell for b in walk(d["layout"]) if b["type"] == "table" for cell in b["cells"] if cell.get("blank")]
    assert blanks  # 비워 둔 값 칸은 화면 강조용 표시가 붙는다(서식 파일에는 없음)


def test_d09_overview_keeps_form_text(api):
    """별지 제1호 개요: 자리 표시(000·00 000)만 바꾸고 사실은 넣지 않는다. 같은 문단의 글자 모양(run)은 그대로다."""
    from app.documents import official
    from app.documents.templates import CATALOG, _template_bytes
    act, c = _case_with_act(api)
    c = _patch(api, c, [{"path": f"/acts/{act}/charge_category", "value": "품위유지의무위반(기타)"}])
    full = api.get(f"/v1/cases/{c['id']}").json()["data"]
    vals, _ = CATALOG["D09"].build_values(full)
    xml = package.read_package(official.render(_template_bytes(CATALOG["D09"]), vals["__ops__"]))["Contents/section0.xml"]
    root = DET.fromstring(xml)
    para = next(p for p in root.iter(HP + "p") if p.find(".//" + HP + "tbl") is None
                and "결과보고임" in "".join("".join(t.itertext()) for t in p.iter(HP + "t")))
    runs = ["".join("".join(t.itertext()) for t in r.iter(HP + "t")) for r in para.findall(HP + "run")]
    assert "품위유지" in runs and "의무 등을 " in runs and "결과보고임." in runs  # 원래 run 나뉨 유지
    assert "병장 가상대상자에 대한 사실조사" in "".join(runs)


def test_formset_anchors_exist_in_hwpx():
    """서식 묶음 선언의 모든 앵커가 서식 파일에 있고 파일 해시가 맞는지(서식 개정 감지)."""
    from app.documents import formsets
    data = formsets.load()
    assert formsets.check(data) == []
    assert {f["doc"] for f in data["forms"]} >= {"D09", "D09A", "D21", "D21S", "D38"}


def test_strict_cell_refuses_non_blank_target():
    """값 칸이 빈칸·안내 문구가 아니면 덮어쓰지 않고 오류(예전 '!'·inline 우회는 없다)."""
    import pytest
    from pathlib import Path
    from app.documents import official
    src = (Path(__file__).resolve().parents[2] / "packages/content/raw/forms/ADM_3084/별지9.hwpx").read_bytes()
    with pytest.raises(official_xml.FormMappingError):
        official.render(src, official_xml.Ops(cells=[("의결주문", "right", "가")]))  # 안내 문구 선언 없음
    out = official.render(src, official_xml.Ops(cells=[("의결주문", "right", "가", "별표 9 징계등 의결서 주문란 기재방법에 따라 기재")]))
    assert b"\xea\xb0\x80" in hwpx_section(out)


def hwpx_section(data: bytes) -> bytes:
    return package.read_package(data)["Contents/section0.xml"]


def test_switch_form_set_shows_only_declared_roles(tmp_path, monkeypatch):
    """다른 서식 묶음으로 바꾸면 그 묶음에 선언된 역할만 보인다(다른 묶음으로 대신하지 않음)."""
    import json
    from app.documents import formsets
    from app.documents import service as S
    base = formsets.load()
    fake = {**{k: v for k, v in base.items() if not k.startswith("_")}, "set_id": "test-army", "name": "가상 육군 규정",
            "forms": [dict(f, label="가상 서식 제1호") for f in base["forms"] if f["doc"] in ("D09", "D09A")]}
    (tmp_path / "test-army").mkdir()
    (tmp_path / "test-army" / "formset.json").write_text(json.dumps(fake, ensure_ascii=False), "utf-8")
    saved = dict(templates.CATALOG)
    try:
        templates.CATALOG.clear()
        templates.CATALOG.update(templates.build_catalog(formsets.load("test-army", tmp_path)))
        assert set(templates.CATALOG) == {"D09", "D09A"}
        assert templates.form_label(templates.CATALOG["D09"]) == "가상 육군 규정 가상 서식 제1호"
        assert [t.type_id for t in templates.templates_for_step(8, False)] == []
    finally:
        templates.CATALOG.clear()
        templates.CATALOG.update(saved)
    monkeypatch.setenv("DA_FORM_SET", "test-army")
    assert formsets.active_set_id() == "test-army"
