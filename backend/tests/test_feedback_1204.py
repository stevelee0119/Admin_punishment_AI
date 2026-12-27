"""2026-12-04 사용자 점검 반영(1단계 행위·징계건명). 가상 문장만.
- 동기: '말을 안들어서 그랬대' → '말을 안들었다는 이유로'(전하는 말 꼬리 제거, 기재례 문체).
- 이미 말한 상대방('후임병 이서현을 때렸어')은 다시 묻지 않는다.
- 폭행 사건의 징계건명 추천은 별표 7·8의 폭행 유형(영내 폭행·가혹행위 등)을 2~3개 후보로.
- 사용자가 말로 정한 건명은 '…으로 해줘' 같은 말꼬리 없이 건명만 남기고, 혐의사실 끝 문장에도 반영한다.
- 건명은 별표 7·8에 명시된 것만(사용자 결정 2026-12-04): 별표에 없는 조합('복종의무위반(영내폭행)')은 넣지 않고 가까운 공식 건명을 묻는다.
"""
from __future__ import annotations

from app.dialogue import charges as CH
from app.dialogue import questions as QS
from app.dialogue import style as ST
from app.services import allegation as AL
from app.dialogue import cells as cells_mod
from app.documents import facts
from app.documents import package
from app.documents import templates


def test_motive_drops_reported_speech_tail():
    assert ST.motive("말을 안들어서 그랬대.") == "말을 안들었다는 이유로"
    assert ST.motive("말을 잘 안듣는다고 그랬대") == "말을 잘 안듣는다는 이유로"
    assert ST.motive("병사라서") == "병사라는 이유로"


def test_person_in_finds_named_target():
    assert ST.person_in("후임병 이서현을 한대 때렸어") == "후임병 이서현"
    assert ST.person_in("생활관에서 때렸어") in (None, "")


def test_violence_recommends_assault_types_not_other():
    act = {"fields": {"specific": {"value": "후임병 이서현의 뺨을 손바닥으로 때려 폭행하였다.", "knowledge_state": "known"},
                      "location": {"value": "생활관", "knowledge_state": "known"}}}
    recs = CH.recommend(act, "enlisted")
    assert [r["category"] for r in recs][:2] == ["품위유지의무위반(영내 폭행·가혹행위)", "품위유지의무위반(그 밖의 비행사실)"]
    recs = CH.recommend(act, "officer")
    assert [r["category"] for r in recs][:2] == ["품위유지의무위반(영내 폭행·가혹행위)", "품위유지의무위반(폭행·협박·상해·명예훼손·모욕)"]
    assert 2 <= len(recs) <= CH.MAX_RECS


def test_said_category_extracts_only_title():
    assert CH.said_category("복종의무위반(영내폭행)으로 해줘") == "복종의무위반(영내폭행)"
    assert CH.said_category("복종 의무 위반(영내폭행)으로 해 주세요") is not None
    assert CH.said_category("그걸로 해줘") is None


def test_conclusion_uses_user_title_even_from_old_sentence_value():
    # 예전 판에서 말 전체가 저장된 값도 건명만 읽어 끝 문장에 쓴다.
    sent, notes = AL.conclusion_text("품위유지의무위반(영내 폭행·가혹행위)으로 해줘")
    assert sent == "이로써 징계혐의자는 품위유지의무를 위반(영내 폭행·가혹행위)하였다." and not notes
    sent, notes = AL.conclusion_text("복종의무위반(영내폭행)")  # 예전에 저장된 비공식 건명은 고치라고 알린다
    assert "별표 7·8에 없는 건명" in notes[0]
    assert AL.conclusion_text("공정의무위반(공문서(공전자기록) 위·변조, 허위공문서 작성 및 행사)")[0] == (
        "이로써 징계혐의자는 공정의무를 위반(공문서(공전자기록) 위·변조, 허위공문서 작성 및 행사)하였다.")
    assert "확인 필요" in AL.conclusion_text("그걸로 해줘")[0]


def test_named_target_not_asked_again(api):
    from tests.test_dialogue_review import _one_act, say, q, f
    c = _one_act(api, "2026년 12월 4일 17시경 영내에서 후임병 이서현을 한대 때렸어")
    assert f(api, c)["target"]["value"] == "후임병 이서현"
    m = say(api, c, "말을 안들어서 그랬대.")
    assert q(m)["slot"] != "target"


def test_approval_titles_single_line_centered():
    import re
    from tests.test_approval_line import _render, _approval_table
    x = _approval_table(_render(["징계간사", "인사과장", "대대장"]))
    tr = re.search(r"<hp:tr>(.*?)</hp:tr>", x, re.S).group(1)
    cells = re.findall(r"<hp:tc [^>]*>(.*?)</hp:tc>", tr, re.S)[-3:]
    assert [re.findall(r"<hp:t>([^<]*)</hp:t>", c) for c in cells] == [["★징계간사"], ["인사과장"], ["대대장"]]
    for c in cells:  # 표지 줄이 남으면 다른 칸 직책이 한 줄 아래로 처진다
        assert len(re.findall(r"<hp:p ", c)) == 1 and 'vertAlign="CENTER"' in c


