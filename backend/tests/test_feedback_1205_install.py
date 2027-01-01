"""2026-12-05 설치본(v0.1.0-pilot.163) 사용자 점검 반영(가상 문장만).
여러 일을 날짜로 나눌 때 각 항을 문장으로 매듭짓고, 시각을 빼서 끊긴 '끝난 …'에 '후'를 넣는다."""
from __future__ import annotations

from tests.conftest import new_case
from tests.test_feedback_1205 import _talk, _case, _last_q
from app.dialogue import style as ST
from app.dialogue.engine_text import close_connective
from app.dialogue.read_act import _strip_when
from app.services import allegation as AL
from app.documents import templates
from app.documents import versions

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
    # 2026-12-12 사용자 지정: 어느 일인지와 추천을 한 문장으로
    assert q["text"].startswith("첫 번째 일(12. 1. 오후 3시경 행정반에서 발생)에 대한 의무 조항을 추천해 볼게요.\n\n1. ")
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
    from app.dialogue.read_change import _amount_change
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
    t = templates.CATALOG["D35"]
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
        t = templates.CATALOG[d]
        assert t.origin == "pending_form" and t.step == 3 and "육군규정 서식 확인 시 반영 예정" in templates.form_label(t)
    from tests.test_dialogue_engine import _db
    # 조문은 설치된 자료 패키지(DB)에서 읽는다(자료 업데이트를 따름, 2026-12-05 점검)
    assert "제20조의2" not in "\n".join(F.statement_form({})[0]["body"])  # DB 문맥 없이는 조문을 싣지 않음
    preview, _, _ = F.statement_form(versions._with_context(_db(api), {"settings": {}}))
    body = "\n".join(preview["body"])
    assert "제20조의2(징계조사 간 휴식시간 부여)" in body
    assert "실제 조사시간이 8시간을 초과해서는 안 되고" in body and "③ 제1항의 규정은 피해자, 참고인 등" in body
    c = new_case(api)
    lay = api.get(f"/v1/cases/{c['id']}/documents/D30A/layout").json()
    assert lay["data"]["form_label"].startswith("진술서(육군규정 서식)")


SAID2 = ("26. 11. 13. 오후에 후임병 손희진에게 업무를 하도록 하고 몰래 생활관에 가서 휴대전화로 게임을 했고, "
         "11. 15. 새벽 허용되지 않는 시간대에 휴대전화를 몰래 사용했어.")


def test_one_date_keeps_linked_actions_as_one_fact(api):
    """날짜로 나눈 뒤 한 날짜 안의 '…하고 …했다'는 이어진 한 가지 일로 두고 '-고' 뒤에 쉼표를 넣는다(2026-12-05 사용자 점검)."""
    c = new_case(api)
    _talk(api, c, 1, ["군수과 보급병 상병 손희진입니다.", "나중에", "네, 같아요.", SAID2, "2026년"])
    cs = _case(api, c)
    assert len(cs["acts"]) == 2
    t1, t2 = (AL.compose_act(cs, a) for a in cs["acts"])
    assert "2026. 11. 13. 오후에 후임병 손희진에게 업무를 하도록 하고, 몰래 생활관에 가서 휴대전화로 게임을 하였다." in t1
    assert "2026. 11. 15." in t2 and "휴대전화를 몰래 사용하였다." in t2 and "15:00" not in t2


def test_comma_conj_skips_speech_with_action():
    from app.dialogue.engine_ctx import _comma_conj, _split_acts
    assert _comma_conj("욕을 하고 때렸다") == "욕을 하고, 때렸다"
    assert _comma_conj("'꺼져'라고 말하고 밀쳤다") == "'꺼져'라고 말하고 밀쳤다"
    # 날짜가 하나뿐이면 예전처럼 이음말로 나눈다
    assert len(_split_acts("12. 1. 후임병을 때렸고, 그리고 욕을 했어")) == 2


