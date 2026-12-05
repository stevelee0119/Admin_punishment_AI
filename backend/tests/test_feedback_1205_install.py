"""2026-12-05 설치본(v0.1.0-pilot.163) 사용자 점검 반영(가상 문장만).
여러 일을 날짜로 나눌 때 각 항을 문장으로 매듭짓고, 시각을 빼서 끊긴 '끝난 …'에 '후'를 넣는다."""
from __future__ import annotations

from tests.conftest import new_case
from tests.test_feedback_1205 import _talk, _case
from app.dialogue import style as ST
from app.dialogue.engine import close_connective, _strip_when
from app.services import allegation as AL

SAID = ("2026. 12. 1. 오후 세시쯤 행정반에서 후임병 정민영이 휴가가 없는데도 있는 것처럼 휴가증을 발급해주고, "
        "오후 여섯시쯤 정민영으로부터 현금 30만원을 받은 다음, 12. 2. 점호가 끝난 밤 10시쯤 사이버도박을 했어.")


def test_each_split_act_ends_as_a_sentence(api):
    c = new_case(api)
    msgs = _talk(api, c, 1, ["군수과 보급병 상병 손희진입니다.", "나중에", "네, 같아요.", SAID])
    applied = next(m for m in msgs if m["type"] == "applied")["payload"]
    # 말하지 않은 시간 범위(15:00~18:00)를 만들지 않는다 — 시각이 둘이어도 '부터·까지'가 없으면 첫 시각만
    assert "15:00~18:00" not in applied["text"] and "첫 번째 일 시간은 15:00" in applied["text"]
    # 채팅에는 혐의사실 문장을 다시 쓰지 않고 우측 초안을 보도록 안내한다
    assert applied["preview_head"] == "우측 혐의사실 반영 내용을 확인해 주세요."
    _talk(api, c, 1, ["2026년"])
    cs = _case(api, c)
    assert cs["acts"][0]["fields"]["time_text"]["value"] == "15:00"
    t1, t2 = (AL.compose_act(cs, a) for a in cs["acts"])
    assert ("징계혐의자는 2026. 12. 1. 15:00경 행정반에서 후임병 정민영이 휴가가 없는데도 있는 것처럼 휴가증을 발급해주고, "
            "정민영으로부터 현금 30만원을 받았다.") in t1
    assert "받은 다음" not in t1
    assert "2026. 12. 2. 22:00경 점호가 끝난 후 사이버도박을 하였다." in t2


def test_close_connective_then_forms():
    cases = {"현금 30만원을 받은 다음": "현금 30만원을 받았음", "휴가증을 발급해준 후": "휴가증을 발급해주었음",
             "보고를 한 뒤에": "보고를 하였음", "집에 간 다음": "집에 갔음", "물건을 훔친 다음": "물건을 훔쳤음",
             "돈을 보낸 뒤": "돈을 보냈음", "차를 본 다음": "차를 보았음", "창고 뒤": "창고 뒤"}
    for said, want in cases.items():
        assert close_connective(said) == want
    assert ST.written(close_connective("집에 간 다음")) == "집에 갔다."


def test_strip_when_keeps_after_word():
    assert _strip_when("일과가 끝난 오후 6시쯤 술을 마셨어") == "일과가 끝난 후 술을 마셨어"
    assert _strip_when("점호가 끝난 후 밤 10시쯤 도박을 했어") == "점호가 끝난 후 도박을 했어"
    assert _strip_when("행정반에서 오후 3시쯤 휴가증을 발급했어") == "행정반에서 휴가증을 발급했어"


def test_time_range_only_when_said():
    from app.dialogue import when
    assert when.parse("2026. 12. 1. 오후 3시쯤 발급해주고, 오후 6시쯤 받았어").time_text == "15:00"
    assert when.parse("2026. 12. 1. 오후 2시부터 오후 4시까지 자리를 비웠어").time_text == "14:00~16:00"


def _to_step2(api):
    from tests.test_dialogue_script import _advance
    c = new_case(api)
    _talk(api, c, 1, ["군수과 보급병 상병 손희진입니다.", "나중에", "네, 같아요.", SAID, "2026년", "생활관", "없어", "없어", "없어", "없어"])
    _advance(api, c)
    return c


def test_money_receipt_recommends_article_23_and_names_each_act(api):
    c = _to_step2(api)
    msgs = _talk(api, c, 2, [])
    q = [m for m in msgs if m["type"] == "question"][-1]["payload"]
    assert q["slot"] == "duty"
    assert q["text"].startswith("첫 번째 일(12. 1. 오후 3시경 행정반에서 발생)에 대해 여쭤볼게요.")
    assert q["duty_options"][0]["label"].startswith("제23조")
    assert "직무와 관련하여 직접 또는 간접을 불문하고 사례ㆍ증여 또는 향응을 주거나 받아서는 아니 된다" in q["suggestion"]
    msgs = _talk(api, c, 2, ["1"])
    q = [m for m in msgs if m["type"] == "question"][-1]["payload"]
    assert q["slot"] == "duty" and q["text"].startswith("두 번째 일(12. 2. 오후 10시경")
    assert q["duty_options"][0]["label"].startswith("제27조")


def test_bare_number_picks_charge(api):
    c = _to_step2(api)
    _talk(api, c, 2, [])
    msgs = _talk(api, c, 2, ["1", "1"])
    q = [m for m in msgs if m["type"] == "question"][-1]["payload"]
    assert q["slot"] == "charge"
    first = q["recommendations"][0]["category"]
    msgs = _talk(api, c, 2, ["1"])
    cs = _case(api, c)
    assert cs["acts"][0]["fields"]["charge_category"]["value"] == first
    q = [m for m in msgs if m["type"] == "question"][-1]["payload"]
    assert q["slot"] == "charge" and q["text"].startswith("두 번째 일")
    _talk(api, c, 2, ["2"])
    cs = _case(api, c)
    assert cs["acts"][1]["fields"]["charge_category"]["value"]


