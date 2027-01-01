"""2026-12-13 사용자 점검 반영(사용자가 보낸 실제 문장, 사람 이름은 사용자 예시 그대로).
① 날짜가 다른 두 일('11. 1. …고함을 지르고, 11. 3. …발언')을 두 항으로 나누고 항마다 끝맺는다:
   '…고함을 질러 폭언하였다.' / '…다고 부적절한 발언을 하였다.'(사용자 지정 문체)
② '준비하면서' 속 '비하'를 평가 낱말로 읽어 '‘비하’라고 하셨는데'·'실제로 무엇을 어떻게…'를 묻던 오류
③ 따옴표 없이 옮긴 말('…안 해?라고 소리를 질렀대요')을 질문으로 보던 오류
④ 숫자만 한 답('14')을 물은 뜻(몇 시·몇 년도·몇 월 며칠·연도·날짜·시간)대로 읽기 — 모든 단계 공통
"""
from __future__ import annotations

from app.dialogue import concrete, when as W
from app.dialogue import style as ST
from app.services import allegation as AL
from app.dialogue import engine_ctx
from app.dialogue import engine_text
from app.dialogue import read_base
from app.dialogue import revise_text
from tests.conftest import new_case
from tests.test_dialogue_engine import _case
from tests.test_feedback_1205 import _talk

ACT = ("11. 1. 국제안보법심포지엄을 준비하면서 소령 김한솔 등 준비 인원들에게 빨리 행동하지 않는다고 고함을 지르고, "
       "11. 3. 심포지엄 종료 격려회식에 참석해서 다른 사람들은 행사에 거의 기여하지 않았다고 발언")
SUBJECT = ["법무실 법무장교 대위 홍길동입니다.", "나중에", "같아요"]


def _qs(msgs):
    return [m["payload"].get("text") or "" for m in msgs if m["type"] == "question"]


# ---------- ② 낱말 속 '비하'·'욕을' ----------
def test_evaluation_word_inside_other_word_is_not_evaluation():
    assert concrete.category("국제안보법심포지엄을 준비하면서 준비 인원들에게 고함을 지르고") is None
    assert concrete.kind("국제안보법심포지엄을 준비하면서 준비 인원들에게 고함을 지르고") is None
    assert concrete.category("목욕을 하지 않았어") is None and ST.label_of("목욕을 하지 않았어") is None
    # 낱말 첫머리의 평가 낱말은 예전처럼 묻는다
    assert concrete.category("후임병을 비하했어") == "speech"
    assert concrete.category("인격비하 발언을 했어") == "speech"
    assert concrete.category("후임에게 욕을 했어") == "speech"
    assert ST.label_of("후임에게 욕을 했어") == "욕설"


# ---------- ① 두 일 나누기와 끝맺음 ----------
def test_split_two_acts_by_date():
    parts = engine_ctx._split_acts(ACT)
    assert len(parts) == 2 and parts[0].startswith("11. 1.") and parts[1].startswith("11. 3.")


def test_close_connective_verb_go():
    # 행위 마디(날짜로 나눈 앞 일)에만: 일반 끝맺음은 '술을 마시고'를 그대로 둔다(2026-12-07 규칙, test_feedback_1207)
    assert engine_text._content_of("준비 인원들에게 빨리 행동하지 않는다고 고함을 지르고").endswith("고함을 질렀음")
    assert engine_text._content_of("물건을 숨기고") == "물건을 숨겼음"
    assert engine_text._content_of("노래를 부르고") == "노래를 불렀음"
    assert engine_text._content_of("후임에게 돈을 빌려주고 갚지 않고") == "후임에게 돈을 빌려주고 갚지 않았음"  # 기존 규칙 유지
    assert engine_text.close_connective("술을 마시고") == "술을 마시고"
    assert engine_text._close_verb_go("휴대전화로 게임을 했고") == "휴대전화로 게임을 했고"  # 이미 지난 일: 다른 규칙이 맺음('했었다' 방지)
    assert engine_text._close_verb_go("불손한 발언을 하였고") == "불손한 발언을 하였고"