def test_daypart_only_asks_time_then_daypart_unknown(api):
    """'오후'·'새벽'만 말하고 시각이 없으면 시각을 묻고, 모르면 '오후 시간불상경'(행위 문장 앞 '오후에'는 빼기, 2026-12-05 사용자 점검)."""
    c = new_case(api)
    msgs = _talk(api, c, 1, ["군수과 보급병 상병 손희진입니다.", "나중에", "네, 같아요.", SAID2, "2026년"])
    cs = _case(api, c)
    a1, a2 = cs["acts"]
    q = _last_q(msgs)  # 연도를 답한 두 번째 일(11. 15. 새벽)의 시각부터
    assert q["slot"] == "when" and q["act_id"] == a2["id"]
    msgs = _talk(api, c, 1, ["몇 시인지는 모르겠어요"])
    q = _last_q(msgs)  # 첫 번째 일('오후에'만 말함)의 시각도 묻는다
    assert q["slot"] == "when" and q["act_id"] == a1["id"] and "시" in q["text"]
    _talk(api, c, 1, ["모르겠어요"])
    cs = _case(api, c)
    assert [a["fields"]["time_text"]["value"] for a in cs["acts"]] == ["오후 시간불상", "새벽 시간불상"]
    t1, t2 = (AL.compose_act(cs, a) for a in cs["acts"])
    assert "징계혐의자는 2026. 11. 13. 오후 시간불상경 후임병 손희진에게 업무를 하도록 하고, 몰래 생활관에 가서" in t1
    assert "징계혐의자는 2026. 11. 15. 새벽 시간불상경 허용되지 않는 시간대에 휴대전화를 몰래 사용하였다." in t2


def test_daypart_with_hour_answer(api):
    c = new_case(api)
    _talk(api, c, 1, ["군수과 보급병 상병 손희진입니다.", "나중에", "네, 같아요.", SAID2, "2026년", "새벽 3시", "오후 2시쯤이요"])
    cs = _case(api, c)
    assert [a["fields"]["time_text"]["value"] for a in cs["acts"]] == ["14:00", "03:00"]
    assert "2026. 11. 13. 14:00경 후임병 손희진에게" in AL.compose_act(cs, cs["acts"][0])
    assert "2026. 11. 15. 03:00경 허용되지 않는" in AL.compose_act(cs, cs["acts"][1])


def _to_step2_b(api):
    from tests.test_dialogue_script import _advance
    c = new_case(api)
    _talk(api, c, 1, ["군수과 보급병 상병 손희진입니다.", "나중에", "네, 같아요.", SAID2, "2026년", "새벽 3시", "오후 2시",
                      "행정반", "생활관", "없어", "없어", "없어", "없어", "없어", "없어"])
    _advance(api, c)
    return c


def test_work_shirk_recommends_21_and_29(api):
    """후임병에게 업무를 시키고 몰래 생활관에 가서 게임 → 제21조(성실)·제29조(직무이탈) 추천(2026-12-05 사용자 점검)."""
    c = _to_step2_b(api)
    msgs = _talk(api, c, 2, [])
    q = _last_q(msgs)
    assert q["slot"] == "duty" and q["duty_options"][0]["label"].startswith("제21조(성실의 의무)·제29조(직무이탈 금지)")
    assert [o["label"].split("(")[0] for o in q["duty_options"][1:3]] == ["제21조", "제29조"]
    # 2026-12-11 사용자 결정: 특정 유형에 해당하지 않는 행위의 조항(제27조 제1항 제4호)을 마지막 후보로 항상 보인다
    assert q["duty_options"][-1]["label"] == "제27조 제1항 제4호(군기문란 행위 등의 금지)" and len(q["duty_options"]) == 4


