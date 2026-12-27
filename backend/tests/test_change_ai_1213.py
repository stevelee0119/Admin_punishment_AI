"""4단계 '달라진 점' AI 해석(dialogue/change, 2026-12-13): 코드 검증만 시험한다(AI 답은 가짜).

AI가 무엇을 내든 반영은 ① 원래 구절이 그 일의 기록에 있고 ② 새 구절의 낱말·숫자가 담당자 말·원래 구절에서 왔고
③ 날짜·시각이 아닐 때만. 못 고치면 그 까닭을 남긴다(엔진이 그 말에 맞게 응답).
"""
from app.dialogue import change as CG
from app.dialogue import change_check
from app.dialogue import change_words

ACT = {"id": "a1", "position": 1, "fields": {
    "content": {"value": "21시 30분경 2생활관에서 피해자 A(후임 일병)의 뺨을 손바닥으로 2회 때렸어요"},
    "specific": {"value": "피해자(후임 일병)의 뺨을 손바닥으로 2회 때렸어요"},
    "location": {"value": "2생활관"}, "target": {"value": "피해자 A"},
    "circumstance": {"value": "말을 안 들었다는 이유로 그랬대"}, "date_exact": {"value": "2026-11-03"}}}
ACT2 = {"id": "a2", "position": 2, "fields": {"content": {"value": "22시경 3생활관에서 휴대전화로 온라인 도박을 했음"}}}


def _path(aid, key):
    return f"/acts/{aid}/{key}"


def _raw(*edits, kind="고침", ask=""):
    return {"판단": kind, "고칠것": [{"일": e[0], "원래": e[1], "새": e[2]} for e in edits], "물음": ask}


def test_grounded_edit_is_applied_to_every_fact_field():
    r = change_check.check([ACT], _raw((1, "손바닥으로", "주먹으로")), "알고 보니 손바닥이 아니라 주먹이었대요")
    assert [e["new"] for e in r.edits] == ["주먹으로"] and not r.refused
    got = {i["path"]: i["value"] for i in CG.items(r, _path)}
    assert "주먹으로 2회" in got["/acts/a1/content"] and "주먹으로 2회" in got["/acts/a1/specific"]


def test_conjugated_verb_from_said_word_is_accepted():
    r = change_check.check([ACT], _raw((1, "때렸어요", "밀쳤어요")), "때린 게 아니라 밀친 거였대요")
    assert r.edits and r.edits[0]["new"] == "밀쳤어요"


def test_invented_words_are_refused():
    # 담당자는 '다른 데'라고만 했는데 AI가 '화장실'을 지어냄 → 반영하지 않음
    r = change_check.check([ACT], _raw((1, "2생활관에서", "화장실에서")), "장소가 다른 데였대요")
    assert not r.edits and r.refused == ["근거없음:2생활관에서"]


def test_invented_number_is_refused():
    r = change_check.check([ACT], _raw((1, "2회", "5회")), "횟수가 좀 더 많았대요")
    assert not r.edits and r.refused


def test_korean_numeral_supports_digit():
    r = change_check.check([ACT], _raw((1, "2회", "3회")), "두 번이 아니라 세 번 때렸대요")
    assert r.edits and r.edits[0]["new"] == "3회"


def test_old_phrase_must_exist_in_record():
    r = change_check.check([ACT], _raw((1, "발로", "주먹으로")), "발로 찬 게 아니라 주먹이었대요")
    assert not r.edits and r.refused == ["찾지못함:발로"]


def test_date_is_left_to_rules_time_needs_grounding():
    """2026-12-13 변경: 날짜는 AI가 고치지 않는다. 시각은 말에 그 시각이 있을 때만 받는다(코드 검증)."""
    r = change_check.check([ACT], _raw((1, "21시 30분경", "22시경")), "22시쯤이었대요")
    assert r.edits and r.edits[0]["times"] == [("21:30", "22:00")]
    r = change_check.check([ACT], _raw((1, "21시 30분경", "23시경")), "22시쯤이었대요")
    assert not r.edits and r.refused == ["일시"]
    r = change_check.check([ACT], _raw((1, "21시 30분경", "11월 4일 21시 30분경")), "날짜가 4일이었대요")
    assert not r.edits and r.refused == ["일시"]


