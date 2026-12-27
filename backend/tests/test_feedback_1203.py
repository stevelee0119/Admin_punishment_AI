"""2026-12-03 사용자 점검 반영. 가상 문장만.
- 2단계 조사로 확인할 점·목격자 질문은 2026-12-05 사용자 결정으로 삭제.
"""
from __future__ import annotations

from app.dialogue import engine as E
from app.dialogue import apply
from app.dialogue import cells
from app.dialogue import engine_base
from app.dialogue import engine_slots
from app.dialogue.questions import step2
from app.dialogue import turn_send
from app.documents import common
from app.documents import package
from app.documents import exports
from app.documents import templates
from tests.test_dialogue_review import _one_act, say, q
from tests.test_dialogue_script import _advance
from tests.test_dialogue_engine import _case, _db


def _to_step2(api):
    c = _one_act(api)
    for t in ("2026년 11월 3일 21시예요", "위병소요", "모름", "모름", "없어요"):
        m = say(api, c, t)
        if any(x["type"] == "step_done" for x in m):
            break
    _advance(api, c)
    E.start_step(_db(api), _case(api, c), 2, None)
    return c


def test_step2_skips_points_parties_and_surcharge(api):
    """2026-12-05 사용자 결정: 조사로 확인할 점·목격자 질문을 묻지 않고, 징계부가금은 혐의사실·건명의 낱말로 정한다."""
    c = _to_step2(api)
    m = say(api, c, "네, 그대로 해 주세요.", step=2)  # 의무 조항(징계건명보다 먼저)
    m = say(api, c, "①번이요.", step=2)
    assert any(x["type"] == "step_done" for x in m)
    assert not any(x["type"] == "question" and x["payload"].get("slot") in ("points", "parties", "surcharge") for x in m)
    assert _case(api, c)["case_fields"]["surcharge_applicable"]["value"] == "no"
    assert any(x["type"] == "applied" and "징계부가금" in x["payload"]["text"] for x in m)


def test_surcharge_guess_from_words():
    act = {"fields": {"content": {"knowledge_state": "known", "value": "업체로부터 금품을 받았다"}}}
    assert step2.surcharge_guess({"acts": [act]}) == ("yes", "금품")
    act = {"fields": {"charge_category": {"knowledge_state": "known", "value": "성실의무위반(공금 횡령·유용)"}}}
    assert step2.surcharge_guess({"acts": [act]})[0] == "yes"
    act = {"fields": {"content": {"knowledge_state": "known", "value": "후임병에게 담배 1갑을 빌려서 갚아주지 않았다"}}}
    assert step2.surcharge_guess({"acts": [act]}) == ("no", "")


# ---- 3단계 확보 자료 → 4단계 증거요지 ----
def _to_materials(api):
    c = _to_step2(api)
    say(api, c, "네, 그대로 해 주세요.", step=2)
    say(api, c, "①번이요.", step=2)
    _advance(api, c)
    m = E.start_step(_db(api), _case(api, c), 3, None)
    assert q(m)["slot"] == "materials"  # 포상·처벌·근무 태도는 묻지 않는다(2026-12-05)
    return c


def _materials(api, c):
    return [(x["fields"]["name"]["value"], (x["fields"].get("made_date") or {}).get("value")) for x in _case(api, c)["materials"]]


def test_statements_split_per_person_and_dates_asked(api):
    from app.documents import catalog_b2 as B
    c = _to_materials(api)
    m = say(api, c, "강한솔 소령, 한정훈 주무관의 진술서가 있어요.", step=3)
    assert sorted(_materials(api, c)) == [("강한솔 소령 진술서", None), ("한정훈 주무관 진술서", None)]
    p = q(m)
    assert p["slot"] == "material_dates" and "강한솔 소령 진술서" in p["text"] and "한정훈 주무관 진술서" in p["text"]
    say(api, c, "강한솔 소령은 2026년 11월 5일, 한정훈 주무관은 2026년 11월 6일에 썼어요.", step=3)
    assert sorted(_materials(api, c)) == [("강한솔 소령 진술서", "2026-11-05"), ("한정훈 주무관 진술서", "2026-11-06")]
    preview, fields, _ = B.fact_report(_case(api, c))
    assert preview["evidence"] == fields["evidence"] == ["강한솔 소령 진술서(2026. 11. 5.)", "한정훈 주무관 진술서(2026. 11. 6.)"]


