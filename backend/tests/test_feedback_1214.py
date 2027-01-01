"""2026-12-14 사용자 점검: 두 행위가 한 문장으로 묶이고 '…않은 상태에서'의 '상태'가 장소로 떼어져 혐의사실이 깨짐. 가상 자료만."""
from __future__ import annotations

from app.dialogue import structure as S
from app.dialogue import read_place

SAID = ("12. 1. 보안감사 기간임에도 휴대전화 보안 어플리케이션을 실행하지 않은 상태에서 본청에서 사용했고, "
        "11. 30. 종합행정학교 법무교육단장 이창민 대령에게 법령에 근거없는 개인적인 법률상담을 요구함")


def test_place_is_not_decided_by_rule_when_ambiguous():
    # '…에서'가 둘이면 규칙은 장소를 정하지 않는다(AI 추출·장소 질문이 채움), 꾸미는 말 뒤의 '…에서'도 같다
    assert read_place._loc(SAID.split(", 11. 30.")[0] + " ") is None
    assert read_place._loc("근무하던 초소에서 잠을 잤다 ") is None
    # 뚜렷한 경우는 예전 그대로
    assert read_place._loc("어제 생활관에서 후임을 때렸어") == "생활관"
    assert read_place._loc("트럭을 영내에서 몰았다 ") == "영내"
    assert read_place._loc("11. 18. 부대 자체 조사에서 적발됨 ") == "부대 자체 조사"


def test_ai_continuation_label_on_an_earlier_date_after_a_finished_clause_is_rejected():
    # AI가 11. 30.을 앞 행위의 '이어짐'으로 표시해도, 앞 마디가 '…했고,'로 끝났고 앞 행위보다 앞선 날이면 받지 않는다(규칙이 나눔)
    assert S.apply(SAID, {"비위": True, "날짜": ["행위", "이어짐"], "끝": ["사용하였다"]}) is None
    assert S.apply(SAID, {"비위": True, "날짜": ["행위", "내용"], "끝": ["사용하였다"]}) is None
    assert len(S.apply(SAID, {"비위": True, "날짜": ["행위", "행위"], "끝": ["사용하였다", "요구하였다"]})) == 2


def test_real_continuations_are_still_accepted():
    # 뒤의 날(복귀·해를 넘긴 날)과 기한('…까지')은 그대로 받는다
    assert S.apply("11. 3. 외출했다가 11. 5. 복귀했어요", {"비위": True, "날짜": ["행위", "이어짐"], "끝": ["복귀하였다"]})
    assert S.apply("12. 30. 23시에 무단으로 이탈했고, 1. 2. 복귀했다", {"비위": True, "날짜": ["행위", "이어짐"], "끝": ["이탈하였다"]})
    assert S.apply("2026년 11월 5일 돈을 빌렸고, 11. 1.까지 갚기로 했으나 갚지 않았다", {"비위": True, "날짜": ["행위", "내용"], "끝": ["않았다"]})


def test_rule_path_splits_the_two_acts_and_keeps_the_sentence(tmp_path):
    from tests.flow24 import Flow
    f = Flow(tmp_path)
    r = f.turn("base", 1, "acts", SAID)
    assert r.diff.get("act/count") == "2", r.diff
    assert "실행하지 않은 상태에서 본청에서 사용" in r.diff["act1/content"]
    assert "act1/location" not in r.diff or r.diff["act1/location"] != "상태"


def test_count_question_is_not_asked_and_more_acts_is_asked_before_number(tmp_path):
    # 2026-12-14 사용자 결정: '한 번이었나요, 여러 번이었나요?'는 묻지 않고, 사실관계 확인이 끝나면 징계번호 전에 더 있는지 묻는다
    from tests.flow24 import Flow
    f = Flow(tmp_path)
    cid, q = f.at("base", 1, "more_acts")
    assert "반영될 사항이 더 있으신가요" in q["text"]
    t = f.say(cid, 1, "네 있어요", q)
    assert not t.diff and t.next == "more_acts" and "어떤 일인지" in t.text()
    t = f.say(cid, 1, "2026년 12월 7일 14시경 행정반에서 후임 일병 피해자 B에게 욕설을 했어요")
    assert any(k.startswith("act2/") for k in t.diff), t.diff
    seen = []
    for _ in range(12):  # 새 일도 앞의 일과 같은 확인 질문을 거치고, 끝나면 다시 '더 있으신가요?'로 돌아온다
        seen.append(t.next)
        if t.next == "more_acts":
            break
        t = f.say(cid, 1, "모르겠어요")
    assert t.next == "more_acts", seen
    assert "count" not in seen
    t = f.say(cid, 1, "없어요")
    assert t.next == "number", t.next