def test_space_difference_in_old_phrase_is_allowed():
    r = change_check.check([ACT], _raw((1, "피해자A(후임 일병)", "피해자 A(후임 일병) 및 피해자 B")), "피해자 B도 같이 맞았대요")
    got = {i["path"]: i["value"] for i in CG.items(r, _path)}
    assert "피해자 A(후임 일병) 및 피해자 B의 뺨" in got["/acts/a1/content"]


def test_which_act_in_multi():
    r = change_check.check([ACT, ACT2], _raw((2, "휴대전화로", "사이버지식정보방 컴퓨터로")), "도박은 휴대전화 말고 사이버지식정보방 컴퓨터로 했대요")
    assert r.edits and r.edits[0]["act"]["id"] == "a2"
    # 그 일 기록에 없는 구절을 다른 일 번호로 내면 거부
    r = change_check.check([ACT, ACT2], _raw((1, "휴대전화로", "컴퓨터로")), "도박은 컴퓨터로 했대요")
    assert not r.edits and r.refused


def test_non_edit_kinds_keep_ai_question_only_when_safe():
    r = change_check.check([ACT], {"판단": "불명", "고칠것": [], "물음": "피해자 진술 중 어느 부분이 달라졌나요?"}, "피해자 말이 처음이랑 달라요")
    assert r.kind == "불명" and r.ask.startswith("피해자 진술")
    r = change_check.check([ACT], {"판단": "불명", "고칠것": [], "물음": "혹시 5회였나요?"}, "좀 달라요")  # 말에 없는 숫자는 묻지 않음
    assert r.ask == ""
    assert change_check.check([ACT], {"판단": "아무거나"}, "음").kind == "불명"
    assert change_check.check([ACT], None, "음").kind == "불명"



def test_speech_style_gets_retry_hint_and_is_not_applied():
    r = change_check.check([ACT], _raw((1, "2회", "한 대만 때린걸로 하겠습니다")), "한 대만 때린걸로 하겠습니다")
    assert not r.edits and r.hint


def test_retry_uses_hint_once():
    calls = []

    def fake(system, user, schema, n):
        calls.append(user)
        if len(calls) == 1:
            return _raw((1, "2회", "한 대만 때린걸로 하겠습니다"))
        return _raw((1, "2회", "1회"))
    r = CG.ask_with(fake, [ACT], "두 대 중 한 대는 확인이 안돼서 한 대만 때린걸로 하겠습니다")
    assert len(calls) == 2 and "앞 답의 문제" in calls[1] and r.edits[0]["new"] == "1회"


def test_short_field_follows_with_particles_stripped():
    r = change_check.check([ACT], _raw((1, "2생활관에서", "화장실에서")), "화장실에서 그랬대요 생활관이 아니고")
    got = {i["path"]: i["value"] for i in CG.items(r, _path)}
    assert got["/acts/a1/location"] == "화장실" and "화장실에서 피해자" in got["/acts/a1/content"]


def test_addition_with_record_verb_form_is_grounded():
    r = change_check.check([ACT], _raw((1, "손바닥으로 2회 때렸어요", "손바닥으로 2회 때리고 볼펜으로 이마를 찔렀어요")), "볼펜으로 이마도 찔렀다는데요")
    assert r.edits, r.refused