def test_no_match_lists_articles_and_citation_builds_sentence(api):
    """추천이 없으면 제20조~제34조(행위일 시행 조문) 원문을 눌러 볼 수 있게 붙이고, '군인복무기본법 제21조'만 말해도 원문 문장으로 넣는다."""
    c = _to_step2_b(api)
    msgs = _talk(api, c, 2, ["1"])  # 첫 번째 일은 추천 1번
    q = _last_q(msgs)
    # 2026-12-11 사용자 결정: 맞는 조문을 찾지 못한 일에는 제27조 제1항 제4호만 후보로 보이고, 다른 의무 규정은 눌러 볼 수 있게 붙인다
    assert q["slot"] == "duty" and [o["label"] for o in q["duty_options"]] == ["제27조 제1항 제4호(군기문란 행위 등의 금지)"]
    locs = [r["article_locator"] for r in q["refs"]]
    assert locs[0] == "제20조" and "제29조" in locs and locs[-1] == "제34조"  # 2026. 11. 15. 시행 조문(제34조의2는 12. 10. 시행)
    # 2026-12-12 사용자 요청: 범위 안내 대신 짧게 — 조문은 아래 목록에서 보고 번호로 입력
    assert "그 외 다른 조항을 아래에서 확인하고, 조문 번호를 입력해 주셔도 됩니다(예: 제22조)." in q["text"]
    assert "\n1. 제27조 제1항 제4호(군기문란 행위 등의 금지)" in q["text"] and "원문 그대로" not in q["text"]
    _talk(api, c, 2, ["군인복무기본법 제21조"])
    cs = _case(api, c)
    duty = cs["acts"][1]["fields"]["duty_basis"]["value"]
    assert duty.startswith("군인의 지위 및 복무에 관한 기본법 제21조에 따르면 군인은") and duty.endswith("다.")
    assert "그럼에도 불구하고 징계혐의자는" in AL.compose_act(cs, cs["acts"][1])


def test_from_citation_rules(api):
    from app.dialogue import duty as DU
    from tests.test_dialogue_engine import _db
    db = _db(api)
    assert DU.from_citation(db, "도로교통법 제44조", "2026-11-15") is None
    assert DU.from_citation(db, "군인복무기본법 제21조에 따라 군인은 성실해야 한다", "2026-11-15") is None
    assert DU.from_citation(db, "군인복무기본법 제19조", "2026-11-15") is None  # 의무 규정 밖
    assert DU.from_citation(db, "군인복무기본법 제21조, 제29조", "2026-11-15") == (
        "군인의 지위 및 복무에 관한 기본법 제21조, 제29조에 따르면 군인은 직무 수행에 따르는 위험과 책임을 회피하지 아니하고 "
        "성실하게 그 직무를 수행하여야 하고, 상관의 허가 또는 정당한 사유 없이 직무를 이탈하여서는 아니 된다.")