def test_written_shout_and_remark():
    assert ST.written("준비 인원들에게 빨리 행동하지 않는다고 고함을 질렀음") == "준비 인원들에게 빨리 행동하지 않는다고 고함을 질러 폭언하였다."
    assert ST.written("다른 사람들은 행사에 거의 기여하지 않았다고 발언함") == "다른 사람들은 행사에 거의 기여하지 않았다고 부적절한 발언을 하였다."
    # 사용자가 평가를 이미 붙였으면 그대로(12-06 시험 문장)
    assert ST.written("과장이던 이철호 대령에게 '못해먹겠네'라고 불손한 발언을 하였음").endswith("불손한 발언을 하였다.")


def test_dialogue_user_sentence(api):
    c = new_case(api)
    msgs = _talk(api, c, 1, SUBJECT + [ACT, "2026년", "14시"])
    qs = " ".join(_qs(msgs))
    assert "비하" not in qs and "실제로 무엇을 어떻게" not in qs and "누구에게 한 일" not in qs  # 행위·상대방이 문장에 있다
    _talk(api, c, 1, ["모름", "2026년", "19시", "모름"])
    cs = _case(api, c)
    a1, a2 = cs["acts"]
    t1, t2 = AL.compose_act(cs, a1), AL.compose_act(cs, a2)
    assert "11. 1. 14:00경" in t1 and "소령 김한솔 등 준비 인원들에게 빨리 행동하지 않는다고 고함을 질러 폭언하였다." in t1
    assert "심포지엄 종료" not in t1
    assert "11. 3. 19:00경" in t2 and "다른 사람들은 행사에 거의 기여하지 않았다고 부적절한 발언을 하였다." in t2
    assert "고함" not in t2


# ---------- ③ 따옴표 없이 옮긴 말 ----------
def test_said_words_with_question_mark_are_not_question():
    for t in ("이 새끼야 똑바로 안 해?라고 소리를 질렀대요", "이 새끼야 똑바로 안 해? 라고 소리를 질렀대요",
              "“이 새끼야 똑바로 안 해? ”라고 소리를 질렀대요", "“이 새끼야 똑바로 안 해?”라고 소리를 질렀대요"):
        assert read_base._split_question(read_base.normalize_input(t))[0] is None, t
    # 진짜 물음은 그대로 질문
    assert read_base._split_question("징계 감경이 되나요?")[0] == "징계 감경이 되나요?"
    assert read_base._split_question("징계시효는 몇 년인가요? 그리고 장소는 행정반이야")[0] == "징계시효는 몇 년인가요?"


def test_said_words_answer_to_speech_prompt_is_saved(api):
    c = new_case(api)
    m0 = _talk(api, c, 1, SUBJECT + ["2026. 11. 3. 21시경 생활관에서 후임 일병 피해자 A를 비하했어"])
    assert "‘비하’라고 하셨는데" in _qs(m0)[-1]
    msgs = _talk(api, c, 1, ["이 새끼야 똑바로 안 해?라고 소리를 질렀대요"])
    assert not any(m["type"] in ("answer", "answer_highlight") for m in msgs)  # 규정 답변으로 가지 않음
    a = _case(api, c)["acts"][0]
    assert "똑바로 안 해?라고 소리를" in (a["fields"]["specific"] or {}).get("value", "")


# ---------- ④ 숫자만 한 답 ----------
def test_expand_bare_by_question():
    assert W.asked_kind("몇 시쯤이었나요? 모르면 ‘시간 모름’이라고 해 주세요.") == "time"
    assert W.asked_kind("11월 1일은 몇 년도였나요?") == "year"
    assert W.asked_kind("몇 월 며칠인가요?") == "date"
    assert W.asked_kind("위원회는 언제 열리나요? 연도·날짜·시간까지 알려 주세요.") == "datetime"
    assert W.asked_kind("처분일은 언제인가요? 연도·날짜까지 알려 주세요.") == "ymd"
    assert W.asked_kind("몇 시부터 몇 시까지 근무지를 벗어나 있었나요?") == "range"
    assert W.asked_kind("어디에서였나요?") is None
    cases = {("14", "time"): "14시", ("14쯤이요", "time"): "14시", ("오후 2", "time"): "오후 2시", ("1430", "time"): "14시 30분",
             ("14 30", "time"): "14시 30분", ("26", "year"): "2026년", ("2026", "year"): "2026년", ("11 3", "date"): "11월 3일",
             ("11/3", "date"): "11월 3일", ("2026 11 3", "ymd"): "2026년 11월 3일", ("20261103", "ymd"): "2026년 11월 3일",
             ("2026 11 3 14", "datetime"): "2026년 11월 3일 14시", ("2026. 11. 3. 14", "datetime"): "2026년 11월 3일 14시",
             ("11월 3일 14", "datetime"): "11월 3일 14시", ("14~15", "range"): "14시부터 15시까지",
             ("14 15:30", "range"): "14시부터 15시 30분까지"}
    for (t, k), want in cases.items():
        assert W.expand_bare(t, k) == want, (t, k)
    # 바꾸지 않는 답: 단위를 붙인 답·뜻 없는 수·숫자가 아닌 말·묻지 않은 자리
    for t, k in (("14시", "time"), ("14:30", "time"), ("35", "time"), ("시간 모름", "time"), ("2026년", "year"),
                 ("생활관", "time"), ("본관 1210호", "datetime"), ("14", None), ("2026년 11월 3일 14시", "datetime")):
        assert W.expand_bare(t, k) is None, (t, k)