def test_particle_only_and_contracted_forms_are_grounded():
    # 조사('와')만 더한 구절도 근거가 있다. 이름 뒤 괄호 설명까지 '원래'에 써야 받는다(2026-12-14: '피해자 A'만 바꾸면
    # '(후임 일병)'이 C에게 붙는 결함 — 결과 문장 꼴 검증, test_result_sentence_shape_is_verified)
    r = change_check.check([ACT], _raw((1, "피해자 A(후임 일병)", "피해자 A(후임 일병)와 피해자 C(동기 상병)")), "목격자 진술로는 A 말고 피해자 C(동기 상병)도 맞았어요")
    assert r.edits, r.refused
    act = {"id": "m1", "position": 1, "fields": {"content": {"value": "14시경 위병소 근무 중에 허락 없이 근무지를 벗어나 매점에 다녀왔고"}}}
    r = change_check.check([act], _raw((1, "매점에 다녀왔고", "매점에 가고 택배도 찾아왔음")), "매점 갔다가 택배도 찾아왔대요")
    assert r.edits, r.refused


def test_hearsay_past_ending_becomes_record_style():
    assert change_check.record_style("2회 때렸고 발로도 찼답니다") == "2회 때렸고 발로도 찼음"
    assert change_check.record_style("주먹으로") == "주먹으로"
    r = change_check.check([ACT], _raw((1, "2회 때렸어요", "2회 때렸고 발로도 찼답니다")), "뺨 때리고 발로도 찼답니다")
    assert r.edits and r.edits[0]["new"].endswith("찼음")


def test_ungrounded_word_gives_hint_naming_it():
    mo = {"id": "o1", "position": 1, "fields": {"content": {"value": "19시경 부대 인근 식당에서 납품업체 직원에게서 현금 50만원을 받았음"}}}
    r = change_check.check([mo], _raw((1, "현금 50만원을 받았음", "현금 50만원을 받았으나, 이는 밥값이었음")), "그날 밥값도 업체가 냈더라구요")
    assert not r.edits and "말하지 않은" in r.hint


def test_no_doubled_particle():
    r = change_check.check([ACT], _raw((1, "2생활관", "화장실에서")), "화장실에서 그랬대요 생활관이 아니고")
    got = {i["path"]: i["value"] for i in CG.items(r, _path)}
    assert "화장실에서 피해자" in got["/acts/a1/content"] and "에서에서" not in got["/acts/a1/content"]



def test_deletion_needs_drop_cue_and_existing_phrase():
    r = change_check.check([ACT], _raw((1, "말을 안 들었다는 이유로 그랬대", "")), "동기는 빼 주세요, 확인 안 된 얘기래요")
    got = {i["path"]: (i["value"], i["knowledge_state"]) for i in CG.items(r, _path)}
    assert got["/acts/a1/circumstance"] == (None, "unknown"), got
    r = change_check.check([ACT], _raw((1, "말을 안 들었다는 이유로 그랬대", "")), "동기가 좀 다르대요")  # 빼라는 말이 없으면 빼지 않음
    assert not r.edits


def test_vague_new_value_is_refused():
    r = change_check.check([ACT], _raw((1, "2생활관에서", "다른 장소에서")), "그거 장소가 다르대요")
    assert not r.edits and any(x.startswith("모호") for x in r.refused)


def test_sino_numbers_and_native_counts():
    assert {"50", "70"} <= change_words._numbers("받은 돈이 오십이 아니고 칠십이었어요")
    assert change_check.record_style("한 대 때렸어요") == "1회 때렸어요"


