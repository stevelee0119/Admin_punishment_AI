"""2026-12-05 사용자 점검 반영(가상 문장만).
③ 직책 추출 ④ 비위 당시 소속·직책 문장 ⑤ 여러 일을 날짜로 나눔 ⑥⑦ 연도 답의 시간 유지 ⑧ '오후 두시'
⑨ 징계건명 2~3개(도박·갑질) ⑩⑪ 2단계 질문 정리·징계부가금 자동 ⑭⑯ 3·4단계 질문 정리 ⑮ 달라진 점 반영 ⑰ 의무 조항 → 징계건명 연결
"""
from __future__ import annotations

from tests.conftest import new_case
from tests.test_dialogue_engine import _case
from tests.test_dialogue_script import _advance
from app.dialogue import charges as CH
from app.dialogue.engine_base import _SURCHARGE_SAY
from app.dialogue.when import spoken_to_digits
from app.services import allegation as AL
from app.dialogue.questions import ask
from app.documents import facts
from app.dialogue import late_recusal

ACTS = "12. 1. 후임병에게 담배 1갑을 빌려서 갚아주지 않고, 12. 3.에는 부소대장에게 10만원을 빌려 사이버 도박을 했어."


def _talk(api, c, step, lines):
    cid = c["id"]
    out = api.post(f"/v1/cases/{cid}/dialogue/start", {"step": step}).json()["data"]
    for t in lines:
        r = api.post(f"/v1/cases/{cid}/dialogue/messages", {"step": step, "text": t, "expected_revision": _case(api, c)["revision"]})
        assert r.status_code == 201, r.text
        out = r.json()["data"]
    return out


def _last_q(msgs):
    qs = [m for m in msgs if m["type"] == "question"]
    return qs[-1]["payload"] if qs else None


def _step1(api):
    c = new_case(api)
    msgs = _talk(api, c, 1, ["군수과 보급병 상병 손희진입니다.", "나중에", "인사과 행정병이었어.", ACTS, "2026. 12. 1. 13:00경", "행정반",
                             "2026년", "오후 두시", "생활관"])
    return c, msgs


def test_step1_subject_at_act_split_year_time(api):
    c, msgs = _step1(api)
    cs = _case(api, c)
    s = {k: (v or {}).get("value") for k, v in cs["subject"].items()}
    assert (s["unit"], s["position"], s["rank"], s["name"]) == ("군수과", "보급병", "상등병", "손희진")
    assert (s["unit_at_act"], s["position_at_act"]) == ("인사과", "행정병")
    assert AL.position_text(cs)[0] == "징계혐의자는 사건발생당시 인사과 행정병으로 근무하다 현재는 군수과 보급병으로 근무하는 자이다."
    a1, a2 = cs["acts"]
    f1, f2 = a1["fields"], a2["fields"]
    # 연도 답 '2026. 12. 1. 13:00경'은 종료일을 만들지 않고 시간을 유지한다
    assert f1["date_exact"]["value"] == "2026-12-01" and f1["time_text"]["value"] == "13:00"
    assert "date_end" not in f1 or not (f1["date_end"] or {}).get("value")
    # 두 번째 일도 연도를 묻고, '오후 두시'를 14:00으로 읽는다
    assert f2["date_exact"]["value"] == "2026-12-03" and f2["time_text"]["value"] == "14:00"
    t1, t2 = AL.compose_act(cs, a1), AL.compose_act(cs, a2)
    assert "후임병에게 담배 1갑을 빌려서 갚아주지 않았다." in t1 and "사이버 도박" not in t1
    assert "부소대장에게 10만원을 빌려 사이버 도박을 하였다." in t2


def test_multi_act_ack_names_each_act(api):
    c = new_case(api)
    msgs = _talk(api, c, 1, ["군수과 보급병 상병 손희진입니다.", "나중에", "네, 같아요.", ACTS])
    ack = next(m for m in msgs if m["type"] == "applied")["payload"]["text"]
    assert "첫 번째 일 날짜 원문은 12. 1." in ack and "두 번째 일 날짜 원문은 12. 3." in ack


def test_spoken_time_words():
    assert spoken_to_digits("오후 두시") == "오후 2시"
    assert spoken_to_digits("밤 열한시 반") == "밤 11시 반"
    assert spoken_to_digits("정오") == "12시"
    assert "시간" in spoken_to_digits("두 시간 동안")


def test_short_title_does_not_cut_mid_word():
    assert ask.short_title("후임병에게 담배 1갑을 빌려서 갚아주지 않았다") == "후임병에게 담배 1갑을 빌려서…"