def test_every_duty_article_citation_uses_original_text(api):
    """2026-12-05 사용자 요청: 제21조 외 모든 의무 조문(제20조~제34조의2)도 번호만 말하면 원문으로 반영.
    항이 여럿이면 군인의 의무를 정한 항(‘군인은 …’)을 모두 원문으로, 호를 골라야 하는 조는 고를 거리를 돌려준다."""
    import re
    from app.dialogue import duty as DU
    from tests.test_dialogue_engine import _db
    db = _db(api)
    for day in ("2026-11-15", "2026-12-15"):
        arts = DU.reference_articles(db, day)
        assert arts[0]["article_locator"] == "제20조"
        assert arts[-1]["article_locator"] == ("제34조의2" if day >= "2026-12-10" else "제34조")
        for a in arts:
            loc = a["article_locator"]
            text = DU.from_citation(db, f"군인복무기본법 {loc}", day)
            choices = DU.citation_choices(db, f"군인복무기본법 {loc}", day)
            assert (text is None) == bool(choices), loc
            if choices:  # 제27조·제31조·제33조: 항·호를 고른 문장이 모두 만들어져야 한다
                assert loc in ("제27조", "제31조", "제33조"), loc
                for ch in choices:
                    t = DU.from_citation(db, ch["cite"], day)
                    assert t and t.startswith(f"군인의 지위 및 복무에 관한 기본법 {ch['cite']}에 따르면 군인은"), ch
                continue
            assert text.startswith(f"군인의 지위 및 복무에 관한 기본법 {loc}"), loc
            assert not re.search(r"[①-⑨]", text) and text.endswith("다."), text
    t = DU.from_citation(db, "군인복무기본법 제23조", "2026-11-15")
    assert t == ("군인의 지위 및 복무에 관한 기본법 제23조 제1항 및 제2항에 따르면 군인은 직무와 관련하여 직접 또는 간접을 불문하고 "
                 "사례ㆍ증여 또는 향응을 주거나 받아서는 아니 되며, 직무상의 관계 여하를 불문하고 그 소속 상관에게 증여하거나 "
                 "소속 부하로부터 증여를 받아서는 아니 된다.")
    t = DU.from_citation(db, "군인복무기본법 제30조", "2026-11-15")  # ②(대통령령 위임)는 의무가 아니라 뺀다
    assert t.startswith("군인의 지위 및 복무에 관한 기본법 제30조 제1항에 따르면 군인은 군무(軍務) 외에")
    t = DU.from_citation(db, "군인복무기본법 제34조", "2026-12-15")  # 12. 10. 시행 헌법·법령 준수 의무
    assert t.startswith("군인의 지위 및 복무에 관한 기본법 제34조 제1항에 따르면 군인은 「대한민국헌법」")
    assert DU.from_citation(db, "군인복무기본법 제34조", "2026-11-15").startswith(  # ②는 국방부장관 교육 의무가 섞여 뺀다
        "군인의 지위 및 복무에 관한 기본법 제34조 제1항에 따르면 군인은 무력충돌 행위에")
    assert DU.from_citation(db, "군인복무기본법 제27조 제1항 제1호", "2026-11-15").endswith("성희롱ㆍ성추행 및 성폭력 등의 행위를 하여서는 아니 된다.")


def test_bare_item_article_asks_which_item_then_uses_it(api):
    """'제27조'처럼 호를 골라야 문장이 되는 조는 짐작하지 않고 항·호를 번호로 묻고, 번호 답으로 원문 문장을 넣는다."""
    c = _to_step2_b(api)
    _talk(api, c, 2, ["1"])
    msgs = _talk(api, c, 2, ["군인복무기본법 제27조"])
    q = _last_q(msgs)
    assert q["slot"] == "duty" and "1. 제27조 제1항 제1호(성희롱ㆍ성추행 및 성폭력 등의 행위)" in q["text"]
    assert "4. 제27조 제1항 제4호(그 밖에 군기를 문란하게 하는 행위)" in q["text"]
    assert not _case(api, c)["acts"][1]["fields"].get("duty_basis", {}).get("value")
    _talk(api, c, 2, ["4호"])
    duty = _case(api, c)["acts"][1]["fields"]["duty_basis"]["value"]
    assert duty == "군인의 지위 및 복무에 관한 기본법 제27조 제1항 제4호에 따르면 군인은 그 밖에 군기를 문란하게 하는 행위를 하여서는 아니 된다."


def test_pending_forms_blank_download_and_d09a_not_in_step3(api, tmp_path):
    """2026-12-05 사용자 요청: 진술서·진술조서도 빈 서식 저장 버튼을 쓰고(육군규정 서식 대기 → 공식 서식 아님 표시),
    3단계(조사·자료 수집)에는 작성 문서가 아닌 붙임 「징계혐의사실」을 보이지 않는다."""
    c = new_case(api)
    docs = {d["type_id"]: d for d in api.get(f"/v1/cases/{c['id']}/steps/3").json()["data"]["documents"]}
    assert "D09A" not in docs
    for d in ("D30A", "D30B"):
        assert docs[d]["public_form"] == f"PENDING:{d}"
        r = api.post(f"/v1/cases/{c['id']}/public-forms/PENDING:{d}/export", {}, mutate=False)
        assert r.status_code == 200, r.text
        name = r.json()["data"]["file_name"]
        assert "_빈서식_" in name and name.endswith(".hwpx")
        data = (tmp_path / "dev-exports" / name).read_bytes()
        assert data[:2] == b"PK"
        from app.documents import layout
        txt = str(layout.extract(data))
        assert "공식 서식 아님" in txt and "제20조의2" in txt
    for step in (1, 2, 4):
        assert "D09A" in {d["type_id"] for d in api.get(f"/v1/cases/{c['id']}/steps/{step}").json()["data"]["documents"]}