def test_named_phrase_with_drop_cue_is_deleted_not_rewritten():
    """모델이 '빼라'는 말을 다른 말로 바꿔 써도(근거 없음), 담당자가 가리킨 구절은 뺀다 — 바꿔 쓴 말은 넣지 않는다."""
    act = {"id": "m1", "position": 1, "fields": {"content": {"value": "14시경 위병소 근무 중에 허락 없이 근무지를 벗어나 매점에 다녀왔고"}}}
    r = change_check.check([act], _raw((1, "매점에 다녀왔고", "근무지만 벗어난 것")), "매점 다녀왔다는 건 사실이 아니래요, 그냥 근무지만 벗어난 거고 어디 갔는지는 몰라요")
    got = {i["path"]: i["value"] for i in CG.items(r, _path)}
    assert got["/acts/m1/content"] == "14시경 위병소 근무 중에 허락 없이 근무지를 벗어나", got
    # 빼라는 말이 없으면 그대로 거부
    r = change_check.check([act], _raw((1, "매점에 다녀왔고", "근무지만 벗어난 것")), "매점 말고 다른 데 갔대요")
    assert not r.edits


def test_drop_takes_following_particle():
    assert change_check._drop("19시경 부대 인근 식당에서 납품업체 직원에게서 현금 50만원을 받았음", "부대 인근 식당") == "19시경 납품업체 직원에게서 현금 50만원을 받았음"


def test_reported_speech_is_not_written_as_fact():
    r = change_check.check([ACT], _raw((1, "뺨을 손바닥으로 2회 때렸어요", "때린 적 없다고 진술함")), "때린 적 없다고 진술하는데요")
    assert not r.edits and r.hint


def test_added_act_on_motive_field_is_refused_and_retried():
    """C-025 꼴: 동기 칸 구절 뒤에 새 행위를 붙이면 받지 않고 까닭을 알려 다시 묻는다; 다시 답이 행위 내용이면 반영."""
    said = "때리면서 욕도 했대요 '이 XX야 똑바로 안해?'라고"
    bad = _raw((1, "말을 안 들었다는 이유로", "말을 안 들었다는 이유로 때리면서 '이 XX야 똑바로 안해?'라고 욕설을 했음"))
    r = change_check.check([ACT], bad, said)
    assert not r.edits and "동기" in r.hint
    act_s = {**ACT, "fields": {**ACT["fields"], "specific": {"value": "말을 안 들었다는 이유로 피해자의 뺨을 2회 때렸어요"}}}
    assert "동기" in change_check.check([act_s], bad, said).hint  # 만든 문장 칸에 동기가 있어도 같다(실측 C-025)
    good = _raw((1, "2회 때렸어요", "2회 때리면서 '이 XX야 똑바로 안해?'라고 욕설을 했음"))
    calls = iter([bad, good])
    r = CG.ask_with(lambda *a, **k: next(calls), [ACT], said)
    assert r.edits and "욕설" in r.edits[0]["new"]
    got = {i["path"]: i["value"] for i in CG.items(r, _path)}
    assert "욕설" in got[_path("a1", "content")] and _path("a1", "circumstance") not in got
    # 실측 C-025: 동기 칸 값 전체를 바꿔 행위를 붙인 꼴('…이유로 그랬대' → '…이유로 때리면서 …했대요'), 근거 없는 '하며' 꼴도
    for old, new in [("말을 안 들었다는 이유로 그랬대", "말을 안 들었다는 이유로 때리면서 '이 XX야 똑바로 안해?'라고 욕설을 했대요"),
                     ("말을 안 들었다는 이유로", "말을 안 들었다는 이유로 욕설을 하며")]:
        r = change_check.check([ACT], _raw((1, old, new)), said)
        assert not r.edits and "동기" in r.hint, (old, r)
    # 동기 자체를 고친 말은 그대로 받는다
    r = change_check.check([ACT], _raw((1, "말을 안 들었다는 이유로", "경례를 하지 않았다는 이유로")), "이유가 말을 안 들어서가 아니라 경례를 하지 않았다는 거였대요")
    assert r.edits


LV = {"id": "l1", "position": 1, "fields": {
    "content": {"value": "14시경 위병소 근무 중에 허락 없이 근무지를 벗어나 매점에 다녀왔고"},
    "time_text": {"value": "14:00"}, "leave_from": {"value": "14:00"}, "leave_to": {"value": "14:40"}}}