def test_one_date_for_two_statements(api):
    from tests.test_dialogue_script import _advance
    c = _to_step2(api)
    _talk(api, c, 2, ["1", "1", "1", "1"])
    _advance(api, c)
    msgs = _talk(api, c, 3, [])
    q = [m for m in msgs if m["type"] == "question"][-1]["payload"]
    assert q["slot"] == "materials" and q["text"].startswith("징계사실조사결과보고의 증거요지에 포함할 핵심 자료를 2가지 가량만")
    _talk(api, c, 3, ["정민영, 손희진의 진술서"])
    msgs = _talk(api, c, 3, ["손희진, 정민영 모두 2026. 12. 2."])
    cs = _case(api, c)
    dates = {m["fields"]["name"]["value"]: (m["fields"].get("made_date") or {}).get("value") for m in cs["materials"]}
    assert dates == {"정민영의 진술서": "2026-12-02", "손희진의 진술서": "2026-12-02"}
    assert not any(m["type"] == "question" and "작성일" in m["payload"]["text"] for m in msgs[1:])


def test_changed_amount_without_old_value(api):
    from tests.test_feedback_1205 import _step1
    from tests.test_dialogue_script import _advance
    c, _ = _step1(api)  # 두 번째 일: '부소대장에게 10만원을 빌려 사이버 도박을 하였다.'
    _talk(api, c, 1, ["없어", "없어", "없어"])
    _advance(api, c)
    _talk(api, c, 2, [])
    _talk(api, c, 2, ["1", "1", "1", "1"])
    _advance(api, c)
    _talk(api, c, 3, [])
    _talk(api, c, 3, ["없어"])
    _advance(api, c)
    _talk(api, c, 4, ["도박을 한 액수가 50만원이었어."])
    cs = _case(api, c)
    assert "부소대장에게 50만원을 빌려 사이버 도박을 하였다." in AL.compose_act(cs, cs["acts"][1])
    assert "담배 1갑" in AL.compose_act(cs, cs["acts"][0])


def test_amount_inserted_when_sentence_has_none():
    from app.dialogue.engine import _amount_change
    case = {"acts": [
        {"id": "a1", "position": 1, "fields": {"specific": {"knowledge_state": "known", "value": "휴가증을 발급해주고, 현금 30만원을 받았음"}}},
        {"id": "a2", "position": 2, "fields": {"specific": {"knowledge_state": "known", "value": "점호가 끝난 후 사이버도박을 했음"}}}]}
    out = _amount_change(case, "도박을 한 액수가 50만원이었어.", None)
    assert [(i["path"], i["value"]) for i in out] == [("/acts/a2/specific", "점호가 끝난 후 50만원 상당의 사이버도박을 했음")]
    out = _amount_change(case, "받은 돈은 40만원이었어", None)
    assert [i["value"] for i in out] == ["휴가증을 발급해주고, 현금 40만원을 받았음"]


def test_confirmation_award_cells_merged_in_hwpx():
    """확인서 '감경 대상 공적 유무 및 처벌전력'의 공적·징계 표(3행)를 한 칸으로 합치고 참조 문구를 쓴다."""
    import io, zipfile
    import xml.etree.ElementTree as ET
    from app.documents import service as S, official
    t = S.CATALOG["D35"]
    out = official.render(t.file.read_bytes(), official.ops_from(t.anchors, {"awards_ref": "붙임 「상벌발췌확인서」 참조"}))
    x = ET.fromstring(zipfile.ZipFile(io.BytesIO(out)).read("Contents/section0.xml"))
    P = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
    tbl = next(x.iter(P + "tbl"))
    assert tbl.get("rowCnt") == "30" and len(tbl.findall(P + "tr")) == 30
    cells = {"".join(tc.itertext()).strip(): tc for tr in tbl.findall(P + "tr") for tc in tr.findall(P + "tc")}
    merged = cells["붙임 「상벌발췌확인서」 참조"]
    assert merged.find(P + "cellSpan").get("colSpan") == "9" and merged.find(P + "cellSz").get("width") == "36150"
    head = next(tc for k, tc in cells.items() if k.startswith("감경 대상 공적"))
    assert head.find(P + "cellSpan").get("rowSpan") == "2"
    assert not any(k in cells for k in ("포상일", "징계 사항[경고 포함]"))
    addrs = [int(tc.find(P + "cellAddr").get("rowAddr")) for tr in tbl.findall(P + "tr") for tc in tr.findall(P + "tc")]
    assert max(addrs) == 29


def test_statement_forms_pending_with_article_20_2(api):
    from app.documents import service as S, catalog_forms as F
    for d in ("D30A", "D30B"):
        t = S.CATALOG[d]
        assert t.origin == "pending_form" and t.step == 3 and "육군규정 서식 확인 시 반영 예정" in S.form_label(t)
    preview, _, _ = F.statement_form({})
    body = "\n".join(preview["body"])
    assert "제20조의2(징계조사 간 휴식시간 부여)" in body
    assert "실제 조사시간이 8시간을 초과해서는 안 되고" in body and "③ 제1항의 규정은 피해자, 참고인 등" in body
    c = new_case(api)
    lay = api.get(f"/v1/cases/{c['id']}/documents/D30A/layout").json()
    assert lay["data"]["form_label"].startswith("진술서(육군규정 서식)")