def _to_step4_b(api):
    from tests.test_dialogue_script import _advance
    c = _to_step2_b(api)
    _talk(api, c, 2, ["1", "제21조", "1", "1"])  # 둘째 일은 추천 조항이 없어 조문 번호로 답한다(번호만 답하면 다시 물음, 2026-12-06)
    _advance(api, c)
    _talk(api, c, 3, ["없어"])
    _advance(api, c)
    return c


def test_step4_change_of_time_updates_draft(api):
    """2026-12-05 사용자 점검: 4단계 '달라진 점'에 '새벽 휴대전화 사용 시간이 03:00가 아니라 02:00야'라고 하면
    그 행위의 시각을 고치고 우측 붙임 「징계혐의사실」에 반영한다. 옛 시각 없이 말하거나 '세시가 아니라 두시 반'처럼 말해도 된다."""
    c = _to_step4_b(api)
    _talk(api, c, 4, ["새벽 휴대전화 사용 시간이 03:00가 아니라 02:00야."])
    cs = _case(api, c)
    assert [a["fields"]["time_text"]["value"] for a in cs["acts"]] == ["14:00", "02:00"]
    assert "2026. 11. 15. 02:00경" in AL.compose_act(cs, cs["acts"][1])
    lay = str(api.get(f"/v1/cases/{c['id']}/documents/D09A/layout").json()["data"]["layout"])
    assert "02:00경" in lay and "03:00경" not in lay
    for say, want in (("새벽 휴대전화 사용 시간은 새벽 2시였어", ["14:00", "02:00"]),
                      ("게임한 시간이 오후 2시가 아니라 오후 4시였어", ["16:00", "03:00"])):
        c = _to_step4_b(api)
        _talk(api, c, 4, [say])
        assert [a["fields"]["time_text"]["value"] for a in _case(api, c)["acts"]] == want, say


def test_numbering_gaps_and_indent_all_docs(api):
    """2026-12-05 사용자 요청(모든 문서 공통): 숫자 항(1. 2.)이 바뀔 때 빈 줄 2개, 한글 항(가. 나.)이 바뀔 때 빈 줄 1개,
    항 제목이 아닌 문단은 2칸 들여쓰기(서식 원본 글·표 칸 값은 그대로). 의결서 '마. 의결방법'은 모든 사건 같은 문구."""
    from app.documents import service as S, catalog_c as CC
    from app.documents.layout import walk
    from tests.test_dialogue_review import _case, _db
    c = _to_step4_b(api)
    db = _db(api)

    def paras(d):
        return ["".join(r["text"] for r in b["runs"]) for b in walk(S.layout_for(db, _case(api, c), d, True)["layout"]) if b["type"] == "p"]
    a = paras("D09A")
    i2 = next(i for i, t in enumerate(a) if t.startswith("2. "))
    assert a[i2 - 1] == "" and a[i2 - 2] == "" and a[i2 - 3].strip()  # 1.→2. 사이 빈 줄 2개
    assert a[i2 + 1].startswith("  ") and next(t for t in a if "근무하는 자이다" in t).startswith("  징계혐의자는")
    d = paras("D17")
    m = d.index(" 마. 의결방법")
    assert d[m + 1] == "  " + CC.VOTE_METHOD
    assert d[m + 2] == "" and d[m + 3].startswith(" 바. ")  # 가.→나. 계열 사이 빈 줄 1개
    assert "군수과" in d and "  군수과" not in d  # 표 칸 값은 들여쓰지 않음
    from app.documents import numbering as N
    assert N.H1.match("1. 비행건명") and N.H2.match(" 가. 출석") and not N.H1.match("2026. 11. 13.")