def test_ai_time_edit_is_verified_against_said_times():
    """시각은 AI가 고칠 수 있다: 새 시각이 담당자 말에 있을 때만(12시간 꼴을 오후로 읽은 것 포함), 시각 칸도 함께."""
    said = "시작은 1시 반, 돌아온 건 3시였대요"
    r = change_check.check([LV], _raw((1, "14시경", "13시 30분경")), said)
    assert r.edits and r.edits[0]["times"] == [("14:00", "13:30")]
    got = {i["path"]: i["value"] for i in CG.items(r, _path)}
    assert got[_path("l1", "content")].startswith("13시 30분경") and got[_path("l1", "leave_from")] == "13:30"
    assert got[_path("l1", "time_text")] == "13:30"
    r = change_check.check([LV], {"판단": "고침", "고칠것": [{"일": 1, "원래": "14시 40분", "새": "15시"}]}, said)  # 시각 칸에만 있는 값
    assert {i["path"]: i["value"] for i in CG.items(r, _path)}[_path("l1", "leave_to")] == "15:00"
    # 말에 없는 시각·날짜는 받지 않는다
    assert not change_check.check([LV], _raw((1, "14시경", "12시경")), said).edits
    assert not change_check.check([LV], _raw((1, "14시경", "11월 9일 14시경")), said).edits


def test_am_pm_mismatch_is_sent_back_to_ai_not_guessed():
    """기록은 오후인데 AI가 말의 12시간 꼴을 오전으로 쓰면 받지 않고 까닭을 알려 다시 묻는다(코드가 오후로 정하지 않음)."""
    said = "시작은 1시 반, 돌아온 건 3시였대요"
    r = change_check.check([LV], _raw((1, "14시경", "1시 반")), said)
    assert not r.edits and "오후" in r.hint
    calls = iter([_raw((1, "14시경", "1시 반")), _raw((1, "14시경", "13시 30분경"))])
    r = CG.ask_with(lambda *a, **k: next(calls), [LV], said)
    got = {i["path"]: i["value"] for i in CG.items(r, _path)}
    assert got[_path("l1", "leave_from")] == "13:30" and got[_path("l1", "content")].startswith("13시 30분경")
    assert not change_check.check([LV], _raw((1, "14시경", "1시 반")), "새벽 1시 반이었대요").hint  # 오전·오후를 말했으면 걸지 않음


def test_time_edit_updates_every_place_the_time_is_written():
    r = change_check.check([LV], {"판단": "고침", "고칠것": [{"일": 1, "원래": "14:00", "새": "13:30"}]}, "13시 30분에 시작한 걸로 정정합니다")
    got = {i["path"]: i["value"] for i in CG.items(r, _path)}
    assert got[_path("l1", "content")].startswith("13시 30분경")
    assert got[_path("l1", "leave_from")] == "13:30" and got[_path("l1", "time_text")] == "13:30"


def test_verified_new_time_is_written_in_record_form():
    """AI가 담당자 말투 그대로('오후 6시 40분쯤') 쓴 새 시각은 값은 그대로 두고 기록 꼴로 적는다(세트 3 M-034 꼴)."""
    said = "오후 6시 40분쯤에 받았답니다, 퇴근 직후에요."
    money = {"id": "m1", "position": 1, "fields": {"content": {"value": "19시경 부대 인근 식당에서 납품업체 직원에게서 현금 50만원을 받았음"},
                                                   "time_text": {"value": "19:00"}}}
    r = change_check.check([money], {"판단": "고침", "고칠것": [{"일": 1, "원래": "19시경", "새": "오후 6시 40분쯤"}]}, said)
    got = {i["path"]: i["value"] for i in CG.items(r, _path)}
    assert got[_path("m1", "content")].startswith("18시 40분경 부대") and got[_path("m1", "time_text")] == "18:40"