def test_statement_dates_given_inline(api):
    c = _to_materials(api)
    m = say(api, c, "강한솔 소령 진술서(2026. 11. 5.), 한정훈 주무관 진술서(2026. 11. 6.), 위병소 근무일지요.", step=3)
    assert sorted(_materials(api, c)) == [("강한솔 소령 진술서", "2026-11-05"), ("위병소 근무일지", None), ("한정훈 주무관 진술서", "2026-11-06")]
    assert q(m) is None or q(m)["slot"] != "material_dates"


def test_statement_date_without_year_asks_again(api):
    c = _to_materials(api)
    say(api, c, "강한솔 소령 진술서요.", step=3)
    m = say(api, c, "11월 5일이요.", step=3)
    assert _materials(api, c) == [("강한솔 소령 진술서", None)]
    assert q(m)["slot"] == "material_dates" and "연도" in q(m)["text"]
    m = say(api, c, "2026년 11월 5일이요.", step=3)
    assert _materials(api, c) == [("강한솔 소령 진술서", "2026-11-05")]


# ---- 4단계 의무 조항 추천(비위 유형 추천처럼 번호로 고름) ----
def test_duty_recommend_lists_numbered_options(api):
    from app.dialogue import duty as D
    recs = D.recommend(_db(api), "복종의무위반(근무지이탈금지의무 위반)", "2026-11-03")
    assert len(recs) >= 2
    assert recs[0]["label"] == "제25조(명령 복종의 의무)·제29조(직무이탈 금지)" and recs[0]["reason"]
    assert recs[0]["text"] == D.suggest(_db(api), "복종의무위반(근무지이탈금지의무 위반)", "2026-11-03")["text"]
    assert any(r["label"] == "제29조(직무이탈 금지)" for r in recs[1:])
    for r in recs:  # 모든 문장은 조문 원문에서 만든다
        assert r["text"].startswith("군인의 지위 및 복무에 관한 기본법 ") and r["articles"]


def test_duty_recommend_none_for_unmatched(api):
    from app.dialogue import duty as D
    assert D.recommend(_db(api), "품위유지의무위반(기타)", "2026-11-03") == []


def _duty_ready(api):
    from tests.test_dialogue_review import _new
    c = _new(api)
    say(api, c, "허가 없이 근무지를 이탈했어요")
    a = _case(api, c)["acts"][0]
    db = _db(api)
    apply.apply_values(db, _case(api, c), [{"path": f"/acts/{a['id']}/charge_category", "value": "복종의무위반(근무지이탈금지의무 위반)"},
                                         {"path": f"/acts/{a['id']}/date_mode", "value": "exact"},
                                         {"path": f"/acts/{a['id']}/date_exact", "value": "2026-11-03"},
                                         {"path": "/case/allegation_change", "value": "none"}], "t")
    st = engine_base._state(db, c["id"], 2)  # 의무 조항은 2단계에서 묻는다(2026-12-05)
    st["started"], st["flags"] = True, []
    engine_base._save(db, c["id"], 2, st)
    return c, a, db, cells.Question("duty", "x", None, a["id"])


def test_duty_question_shows_numbered_recommendations(api):
    c, a, db, qq = _duty_ready(api)
    p = turn_send._question_msg(db, _case(api, c), 4, qq, None)["payload"]
    assert "1. 제25조(명령 복종의 의무)·제29조(직무이탈 금지)" in p["text"] and "2. " in p["text"]
    assert len(p["duty_options"]) >= 2