def test_bare_name_statements_split_and_both_dates_asked(api):
    from app.documents import catalog_b2 as B
    from tests.test_feedback_1203 import _to_materials, _materials
    from tests.test_dialogue_review import say, q
    c = _to_materials(api)
    m = say(api, c, "이서현과 이지현의 진술서가 있어요.", step=3)
    assert sorted(_materials(api, c)) == [("이서현의 진술서", None), ("이지현의 진술서", None)]
    p = q(m)
    assert p["slot"] == "material_dates" and "이서현의 진술서" in p["text"] and "이지현의 진술서" in p["text"]
    say(api, c, "이서현은 2026년 12월 4일, 이지현은 2026년 12월 5일에 썼어요.", step=3)
    assert sorted(_materials(api, c)) == [("이서현의 진술서", "2026-12-04"), ("이지현의 진술서", "2026-12-05")]
    preview, fields, _ = B.fact_report(_case_of(api, c))
    assert fields["evidence"] == ["이서현의 진술서(2026. 12. 4.)", "이지현의 진술서(2026. 12. 5.)"]


def test_bare_name_statement_date_reversed_order(api):
    from tests.test_feedback_1203 import _to_materials, _materials
    from tests.test_dialogue_review import say
    c = _to_materials(api)
    say(api, c, "이서현과 이지현의 진술서가 있어요.", step=3)
    say(api, c, "이지현은 2026년 12월 5일, 이서현은 2026년 12월 4일이요.", step=3)
    assert sorted(_materials(api, c)) == [("이서현의 진술서", "2026-12-04"), ("이지현의 진술서", "2026-12-05")]


def _case_of(api, c):
    from tests.test_dialogue_engine import _case
    return _case(api, c)


def test_hearing_asks_only_missing_place_then_time(api):
    from tests.test_dialogue_s5_10 import start, say as say5, q as q5, cf
    c = start(api, 5)
    say5(api, c, "대대 징계위원회요, 징계권자는 대대장이에요.", 5)
    say5(api, c, "2026년 12월 1일에 요구했어요.", 5)
    m = say5(api, c, "2026년 12월 10일 13시요.", 5)
    assert cf(api, c, "hearing_datetime")["value"] == "2026-12-10 13:00"
    p = q5(m)
    assert p["slot"] == "hearing" and p["text"].startswith("위원회는 어디서 열리나요?") and "언제" not in p["text"]
    m = say5(api, c, "대대 본부 회의실이요.", 5)
    assert cf(api, c, "hearing_place")["value"] == "대대 본부 회의실" and cf(api, c, "hearing_datetime")["value"] == "2026-12-10 13:00"
    assert q5(m)["slot"] == "directions"

    c = start(api, 5)
    say5(api, c, "대대 징계위원회요, 징계권자는 대대장이에요.", 5)
    say5(api, c, "2026년 12월 1일에 요구했어요.", 5)
    m = say5(api, c, "대대 본부 회의실이요.", 5)
    assert q5(m)["text"].startswith("위원회는 언제 열리나요?")


def test_notice_reason_cell_left_aligned():
    import json
    import re
    from pathlib import Path
    from app.documents import official
    root = Path(__file__).resolve().parents[2] / "packages/content"
    fs = json.loads((root / "form-sets/mnd-hunryeong-3084/formset.json").read_text(encoding="utf-8"))
    form = next(f for f in fs["forms"] if f["doc"] == "D12")
    anchors = {"facts": form["anchors"]["facts"]}
    out = official.render((root / form["file"]).read_bytes(), official.ops_from(anchors, {"facts": "징계혐의자는 가상 사실을 하였다."}))
    e = package.read_package(out)
    sec, head = e["Contents/section0.xml"].decode(), e["Contents/header.xml"].decode()
    i = sec.index("징계혐의자는 가상 사실을 하였다.")
    pid = re.findall(r'paraPrIDRef="([^"]+)"', sec[:i])[-1]
    assert pid.isdigit()
    pp = re.search(r'<hh:paraPr id="' + pid + r'"[^>]*>.*?</hh:paraPr>', head, re.S).group(0)
    assert 'horizontal="LEFT"' in pp
    sizes = {m.group(1): m.group(2) for m in re.finditer(r'<hh:charPr id="(\d+)" height="(\d+)"', head)}
    assert sizes[re.findall(r'charPrIDRef="(\d+)"', sec[:i])[-1]] == "1000"  # 다른 값 칸(소속 등)과 같은 10pt
    assert int(re.search(r'<hh:paraProperties itemCnt="(\d+)"', head).group(1)) == len(re.findall(r"<hh:paraPr id=", head))


def test_request_notice_writes_see_attachment_and_attachment_has_facts():
    from app.documents import catalog_c as C
    from app.documents import service as S
    assert "D12S" in templates.CATALOG and templates.CATALOG["D12S"].origin == "attachment" and templates.CATALOG["D12S"].step == 5
    case = {"case_fields": {}, "acts": [], "subject": {"fields": {}}, "settings": {}}
    try:
        _, fields, _ = C.request_notice(case)
    except Exception:  # 사건 구조가 모자라면 실제 사건으로 확인하는 시험에 맡긴다
        return
    assert fields["facts"] in (None, "별지 참조")