def test_bare_hour_in_step1_dialogue(api):
    c = new_case(api)
    _talk(api, c, 1, SUBJECT + [ACT, "2026년"])
    msgs = _talk(api, c, 1, ["14"])
    notes = [m["payload"]["text"] for m in msgs if m["type"] == "notice"]
    assert any("‘14’ → ‘14시’로 읽었어요" in n for n in notes)
    assert "잘 알아듣지 못했어요" not in " ".join(_qs(msgs))
    assert _case(api, c)["acts"][0]["fields"]["time_text"]["value"] == "14:00"


def test_bare_year_and_hour_in_step5(api):
    from tests.test_dialogue_s5_10 import cf, q
    from tests.test_dt_followup_1205 import _to_hearing
    from tests.test_place_1205 import say
    c = _to_hearing(api)
    m = say(api, c, "12. 3.", 5)  # 연도·시각이 빠짐 → 연도부터 물음
    assert "몇 년도" in q(m)["text"]
    m = say(api, c, "26", 5)
    assert "몇 시" in q(m)["text"]
    say(api, c, "14", 5)
    assert cf(api, c, "hearing_datetime")["value"] == "2026-12-03 14:00"


def test_bare_datetime_in_step5(api):
    from tests.test_dialogue_s5_10 import cf
    from tests.test_dt_followup_1205 import _to_hearing
    from tests.test_place_1205 import say
    c = _to_hearing(api)
    say(api, c, "2026. 12. 3. 14", 5)
    assert cf(api, c, "hearing_datetime")["value"] == "2026-12-03 14:00"


# ---------- ⑤ 4단계 '‘A’을 ‘B’로 바꿔줘'(문장 속 구절 바꾸기) ----------
STEP4_ACT = ("2026. 11. 1. 14:30경 서울 용산구 밀리토피아 호텔 3층 세미나실에서 준비 상태가 미흡했다는 이유로 소령 김한솔 등 "
             "국제안보법 심포지엄 스탭에게 행동을 빨리하지 않는다고 고함을 질렀다.")


def test_edit_parse_phrase_swap():
    from app.dialogue import edit as ED
    for t in ("'소령 김한솔'을 '중령 정민영, 소령 김한솔'로 바꿔줘.", "소령 김한솔을 중령 정민영, 소령 김한솔로 바꿔줘"):
        cmd = ED.parse(t, 4)
        assert (cmd.kind, cmd.label, cmd.value) == ("swap", "소령 김한솔", "중령 정민영, 소령 김한솔"), t
    cmd = ED.parse("장소를 3생활관으로 바꿔 줘", 4)  # 칸 이름이면 예전처럼 그 칸을 바꾼다
    assert (cmd.kind, cmd.key, cmd.value) == ("set", "location", "3생활관")


def _drain(api, c, step, ans, n=12):
    for _ in range(n):
        msgs = _talk(api, c, step, [ans])
        if any(m["type"] == "step_done" for m in msgs) or any("다 했어요" in (m["payload"].get("text") or "") for m in msgs):
            return


