"""대화 엔진 5: 징계건명 추천(훈령 제3조·별표 8, 기재례 유형)과 사실 요소로 기재례 문장 자동 작성. 가상 값만."""
from __future__ import annotations

from app.dialogue import charges
from app.services import allegation
from tests.test_b2 import _case_with_act, _patch


def _act(**f):
    return {"id": "a1", "position": 1, "fields": {k: {"value": v, "knowledge_state": "known"} for k, v in f.items()}}


def test_recommend_speech_case():
    act = _act(specific="“이 새끼야 똑바로 안 해?”라고 소리침", target="후임 일병(피해자 A)")
    r = charges.recommend(act, "officer")
    assert r[0]["category"] == "품위유지의무위반(폭행·협박·상해·명예훼손·모욕)" and len(r) <= 3 and r[0]["basis"] == "훈령 제3조 · 별표 7"
    r = charges.recommend(act, "enlisted")  # 병은 별표 8: 언어폭력 항목이 따로 없다
    assert r[0]["category"] == "품위유지의무위반(그 밖의 비행사실)" and r[0]["basis"] == "훈령 제3조 · 별표 8"


def test_recommend_duty_leave():
    act = _act(specific="위병소 근무 중 허가 없이 PX 앞 자판기에 다녀옴", on_duty="위병소 근무 중")
    assert charges.recommend(act, "officer")[0]["category"] == "근무지이탈금지의무위반(무단 이탈)"
    assert charges.recommend(act, "enlisted")[0]["category"] == "근무지이탈금지의무위반"
    both = [x["category"] for x in charges.recommend(act)]  # 계급을 모르면 두 표의 건명을 함께
    assert both[:2] == ["근무지이탈금지의무위반(무단 이탈)", "근무지이탈금지의무위반"]


def test_recommend_barracks_violence_warns():
    r = charges.recommend(_act(specific="생활관에서 후임을 주먹으로 2회 때렸음"))
    assert "제10조" in r[0].get("warning", "")


def test_recommend_fallback():
    assert charges.recommend(_act(specific="가상 행위"), "officer")[0]["category"] == "품위유지의무위반(기타)"
    assert charges.recommend(_act(specific="가상 행위"), "enlisted")[0]["category"] == "품위유지의무위반(그 밖의 비행사실)"


def _byeolpyo(n):
    import json
    from pathlib import Path
    root = Path(__file__).resolve().parents[2] / "packages/content/raw/byeolpyo"
    return charges._key(" ".join(json.loads((root / f"ADM_3084_별표{n}.json").read_text(encoding="utf-8"))["lines"]))


def test_every_official_name_is_in_byeolpyo_text():
    """건명 목록의 의무·세부 항목(줄인 것은 원문 구절)이 별표 7·8 원문에 그대로 있다(2026-12-04 사용자 결정)."""
    for table, items in ((7, charges.OFFICER), (8, charges.ENLISTED)):
        raw = _byeolpyo(table)
        for main, sub, src in items:
            frag = src or sub or main
            assert charges._key(frag) in raw, (table, frag)
            if sub and not src:
                assert charges._key(sub) in raw


def test_every_recommendation_is_official():
    for spec in ("생활관에서 후임을 주먹으로 때렸음", "민간인을 때렸음", "상관에게 욕을 했음", "음주운전을 했음", "보안 문서를 촬영함",
                 "개인정보를 유출함", "공문서를 위조함", "보고하지 않았음", "도박을 했음", "가상 행위", "근무 중 졸았음"):
        for cls, table in (("officer", charges.official_names("officer")), ("enlisted", charges.official_names("enlisted")), (None, charges.official_names())):
            for r in charges.recommend(_act(specific=spec), cls):
                assert r["category"] in table, (spec, cls, r["category"])


def test_user_title_must_be_official():
    assert charges.check_said("복종의무위반(영내폭행)으로 해줘", "enlisted") == (
        None, ["품위유지의무위반(영내 폭행·가혹행위)", "복종의무위반(그 밖의 비행사실)"])
    assert charges.check_said("품위 유지 의무 위반(영내 폭행ㆍ가혹행위)으로 해 주세요", "officer")[0] == "품위유지의무위반(영내 폭행·가혹행위)"
    assert charges.check_said("영내 폭행 가혹행위로 해줘", "enlisted")[0] == "품위유지의무위반(영내 폭행·가혹행위)"
    assert charges.check_said("공정의무위반으로 해줘", "enlisted")[0] == "공정의무위반"
    hit, near = charges.check_said("공정의무위반으로 해줘", "officer")  # 간부는 세부 항목까지
    assert hit is None and near == ["공정의무위반(부정인사)", "공정의무위반(공문서(공전자기록) 위·변조, 허위공문서 작성 및 행사)"]
    assert charges.check_said("품위유지의무위반(폭행·협박·상해·명예훼손·모욕)", "enlisted")[0] is None  # 별표 8에 없는 항목
    assert charges.rank_class("일병") == "enlisted" and charges.rank_class("중사") == "officer" and charges.rank_class(None) is None