def test_duty_pick_second_option(api):
    from app.dialogue import duty as D
    c, a, db, _ = _duty_ready(api)
    recs = D.recommend(db, "복종의무위반(근무지이탈금지의무 위반)", "2026-11-03")
    E.handle(db, _case(api, c), 2, "2번으로 할게요", lambda *x: [], None)
    assert _case(api, c)["acts"][0]["fields"]["duty_basis"]["value"] == recs[1]["text"]


# ---- 4단계 혐의사실 확정(대화 답에 부정어가 섞여도 '확정'이면 확정) ----
def test_confirm_snapshot_with_other_negative_words(api):
    from app.dialogue import plan
    c, a, db, _ = _duty_ready(api)
    apply.apply_values(db, _case(api, c), [{"path": f"/acts/{a['id']}/duty_basis", "value": "가상 의무 문장"},
                                         {"path": "/case/referral_decision", "value": "request"},
                                         {"path": "/case/violation_types", "value": []},
                                         {"path": "/case/criminal_status", "value": "none"},
                                         {"path": "/case/execution_check", "value": "ok"}], "t")
    assert plan.next_question(_case(api, c), 4, {"flags": []}) is None  # 확정 질문은 묻지 않는다(2026-12-13) — 말로 청하면 확정
    E.handle(db, _case(api, c), 4, "네, 확정해 주세요. 다른 내용은 없어요.", lambda *x: [], None)
    snap = _case(api, c)["allegation_snapshot"]
    assert snap and snap["is_current"]


def test_confirm_snapshot_declined(api):
    c, a, db, _ = _duty_ready(api)
    apply.apply_values(db, _case(api, c), [{"path": f"/acts/{a['id']}/duty_basis", "value": "가상 의무 문장"},
                                         {"path": "/case/referral_decision", "value": "request"},
                                         {"path": "/case/violation_types", "value": []},
                                         {"path": "/case/criminal_status", "value": "none"},
                                         {"path": "/case/execution_check", "value": "ok"}], "t")
    E.handle(db, _case(api, c), 4, "아직 확정하지 말아 주세요.", lambda *x: [], None)
    assert not _case(api, c).get("allegation_snapshot")


def test_completing_fact_attachment_confirms_allegation(api):
    """붙임 「징계혐의사실」·조사결과보고를 작성 완료하면 그 내용으로 혐의사실을 확정한다(의결요구일 때)."""
    c, a, db, _ = _duty_ready(api)
    apply.apply_values(db, _case(api, c), [{"path": "/case/referral_decision", "value": "request"}], "t")
    cur = _case(api, c)
    assert not cur.get("allegation_snapshot")
    v = api.post(f"/v1/cases/{c['id']}/documents", {"type_id": "D09A", "expected_revision": cur["revision"]}).json()["data"]
    r = api.post(f"/v1/document-versions/{v['id']}/complete", {"expected_revision": cur["revision"], "acknowledged": True})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["status"] == "completed" and r.json()["data"]["allegation_snapshot_version"] == 1
    snap = _case(api, c)["allegation_snapshot"]
    assert snap and snap["is_current"]
    docs = api.get(f"/v1/cases/{c['id']}/steps/4").json()["data"]["documents"]
    d = next(x for x in docs if x["type_id"] == "D09A")["latest_version"]
    assert d["status"] == "completed" and not d["review_required"]  # 확정으로 버전이 올라도 '재검토 필요'로 바뀌지 않음


# ---- 4단계 집행 여건 확인(이상 유무를 대화로 받아 점검 결과에 반영) ----
def _execution_ready(api):
    c, a, db, _ = _duty_ready(api)
    apply.apply_values(db, _case(api, c), [{"path": f"/acts/{a['id']}/duty_basis", "value": "가상 의무 문장"},
                                         {"path": "/case/referral_decision", "value": "request"},
                                         {"path": "/case/violation_types", "value": []},
                                         {"path": "/case/criminal_status", "value": "없음"}], "t")
    return c, db