def test_negated_phrase_and_appended_value_are_sent_back():
    """원래 구절을 부정문으로 바꾼 것·값 칸에 다른 값을 덧붙인 것은 받지 않고 까닭을 알려 AI가 다시 판단한다(세트 4 개발 S4-070·071 꼴)."""
    lv = {"id": "l1", "position": 1, "fields": {"content": {"value": "14시경 위병소 근무 중에 허락 없이 근무지를 벗어나 매점에 다녀왔고"}}}
    r = change_check.check([lv], {"판단": "고침", "고칠것": [{"일": 1, "원래": "위병소 근무 중", "새": "근무하지 않았음"}]}, "위병소 근무 중이었다는 건 틀렸어요 그날 근무 아니었대요")
    assert not r.edits and "빈칸" in r.hint
    g = {"id": "g1", "position": 1, "fields": {"content": {"value": "22시경 3생활관에서 휴대전화로 온라인 도박을 했음"}, "amount": {"value": "30만 원"}}}
    r = change_check.check([g], {"판단": "고침", "고칠것": [{"일": 1, "원래": "30만 원", "새": "30만 원 + 10만 원"}]}, "도박 사이트 충전하려고 다른 병사한테 10만원도 빌렸대요")
    assert not r.edits and "더해진" in r.hint
    r = change_check.check([g], {"판단": "고침", "고칠것": [{"일": 1, "원래": "30만 원", "새": "50만 원"}]}, "30만원이 아니라 50만원이었어요")
    assert r.edits  # 값이 바뀐 것은 그대로 받는다


def test_round13_value_style_duration_and_time_hint():
    """세트 4 개발에서 찾은 꼴: 명사 값의 말투('…였습니다')는 떼고, '10분'은 시각이 아니며, 말하지 않은 시각은 까닭을 알려 다시 묻는다."""
    g = {"id": "g1", "position": 1, "fields": {"content": {"value": "22시경 3생활관에서 휴대전화로 온라인 도박을 했음"},
                                               "means": {"value": "인터넷 스포츠 토토였어요"}}}
    r = change_check.check([g], {"판단": "고침", "고칠것": [{"일": 1, "원래": "인터넷 스포츠 토토였어요", "새": "온라인 카지노(바카라)였습니다"}]},
                 "도박 종류가 스포츠 토토가 아니라 온라인 카지노(바카라)였습니다")
    assert r.edits and r.edits[0]["new"] == "온라인 카지노(바카라)"
    b = {"id": "b1", "position": 1, "fields": {"content": {"value": "21시 30분경 2생활관에서 피해자 A의 뺨을 손바닥으로 2회 때렸어요"}}}
    r = change_check.check([b], {"판단": "고침", "고칠것": [{"일": 1, "원래": "2회 때렸어요", "새": "2회 때린 다음에 엎드려뻗쳐 10분 시켰음"}]},
                 "때린 다음에 엎드려뻗쳐도 10분 시켰음")
    assert r.edits, r
    r = change_check.check([LV], {"판단": "고침", "고칠것": [{"일": 1, "원래": "14시경", "새": "14시 30분경"}]}, "첫번재 건 날짜는 맞는데 복귀가 세시 십분이었어요")
    assert not r.edits and "15:10" in r.hint


def test_unconfirmed_or_rumored_change_is_not_written_as_fact():
    """말 전체가 가능성·확인 전 꼴이면(소문·'…을지 모른다는 얘기') AI가 고침이라 해도 받지 않고 다시 판단하게 하며,
    그래도 고치려 하면 '확인중'으로 둔다(세트 5 개발 S5-043·063 꼴)."""
    g = {"id": "g1", "position": 1, "fields": {"content": {"value": "22시경 3생활관에서 휴대전화로 온라인 도박을 했음"}, "amount": {"value": "30만 원"}}}
    for said in ("도박 금액 100만원 넘는다는 소문이 있긴 한데 확인 전이에요", "현금 말고 상품권도 받았을지 모른다는 얘기가 있음"):
        raw = {"판단": "고침", "고칠것": [{"일": 1, "원래": "30만 원", "새": "100만원"}]}
        r = CG.ask_with(lambda *a, **k: raw, [g], said)
        assert not r.edits and r.kind == "확인중", (said, r)
    r = change_check.check([g], {"판단": "고침", "고칠것": [{"일": 1, "원래": "30만 원", "새": ""}]}, "확인이 안 돼서 금액은 빼 주세요")
    assert r.edits  # 확인되지 않았다며 빼라는 말은 고침(빼기)