def test_step4_phrase_swap_dialogue(api):
    from tests.test_dialogue_script import _advance
    c = new_case(api)
    _talk(api, c, 1, SUBJECT + [STEP4_ACT])
    _drain(api, c, 1, "모름")
    _advance(api, c)
    _talk(api, c, 2, [])
    _drain(api, c, 2, "1")
    _advance(api, c)
    _talk(api, c, 3, [])
    _drain(api, c, 3, "없어")
    _advance(api, c)
    _talk(api, c, 4, [])
    msgs = _talk(api, c, 4, ["'소령 김한솔'을 '중령 정민영, 소령 김한솔'로 바꿔줘."])
    assert any(m["type"] == "applied" for m in msgs)
    cs = _case(api, c)
    t = AL.compose_act(cs, cs["acts"][0])
    assert "중령 정민영, 소령 김한솔 등 국제안보법 심포지엄 스탭에게" in t
    assert cs["case_fields"]["allegation_change"]["value"] == "changed"
    # '취소해 주세요'로 되돌린다
    _talk(api, c, 4, ["취소해 주세요"])
    cs = _case(api, c)
    assert "중령 정민영" not in AL.compose_act(cs, cs["acts"][0])


def test_phrase_swap_not_in_record_is_not_applied(api):
    c = new_case(api)
    _talk(api, c, 1, SUBJECT + [STEP4_ACT])
    before = _case(api, c)["acts"][0]["fields"]["content"]["value"]
    _talk(api, c, 1, ["'대위 박철수'를 '중령 정민영'으로 바꿔줘."])  # 기록에 없는 구절은 바꾸지 않는다
    assert _case(api, c)["acts"][0]["fields"]["content"]["value"] == before


def test_step4_adding_person_is_not_a_replacement():
    """2026-12-13 실측: 4단계 '피해자 A 말고 피해자 B도 같이 맞았대요'가 상대방을 '피해자 B도 같'으로 바꿨다 — 더하는 말은 바꾸지 않는다."""
    from app.dialogue import revise as RV
    for t in ("피해자 A 말고 피해자 B도 같이 맞았대요", "손바닥 말고 주먹도 썼대요"):
        assert revise_text._split_contrast(t) is None and revise_text.contrast_kind(t) is None, t
    for t in ("손바닥이 아니라 주먹으로 때렸대요", "2회 말고 3회였어요", "2생활관이 아니라 화장실도 아니고 복도였어요"):
        assert revise_text._split_contrast(t) is not None, t


def test_one_letter_swap_needs_quotes():
    """2026-12-13 실측: 4단계 "'뺨'을 '얼굴'로 바꿔 주세요"가 반영되지 않음(두 글자 이상만 받던 조건). 따옴표로 짚은 한 글자는 받는다."""
    from app.dialogue import edit as ED
    cmd = ED.parse("'뺨'을 '얼굴'로 바꿔 주세요", 4)
    assert (cmd.kind, cmd.label, cmd.value) == ("swap", "뺨", "얼굴")
    assert ED.parse("뺨을 얼굴로 바꿔줘", 4) is None  # 따옴표 없는 한 글자는 짐작하지 않는다


def test_adds_only_inside_the_new_phrase():
    """'도'가 다음 마디에 있으면('…13일이고, 장소도 …', '…오가상이에요. 자료 이름도 …') 바꾸는 말 그대로다(개발 세트 W3-049·W4-013 회귀)."""
    from app.dialogue import revise as RV
    for t in ("11월 12일이 아니라 2026년 11월 13일이고, 장소도 3생활관이 아니라 체력단련실입니다.",
              "목격자가 이가상이 아니라 오가상이에요. 자료 이름도 목격자 일병 오가상 진술서예요"):
        assert revise_text._split_contrast(t) is not None, t
    assert revise_text._split_contrast("피해자 A 말고 피해자 B도 같이 맞았대요") is None


from tests.flow24 import flow  # noqa: E402,F401


def test_step4_added_and_verb_changes_dialogue(flow):  # noqa: F811
    """2026-12-13 실측: 4단계 '달라진 점'에서 더하는 말·행위 동사가 바뀐 말이 반영되지 않거나(다시 묻기) 장소를 '화장실에서도 때렸대'로 저장했다."""
    cases = {
        "피해자 A 말고 피해자 B도 같이 맞았대요": "피해자 A(후임 일병) 및 피해자 B의 뺨을",
        "손바닥 말고 주먹도 썼대요": "손바닥 및 주먹으로",
        "2생활관 말고 화장실에서도 때렸대요": "2생활관 및 화장실에서",
        "때린 게 아니라 밀친 거였대요": "2회 밀쳤어요",
        "조사해 보니 때린 게 아니라 꼬집은 거였어요": "2회 꼬집었어요",
    }
    for said, want in cases.items():
        cid, _q = flow.at("base", 4, "change")
        t = flow.say(cid, 4, said)
        assert want in (t.diff.get("act1/content") or ""), (said, t.diff)
        assert "act1/location" not in t.diff and t.diff.get("case/allegation_change") == "changed", (said, t.diff)