def _leave_rule(api, c):
    from app.rules import engine as R
    ev = R.evaluate(_db(api), _case(api, c), 4, "transition", development=True)
    return next(r for r in ev["results"] if r["rule_id"] == "R04_LEAVE")


def test_execution_question_and_rule_ok(api):
    from app.dialogue import plan
    c, db = _execution_ready(api)
    assert plan.next_question(_case(api, c), 4, {"flags": []}).slot == "execution"
    r = _leave_rule(api, c)
    assert r["status"] == "needs_confirmation" and "대화창" in r["message"]
    E.handle(db, _case(api, c), 4, "없어요.", lambda *x: [], None)
    assert _case(api, c)["case_fields"]["execution_check"]["value"] == "ok"
    r = _leave_rule(api, c)
    assert r["status"] == "pass" and "법무 검토 전" in r["message"]


def test_execution_issue_recorded(api):
    c, db = _execution_ready(api)
    E.handle(db, _case(api, c), 4, "2026년 12월 20일에 전역 예정이에요.", lambda *x: [], None)
    cf = _case(api, c)["case_fields"]
    assert cf["execution_check"]["value"] == "issue" and "전역" in cf["schedule_note"]["value"]
    r = _leave_rule(api, c)
    assert r["status"] == "needs_confirmation" and "전역" in r["message"]


# ---- 확인서 공적·징계 사항이 많으면 본문 '별지 참조' + 별지 「상벌 현황」 ----
def _with_awards(n_award, n_pun):
    def aw(kind, i):
        return {"id": f"{kind}{i}", "fields": {"award_type": {"value": kind, "knowledge_state": "known"},
                                               "award_date": {"value": f"2026-0{i + 1}-15", "knowledge_state": "known"},
                                               "content": {"value": f"가상 {kind} {i}", "knowledge_state": "known"}}}
    return {"subject": {}, "acts": [], "case_fields": {"award_status": {"value": "exists", "knowledge_state": "known"},
                                                       "referral_decision": {"value": "request", "knowledge_state": "known"}},
            "awards": [aw("상", i) for i in range(n_award)] + [aw("벌", i) for i in range(n_pun)], "settings": {}}


def test_confirmation_awards_refer_to_extract():
    """2026-12-05 사용자 요청: 공적·징계 표는 한 칸으로 합쳐 '붙임 「상벌발췌확인서」 참조'(예전 '별지 참조'·「상벌 현황」 대체)."""
    from app.documents import catalog_forms as F, service as S
    for n in ((2, 1), (4, 1), (0, 0)):
        _, fields, _ = F.confirmation(_with_awards(*n))
        assert fields["awards_ref"] == "붙임 「상벌발췌확인서」 참조" and "award_dates" not in fields
    preview, _, _ = F.award_extract(_with_awards(4, 1))
    text = "\n".join(preview["awards_block"])
    assert "1. 공적 사항" in text and "4) 2026. 4. 15.  가상 상 3" in text
    t = templates.CATALOG["D35B"]
    assert t.origin == "pending_form" and t.step == 4 and "육군규정" in templates.form_label(t)


def test_case_folder_name_for_export():
    from app.documents import service as S
    assert exports.case_folder_name({"title": "홍길동 병 징계사건"}) == "홍길동 병 징계사건"
    assert exports.case_folder_name({"title": 'a/b:c*?"<>|', "internal_number": "X"}) == "abc"
    assert exports.case_folder_name({"title": "", "internal_number": "2026-0001"}) == "2026-0001"