def test_d17_back2_new_page_and_committee_line_bold_same_size(api):
    """별지 제9호: '(이면2)'는 새 쪽, '○○부대 징계위원회' 줄은 부대명도 '징계위원회'와 같은 크기·굵게(2026-12-05 사용자 점검)."""
    import re as _re
    from app.documents import service as S
    from app.documents.layout import walk
    from tests.test_dialogue_review import _case, _db
    api.patch("/v1/settings", {"values": {"unit.name": "가상 제1대대"}})
    c = new_case(api)
    # 이면은 5단계 '징계등 의결기록'(D17R)으로 나뉘었다(2026-12-06 사용자 요청) — 두 문서를 함께 본다
    blocks = [b for d in ("D17", "D17R") for b in walk(S.layout_for(_db(api), _case(api, c), d, True)["layout"]) if b["type"] == "p"]
    back2 = next(b for b in blocks if "".join(r["text"] for r in b["runs"]).replace(" ", "").startswith("(이면2"))
    assert back2.get("page_break")
    lines = [b for b in blocks if _re.search(r"징\s*계\s*위\s*원\s*회$", "".join(r["text"] for r in b["runs"]).strip())
             and "가상" in "".join(r["text"] for r in b["runs"])]
    assert len(lines) >= 2
    for b in lines:
        runs = [r for r in b["runs"] if r["text"].strip()]
        assert len({r.get("size") for r in runs}) == 1, runs
        assert all(r.get("bold") for r in runs), runs


def test_d21_reason_fixed_text_with_end_mark(api):
    """처분서 '3. 처분이유'는 모든 사건 같은 문구이고 '끝'은 그 끝에, 따로 있던 '끝.' 줄은 지운다(2026-12-05 사용자 지정)."""
    from app.documents import service as S
    from app.documents.layout import walk
    from tests.test_dialogue_review import _case, _db
    c = new_case(api)
    lay = S.layout_for(_db(api), _case(api, c), "D21", True)["layout"]
    texts = ["".join(r["text"] for r in b["runs"]) for b in walk(lay) if b["type"] == "p"]
    line = next(t for t in texts if "3. 처분이유" in t)
    assert line.replace("\xa0", " ").strip().endswith("3. 처분이유 : 군인사법 제56조(군무원인사법 제37조)에 따라 징계사유 인정됨. 끝")
    assert not any(t.strip() == "끝." for t in texts)


def test_d21_authority_values_three_more_spaces_after_label(api):
    """처분서 하단 '직위·계급·성명'과 징계권자 정보 사이에 3칸을 더 띄운다(2026-12-05 사용자 요청, 앵커 'lead')."""
    from app.documents import service as S
    from app.documents.layout import walk
    from tests.test_dialogue_review import _case, _db
    api.patch("/v1/settings", {"values": {"authority.title": "가상대대장", "authority.rank": "중령", "authority.name": "박가상"}})
    c = new_case(api)
    lay = S.layout_for(_db(api), _case(api, c), "D21", True)["layout"]
    line = next("".join(r["text"] for r in b["runs"]) for b in walk(lay) if b["type"] == "p"
                and "(직    인)" in "".join(r["text"] for r in b["runs"]))
    for label, val in (("직    위", "가상대대장"), ("계    급", "중령"), ("성    명", "박가상")):
        assert label + "    " + val in line, line
    assert line.rstrip().endswith("(직    인)")