def test_hits_counted_in_dae_are_noticed_as_unused():
    b = {"id": "b1", "position": 1, "fields": {"content": {"value": "21시 30분경 2생활관에서 피해자 A의 뺨을 손바닥으로 2회 때렸어요"}}}
    r = change_check.check([b], {"판단": "고침", "고칠것": [{"일": 1, "원래": "뺨을", "새": "등을"}]}, "다섯 대 때린 걸로 확인됐어요, 뺨 말고 등을요")
    assert CG.unused_values([b], r, "다섯 대 때린 걸로 확인됐어요, 뺨 말고 등을요") == ["다섯 대"]


def test_result_sentence_shape_is_verified():
    """고친 결과 문장이 서술어 없이 끊기거나, 괄호 설명이 다른 사람에게 붙으면 받지 않고 AI가 다시 판단한다(세트 5 개발 S5-018·016 꼴)."""
    b = {"id": "b1", "position": 1, "fields": {"content": {"value": "21시 30분경 2생활관에서 피해자 A(후임 일병)의 뺨을 손바닥으로 2회 때렸어요"}}}
    r = change_check.check([b], {"판단": "고침", "고칠것": [{"일": 1, "원래": "손바닥으로 2회 때렸어요", "새": ""}]}, "손바닥으로 때렸다는 부분은 사실이 아니어서 빼 주세요")
    assert not r.edits and "끊겨요" in r.hint
    r = change_check.check([b], {"판단": "고침", "고칠것": [{"일": 1, "원래": "손바닥으로", "새": ""}]}, "손바닥으로 때렸다는 부분은 사실이 아니어서 빼 주세요")
    assert r.edits  # 구절만 빼면 받는다
    r = change_check.check([b], {"판단": "고침", "고칠것": [{"일": 1, "원래": "피해자 A", "새": "피해자 A와 B"}]}, "피해자 B(동기 상병)도 같이 맞았대요")
    assert not r.edits and "(후임 일병)" in r.hint
    r = change_check.check([b], {"판단": "고침", "고칠것": [{"일": 1, "원래": "피해자 A(후임 일병)", "새": "피해자 A(후임 일병)와 피해자 B(동기 상병)"}]}, "피해자 B(동기 상병)도 같이 맞았대요")
    assert r.edits


def test_grammar_tokens_are_not_new_content():
    """새 구절의 문법 조각은 지어낸 내용이 아니다: 따옴표 뒤 '라고', 앞뒤를 잇는 '후', 담당자 말 '썼다고'의 기록체 '씀'
    (개발 세트 N-042·S5-002·N-053 꼴). 지어낸 내용 낱말은 그대로 거부한다."""
    r = change_check.check([ACT], _raw((1, "2회 때렸어요", "2회 때리면서 '이 새끼야'라고 욕설을 했어요")), "뺨 때리면서 욕도 했어요 '이 새끼야' 이러면서")
    assert r.edits, r.hint
    r = change_check.check([ACT], _raw((1, "2회 때렸어요", "2회 때린 후 발로 정강이를 한 번 더 찼어요")), "때리고 나서 발로 정강이를 한 번 더 찼대요")
    assert r.edits, r.hint
    mo = {"id": "o1", "position": 1, "fields": {"content": {"value": "19시경 부대 인근 식당에서 납품업체 직원에게서 현금 50만원을 받았음"}}}
    r = change_check.check([mo], _raw((1, "받았음", "받았고, 그 중 20만원은 부하들 회식비로 씀")), "그리고 받은 돈 중에 20만원은 부하들 회식비로 썼다고 하네요")
    assert r.edits, r.hint
    r = change_check.check([ACT], _raw((1, "2회 때렸어요", "2회 때린 후 발로 정강이를 걷어찼어요")), "때리고 나서 발로 정강이를 한 번 더 찼대요")
    assert not r.edits  # '걷어찼어요'는 말하지 않은 낱말