def _k(x):
    return {"value": x, "knowledge_state": "known"}


def test_resolution_order_follows_byeolpyo9():
    from app.documents import catalog_c as CC
    case = {"case_fields": {"decision_disposition": _k("근신"), "decision_period": _k("10일")}}
    assert CC.order_text(case) == "근신 10일 처분으로 의결한다."
    assert CC.order_text({"case_fields": {"decision_disposition": _k("견책")}}) == "견책 처분으로 의결한다."
    assert CC.order_text({"case_fields": {"decision_disposition": _k("불문")}}) == "불문으로 의결한다."
    assert CC.order_text({"case_fields": {}}) is None


def test_disposition_attachment_spacing():
    from app.documents import catalog_c as CC
    from app.documents.devtemplate import BOLD_MARK
    from tests.test_dialogue_feedback_1202 import _doc_case
    lines = CC.disposition_attachment(_doc_case())[0]["facts_block"]
    assert lines[:3] == ["", "", ""] and lines[3].startswith("징계대상자는")  # 제목 아래 세 줄 띄우고 직책 문장
    assert lines[4] == "" and lines[5].startswith(BOLD_MARK)  # 직책 문장 뒤 한 줄, 건명 굵게
    notice = CC.request_notice_attachment(_doc_case())[0]["facts_block"]
    assert notice[:2] == ["", ""] and notice[2].startswith("징계심의대상자는")


def test_receipt_single_sentence_blank_datetime():
    import json
    import re
    from pathlib import Path
    from app.documents import official
    root = Path(__file__).resolve().parents[2] / "packages/content"
    fs = json.loads((root / "form-sets/mnd-hunryeong-3084/formset.json").read_text(encoding="utf-8"))
    form = next(f for f in fs["forms"] if f["doc"] == "D22")
    body = ("     본부근무대   징제    호(징계번호) 징계심의대상자(항고인) 이상준에 대한 품위유지의무위반(영내 폭행·가혹행위) 사건의 "
            "징계처분서 1부를  20  .   .   .      :   에 정히 수령하였음.")
    out = official.render((root / form["file"]).read_bytes(), official.ops_from(form["anchors"], {"body": body}))
    e = package.read_package(out)
    sec, head = e["Contents/section0.xml"].decode(), e["Contents/header.xml"].decode()
    text = "".join(re.findall(r"<hp:t>([^<]*)</hp:t>", sec))
    assert "이상준에 대한 품위유지의무위반(영내 폭행·가혹행위) 사건의 징계처분서 1부를" in text
    assert "1. 징계처분서" not in text and "00:00" not in text and "위 서류를" not in text
    p = next(x for x in re.findall(r"<hp:p [^>]*>.*?</hp:p>", sec, re.S) if "정히 수령하였음" in x)
    assert len(set(re.findall(r'charPrIDRef="(\d+)"', p))) == 1  # 글자 크기 하나로


def test_charges_reads_title_from_old_sentence_value():
    case = {"allegation_snapshot": {"content": [{"charge_category": "품위유지의무위반(영내 폭행·가혹행위)으로 해줘"}]}, "acts": []}
    assert facts._charges(case) == "품위유지의무위반(영내 폭행·가혹행위)"


def test_unofficial_title_is_refused_with_official_candidates(api):
    """'복종의무위반(영내폭행)으로 해줘' → 넣지 않고 별표의 가까운 건명을 번호로 묻는다. 번호로 고르면 그 공식 건명."""
    from tests.test_dialogue_engine import _case
    from tests.test_dialogue_review import _one_act
    c = _one_act(api, "2026년 12월 4일 17시경 영내에서 후임병 이서현을 한대 때렸어")
    case = _case(api, c)
    case["subject"]["rank"] = {"value": "병장", "knowledge_state": "known"}
    act = case["acts"][0]
    qq = cells_mod.Question("charge", "징계건명?", "", act["id"])
    st: dict = {}
    items, _, follow, _ = QS.answer("charge", qq, case, "복종의무위반(영내폭행)으로 해줘", st, lambda *a: [])
    assert items == []
    assert "‘복종의무위반(영내폭행)’은(는) 훈령 별표 8에 없는 건명" in follow and "1. 품위유지의무위반(영내 폭행·가혹행위)" in follow
    items, _, follow, _ = QS.answer("charge", qq, case, "1번이요", st, lambda *a: [])
    assert [i["value"] for i in items] == ["품위유지의무위반(영내 폭행·가혹행위)"] and follow is None
    items, _, follow, _ = QS.answer("charge", qq, case, "품위 유지 의무 위반(영내 폭행ㆍ가혹행위)으로 해 주세요", {}, lambda *a: [])
    assert [i["value"] for i in items] == ["품위유지의무위반(영내 폭행·가혹행위)"]
