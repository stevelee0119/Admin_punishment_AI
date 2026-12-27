"""징계유예(2026-12-06 사용자 요청): 7단계에서 징계권자가 '유예'를 조치하면 별지 제14호 징계유예 통지서(D19Y)와
별지 제15호 징계유예 취소 결정서(D19C)를 작성할 수 있게 문서 탭을 만든다.
근거: 국방부 군인·군무원 징계업무처리 훈령 제46조①(유예 → 별지 제14호 교부)·②(취소 → 별지 제15호 통보), 군인 징계령 제21조. 가상 자료만."""
from __future__ import annotations

import io
import re
import zipfile

from app.dialogue import copy as C
from app.documents import service as S, catalog_c as CC
from app.documents import formsets
from app.documents import package
from app.documents import templates
from app.documents import versions
from tests.conftest import new_case
from tests.test_b2 import _patch
from tests.test_dialogue_s5_10 import cf, q, say, start
from tests.test_dialogue_engine import _case, _db


def _text(data: bytes) -> str:
    x = zipfile.ZipFile(io.BytesIO(data)).read("Contents/section0.xml").decode()
    return re.sub(r"\s+", " ", " ".join(re.findall(r"<hp:t>([^<]*)</hp:t>", x)))


def test_catalog_declares_both_forms_at_step7():
    y, c = templates.CATALOG["D19Y"], templates.CATALOG["D19C"]
    assert y.label == "별지 제14호서식" and y.title == "징계유예 통지서" and y.step == 7
    assert c.label == "별지 제15호서식" and c.title == "징계유예 취소 결정서" and c.step == 7
    assert y.origin == c.origin == "official_public"
    # 연결했으므로 '연결하지 않은 서식' 목록에서 뺀다
    labels = {n["label"] for n in formsets.load().get("not_wired", [])}
    assert "별지 제14호서식" not in labels and "별지 제15호서식" not in labels


def _deferred_case(api):
    c = new_case(api)
    c = _patch(api, c, [{"path": "/subject/name", "value": "가상인"}, {"path": "/subject/rank", "value": "중사"},
                        {"path": "/subject/unit", "value": "제1대대"}, {"path": "/subject/service_number", "value": "06-10129"},
                        {"path": "/case/decision_disposition", "value": "근신"}, {"path": "/case/decision_period", "value": "10일"},
                        {"path": "/case/authority_title", "value": "제1대대장"}])
    return c


def test_tabs_only_when_deferred(api):
    c = _deferred_case(api)
    docs = {d["type_id"]: d for d in S.list_for_case(_db(api), _case(api, c), 7, False)}
    assert docs["D19Y"]["available"] is False and docs["D19C"]["available"] is False
    c = _patch(api, c, [{"path": "/case/authority_action", "value": "유예"}])
    docs = {d["type_id"]: d for d in S.list_for_case(_db(api), _case(api, c), 7, False)}
    assert docs["D19Y"]["available"] is True and docs["D19C"]["available"] is True
    for other in ("확인", "감경", "심사청구"):
        c = _patch(api, c, [{"path": "/case/authority_action", "value": other}])
        docs = {d["type_id"]: d for d in S.list_for_case(_db(api), _case(api, c), 7, False)}
        assert docs["D19Y"]["available"] is False, other


def test_notice_fills_form(api):
    c = _deferred_case(api)
    c = _patch(api, c, [{"path": "/case/authority_action", "value": "유예"},
                        {"path": "/case/deferral_reason", "value": "표창 공적이 있고 깊이 뉘우치고 있음"}])
    ctx = versions._with_context(_db(api), _case(api, c))
    prev, fields, _missing = CC.deferral_notice(ctx)
    assert fields["kind"] == "근신 10일" and fields["reason"] == "표창 공적이 있고 깊이 뉘우치고 있음"
    assert fields["facts_ref"] == "별지 ‘징계대상사실’과 같음"
    T = templates.CATALOG["D19Y"]
    vals, _ = T.build_values(ctx)
    data = versions._render(T, vals)
    package.read_package(data)
    t = _text(data)
    assert "징 계 유 예 통 지 서" in t and "근신 10일" in t and "표창 공적이 있고 깊이 뉘우치고 있음" in t and "가상인" in t
    # 서식의 효력 상실 안내 문구는 그대로
    assert "6월이 경과한 경우에는" in t
    # 취소 결정서: 취소 사유는 유예기간 중 다시 징계사유가 생겼을 때 적는다(빈칸이면 화면에서만 알림)
    T = templates.CATALOG["D19C"]
    vals, missing = T.build_values(ctx)
    data = versions._render(T, vals)
    package.read_package(data)
    t = _text(data)
    assert "징 계 유 예 취 소 결 정 서" in t and "근신 10일" in t and "가상인" in t
    assert any(m.get("path") == "/case/deferral_cancel_reason" for m in missing)


def test_notice_attachment_listed_with_deferral(api):
    """통지서 '2. 비행사실'은 처분서처럼 별지 ‘징계대상사실’로 붙인다(사실은 확정한 혐의사실 그대로)."""
    a = templates.CATALOG["D19YS"]
    assert a.step == 7 and a.role == "disposition_attachment" and a.origin == "attachment"


def test_dialogue_asks_deferral_reason_after_defer(api):
    c = _deferred_case(api)
    start(api, 7, c)
    m = say(api, c, "유예했어요. 2026년 12월 9일", 7)
    assert cf(api, c, "authority_action")["value"] == "유예" and cf(api, c, "action_date")["value"] == "2026-12-09"
    assert q(m)["slot"] == "deferral_reason" and q(m)["text"] == C.ASK["deferral_reason"]
    m = say(api, c, "표창 공적이 있고 깊이 뉘우치고 있어요", 7)
    assert "표창 공적" in cf(api, c, "deferral_reason")["value"]
    assert any(x["type"] == "step_done" for x in m)


def test_deferral_limits_notice_for_enlisted(api):
    """훈령 제46조①·징계령 제21조①: 유예는 장교·준사관·부사관의 근신·견책 의결에만. 병이거나 다른 처분이면 안내(막지 않음)."""
    c = _deferred_case(api)
    c = _patch(api, c, [{"path": "/subject/rank", "value": "병장"}])
    start(api, 7, c)
    m = say(api, c, "유예했어요. 2026년 12월 9일", 7)
    texts = " ".join(str(x["payload"].get("text", "")) for x in m)
    assert "장교, 준사관 및 부사관" in texts and "근신, 견책" in texts
    assert cf(api, c, "authority_action")["value"] == "유예"  # 사용자가 말한 값은 그대로 반영