def test_d38_appeal_record_new_page_and_summary_in_note(api):
    """별지 제24호: 원심·항고심 사건기록은 각자 한 쪽, 10단계 결과 요약은 원심 쪽 '비고'에(2026-12-05 사용자 요청)."""
    from app.dialogue import engine as E
    from app.documents import service as S
    from app.documents.layout import walk
    from tests.test_dialogue_review import _db
    from tests.test_dialogue_s5_10 import q, say
    c = new_case(api)
    m = E.start_step(_db(api), _case(api, c), 10, None)
    for _ in range(4):
        if q(m) and q(m).get("slot") == "result_summary":
            break
        m = say(api, c, "없음", 10)
    assert q(m)["slot"] == "result_summary" and "비고" in q(m)["text"]
    say(api, c, "근신 10일로 의결되어 확인 조치함", 10)
    lay = S.layout_for(_db(api), _case(api, c), "D38", True)["layout"]
    tables = [b for b in lay["blocks"] if b["type"] == "table"]
    assert len(tables) == 2 and tables[1].get("page_break") and not tables[0].get("page_break")
    def cell_text(t):
        return ["".join(r["text"] for x in walk({"blocks": cc.get("blocks", [])}) if x["type"] == "p" for r in x["runs"]) for cc in t["cells"]]
    first, second = cell_text(tables[0]), cell_text(tables[1])
    assert any("근신 10일로 의결되어 확인 조치" in t for t in first)
    assert not any("근신 10일로 의결되어" in t for t in second)


def test_d17_facts_two_blank_lines_between_charges(api):
    """2026-12-06 사용자 점검: 징계의결서 '2. 징계등 혐의사실'에서 첫째·둘째 건명의 사실 사이에도 빈 줄 2개.
    원인: 사실 한 항이 '건명 + 줄바꿈 + 본문' 한 문단이라 번호 간격 규칙이 앞 항을 내용 없는 제목으로 보았다."""
    from app.documents import service as S
    from app.documents.layout import walk
    from tests.test_dialogue_review import _case, _db
    from app.services import cases as CS
    c = _to_step4_b(api)
    db = _db(api)
    CS.create_allegation_snapshot(db, c["id"], _case(api, c)["revision"])
    lay = S.layout_for(db, _case(api, c), "D17", True)["layout"]
    d = ["".join(r["text"] for r in b["runs"]) for b in walk(lay) if b["type"] == "p"]
    i2 = next(i for i, t in enumerate(d) if t.startswith("2. 품위"))
    assert d[i2 - 1].strip() == "" and d[i2 - 2].strip() == "" and d[i2 - 3].strip()


def test_bare_number_without_options_and_no_place_are_not_stored(api):
    """2026-12-06 점검: 추천 조항이 없는 의무 근거 질문에 '1'만 답하면 '1'을 의무 근거로 적었고,
    장소 질문에 '없어'라고 답하면 장소를 '없어'로 적었다(혐의사실에 '없어에서'). 번호는 다시 묻고, '없어'는 모르는 장소로 둔다."""
    from tests.conftest import new_case
    c = new_case(api)
    _talk(api, c, 1, ["군수과 보급병 상병 손희진입니다.", "나중에", "네, 같아요.", SAID2, "2026년", "새벽 3시", "오후 2시",
                      "행정반", "생활관", "없어", "없어"])
    a2 = _case(api, c)["acts"][1]["fields"]
    assert a2["location"]["knowledge_state"] == "unknown" and not a2["location"].get("value")
    from tests.test_dialogue_script import _advance
    _talk(api, c, 1, ["없어", "없어", "없어", "없어"])
    _advance(api, c)
    _talk(api, c, 2, [])
    q = _last_q(_talk(api, c, 2, ["1"]))  # 첫째 일: 추천 1번 → 둘째 일 의무 근거(규칙 추천 없음)
    # 2026-12-11 사용자 결정: 규칙 추천이 없어도 제27조 제1항 제4호가 1번 후보 — '1'은 그 조문 원문 문장으로 들어가고 '1' 글자로 적지 않는다
    assert q["slot"] == "duty" and len(q["duty_options"]) == 1
    _talk(api, c, 2, ["1"])
    duty = _case(api, c)["acts"][1]["fields"]["duty_basis"]["value"]
    assert duty != "1" and "제27조 제1항 제4호에 따르면" in duty