def _act(text):
    return {"fields": {"content": {"knowledge_state": "known", "value": text}}}


def test_charge_recommends_two_or_more_for_gambling_and_gapjil():
    gamble = [r["category"] for r in CH.recommend(_act("부소대장에게 10만원을 빌려 사이버 도박을 하였다"), "enlisted")]
    assert gamble[:2] == ["품위유지의무위반(그 밖의 비행사실)", "법령준수의무위반"]
    officer = [r["category"] for r in CH.recommend(_act("부소대장에게 10만원을 빌려 사이버 도박을 하였다"), "officer")]
    assert officer == ["품위유지의무위반(도박)", "품위유지의무위반(상습도박)", "법령준수의무위반(기타)"]
    gap = [r["category"] for r in CH.recommend(_act("후임병에게 담배 1갑을 빌려서 갚아주지 않았다"), "officer")]
    assert gap[0] == "성실의무위반(갑질행위)" and len(gap) >= 2
    for names in (gamble, officer, gap):
        assert all(n in CH.official_names() for n in names)


def test_duty_first_then_linked_charge(api):
    """의무 조항을 먼저 고르고, 같은 비위 유형의 건명을 앞에 둔다."""
    c, _ = _step1(api)
    _talk(api, c, 1, ["없어", "없어", "없어"])
    _advance(api, c)
    msgs = _talk(api, c, 2, [])
    q = _last_q(msgs)
    assert q["slot"] == "duty" and "제27조 제1항 제4호" in q["text"]
    msgs = _talk(api, c, 2, ["1번", "1번"])
    q = _last_q(msgs)
    assert q["slot"] == "charge" and q["recommendations"][0]["category"] == "성실의무위반(그 밖의 비행사실)"
    assert "고른 의무 조항과 맞는 건명" in q["recommendations"][0]["reason"]
    msgs = _talk(api, c, 2, ["1번", "1번"])
    assert any(m["type"] == "step_done" for m in msgs)
    assert not any(m["type"] == "question" and m["payload"].get("slot") in ("points", "parties", "surcharge") for m in msgs)
    cs = _case(api, c)
    assert cs["case_fields"]["surcharge_applicable"]["value"] == "no"
    # 3단계: 포상·처벌·근무 태도를 묻지 않는다
    _advance(api, c)
    assert _last_q(_talk(api, c, 3, []))["slot"] == "materials"
    _talk(api, c, 3, ["없어"])
    # 4단계: 달라진 점을 혐의사실 문장에 반영하고, 조사 의견을 묻지 않는다
    _advance(api, c)
    msgs = _talk(api, c, 4, ["부소대장에게 빌린돈이 10만원이 아니라 20만원이었어"])
    cs = _case(api, c)
    assert "부소대장에게 20만원을 빌려 사이버 도박을 하였다." in AL.compose_act(cs, cs["acts"][1])
    assert _last_q(msgs)["slot"] == "decision"


def test_surcharge_spoken_correction():
    for t, v in (("징계부가금 대상이야", "yes"), ("징계부가금 해당 없어", "no"), ("징계부가금 대상 아니야", "no")):
        m = _SURCHARGE_SAY.search(t)
        assert m and ("no" if m.group(1) else "yes") == v
    assert not _SURCHARGE_SAY.search("징계부가금이 뭐야")


def test_official_number_question_and_forms(api):
    """⑬ 1단계 징계번호 질문('아직 없음' 가능), 나중에 '징계번호는 …'으로 넣으면 서식·사건 목록에 반영."""
    from app.documents import service as S
    from app.documents.layout import walk
    from tests.test_dialogue_engine import _db
    c = new_case(api)
    msgs = _talk(api, c, 1, ["군수과 보급병 상병 손희진입니다.", "나중에", "네, 같아요.", "2026년 12월 1일 13시에 행정반에서 후임병에게 담배를 빌려서 갚지 않았어."])
    for t in ("없어", "한 번", "없어"):
        if _last_q(msgs)["slot"] == "number":
            break
        msgs = _talk(api, c, 1, [t])
    assert _last_q(msgs)["slot"] == "number"
    msgs = _talk(api, c, 1, ["아직 없음"])
    assert _case(api, c)["case_fields"]["official_number"]["knowledge_state"] == "unknown" and _last_q(msgs)["slot"] == "notice"
    _talk(api, c, 1, ["징계번호는 2026-12야"])
    assert _case(api, c)["case_fields"]["official_number"]["value"] == "2026-12"
    rows = api.get("/v1/cases").json()["data"]
    assert any(r["official_number"] == "2026-12" for r in rows)
    lay = S.layout_for(_db(api), _case(api, c), "D09", True)["layout"]
    txt = "".join(r["text"] for b in walk(lay) if b["type"] == "p" for r in b["runs"])
    assert "2026-12" in txt