def test_short_field_follows_the_changed_span():
    """행위 내용에서 바뀐 부분이 짧은 칸 값(수단 '휴대전화') 그대로이면 그 칸도 바꾸거나 비운다(개발 S5-070·071 꼴)."""
    g = {"id": "g1", "position": 2, "fields": {"content": {"value": "22시경 3생활관에서 휴대전화로 온라인 도박을 했음"},
                                               "means": {"value": "휴대전화"}}}
    r = change_check.check([g], _raw((2, "휴대전화로 온라인 도박을", "사지방 PC로 온라인 도박을")), "두번째 일 휴대폰이 아니라 사지방 PC로 했대요")
    got = {i["path"]: i["value"] for i in CG.items(r, _path)}
    assert got.get("/acts/g1/means") == "사지방 PC", got
    r = change_check.check([g], _raw((2, "휴대전화로 온라인 도박을", "온라인 도박을")), "2번째 일 휴대전화로 했다는 건 아니었어요, 그 부분은 빼 주세요")
    got = {i["path"]: i["value"] for i in CG.items(r, _path)}
    assert "/acts/g1/means" in got and got["/acts/g1/means"] is None, got


def test_speech_act_said_by_officer_is_a_fact():
    """담당자가 그 사람이 한 말 자체를 행위로 말했으면('보고하지 말라고 했대요') '…라고 했음'은 사실이다(개발 S5-087 꼴).
    진술·주장 꼴이나 담당자 말에 없는 '라고 했'은 그대로 거부한다."""
    m = {"id": "m1", "position": 1, "fields": {"content": {"value": "14시경 위병소 근무 중에 허락 없이 근무지를 벗어나 매점에 다녀왔고"}}}
    said = "근무지 이탈하면서 같이 근무서던 후임한테 보고하지 말라고 했대요"
    r = change_check.check([m], _raw((1, "매점에 다녀왔고", "매점에 다녀왔으며, 같이 근무서던 후임에게 보고하지 말라고 했음")), said)
    assert r.edits, r.hint
    r = change_check.check([m], _raw((1, "매점에 다녀왔고", "매점에 다녀왔다고 진술함")), said)
    assert not r.edits
    mo = {"id": "o1", "position": 1, "fields": {"content": {"value": "19시경 부대 인근 식당에서 납품업체 직원에게서 현금 50만원을 받았음"}}}
    r = change_check.check([mo], _raw((1, "현금 50만원을 받았음", "현금 50만원은 빌린 돈이라고 했음")), "혐의자는 빌린 돈이라고 우기고 있어요")
    assert not r.edits


def test_negating_noun_phrase_is_not_a_rewrite():
    """'위병소 근무 중' → '근무 중이 아님'처럼 원래 구절을 부정한 꼴은 빼기로 다시 판단하게 한다(세트 4 개발 S4-070 꼴)."""
    m = {"id": "m1", "position": 1, "fields": {"content": {"value": "14시경 위병소 근무 중에 허락 없이 근무지를 벗어나 매점에 다녀왔고"}}}
    r = change_check.check([m], _raw((1, "위병소 근무 중", "근무 중이 아님")), "1번 일 위병소 근무 중이었다는 건 틀렸어요 그날 근무 아니었대요")
    assert not r.edits and "빼" in r.hint