def test_compose_act_like_example():
    case = {"subject": {"unit": {"value": "제3보병대대 1중대", "knowledge_state": "known"}, "position": {"value": "운전병", "knowledge_state": "known"}},
            "case_fields": {}, "acts": []}
    act = _act(date_mode="exact", date_exact="2026-11-03", time_text="21:30", location="제3보병대대 2생활관",
               circumstance="점호 준비가 늦었다는 이유로", target="후임 일병(피해자 A)", specific="“이 새끼야 똑바로 안 해?”라고 소리침",
               count_text="1회", charge_category="품위유지의무위반(그 밖의 비행사실)")
    t = allegation.compose_act(case, act)
    assert t.startswith("징계혐의자는 2026. 11. 3. 21:30경 제3보병대대 2생활관에서 점호 준비가 늦었다는 이유로 피해자 A(후임 일병)에게")  # 기재례처럼 가명을 앞에(2026-11-30 ⑥)
    assert "“이 새끼야 똑바로 안 해?”라고 소리" in t
    assert t.rstrip().endswith("이로써 징계혐의자는 품위유지의무를 위반(그 밖의 비행사실)하였다.")


def test_compose_act_range_and_duty_first():
    case = {"subject": {}, "case_fields": {}, "acts": []}
    act = _act(date_mode="range", date_start="2026-11-03", date_end="2026-11-10", time_text="21:30 · 그 외 21:00",
               location="2생활관", target="후임 일병(피해자 A)", specific="“이 새끼야 똑바로 안 해?”라고 소리침", count_text="총 3회",
               duty_basis="가상 규정에 따르면 군인은 사적 제재를 하여서는 아니 된다.", charge_category="품위유지의무위반(그 밖의 비행사실)")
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


# --- 2023 지방공무원 징계업무편람 제4장을 참고해 넓힌 추천 규칙(가상 문장) ---

def _cats(text, cls):
    return [x["category"] for x in charges.recommend(_act(specific=text), cls)]


def test_handbook_rules_bribery_and_embezzlement():
    assert _cats("납품업체 대표에게서 현금 50만원을 받았음", "officer")[0] == "청렴의무위반(법 제56조의2제1항제1호에 해당하는 비위)"
    assert _cats("납품업체 대표에게서 현금 50만원을 받았음", "enlisted")[0] == "청렴의무위반"
    c = _cats("부대 운영비 30만원을 횡령하였음", "officer")
    assert c[0] == "성실의무위반(법 제56조의2제1항제2호에 해당하는 비위)" and "청렴의무위반(기타)" in c


def test_handbook_rules_order_absence_side_jobs():
    c = _cats("중대장의 출동 명령을 거부하였음", "officer")
    assert c[0] == "복종의무위반(항명)" and "복종의무위반(기타 지시불이행)" in c
    assert _cats("휴가 후 부대에 복귀하지 않았음", "officer")[0] == "근무지이탈금지의무위반(무단 이탈)"
    assert _cats("주말마다 배달 대행 아르바이트를 하였음", "officer")[0] == "영리업무 및 겸직금지의무위반"
    assert _cats("주말마다 배달 대행 아르바이트를 하였음", "enlisted")[0] == "법령준수의무위반"  # 별표 8에 겸직 항목 없음
    assert _cats("소속 부대원들이 집단으로 연판장을 돌렸음", "enlisted")[0] == "집단행위금지의무위반"


def test_handbook_rules_use_official_names_only():
    officer, enlisted = set(charges.official_names("officer")), set(charges.official_names("enlisted"))
    for _pat, o, e, _why, _ex in charges.RULES:
        assert o in officer, o
        assert e in enlisted, e


def test_handbook_ref_pages_match_reference_file():
    import json
    from pathlib import Path
    ref = Path(__file__).resolve().parents[2] / "docs/reference/지방공무원_징계업무편람_2023_제4장_징계사유.jsonl"
    rows = [json.loads(line) for line in ref.read_text(encoding="utf-8").splitlines() if line.strip()]
    for cat, (title, page) in charges.HANDBOOK_REF.items():
        pages = [r["page_printed"] for r in rows if title.replace(" ", "") in (r.get("section_title") or "").replace(" ", "")]
        assert pages and min(pages) == page, (cat, title, pages)
    r = charges.recommend(_act(specific="납품업체 대표에게서 현금 50만원을 받았음"), "officer")[0]
    assert "지방공무원 기준" in r["ref"] and "24쪽" in r["ref"]