def test_limitation_start_question_finds_mpa_60_3(api):
    """'징계시효의 기산점'은 징계처분 기간(징계령 제24조)이 아니라 군인사법 제60조의3①(사유 발생일부터)을 찾는다."""
    from app.retrieval import answer as A
    db = _db(api)
    for q in ("징계시효의 기산점을 어떻게 확인해", "징계시효는 언제부터 계산해?"):
        got = [f"{s['doc_id']}:{s['article_locator']}" for s in A.find_sources(db, q)]
        assert got[0] == "LAW_MPA:제60조의3" and "DEC_MDD:제24조" not in got, (q, got)
    # 처분 기간 질문은 그대로 제24조
    got = [f"{s['doc_id']}:{s['article_locator']}" for s in A.find_sources(db, "징계처분 기간은 언제부터 기산해?")]
    assert got[0] == "DEC_MDD:제24조"


# ---- 문서 초안 직접 고치기 ----
def test_doc_override_changes_draft_and_keeps_facts(api):
    import json as _j
    from app.documents import service as S
    c, a, db, _ = _duty_ready(api)
    apply.apply_values(db, _case(api, c), [{"path": "/case/referral_decision", "value": "request"}], "t")
    lay = S.layout_for(db, _case(api, c), "D09", True)
    keys = {f["key"] for f in lay["edit_fields"]}
    assert "authority_unit" in keys and "evidence" in keys
    assert not keys & {"facts", "approval", "authority_action", "overview_indent"}
    ov = {"D09": {"authority_unit": "가상 직접부대", "evidence": "가상 증거 1\n가상 증거 2", "facts": "몰래 바꾼 사실"}}
    apply.apply_values(db, _case(api, c), [{"path": "/case/doc_overrides", "value": _j.dumps(ov, ensure_ascii=False)}], "t")
    lay = S.layout_for(db, _case(api, c), "D09", True)
    text = str(lay["layout"])
    assert "가상 직접부대" in text and "가상 증거 2" in text and "몰래 바꾼 사실" not in text
    ef = {f["key"]: f for f in lay["edit_fields"]}
    assert ef["authority_unit"]["edited"] and ef["authority_unit"]["value"] == "가상 직접부대"
    assert not any("부대 이름" in m["label"] for m in lay["missing"])


def test_d09_bottom_unit_name_is_bold(api):
    """2026-12-05 사용자 요청: 징계혐의 사실조사결과 보고(별지 제1호) 맨 아래 부대명은 굵게."""
    import json as _j
    from app.documents import service as S
    c, a, db, _ = _duty_ready(api)
    apply.apply_values(db, _case(api, c), [{"path": "/case/doc_overrides", "value": _j.dumps({"D09": {"authority_unit": "가상 직접부대"}}, ensure_ascii=False)}], "t")
    lay = S.layout_for(db, _case(api, c), "D09", True)["layout"]
    runs = []

    def walk(x):
        if isinstance(x, dict):
            if "runs" in x:
                runs.extend(x["runs"])
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(lay)
    unit = [r for r in runs if "가상 직접부대" in r.get("text", "")]
    assert unit and all(r["bold"] for r in unit)
    assert not any(r["bold"] for r in runs if "결과보고" in r.get("text", ""))  # 다른 문단은 그대로


def test_d09_table_charge_numbered_or_etc(api):
    """2026-12-05 사용자 요청: 별지 제1호 표의 징계 건명 — 2건 이하는 '1. …'/'2. …' 항마다 한 줄, 3건 이상은 '첫 건명 등'."""
    from app.documents import catalog_b2 as B, service as S, official, layout
    assert B.table_charge(["성실의무위반(직무태만)"]) == "성실의무위반(직무태만)"
    two = B.table_charge(["성실의무위반(직무태만)", "근무지이탈금지의무위반"])
    assert two == "1. 성실의무위반(직무태만)\n2. 근무지이탈금지의무위반"
    assert B.table_charge(["성실의무위반(직무태만)", "근무지이탈금지의무위반", "품위유지의무위반"]) == "성실의무위반(직무태만) 등"
    t = templates.CATALOG["D09"]
    fields = {k: None for k in t.anchors}
    fields["charge"] = two
    lay = layout.extract(official.render(t.file.read_bytes(), official.ops_from(t.anchors, fields)))
    paras = []

    def walk(x):
        if isinstance(x, dict):
            if "runs" in x:
                paras.append("".join(r.get("text", "") for r in x["runs"]))
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(lay)
    assert two in paras  # 항마다 한 줄(칸 안 줄바꿈 <hp:lineBreak/>)


