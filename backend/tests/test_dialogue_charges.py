"""대화 엔진 5: 징계건명 추천(훈령 제3조·별표 8, 기재례 유형)과 사실 요소로 기재례 문장 자동 작성. 가상 값만."""
from __future__ import annotations

from app.dialogue import charges
from app.services import allegation
from tests.test_b2 import _case_with_act, _patch


def _act(**f):
    return {"id": "a1", "position": 1, "fields": {k: {"value": v, "knowledge_state": "known"} for k, v in f.items()}}


def test_recommend_speech_case():
    r = charges.recommend(_act(specific="“이 새끼야 똑바로 안 해?”라고 소리침", target="후임 일병(피해자 A)"))
    assert r[0]["category"] == "품위유지의무위반(언어폭력)" and len(r) <= 3 and "별표 7·8" in r[0]["basis"]


def test_recommend_duty_leave():
    r = charges.recommend(_act(specific="위병소 근무 중 허가 없이 PX 앞 자판기에 다녀옴", on_duty="위병소 근무 중"))
    assert r[0]["category"] == "복종의무위반(근무지이탈금지의무 위반)"


def test_recommend_barracks_violence_warns():
    r = charges.recommend(_act(specific="생활관에서 후임을 주먹으로 2회 때렸음"))
    assert "제10조" in r[0].get("warning", "")


def test_recommend_fallback():
    assert charges.recommend(_act(specific="가상 행위"))[0]["category"] == "품위유지의무위반(기타)"


def test_compose_act_like_example():
    case = {"subject": {"unit": {"value": "제3보병대대 1중대", "knowledge_state": "known"}, "position": {"value": "운전병", "knowledge_state": "known"}},
            "case_fields": {}, "acts": []}
    act = _act(date_mode="exact", date_exact="2026-11-03", time_text="21:30", location="제3보병대대 2생활관",
               circumstance="점호 준비가 늦었다는 이유로", target="후임 일병(피해자 A)", specific="“이 새끼야 똑바로 안 해?”라고 소리침",
               count_text="1회", charge_category="품위유지의무위반(언어폭력)")
    t = allegation.compose_act(case, act)
    assert t.startswith("징계혐의자는 2026. 11. 3. 21:30경 제3보병대대 2생활관에서 점호 준비가 늦었다는 이유로 피해자 A(후임 일병)에게")  # 기재례처럼 가명을 앞에(2026-11-30 ⑥)
    assert "“이 새끼야 똑바로 안 해?”라고 소리" in t
    assert t.rstrip().endswith("이로써 징계혐의자는 품위유지의무를 위반(언어폭력)하였다.")


def test_compose_act_range_and_duty_first():
    case = {"subject": {}, "case_fields": {}, "acts": []}
    act = _act(date_mode="range", date_start="2026-11-03", date_end="2026-11-10", time_text="21:30 · 그 외 21:00",
               location="2생활관", target="후임 일병(피해자 A)", specific="“이 새끼야 똑바로 안 해?”라고 소리침", count_text="총 3회",
               duty_basis="가상 규정에 따르면 군인은 사적 제재를 하여서는 아니 된다.", charge_category="품위유지의무위반(언어폭력)")
    t = allegation.compose_act(case, act)
    assert t.startswith("가상 규정에 따르면")
    assert "그럼에도 불구하고 징계혐의자는 2026. 11. 3. 21:30경" in t and "2026. 11. 10. 21:00경까지 사이에 총 3회에 걸쳐" in t


def test_attachment_visible_from_step1(api):
    act, c = _case_with_act(api)
    c = _patch(api, c, [{"path": f"/acts/{act}/specific", "value": "노트북을 무단 사용함"}])
    docs = {d["type_id"]: d for d in api.get(f"/v1/cases/{c['id']}/steps/1").json()["data"]["documents"]}
    assert docs["D09A"]["available"]
    lay = api.get(f"/v1/cases/{c['id']}/documents/D09A/layout").json()["data"]["layout"]
    from app.documents.layout import walk
    text = "".join(r["text"] for b in walk(lay) if b["type"] == "p" for r in b["runs"])
    assert "징계혐의자는 2026. 11. 10." in text and "노트북을 무단 사용" in text
