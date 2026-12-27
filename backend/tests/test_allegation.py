"""징계혐의사실 문안 초안(기재례 기반) 시험. 모든 문장은 가상이다."""
from __future__ import annotations

from app.services import allegation as A
from app.documents import package
from tests.test_b2 import _case_with_act, _patch


def test_josa_and_conclusion():
    assert A.josa("품위유지의무", "을/를") == "품위유지의무를"
    assert A.josa("제1대대 행정병", "으로/로") == "제1대대 행정병으로"
    assert A.josa("분대장", "으로/로") == "분대장으로"
    assert A.josa("소속대 운전병", "으로/로") == "소속대 운전병으로"
    assert A.josa("제1대대 상황실", "으로/로").endswith("상황실로")  # ㄹ 받침
    assert A.conclusion_text("성실의무위반(직무태만)")[0] == "이로써 징계혐의자는 성실의무를 위반(직무태만)하였다."
    assert A.conclusion_text("복종의무 위반")[0] == "이로써 징계혐의자는 복종의무를 위반하였다."
    text, warn = A.conclusion_text("기타 비위")
    assert "[확인 필요" in text and warn


def test_formal_ending():
    assert A.formal_ending("노트북을 무단 사용함")[0] == "노트북을 무단 사용하였다."
    assert A.formal_ending("후임에게 폭언했음.")[0] == "후임에게 폭언하였다."
    assert A.formal_ending("근무지를 이탈하였다")[0] == "근무지를 이탈하였다."
    assert A.formal_ending("근무지 이탈")[1] is False


def test_guard_rejects_new_facts():
    src = ["위병 근무 중 근무지를 이탈함", "위병소", "2026. 11. 10."]
    ok = "징계혐의자는 2026. 11. 10. 위병소에서 위병 근무 중 근무지를 이탈하였다."
    assert A.guard(ok, src) is None
    assert "숫자" in A.guard("징계혐의자는 2026. 11. 10. 22:00경 위병소에서 근무지를 이탈하였다.", src)
    assert A.guard("징계혐의자는 2026. 11. 10. 위병소에서 후임 김○○를 폭행하고 근무지를 이탈하였다.", src) is not None
    assert A.guard("위병소에서 근무지를 이탈하였다.", src) == "주어"
    # 실측 사례: 날짜를 빠뜨리거나 원문 일부('위병 근무 중')를 뺀 문장은 거절
    assert "누락" in A.guard("징계혐의자는 위병소에서 근무지를 이탈하였다.", src, required=["2026. 11. 10.", "위병소"])
    assert "누락" in A.guard(ok.replace("위병 근무 중 ", ""), src, keep="위병 근무 중 근무지를 이탈함 위병소")


def test_saved_text_flows_to_snapshot_and_official_form(api):
    from app.documents import official
    from app.documents.templates import CATALOG, _template_bytes

    act, c = _case_with_act(api)
    cid = c["id"]
    r = api.post(f"/v1/cases/{cid}/allegation-snapshots", {"expected_revision": c["revision"]})
    assert r.status_code == 201
    before = api.get(f"/v1/cases/{cid}").json()["data"]
    assert before["allegation_snapshot"]["is_current"]
    text = "가상 규정 제1조에 따라 공용물품을 사적으로 사용하여서는 아니 된다.\n그럼에도 불구하고 징계혐의자는 노트북을 무단 사용하였다.\n이로써 징계혐의자는 품위유지의무를 위반하였다."
    c = _patch(api, before, [{"path": f"/acts/{act}/charge_category", "value": "품위유지의무위반(기타)"},
                             {"path": f"/acts/{act}/allegation_text", "value": text},
                             {"path": "/case/allegation_position", "value": "징계혐의자는 제1대대 행정병으로 근무하는 자이다."}])
    assert not c["allegation_snapshot"]["is_current"]  # 문안이 바뀌면 다시 확정해야 한다
    r = api.post(f"/v1/cases/{cid}/allegation-snapshots", {"expected_revision": c["revision"]})
    assert r.status_code == 201
    full = api.get(f"/v1/cases/{cid}").json()["data"]
    assert full["allegation_snapshot"]["content"][0]["allegation_text"] == text
    vals, _ = CATALOG["D12"].build_values(full)
    out = official.render(_template_bytes(CATALOG["D12"]), vals["__ops__"])
    xml = package.read_package(out)["Contents/section0.xml"].decode("utf-8")
    # 고지서 '징계사유'는 '별지 참조', 사유는 고지서 별지(D12S)에(2026-12-04 사용자 요청)
    assert "별지 참조" in xml and "노트북을 무단 사용하였다." not in xml
    from app.documents.versions import _render
    vals, _ = CATALOG["D12S"].build_values(full)
    xml = package.read_package(_render(CATALOG["D12S"], vals))["Contents/section0.xml"].decode("utf-8")
    assert "1. 품위유지의무위반(기타)" in xml and "노트북을 무단 사용하였다." in xml and "징계사유" in xml
    assert "lineBreak" in xml or xml.count("<hp:p ") > 3  # 줄바꿈은 한글 줄바꿈 요소 또는 문단으로
    # 문안이 없는 기존 스냅샷의 지문은 바뀌지 않는다(값이 있을 때만 포함)
    from app.services.cases import allegation_content
    assert "allegation_text" not in allegation_content([{"id": "x", "position": 1, "fields": {}}])[0]