def test_d09_charge_cell_para_shape_only_that_cell(api):
    """2026-12-06 사용자 요청: 별지 제1호 징계혐의자 표의 징계건명 값 칸만 문단 모양을 왼쪽 정렬·한글 줄나눔 '글자'·들여쓰기 0으로.
    다른 칸의 문단 모양은 원본 그대로."""
    import re
    from app.documents import service as S, official, layout
    t = templates.CATALOG["D09"]
    two = "1. 품위유지의무위반(폭행·협박·상해·명예훼손·모욕)\n2. 품위유지의무위반(성폭력등)"
    fields = {k: None for k in t.anchors}
    fields.update({"charge": two, "unit": "제1대대 본부중대", "name": "이가상"})
    out = official.render(t.file.read_bytes(), official.ops_from(t.anchors, fields))
    base = official.render(t.file.read_bytes(), official.ops_from(t.anchors, {**fields, "charge": None}))
    e, b = package.read_package(out), package.read_package(base)
    s, h = e["Contents/section0.xml"].decode(), e["Contents/header.xml"].decode()

    def cell_of(sec, text):
        i = sec.find(text)
        return sec[sec.rfind("<hp:tc", 0, i):sec.find("</hp:tc>", i)]

    ids = set(re.findall(r'paraPrIDRef="([^"]+)"', cell_of(s, "품위유지의무위반(폭행")))
    assert len(ids) == 1
    pp = re.search(r'<hh:paraPr id="%s".*?</hh:paraPr>' % ids.pop(), h, re.S).group(0)
    assert 'horizontal="LEFT"' in pp and 'breakNonLatinWord="BREAK_WORD"' in pp
    assert re.findall(r'<hc:intent value="(-?\d+)"', pp) == ["0", "0"]
    assert re.findall(r'<hc:left value="(-?\d+)"', pp) == ["0", "0"]
    # 다른 칸(소속·성명)과 원래 문단 모양(id 16)은 그대로
    bs = b["Contents/section0.xml"].decode()
    for v in ("제1대대 본부중대", "이가상"):
        assert re.findall(r'paraPrIDRef="([^"]+)"', cell_of(s, v)) == re.findall(r'paraPrIDRef="([^"]+)"', cell_of(bs, v))
    orig16 = re.search(r'<hh:paraPr id="16".*?</hh:paraPr>', b["Contents/header.xml"].decode(), re.S).group(0)
    assert orig16 in h
    # 미리보기도 같은 모양(왼쪽 정렬·글자 단위·들여쓰기 0)
    found = []

    def walk(x):
        if isinstance(x, dict):
            if "runs" in x and "".join(r.get("text", "") for r in x["runs"]) == two:
                found.append(x)
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(layout.extract(out))
    assert found and found[0]["align"] == "LEFT" and found[0]["keep_word"] is False
    assert found[0].get("indent", 0) == 0


def test_command_unit_from_authority_title():
    """2026-12-06 사용자 요청: 별지 제1호 하단 부대 이름 — '참모총장'이 '참모총'으로 적히던 오류."""
    cases = {"참모총장": "육군본부", "육군참모총장": "육군본부", "해군참모총장": "해군본부", "공군 참모총장": "공군본부",
             "0대대장": "0대대", "0중대장": "0중대", "본부근무대장": "본부근무대", "3대대 8중대장": "3대대 8중대",
             "제2작전사령관": "제2작전사령부", "00사령관": "00사령부", "특수전사령관": "특수전사령부",
             "사령관": None, "인사참모": None, "": None, None: None}
    for title, want in cases.items():
        assert common.command_unit(title) == want, title