def test_victim_rights_notice_and_request_record(api):
    """⑲ 3단계: 훈령 제27조① 권리 고지·개최일시 안내 신청(언제·어떻게)을 기록, 5단계 일정 안내 유의사항에 보여 준다."""
    from app.services import advice
    from tests.test_dialogue_s5_10_gaps import S1_4
    c = new_case(api)
    _talk(api, c, 1, S1_4[1])
    _advance(api, c)
    _talk(api, c, 2, S1_4[2])
    _advance(api, c)
    msgs = _talk(api, c, 3, [])
    q = _last_q(msgs)
    assert q["slot"] == "victim_prefs" and "제27조제1항" in q["text"] and "언제, 어떤 방법" in q["text"]
    msgs = _talk(api, c, 3, ["권리 알렸어요. 진술은 하겠대요. 개최일시 안내를 원한대요. 결과 통보도 원한대요."])
    assert _last_q(msgs)["slot"] == "victim_request"
    _talk(api, c, 3, ["2026년 12월 4일에 서면으로 신청했어요."])
    v = next(p for p in _case(api, c)["parties"] if p["fields"]["relation"]["value"] == "피해자")["fields"]
    assert v["rights_notified"]["value"] == "yes" and v["schedule_notice"]["value"] == "yes"
    assert v["schedule_request_date"]["value"] == "2026-12-04" and v["schedule_request_method"]["value"] == "서면"
    a = next(x for x in advice.for_step(_case(api, c), 5) if x["id"] == "a05_victim")
    assert "피해자 A: 2026. 12. 4. 서면으로 신청(권리 고지함)" in a["text"]


def test_victim_request_given_in_first_answer(api):
    from tests.test_dialogue_s5_10_gaps import S1_4
    c = new_case(api)
    _talk(api, c, 1, S1_4[1])
    _advance(api, c)
    _talk(api, c, 2, S1_4[2])
    _advance(api, c)
    _talk(api, c, 3, [])
    msgs = _talk(api, c, 3, ["권리 알렸고, 2026년 12월 4일에 문자로 개최일시 안내를 신청했어요. 진술은 하겠대요. 결과 통보도 원한대요."])
    assert _last_q(msgs)["slot"] != "victim_request"
    v = next(p for p in _case(api, c)["parties"] if p["fields"]["relation"]["value"] == "피해자")["fields"]
    assert v["schedule_request_method"]["value"] == "문자" and v["schedule_notice"]["value"] == "yes"


def test_directions_go_into_attendance_place():
    """찾아오는 방법은 출석장소 뒤 괄호로 함께 적는다(출석통지서·피해자 개최일시 안내, 2026-12-05 사용자 요청)."""
    from app.services.advice import _victim_request_text
    kv = lambda x: {"value": x, "knowledge_state": "known"}  # noqa: E731
    case = {"case_fields": {"hearing_place": kv("대대 본부 회의실"), "hearing_directions": kv("내비게이션 목적지 : 남성대 교회")},
            "parties": [{"fields": {"relation": kv("피해자"), "schedule_notice": kv("yes"), "alias": kv("피해자 A")}}]}
    assert facts.hearing_place_text(case) == "대대 본부 회의실(내비게이션 목적지 : 남성대 교회)"
    assert "안내할 장소: 대대 본부 회의실(내비게이션 목적지 : 남성대 교회)" in _victim_request_text(case)
    case["case_fields"]["hearing_directions"] = {"value": None, "knowledge_state": "explicitly_none"}
    assert facts.hearing_place_text(case) == "대대 본부 회의실"
    case["case_fields"].pop("hearing_place")
    assert facts.hearing_place_text(case) is None