def test_more_acts_unknown_moves_on(tmp_path):
    # 2026-12-15 전체 시험에서 찾은 결함: '모름'이 공통 모름 처리로 가서 기록할 칸도 넘김 표시도 없이 같은 질문이 끝없이 되풀이됨
    from tests.flow24 import Flow
    f = Flow(tmp_path)
    for said in ("모름", "모르겠어요", "잘 모르겠습니다", "없어요"):
        cid, q = f.at("base", 1, "more_acts")
        t = f.say(cid, 1, said, q)
        assert t.next == "number", (said, t.next)


def test_target_answer_with_alias_and_particle(tmp_path):
    # 2026-12-15 도움말 점검: 도움말이 권하는 답 '피해자 A(후임 일병)에게'가 '(후임 일병)에게(피해자 A)'로 깨져 저장되던 결함
    from tests.flow24 import Flow
    f = Flow(tmp_path)
    for said, want in (("피해자 A(후임 일병)에게", "후임 일병(피해자 A)"), ("피해자 A(후임 일병)", "후임 일병(피해자 A)"),
                       ("후임병 김가을", "후임병 김가을"), ("후임 일병 피해자 A에게요", None)):
        cid, q = f.at("base", 1, "acts")
        f.say(cid, 1, "2026년 11월 3일 14시경 2생활관에서 뺨을 손바닥으로 2회 때렸어요.", q)
        t = f.say(cid, 1, said)
        tg = t.diff.get("act1/target")
        assert tg and "에게" not in tg and not tg.startswith("("), (said, tg)
        if want:
            assert tg == want, (said, tg)


def test_connective_word_is_not_part_of_place():
    # 2026-12-15 사용자 요청: '…때렸고 또 행정반에서' → 장소 '또 행정반'으로 적히던 결함(이음말은 꼴로: 끝난 마디 뒤의 한 글자)
    assert read_place._loc("피해자 A의 뺨을 때렸고 또 행정반에서 욕설을 했다 ") == "행정반"
    assert read_place._loc("뺨을 때렸으며 또 행정반에서 욕설을 했다 ") == "행정반"
    assert read_place._loc("또 행정반에서 욕설을 했다 ") == "행정반"
    assert read_place._loc("어제, 또 행정반에서 욕설을 했다 ") == "행정반"
    # 명사 뒤의 한 글자('앞')·이름 묶음은 예전 그대로
    assert read_place._loc("부대 앞 카페에서 만났다 ") == "부대 앞 카페"
    assert read_place._loc("창고 옆 공터에서 만났다 ") == "창고 옆 공터"  # ‘옆’을 이음말로 떼지 않음(2026-12-26: 앞 이름까지 읽음, 전에는 ‘옆 공터’)
    assert read_place._loc("어제 생활관에서 후임을 때렸어") == "생활관"
    assert read_place._loc("11. 18. 부대 자체 조사에서 적발됨 ") == "부대 자체 조사"


def test_more_acts_non_act_reply_does_not_loop(tmp_path):
    # 2026-12-15 전체 시험에서 찾은 무한 반복: 한 일이 아닌 말(장소 이름)만 되풀이하면 '어떤 일인지' 질문이 끝없이 나옴 →
    # 같은 질문 되풀이 규칙대로 두 번째는 다른 방법 안내, 세 번째는 넘어감
    from tests.flow24 import Flow
    f = Flow(tmp_path)
    cid, q = f.at("base", 1, "more_acts")
    nexts = []
    for _ in range(4):
        t = f.say(cid, 1, "인사제도관리과 사무실", q)
        nexts.append(t.next)
        if t.next != "more_acts":
            break
    assert nexts[-1] == "number" and len(nexts) <= 4, nexts
    assert "세 번째로 같은 질문을 드리지 않을게요" in t.text()
