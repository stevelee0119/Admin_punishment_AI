"""2026-12-14 외부 감사 재현 결함 수정(규칙을 늘리지 않고: 코드 결함 수정·같은 꼴 검사의 고른 적용·AI가 읽고 코드가 검증).
감사 예문을 지금 코드로 다시 넣어 재현된 것만 고쳤다. 실제 모델 효과는 독립 작성자 세트 8(tests/eval/fields8_*.json)로 잰다."""
from __future__ import annotations

from app.dialogue import choose as CH
from app.dialogue import place as P
from app.dialogue.engine_text import formal, record_sentence
from app.dialogue.engine_slots import strip_filler

from .flow24 import EV, flow  # noqa: F401
from app.inference import extract_fields


# ---- 1. 기다려 달라는 꼴은 모든 단계에서 저장하지 않는다(예전: 1·7단계에서 저장) ----
def test_wait_at_position_is_not_stored(flow):  # noqa: F811
    t = flow.turn("base", 1, "position", "잠깐만요 인사명령서 좀 보고 직책 확인해 볼게요")
    assert not t.diff and t.next == "position", (t.diff, t.next)


def test_wait_at_legality_is_not_stored(flow):  # noqa: F811
    t = flow.turn("base", 7, "legality", "잠깐만요 확인해 볼게요")
    assert not t.diff and t.next == "legality", (t.diff, t.next)


def test_later_at_service_number_is_still_unknown(flow):  # noqa: F811
    """1단계에서 '나중에'는 질문이 안내한 '모름' 답이다(기다려 달라는 말로 보지 않음)."""
    t = flow.turn("base", 1, "service_number", "나중에 알려 드릴게요")
    assert t.next != "service_number", (t.diff, t.next)


# ---- 2. 한 값은 한 칸: 군번으로 읽은 말을 직책에 또 넣지 않는다 ----
def test_service_number_answer_is_not_position(flow):  # noqa: F811
    t = flow.turn("base", 1, "position", "26-71234567이요")
    assert t.diff.get("subject/service_number") == "26-71234567" and "subject/position" not in t.diff, t.diff


# ---- 3. 별칭 뒤 괄호로 말한 관계: 괄호가 겹치지 않는다 ----
def test_alias_with_paren_relation_has_single_paren(flow):  # noqa: F811
    from app.services import allegation as AL
    cid, _q = flow.at("base", 1, "acts")
    flow.say(cid, 1, "2생활관에서 후임 뺨을 손바닥으로 때렸어요")
    flow.say(cid, 1, "피해자 A(후임 일병)")
    case = flow.case(cid)
    s = AL.compose_act(case, case["acts"][0], polished=False)
    assert "((" not in s and "피해자 A(후임 일병)" in s, s


# ---- 4. 위원회 질문: 읽지 못한 말을 위원회 이름으로 통째로 넣지 않고, 그 말을 짚어 묻는다 ----
def test_unread_committee_answer_not_saved_and_specific(flow):  # noqa: F811
    t = flow.turn("base", 5, "committee", "5대대장님이세요")
    assert "case/committee_name" not in t.diff, t.diff
    assert "5대대장님이세요" in t.text() and "잘 알아듣지 못했어요" not in t.text(), t.text()


def test_committee_name_with_word_committee_still_read(flow):  # noqa: F811
    t = flow.turn("base", 5, "committee", "본부대 징계위원회요, 징계권자는 본부대장이에요")
    assert t.diff.get("case/committee_name") == "본부대 징계위원회" and t.diff.get("case/authority_title") == "본부대장", t.diff


# ---- 5. 같은 문구 되묻기 대신 그 말과 찾지 못한 칸을 짚는다 ----
def test_unread_duty_answer_is_specific(flow):  # noqa: F811
    t = flow.turn("base", 2, "duty", "첫 번째 추천 문장 그대로 써 주세요")
    assert "잘 알아듣지 못했어요" not in t.text() and "첫 번째 추천 문장 그대로 써 주세요" in t.text(), t.text()


# ---- 6. 기록체 말끝: '-거든요·-잖아요' ----
def test_discourse_endings_become_record_style():
    assert record_sentence("위원들 사이에서는 초범이라 감경하자는 의견이 있었거든요") == "위원들 사이에서는 초범이라 감경하자는 의견이 있었음."
    assert record_sentence("다시는 안 그러겠다고 했잖아요") == "다시는 안 그러겠다고 함."
    assert formal("손바닥으로 왼쪽 어깨를 두 번 세게 때렸거든요") == "손바닥으로 왼쪽 어깨를 두 번 세게 때렸음"
    assert formal("항고 기간이 남아 있어서 기다려야 되거든요") == "항고 기간이 남아 있어서 기다려야 됨"
    assert record_sentence("인정했어요") == "인정함."  # 예전 동작


