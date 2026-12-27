"""2026-12-11 사용자 점검 반영(가상 문장, AI 없음)."""
from __future__ import annotations

import pytest
from tests.flow24 import flow  # noqa: F401
from app.documents import templates
from app.documents import versions


# ---- ① 연도 되묻기에 숫자만('26', '2026') 답해도 연도로 읽는다 ----
def test_bare_year_answer(flow):  # noqa: F811
    for said, year in (("26", "2026"), ("2026", "2026"), ("26년이요", "2026"), ("2025년도", "2025")):
        t = flow.turn("base", 1, "acts", "12. 1. 21시경 생활관에서 후임병 피해자 A를 때렸어요")
        assert "몇 년도" in t.text(), t.text()
        t2 = flow.say(t.cid, 1, said)
        assert any(v and str(v).startswith(f"{year}-12-01") for k, v in t2.diff.items() if k.endswith("date_exact")), (said, t2.diff, t2.text())


# ---- ② 평가 낱말('강요') 바로 앞에 내용 마디('…완성하라고')가 있으면 구체화 질문을 하지 않는다 ----
USER_ACTS = ("12. 1.에 후임병 이신아에게 오늘 밤 11시까지 연말 성과분석회의 자료를 완성하라고 강요하고, "
             "12. 3. 선임병인 정민영에게 선임이면 선임답게 똑바로 하라며 불손한 말을 하였음.")


def test_coercion_with_content_is_not_asked_again(flow):  # noqa: F811
    t = flow.turn("base", 1, "acts", USER_ACTS)
    msgs = [t.text()]
    for a in ("2026", "모름", "모름"):
        msgs.append(flow.say(t.cid, 1, a).text())
    assert not any("무엇을 시키거나" in m for m in msgs), msgs


def test_bare_evaluative_word_is_still_asked():
    from app.dialogue import concrete as c
    assert c.category("후임병에게 강요했어요") == "abuse"
    assert c.category("선임답게 폭언") == "speech"                       # '-게' 꾸밈말은 내용이 아님
    assert c.category("자료를 완성하라고 강요하고 후임에게 폭언") == "speech"  # 뒤 낱말은 내용이 없음
    assert c.category("청소를 대신 하도록 강요함") is None


# ---- ③ 5단계 위원 수 답의 반영 알림에 '출석'을 보이지 않는다(출석은 위원회 당일 확정) ----
def test_member_count_notice_has_no_attendance(flow):  # noqa: F811
    t = flow.turn("base", 5, "members", "4명")
    applied = [m for m in t.msgs if m.get("type") == "applied"][0]["payload"]
    labels = [c["label"] for c in applied["changes"]]
    assert labels.count("역할") == 4 and "출석" not in labels, labels


# ---- ④ 의결서 하단: 부대명과 '징계위원회' 사이 띄어쓰기 ----
def test_resolution_bottom_unit_has_space(api):
    import io as _io
    import re as _re
    import zipfile as _zip
    from app.documents import service as S
    from tests.conftest import new_case
    from tests.test_dialogue_review import _case, _db
    c = new_case(api)
    ctx = versions._with_context(_db(api), _case(api, c))
    ctx = {**ctx, "settings": {**ctx.get("settings", {}), "unit.name": "12보병사단"}}
    T = templates.CATALOG["D17"]
    vals, _ = T.build_values(ctx)
    x = _zip.ZipFile(_io.BytesIO(versions._render(T, vals))).read("Contents/section0.xml").decode()
    text = "".join(_re.findall(r"<hp:t>([^<]*)</hp:t>", x))
    assert "12보병사단 징계위원회" in text, text[-200:]


def test_other_unit_lines_keep_their_spacing(api):
    import io as _io
    import re as _re
    import zipfile as _zip
    from app.documents import service as S
    from tests.conftest import new_case
    from tests.test_dialogue_review import _case, _db
    c = new_case(api)
    ctx = versions._with_context(_db(api), _case(api, c))
    ctx = {**ctx, "settings": {**ctx.get("settings", {}), "unit.name": "12보병사단"}}
    for t in ("D17R",):  # 의결기록 표지 하단은 원래 서식에 빈칸이 있다(겹쳐 띄우지 않음)
        T = templates.CATALOG[t]
        vals, _ = T.build_values(ctx)
        x = _zip.ZipFile(_io.BytesIO(versions._render(T, vals))).read("Contents/section0.xml").decode()
        text = "".join(_re.findall(r"<hp:t>([^<]*)</hp:t>", x))
        assert "12보병사단 징 계 위 원 회" in text and "12보병사단  징" not in text


# ---- ⑥ 5단계 '투표용지' 자리(육군규정 서식 대기) — 대상 구분은 계급으로 ----
def test_ballot_slot_and_subject_class():
    from app.documents import catalog_c as C
    from app.documents import service as S
    T = templates.CATALOG["D17B"]
    assert T.title == "투표용지" and T.step == 5 and T.origin == "pending_form"
    order = [k for k, t in templates.CATALOG.items() if t.step == 5]
    assert order.index("D17B") == order.index("D17R") + 1          # 징계등 의결기록 바로 옆
    assert [C.subject_class(r) for r in ("병장", "상등병", "대위", "중사", "준위", "7급 군무원", "주무관", "", None, "모름")] == \
        ["enlisted", "enlisted", "officer", "officer", "officer", "civilian", "civilian", None, None, None]