def test_step4_target_change_fixes_sentence_and_colloquial_ending(flow):  # noqa: F811
    """2026-12-13 독립 평가: 피해자를 바꾸면 행위 내용의 옛 피해자도 바꾼다, '…였슴다'의 말끝은 값에 넣지 않는다."""
    cid, _q = flow.at("base", 4, "change")
    t = flow.say(cid, 4, "피해자가 A가 아니라 B(후임 이병)였어요")
    assert "피해자 B(후임 이병)의 뺨을" in t.diff.get("act1/content", ""), t.diff
    cid, _q = flow.at("base", 4, "change")
    t = flow.say(cid, 4, "2생활관이 아니라 2생활관 앞 복도였슴다")
    assert t.diff.get("act1/location") == "2생활관 앞 복도", t.diff


def test_step4_two_topics_after_comma(flow):  # noqa: F811
    """2026-12-13 독립 평가: '금액은 70만원, 장소는 부대 인근 노래방이었습니다'의 둘째 마디(장소)도 읽는다."""
    cid, _q = flow.at("money", 4, "change")
    t = flow.say(cid, 4, "금액은 70만원, 장소는 부대 인근 노래방이었습니다")
    assert "70만원" in t.diff.get("act1/content", "") and t.diff.get("act1/location") == "부대 인근 노래방", t.diff


def test_step4_unread_reply_is_specific_not_generic(flow):  # noqa: F811
    """2026-12-13 목표: 읽지 못한 '달라진 점'에 일반 문구로 되묻지 않는다 — 그 말을 되짚고 이 사건 기록의 실제 값을 보인다(AI 없을 때도)."""
    cid, _q = flow.at("base", 4, "change")
    t = flow.say(cid, 4, "네 좀 달라요")
    txt = t.text()
    assert not t.diff and "어느 부분이 어떻게 달라졌는지 알려 주시면" not in txt
    assert "‘네 좀 달라요’를" in txt and "장소 ‘2생활관’" in txt and "장소는 ○○였어요" in txt


def test_step4_round5_rule_fixes(flow):  # noqa: F811
    """2026-12-13 2차 독립 세트(개발)에서 찾은 규칙 결함 — 모두 꼴로."""
    cases = [
        ("money", "장소는 그 식당 맞는데 시간이 저녁 7시가 아니고 6시 반쯤이었다고", {"act1/time_text": "18:30"}, "18시 30분경"),
        ("money", "식당이 아니라 부대 앞 카페에서 받았답니다", {"act1/location": "부대 앞 카페"}, "19시경 부대 앞 카페에서"),
        ("multi", "복귀를 2시 40분에 한게 아니라 3시 20분에 했대요", {"act1/leave_to": "15:20"}, None),
        ("base", "21:30이 아니라 23:00, 점호 끝나고 바로였어요", {"act1/time_text": "23:00"}, "23시경"),
    ]
    for v, said, want, phrase in cases:
        cid, _q = flow.at(v, 4, "change")
        t = flow.say(cid, 4, said)
        for k, x in want.items():
            assert t.diff.get(k) == x, (said, t.diff)
        if phrase:
            assert phrase in t.diff.get("act1/content", ""), (said, t.diff)
    for v, said in [("money", "그리고 받은 돈 중에 20만원은 부하들 회식비로 썼다고 하네요"),
                    ("money", "시간이 19시였는지 20시였는지 확실치 않대요"),
                    ("money", "납품업체 직원한테서 받았다고 돼 있는데 누가 줬는지는 특정이 안 돼요, 그 부분은 빼야겠어요")]:
        cid, _q = flow.at(v, 4, "change")
        t = flow.say(cid, 4, said)
        assert not any(k.startswith("act1/") for k in t.diff), (said, t.diff)  # 사실을 짐작해 고치지 않는다(AI 없음)