def _at_violation(api):
    from app.dialogue import plan
    c, a, db, _ = _duty_ready(api)
    apply.apply_values(db, _case(api, c), [{"path": f"/acts/{a['id']}/duty_basis", "value": "가상 의무 문장"},
                                         {"path": "/case/referral_decision", "value": "request"}], "t")
    assert plan.next_question(_case(api, c), 4, {"flags": []}).slot == "violation"
    return c, db


def _cf(api, c, k):
    return (_case(api, c)["case_fields"].get(k) or {}).get("value")


def test_violation_one_part_answer_asks_rest_and_keeps_it(api):
    """2026-12-06 사용자 점검: '성폭력'만 답하면 같은 질문이 반복되고, 거기에 '없어요'라고 하면 '성폭력'이 지워지던 오류.
    남은 것(형사처벌·변상)만 바꿔 묻고, 뒤 답의 '없다'는 '앞 답 말고는 없다'로 읽는다."""
    from app.dialogue import plan
    c, db = _at_violation(api)
    E.handle(db, _case(api, c), 4, "성폭력", lambda *x: [], None)
    assert _cf(api, c, "violation_types") == ["sexual_violence"]
    nq = plan.next_question(_case(api, c), 4, {"flags": []})
    assert nq.slot == "violation" and "‘성폭력’" in nq.text and "형사처벌이나 변상" in nq.text and "성희롱·음주운전" not in nq.text
    E.handle(db, _case(api, c), 4, "없어요", lambda *x: [], None)
    assert _cf(api, c, "violation_types") == ["sexual_violence"] and _cf(api, c, "criminal_status") == "없음"
    assert plan.next_question(_case(api, c), 4, {"flags": []}).slot == "execution"


def test_violation_later_answer_adds_and_fix_replaces(api):
    c, db = _at_violation(api)
    E.handle(db, _case(api, c), 4, "성폭력", lambda *x: [], None)
    E.handle(db, _case(api, c), 4, "갑질도 있어요. 형사처벌은 없어요", lambda *x: [], None)
    assert _cf(api, c, "violation_types") == ["sexual_violence", "abuse_of_power"] and _cf(api, c, "criminal_status") == "없음"
    c, db = _at_violation(api)
    E.handle(db, _case(api, c), 4, "성폭력이요", lambda *x: [], None)
    E.handle(db, _case(api, c), 4, "성폭력이 아니라 성희롱이에요. 형사처벌은 없어요", lambda *x: [], None)  # 고치는 말이면 바꾼다
    assert _cf(api, c, "violation_types") == ["harassment"] and _cf(api, c, "criminal_status") == "없음"


def test_violation_both_none_in_one_answer_unchanged(api):
    """기존 동작 고정: 한 답에 둘 다 없음."""
    c, db = _at_violation(api)
    E.handle(db, _case(api, c), 4, "해당하는 거 없어요. 형사처벌이나 변상도 없어요.", lambda *x: [], None)
    assert _cf(api, c, "violation_types") == [] and _cf(api, c, "criminal_status") == "없음"


def test_violation_types_alternation_words_detected():
    """'갑질|부당한 행위'처럼 여러 낱말 유형도 잡는다(부정 검사 정규식을 괄호로 묶지 않아 늘 빠지던 오류, 2026-12-06)."""
    assert engine_slots._violation_types("갑질도 있어요. 형사처벌은 없어요") == ["abuse_of_power"]
    assert engine_slots._violation_types("성희롱이요") == ["harassment"] and engine_slots._violation_types("성희롱은 아니에요") == []
    assert engine_slots._violation_types("음주운전 했어요") == ["drunk_driving"] and engine_slots._violation_types("해당하는 거 없어요") == []