def test_ballot_body_names_the_sample():
    from app.documents import catalog_c as C
    body = lambda rank: "\n".join(C.ballot({"subject": {"rank": {"value": rank, "knowledge_state": "known"}}})[0]["body"])  # noqa: E731
    assert "병 투표용지" in body("병장") and "군기교육" in body("병장")
    assert "장교·준사관·부사관 투표용지" in body("대위") and "정직" in body("대위")
    assert "군무원 투표용지" in body("7급 군무원")
    assert "계급 확인 필요" in body("")


# ---- ⑦ 뒤 단계에서 다시 묻는 일시의 예시는 앞서 들은 값으로 ----
def test_held_at_example_uses_step5_hearing_time(flow):  # noqa: F811
    cid, q = flow.at("base", 6, "held_at")
    hearing = flow.case(cid)["case_fields"]["hearing_datetime"]["value"]
    y, mo, d = (int(x) for x in hearing[:10].split("-"))
    assert q["example"].startswith(f"{y}년 {mo}월 {d}일 "), (q["example"], hearing)
    assert q["example"].endswith("에 열렸어요")
    t = flow.say(cid, 6, q["example"])                              # 예시를 그대로 답하면 그 값이 들어간다
    assert t.after.get("case/hearing_held_at") == hearing, t.diff


def test_spoken_form_of_stored_datetime():
    from app.dialogue.engine_msgs import _spoken
    assert _spoken("2026-12-10 14:00") == "2026년 12월 10일 14시"
    assert _spoken("2026-12-10 14:30") == "2026년 12월 10일 14시 30분"
    assert _spoken("2026-12-10") == "2026년 12월 10일"
    assert _spoken("모름") == "모름"


def test_prior_examples_for_other_slots():
    from app.dialogue.engine_msgs import _example
    kn = lambda x: {"value": x, "knowledge_state": "known"}  # noqa: E731
    case = {"case_fields": {"decision_disposition": kn("근신"), "decision_period": kn("10일"),
                            "notice_received_at": kn("2026-12-03 10:00")}}
    assert _example(case, "final_confirmed") == "근신 10일이에요"
    assert _example(case, "attend_delivery") == "2026년 12월 3일 10시에 직접 줬어요"
    assert _example({"case_fields": {}}, "held_at") == "2026년 12월 10일 14시에 열렸어요"   # 앞 값이 없으면 고정 예시


# ---- ⑧ 출석: 변호인이 없으면 '징계심의대상자 본인이 출석하였음.', 있으면 성명까지 ----
def test_participation_without_counsel(flow):  # noqa: F811
    t = flow.turn("base", 6, "participation", "본인이 출석했고 변호인은 없었어요")
    assert t.after["case/participation"] == "징계심의대상자 본인이 출석하였음.", t.diff


def test_participation_with_counsel_name(flow):  # noqa: F811
    t = flow.turn("base", 6, "participation", "본인이 나왔고 변호인은 이민정이었어요")
    assert t.after["case/participation"] == "징계심의대상자 및 변호인 이민정이 출석함.", t.diff


def test_participation_asks_counsel_name(flow):  # noqa: F811
    t = flow.turn("base", 6, "participation", "본인이 출석했고 변호인도 같이 왔어요")
    assert "case/participation" not in t.diff and "변호인의 성명" in t.text(), t.text()
    t2 = flow.say(t.cid, 6, "김철수 변호사예요")
    assert t2.after["case/participation"] == "징계심의대상자 및 변호인 김철수가 출석함.", t2.diff


# ---- ⑨ 의결서 증거의 요지 끝에 '등' ----
def test_evidence_summary_ends_with_deung():
    from app.documents.catalog_c import evidence_summary
    assert evidence_summary(["피해자 A 진술서", "CCTV 영상"]) == "피해자 A 진술서, CCTV 영상 등"
    assert evidence_summary(["위병소 근무일지"]) == "위병소 근무일지 등"
    assert evidence_summary(["진술서 등"]) == "진술서 등"


# ---- ⑩ 인정 여부: 무엇을 인정했는지 드러나게 ----
def test_admission_names_what_was_admitted(flow):  # noqa: F811
    t = flow.turn("base", 6, "admission", "모두 인정했어요")
    assert t.after["case/fact_admission"] == "징계심의대상자는 징계심의대상사실을 모두 인정함.", t.diff
    t = flow.turn("base", 6, "admission", "폭행 사실은 인정했어요")
    assert t.after["case/fact_admission"] == "징계심의대상자는 폭행 사실은 인정함.", t.diff     # 목적어(무엇을)를 말했으면 그대로


@pytest.mark.parametrize("year", ["26", "2026", "26년이요", "2026년입니다"])
def test_material_date_year_only_answer(flow, year):  # noqa: F811
    """자료 작성일을 연도 없이 말해 연도를 되물은 뒤 숫자만 답해도 앞서 말한 월·일과 합친다(2026-12-11 사용자 요청)."""
    t = flow.turn("base", 3, "material_dates", "11월 5일에 썼어요")
    assert not any(k.endswith("made_date") for k in t.diff)
    assert "연도까지" in t.text()
    t2 = flow.say(t.cid, 3, year)
    assert "2026-11-05" in [v for k, v in t2.diff.items() if k.endswith("made_date")]