# ---- 7. 말머리 군말 ----
def test_leading_filler_is_stripped_only_when_content_follows():
    assert strip_filler("음 항고 기간이 남아 있어요") == "항고 기간이 남아 있어요"
    assert strip_filler("어 그러니까 후임한테 다가가서 때렸어요") == "후임한테 다가가서 때렸어요"
    assert strip_filler("음…") == "음…"
    assert strip_filler("음악 교실에서요") == "음악 교실에서요"  # 낱말의 첫 글자는 군말이 아니다


def test_filler_then_content_is_saved(flow):  # noqa: F811
    t = flow.turn("base", 10, "remaining", "음 항고 기간이 남아 있어서 기다려야 되거든요")
    assert t.diff.get("case/remaining_procedures") == "항고 기간이 남아 있어서 기다려야 됨", t.diff


def test_musing_is_still_chatter():
    assert P.is_chatter("음 그 서류를 어디에 뒀더라")
    assert not P.is_chatter("음 항고 기간이 남아 있어요")


# ---- 8. 자료 이름: 두 사람이 서류 이름 하나를 함께 쓰는 꼴 ----
def test_shared_document_head_is_split(flow):  # noqa: F811
    t = flow.turn("base", 3, "materials", "이서현 일병이랑 박민수 상병 진술서를 받아놨어요")
    names = sorted(v for k, v in t.diff.items() if k.endswith("/name"))
    assert names == ["박민수 상병 진술서", "이서현 일병 진술서"], t.diff


def test_comitative_modifier_is_not_split(flow):  # noqa: F811
    t = flow.turn("base", 3, "materials", "출입 기록과 일치하는 CCTV 영상이요")
    names = [v for k, v in t.diff.items() if k.endswith("/name")]
    assert len(names) == 1, t.diff


# ---- 9. 표결을 사람 수·고유어 수로 말한 꼴 ----
def test_vote_said_as_people_count(flow):  # noqa: F811
    t = flow.turn("base", 6, "vote", "세 명은 군기교육 10일, 두 명은 근신 10일이었어요")
    assert t.diff.get("vote1/count") == "3" and t.diff.get("vote2/count") == "2", t.diff
    assert t.diff.get("vote1/disposition") == "군기교육" and t.diff.get("vote2/disposition") == "근신", t.diff


def test_vote_people_count_must_match_attendance(flow):  # noqa: F811
    t = flow.turn("base", 6, "vote", "두 명은 근신 10일, 한 명은 견책이었어요")  # 출석 5명인데 합계 3
    assert "vote1/count" not in t.diff and "5명" in t.text(), (t.diff, t.text())


# ---- 10. AI 자리 고르기: 규칙의 낱말·길이 짐작(other·long)은 AI가 고른 원문 구절이면 받는다. 사실 보호 검사는 그대로 ----
def test_ai_pick_overrides_soft_rule_reasons_only():
    text = "대상자 혼자 들어와서 직접 소명했어요"
    ok = P.verify({"values": [{"field": "출석·진술 상황", "quote": "대상자 혼자 들어와서 직접 소명했어요"}]}, text, ["participation"])
    assert ok.items and ok.items[0][0] == "participation"
    q = "대상자는 출석을 어떻게 적어야 하나요"
    bad = P.verify({"values": [{"field": "출석·진술 상황", "quote": q}]}, q, ["participation"])
    assert not bad.items  # 묻는 말은 AI가 골라도 넣지 않는다
    made = P.verify({"values": [{"field": "출석·진술 상황", "quote": "본인이 출석함"}]}, text, ["participation"])
    assert not made.items  # 원문에 없는 구절은 버린다


def test_ai_authority_drops_honorific():
    text = "5대대장님이세요"
    p = P.verify({"values": [{"field": "징계권자 직위", "quote": "5대대장님"}]}, text, ["authority_title"])
    assert p.items == [("authority_title", "5대대장")]


def test_ai_record_split_is_verified():
    text = "술을 마셔서 기억이 안 난다고 답했어요. 최후 진술로 다시는 안 그러겠다고 했어요."
    raw = {"values": [{"field": "주요 문답", "quote": "술을 마셔서 기억이 안 난다고 답했어요"},
                      {"field": "최후 진술", "quote": "다시는 안 그러겠다고 했어요"}]}
    p = P.verify(raw, text, ["main_qa", "final_statement", "deliberation"])
    assert dict(p.items) == {"main_qa": "술을 마셔서 기억이 안 난다고 답함.", "final_statement": "다시는 안 그러겠다고 함."}