def test_resolution_cover_unit_and_blank_signature(api):
    """의결서 표지: 결재란(징계권자)은 자필 서명 칸이라 비우고, (부대/기관명) 자리에 설정 부대명(2026-12-05 사용자 점검)."""
    from app.documents import service as S
    from app.documents.layout import walk
    from tests.test_dialogue_review import _case, _db
    api.patch("/v1/settings", {"values": {"unit.name": "가상 제1대대", "authority.title": "가상대대장", "authority.rank": "중령",
                                          "authority.name": "박가상"}})
    c = new_case(api)
    lay = S.layout_for(_db(api), _case(api, c), "D17R", True)["layout"]  # 표지는 5단계 징계등 의결기록(2026-12-06 분리)
    t = "".join(r["text"] for b in walk(lay) if b["type"] == "p" for r in b["runs"])
    assert "부 대 / 기 관 명" not in t and "부대/기관명" not in t
    assert t.count("가상 제1대대") >= 2  # 표지 (부대/기관명)·(부대/기관명) 징계위원회
    lay6 = S.layout_for(_db(api), _case(api, c), "D17", True)["layout"]
    assert "가상 제1대대" in "".join(r["text"] for b in walk(lay6) if b["type"] == "p" for r in b["runs"])  # 의결서 위원회 이름
    assert "박가상" not in t and "가상대대장" not in t
    # 자필 서명 칸이라 6단계 화면의 '빈 칸'(노란 강조)으로 보이지 않는다(2026-12-05 사용자 점검)
    sign = None
    for b in walk(lay):
        if b["type"] == "table":
            head = next((x for x in b["cells"] if "".join(r["text"] for p in x["blocks"] if p["type"] == "p"
                                                          for r in p["runs"]).strip() == "징 계 권 자"), None)
            if head:
                sign = next(x for x in b["cells"] if x["col"] == head["col"] and x["row"] > head["row"])
    assert sign is not None and not sign.get("blank")


def test_recusal_victim_member_is_excluded_with_article(api):
    """'인사과장이 피해자야' → 훈령 제30조제1항제2호(직접적인 이해관계) 제척, 조문과 함께 제외 안내(2026-12-05 사용자 요청)."""
    from app.dialogue import engine as E
    from tests.test_dialogue_s5_10 import GENDER, MEMBERS, mem, q, say
    from tests.test_dialogue_review import _db
    c = new_case(api)
    E.start_step(_db(api), _case(api, c), 6, None)
    say(api, c, MEMBERS, 6)
    m = say(api, c, "인사과장이 피해자야", 6)
    rec = {x["position"]: x["recusal"] for x in mem(api, c)}
    assert rec["인사과장"] == "제척" and rec["작전과장"] == "해당 없음"
    note = next(x for x in m if x["type"] == "notice" and "제30조제1항제2호" in x["payload"]["text"])["payload"]
    assert "인사과장" in note["text"] and "제외" in note["text"]
    assert {s["id"] for s in note["sources"]} >= {"ADM_3084:제30조"}
    assert q(m)["slot"] != "recusal"


def test_recusal_reason_needs_member_and_respects_negation(api):
    from app.dialogue import late as L
    kv = lambda x: {"value": x, "knowledge_state": "known"}  # noqa: E731
    case = {"members": [{"id": "a", "fields": {"position": kv("부소대장")}}, {"id": "b", "fields": {"position": kv("소대장")}}]}
    assert set(late_recusal.recusal_reasons(case, "부소대장이 피해자야")) == {"a"}  # '부소대장' 안의 '소대장'은 다른 위원이 아님
    assert late_recusal.recusal_reasons(case, "부소대장은 피해자가 아니야") == {}
    assert late_recusal.recusal_reasons(case, "피해자가 위원 중에 있어") == {}  # 누구인지 모르면 짐작하지 않음
    assert late_recusal.recusal_reasons(case, "소대장이 심의대상자 형이야")["b"][0][1] == "제1호"


def test_step7_shows_resolution_record_page_with_marks(api):
    """7단계: 별지 제9호 중 의결기록 쪽부터, 조치 기재 위치 음영, 기재 위치 안내 전용(2026-12-05 사용자 요청)."""
    from app.documents import service as S
    from app.documents.layout import walk
    from tests.test_dialogue_review import _db
    c = new_case(api)
    docs = S.list_for_case(_db(api), _case(api, c), 7, False)
    d17 = next(d for d in docs if d["type_id"] == "D17R")  # 의결기록은 별도 문서(2026-12-06), 7단계는 기재 위치 안내
    v = d17["view"]
    assert v["from"] == "징계등 의결기록" and "(1) 조    치" in v["mark"] and "징 계 권 자" in v["mark"]
    # 조문은 초안 아래가 아니라 좌측 유의사항 '징계 감경 및 유예'에서 보여 준다(2026-12-05 사용자 결정)
    assert v["articles"] == [] and v["guide_only"] is True
    # 6단계 목록에는 의결서만(의결기록 없음)
    six = {d["type_id"]: d for d in S.list_for_case(_db(api), _case(api, c), 6, False)}
    assert six["D17"]["view"] is None and "D17R" not in six
    lay = S.layout_for(_db(api), _case(api, c), "D17R", True)["layout"]
    t = "".join(r["text"] for b in walk(lay) if b["type"] == "p" for r in b["runs"])
    assert "징계등 의결기록" in t and "(1) 조    치" in t and "징 계 권 자" in t
