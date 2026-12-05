"""징계혐의사실 문안 초안(기재례 기반) 시험. 모든 문장은 가상이다."""
from __future__ import annotations

from app.documents import hwpx
from app.inference.base import AdapterStatus
from app.services import allegation as A
from tests.test_b2 import _case_with_act, _patch


class FakeAdapter:
    """rewrite 결과를 고정한 가짜 Kanana."""

    def __init__(self, text: str):
        self.text = text
        self.calls = []

    def status(self):
        return AdapterStatus(True, "fake", "kanana")

    def rewrite(self, system, user, schema):
        self.calls.append(user)
        return self.text


def test_examples_package_and_categories(api):
    cats = A.categories()
    assert len(A.examples()["cases"]) == 16
    names = {c["category"] for c in cats}
    assert "품위유지의무위반(음주운전)" in names and "성실의무위반(지휘감독소홀)" in names
    r = api.get("/v1/allegation-categories")
    assert r.status_code == 200 and len(r.json()["data"]["categories"]) == len(cats)
    # 같은 유형이 없으면 같은 의무의 기재례를 고른다
    assert all(e["category"].startswith("품위유지의무") for e in A.find_examples("품위유지의무위반(성희롱)"))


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


def test_draft_template_without_ai_and_placeholders(api):
    act, c = _case_with_act(api)
    d = api.post(f"/v1/cases/{c['id']}/acts/{act}/allegation-draft", {"category": "성실의무위반(직무태만)"}, mutate=False).json()["data"]
    assert d["method"] == "template"  # Mock 어댑터는 문안을 다시 쓰지 않는다
    assert d["parts"]["duty"] == A.DUTY_PLACEHOLDER  # 의무 근거는 만들지 않는다
    assert d["parts"]["act"] == "징계혐의자는 2026. 11. 10. 부대 내 PX에서 노트북 무단 사용."
    assert "[확인 필요: 직책]" in d["position_text"]
    assert d["parts"]["conclusion"].endswith("성실의무를 위반(직무태만)하였다.")
    assert d["references"] and d["references"][0]["category"] == "성실의무위반(직무태만)"
    # 초안 계산은 사건을 바꾸지 않는다
    assert api.get(f"/v1/cases/{c['id']}").json()["data"]["revision"] == c["revision"]
    r = api.post(f"/v1/cases/{c['id']}/acts/00000000-0000-4000-8000-000000000000/allegation-draft", {}, mutate=False)
    assert r.status_code == 404


def test_draft_with_ai_guarded(api):
    act, c = _case_with_act(api)
    c = _patch(api, c, [{"path": "/subject/position", "value": "행정병"},
                        {"path": f"/acts/{act}/duty_basis", "value": "가상 규정 제1조에 따라 공용물품을 사적으로 사용하여서는 아니 된다."}])
    full = api.get(f"/v1/cases/{c['id']}").json()["data"]
    good = FakeAdapter("징계혐의자는 2026. 11. 10. 부대 내 PX에서 노트북을 무단 사용하였다.")
    d = A.draft(full, act, "품위유지의무위반(기타)", None, good)
    assert d["method"] == "kanana"
    assert d["parts"]["act"].startswith("그럼에도 불구하고 징계혐의자는")
    assert d["position_text"] == "징계혐의자는 제1대대 행정병으로 근무하는 자이다."
    assert "가상 규정 제1조" in d["text"]
    assert "문체 예시" in good.calls[0]  # 같은 의무 기재례를 문체 참고로 넘긴다
    bad = FakeAdapter("징계혐의자는 2026. 11. 10. 23:40경 부대 내 PX에서 상병 김○○의 노트북을 훔쳤다.")
    d = A.draft(full, act, "품위유지의무위반(기타)", None, bad)
    assert d["method"] == "template" and any("기본 문안" in w for w in d["warnings"])
    assert "23" not in d["parts"]["act"]


def test_saved_text_flows_to_snapshot_and_official_form(api):
    from app.documents import official
    from app.documents.service import CATALOG, _template_bytes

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
    xml = hwpx.read_package(out)["Contents/section0.xml"].decode("utf-8")
    # 고지서 '징계사유'는 '별지 참조', 사유는 고지서 별지(D12S)에(2026-12-04 사용자 요청)
    assert "별지 참조" in xml and "노트북을 무단 사용하였다." not in xml
    from app.documents.service import _render
    vals, _ = CATALOG["D12S"].build_values(full)
    xml = hwpx.read_package(_render(CATALOG["D12S"], vals))["Contents/section0.xml"].decode("utf-8")
    assert "1. 품위유지의무위반(기타)" in xml and "노트북을 무단 사용하였다." in xml and "징계사유" in xml
    assert "lineBreak" in xml or xml.count("<hp:p ") > 3  # 줄바꿈은 한글 줄바꿈 요소 또는 문단으로
    # 문안이 없는 기존 스냅샷의 지문은 바뀌지 않는다(값이 있을 때만 포함)
    from app.services.cases import allegation_content
    assert "allegation_text" not in allegation_content([{"id": "x", "position": 1, "fields": {}}])[0]