def test_step4_round7_rule_fixes(flow):  # noqa: F811
    """2026-12-13 3차 독립 세트(개발)에서 찾은 규칙 결함 — 모두 꼴로(AI 없음)."""
    for v, said, want, phrase in [
        ("base", "시간이 틀렸네요. 아홉 시 반이 아니라 밤 열 시 반쯤이었답니다.", {"act1/time_text": "22:30"}, "22시 30분경"),
        ("money", "업체 측 회계장부를 대조해 보니 현금 50만원 말고 30만원이 맞습니다. 시간은 그대로고 장소도 그대로입니다.", {}, "30만원"),
        ("base", "시각 2130→2140.", {"act1/time_text": "21:40"}, None),
        ("money", "받은 돈이 오십만 원이 아니라 칠십만 원이었습니다.", {}, "70만"),
    ]:
        cid, _q = flow.at(v, 4, "change")
        t = flow.say(cid, 4, said)
        for k, x in want.items():
            assert t.diff.get(k) == x, (said, t.diff)
        assert t.diff.get("act1/location") != "그대로", (said, t.diff)
        if phrase:
            assert phrase in t.diff.get("act1/content", ""), (said, t.diff)
    # 2026-12-13 사용자 결정: 이 질문의 답은 조사로 확정된 사실이다 — 누구의 진술인지 가리지 않고 달라진 부분을 고친다
    cid, _q = flow.at("base", 4, "change")
    t = flow.say(cid, 4, "본인 자필 진술서 보니까 2생활관이 아니라 행정반에서 그랬다고 적혀 있고 다른 병사들 진술도 같습니다")
    assert t.diff.get("act1/location") == "행정반", t.diff
    # 빼 달라는 말에 금액을 넣지 않는다(N-060: 전에는 '30만원 상당의'를 문장에 넣었음)
    cid, _q = flow.at("multi", 4, "change")
    t = flow.say(cid, 4, "도박 금액 30만원은 확인 안 됐어요 빼주세요")
    assert "30만원 상당" not in t.diff.get("act2/content", ""), t.diff


def test_step4_unconfirmed_forms_behave_alike(flow):  # noqa: F811
    """확인되지 않은 말('…일지도 몰라요', '확인 중', '정확히는 모르겠어요', 'A였는지 B였는지')은 모두 같은 처리:
    혐의사실·'달라진 점' 칸을 바꾸지 않고 확인되면 알려 달라고 답한다(2026-12-13: 전에는 꼴에 따라 '모름'으로 적기도 함)."""
    for v, said in [("multi", "금액이 더 클 수도 있어요, 계좌 내역 확인 중입니다."), ("money", "받은 장소가 식당이 아니었을지도 모르겠네요."),
                    ("money", "시간은 일곱 시 전후인데 정확히는 모르겠어요."), ("money", "시간이 19시였는지 20시였는지 확실치 않대요")]:
        cid, _q = flow.at(v, 4, "change")
        t = flow.say(cid, 4, said)
        assert not t.diff and "아직 확인되지 않은 내용" in t.text(), (said, t.diff)
    cid, _q = flow.at("base", 4, "change")
    t = flow.say(cid, 4, "아직 잘 모르겠어요")  # 달라진 점 자체를 모른다는 말은 예전처럼 '모름'
    assert "아직 확인되지 않은 내용" not in t.text()


def test_step4_round8_fixes(flow):  # noqa: F811
    """2026-12-13 8회차(개발 세트) 결함 — 꼴로."""
    cid, _q = flow.at("base", 4, "change")  # 문장은 이미 2회, 횟수 칸만 1회: 칸을 고친다
    # 1단계 횟수 질문은 없앴다(2026-12-14 사용자 결정) — 이 시험의 전제(횟수 칸 1회)는 직접 넣는다
    flow.api.patch(cid, [(f"/acts/{flow.case(cid)['acts'][0]['id']}/count_text", "1회")])
    t = flow.say(cid, 4, "횟수 1회 아니고 2회입니다. 같은 날 두 차례 그랬다고 확인됐어요.")
    assert t.diff.get("act1/count_text") in ("총 2회", "2회") and t.diff.get("case/allegation_change") == "changed", t.diff
    cid, _q = flow.at("base", 4, "change")  # 나중에 하겠다는 말은 저장하지 않는다
    t = flow.say(cid, 4, "아, 오늘 당직이라 이따 마저 할게요.")
    assert not t.diff, t.diff
    cid, _q = flow.at("money", 4, "change")
    t = flow.say(cid, 4, "받은 게 현금이 맞나 모르겠네요 다시 확인해봐야")
    assert not t.diff and "아직 확인되지 않은 내용" in t.text(), t.diff