# ---- 11. 번호 목록 고르기(AI) 검증 ----
def test_choose_check():
    opts = ["제26조(사적 제재 및 직권남용의 금지)", "제27조 제1항 제4호(군기문란 행위 등의 금지)"]
    text = "첫 번째 추천 문장 그대로 써 주세요"
    assert CH.check({"choice": 1, "quote": "첫 번째 추천 문장"}, opts, text) == 1
    assert CH.check({"choice": 3, "quote": "첫 번째"}, opts, text) is None  # 목록 밖
    assert CH.check({"choice": 1, "quote": "세 번째"}, opts, text) is None  # 원문에 없는 구절
    assert CH.check({"choice": 2, "quote": "두 번째"}, opts, "두 번째 말고 다른 거요",
                    lambda t, i: t[i:].lstrip().startswith("말고")) is None  # 뺀 번호
    assert CH.check({"choice": 1, "quote": "첫 번째"}, opts, "첫 번째가 맞나요?") is None  # 묻는 말
    assert CH.check("not json", opts, text) is None


# ---- 12. '안 하고' 앞 낱말에 조사가 이미 있으면 목적격 조사를 더하지 않는다 ----
def test_negation_keeps_existing_particle():
    from app.dialogue import style as S
    assert S.written("상관에게 보고도 안 하고 퇴근했어요") == "상관에게 보고도 하지 않고 퇴근하였다."
    assert S.written("점검 안 하고 마쳤다고 보고했어요") == "점검을 하지 않고 마쳤다고 보고하였다."  # 예전 동작


# ---- 13. 세트 8 개발 사례에서 찾은 일반 결함(꼴) ----
def test_legality_dotted_date_is_read(flow):  # noqa: F811
    t = flow.turn("base", 7, "legality", "26. 12. 15. 군인권지키미로 요청함")
    assert t.diff.get("case/legality_requested_date") == "2026-12-15", t.diff


def test_legality_plain_yes_still_applies(flow):  # noqa: F811
    t = flow.turn("base", 7, "legality", "해당돼요.")
    assert t.diff.get("case/legality_review") == "applicable", t.diff


def test_legality_defer_or_musing_not_stored(flow):  # noqa: F811
    for text in ("요청 날짜는 시스템 들어가서 확인해 볼게요", "언제 올렸더라… 기록을 찾아봐야겠네"):
        t = flow.turn("base", 7, "legality", text)
        assert not t.diff, (text, t.diff)


def test_musing_is_held_at_later_steps(flow):  # noqa: F811
    for step, slot, text in ((3, "materials", "진술서 말고 뭐가 더 있었지…"), (9, "order", "어디로 보내더라… 지난번엔 어디였지")):
        t = flow.turn("base", step, slot, text)
        assert not t.diff, (text, t.diff)


def test_numbered_material_list_is_split():
    from app.dialogue.engine_slots import material_entries
    assert material_entries("1. 피해자 A 진술서 2. 목격자 진술서(일병 이가상)") == [
        ("피해자 A 진술서", None), ("목격자 진술서(일병 이가상)", None)]
    assert material_entries("진술서(2026. 12. 1.) 1부") == [("진술서 1부", "2026-12-01")]  # 날짜의 점은 번호 목록이 아니다


def test_record_label_routes_to_its_field(flow):  # noqa: F811
    t = flow.turn("base", 6, "record", "최후 진술에서 피해자에게 사과하고 싶다고 했어요.")
    assert t.diff.get("case/final_statement") == "최후 진술에서 피해자에게 사과하고 싶다고 함." and "case/main_qa" not in t.diff, t.diff


def test_vote_total_people_is_not_a_vote(flow):  # noqa: F811
    t = flow.turn("base", 6, "vote", "5명 중에 3명이 군기교육 10일, 나머지 2명은 근신 7일 의견이었습니다.")
    assert t.diff.get("vote1/count") == "3" and t.diff.get("vote2/count") == "2" and t.diff.get("vote2/period") == "7일", t.diff


def test_position_label_with_object_particle_is_not_value():
    from app.inference import extract as X
    t = "지금 직책을 적는 건지 사건 당시 직책을 적는 건지 헷갈리네요"
    assert not X.rule_extract(t, extract_fields.SPECS["s01_subject"], {})
    assert [(c.path, c.value) for c in X.rule_extract("직책은 운전병이에요", extract_fields.SPECS["s01_subject"], {})] == [("/subject/position", "운전병")]


def test_filler_does_not_break_candidate_offsets(flow):  # noqa: F811
    t = flow.turn("base", 1, "position", "음… 운전병이었던 걸로 아는데, 네 운전병 맞아요.")
    assert t.diff.get("subject/position") == "운전병", t.diff


def test_defer_value_is_not_accepted_even_if_ai_picks_it():
    p = P.verify({"values": [{"field": "인사명령 통보처", "quote": "인사과에 물어보고 알려 드릴게요"}]},
                 "통보처는 인사과에 물어보고 알려 드릴게요", ["recipient_order"])
    assert not p.items
