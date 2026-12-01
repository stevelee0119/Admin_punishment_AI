"""혐의사실 기재례 보강(2026-11-30 결정 '진행'): 입말 사전(C) + 비위 유형별 빈칸 틀과 챗봇 질문(A) + 문장 직접 고치기(D). 가상 문장만."""
from __future__ import annotations

from app.dialogue import style as S
from app.services import allegation as AL
from tests.test_dialogue_engine import _case
from tests.test_dialogue_review import _new, f, q, say


def _act(**kw):
    return {"id": "a1", "position": 1, "fields": {k: {"value": v, "knowledge_state": "known"} for k, v in kw.items()}}


# ---- C. 입말 사전 ----
def test_colloquial_lexicon():
    assert S.written("총기 점검 안 해 놓고 했다고 중대장에게 보고했어") == "총기 점검을 하지 않고도 하였다고 중대장에게 보고하였다."
    assert S.written("불침번 근무 서다가 초소에서 1시간 정도 잠들었어요") == "불침번 근무를 서던 중 초소에서 1시간 정도 잠들었다."
    assert S.written("점호 끝나고 후임 두 명에게 ‘똑바로 안 해?’라고 소리 질렀어요").startswith("점호가 끝난 후 후임 두 명에게")
    assert S.written("보안구역에서 개인 휴대폰으로 사진 2장 찍음") == "보안구역에서 개인 휴대폰으로 사진 2장을 찍었다."


def test_two_sentences_joined():
    t = S.written("휴가 중에 술 마시고 차를 운전했어. 혈중알코올농도 0.05%였대.")
    assert "0.05%" in t and t.endswith("다.") and t.count("다.") == 1
    assert "였대" not in t and "했어" not in t


def test_lexicon_never_drops_facts():
    for src in ("허락 없이 오후에 부대 밖 편의점에 갔다가 30분 뒤에 돌아왔어", "후임 3명에게 돈을 빌리고 안 갚았는데 합쳐서 15만 원이야"):
        out = S.written(src)
        for tok in ("30분", "편의점", "3명", "15만"):
            if tok in src:
                assert tok in out, (tok, out)


# ---- A. 유형별 빈칸 틀 ----
def test_kind_detection_types():
    from app.dialogue import concrete
    assert concrete.kind("휴가 중에 술 마시고 차를 운전했어") == "drunk_driving"
    assert concrete.kind("보안구역에서 개인 휴대폰으로 사진을 찍었어요") == "security"
    assert concrete.kind("허락 없이 부대 밖 편의점에 다녀왔어요") == "absence"


def test_violence_asks_body_part_and_writes_it(api):
    c = _new(api)
    say(api, c, "가해자가 피해자를 주먹으로 한 대 때렸어.")
    say(api, c, "후임 일병이요. 피해자 A로 할게요.")
    say(api, c, "2026년 11월 3일 21시 30분쯤이요")
    say(api, c, "2생활관이요")
    say(api, c, "점호 준비가 늦었다는 이유로요")
    m = say(api, c, "한 번이요")
    assert q(m)["slot"] == "body_part"
    say(api, c, "왼쪽 뺨이요")
    assert f(api, c)["body_part"]["value"] == "왼쪽 뺨"
    a = _case(api, c)["acts"][0]
    s = AL.compose_act(_case(api, c), a)
    assert "피해자 A(후임 일병)의 왼쪽 뺨을 주먹으로 한 대 때려 폭행하였다." in s


def test_body_part_unknown_is_bubulsang(api):
    """사용자 결정(2026-12-01): 신체 부위를 모르면 '신체 불상 부위'(문장 흐름을 고려한 표기)."""
    c = _new(api)
    say(api, c, "후임을 주먹으로 때렸어요")
    for t in ("후임 일병이요. 피해자 A로 할게요.", "2026년 11월 3일 21시예요", "2생활관이요", "모름", "한 번이요"):
        say(api, c, t)
    m = say(api, c, "모르겠어요")
    assert q(m)["slot"] != "body_part"
    s = AL.compose_act(_case(api, c), _case(api, c)["acts"][0])
    assert "피해자 A(후임 일병)의 신체 불상 부위를 주먹으로 때려 폭행하였다." in s


def test_drunk_driving_frame():
    a = _act(date_mode="exact", date_exact="2026-11-03", time_text="23:15", location="○○네거리 부근 도로",
             content="휴가 중에 술 마시고 차를 운전했어", specific="휴가 중에 술 마시고 차를 운전했어", bac="0.08", means="승용차량",
             distance="약 3km")
    s = AL.compose_act({"acts": [a]}, a)
    assert "혈중알코올농도 0.08%의 술에 취한 상태로 승용차량을 약 3km 운전하였다." in s


def test_dialogue_drunk_asks_bac(api):
    c = _new(api)
    m = say(api, c, "휴가 중에 술 마시고 차를 운전했어")
    asked = [q(m)["slot"]]
    for t in ("2026년 11월 3일 23시 15분이요", "○○네거리 부근 도로요"):
        m = say(api, c, t)
        asked.append(q(m)["slot"])
    assert "bac" in asked
    m = say(api, c, "0.08%였어요")
    assert f(api, c)["bac"]["value"] == "0.08" and q(m)["slot"] == "distance"
    say(api, c, "3km쯤이요")
    assert f(api, c)["distance"]["value"] == "약 3km"


def test_absence_frame(api):
    """근무지 이탈: 근무해야 하는 장소, 이탈 시작·종료 시간, 동기."""
    c = _new(api)
    say(api, c, "허락 없이 부대 밖 편의점에 다녀왔어요")
    say(api, c, "2026년 11월 3일 14시요")
    m = say(api, c, "위병소요")
    assert q(m)["slot"] == "leave_time"
    m = say(api, c, "14시부터 15시 30분까지요")
    a = f(api, c)
    assert a["leave_from"]["value"] == "14:00" and a["leave_to"]["value"] == "15:30" and q(m)["slot"] == "circumstance"
    say(api, c, "간식을 사려고요")
    s = AL.compose_act(_case(api, c), _case(api, c)["acts"][0])
    assert "14:00경부터 15:30경까지 간식을 사려고 근무지인 위병소를 이탈하여 허락 없이 부대 밖 편의점에 다녀왔다." in s


def test_absence_location_question_wording(api):
    c = _new(api)
    say(api, c, "허락 없이 부대 밖 편의점에 다녀왔어요")
    m = say(api, c, "2026년 11월 3일 14시요")
    assert q(m)["slot"] == "location" and "근무" in q(m)["text"]


# ---- D. 문장 직접 고치기 ----
def test_override_sentence_by_command(api):
    c = _new(api)
    say(api, c, "허가 없이 30분간 자리를 비웠어요.")
    say(api, c, "혐의사실 문장을 ‘징계혐의자는 허가 없이 30분간 근무지를 이탈하였다.’로 바꿔 줘")
    s = AL.compose_act(_case(api, c), _case(api, c)["acts"][0])
    assert "징계혐의자는 허가 없이 30분간 근무지를 이탈하였다." in s


# ---- B. AI는 요소만 고르고(원문 구절 검증), 문장은 규칙이 만든다 ----
def test_ai_detail_candidates_are_validated_and_applied(api):
    from app.dialogue import engine as E
    from app.inference.base import Candidate
    from tests.test_dialogue_engine import _db
    text = "후임의 오른쪽 어깨를 주먹으로 세 번 때렸어요."

    def ex(t, case, slot):
        if slot != "s01_act_detail":
            return []
        i = t.index("오른쪽 어깨")
        good = Candidate("/acts/+1/body_part", "오른쪽 어깨", "오른쪽 어깨", i, i + 6)
        bad = Candidate("/acts/+1/bac", "0.08", "0.08", 0, 4)  # 원문에 없는 값 → 거절
        return [good, bad]
    c = _new(api)
    E.handle(_db(api), _case(api, c), 1, text, ex, None)
    a = f(api, c)
    assert a["body_part"]["value"] == "오른쪽 어깨" and "bac" not in a


# ---- 사용자 결정(2026-12-01) 1. 전치 N주 → 상해 ----
def test_injury_wording():
    assert S.written("피해자를 주먹으로 때려서 전치 2주 진단이 나왔어요") == "피해자를 주먹으로 때려 전치 2주의 상해를 가하였다."
    assert S.written("주먹으로 때렸어") == "주먹으로 때려 폭행하였다."


def test_throwing_object_is_violence():
    from app.dialogue import concrete
    assert concrete.kind("후임에게 컵을 집어던졌어요") == "violence"
    assert S.written("후임에게 컵을 집어던졌어요") == "후임에게 컵을 집어던져 폭행하였다."


def test_violence_asks_force_when_missing(api):
    c = _new(api)
    say(api, c, "후임을 때렸어요")
    for t in ("후임 일병이요. 피해자 A로 할게요.", "2026년 11월 3일 21시예요", "2생활관이요", "말대답을 해서요", "한 번이요", "등이요"):
        m = say(api, c, t)
    assert q(m)["slot"] == "force"
    say(api, c, "손바닥으로요")
    s = AL.compose_act(_case(api, c), _case(api, c)["acts"][0])
    assert "피해자 A(후임 일병)의 등을 손바닥으로 때려 폭행하였다." in s


def test_security_frame(api):
    c = _new(api)
    say(api, c, "보안구역에서 사진을 찍었어요")
    m = say(api, c, "2026년 11월 3일 10시요")
    assert q(m)["slot"] == "classified"
    m = say(api, c, "작전계획 문서요, 군사 3급 비밀이에요")
    assert f(api, c)["classified"]["value"] == "작전계획 문서(군사 3급 비밀)" and q(m)["slot"] == "device"
    say(api, c, "개인 휴대폰이요")
    s = AL.compose_act(_case(api, c), _case(api, c)["acts"][0])
    assert "보안구역에서 개인 휴대폰으로 작전계획 문서(군사 3급 비밀)를 촬영하였다." in s
    assert "보안구역에서 보안구역" not in s


# ---- 5. 성희롱·도박·공문서 위·변조 ----
def test_kinds_new():
    from app.dialogue import concrete
    assert concrete.kind("인터넷 스포츠 토토로 돈을 걸었어요") == "gambling"
    assert concrete.kind("휴가증 날짜를 고쳐서 냈어요") == "forgery"


def test_gambling_frame(api):
    c = _new(api)
    say(api, c, "생활관에서 동기들과 돈을 걸고 카드 게임을 했어요")
    m = say(api, c, "2026년 11월 3일 22시예요")
    assert q(m)["slot"] == "amount"  # 장소·종류(카드 게임)는 문장에 있어 묻지 않는다
    m = say(api, c, "모두 30만 원이요")
    assert f(api, c)["amount"]["value"] == "30만 원" and q(m)["slot"] == "count"
    say(api, c, "세 번이요")
    s = AL.compose_act(_case(api, c), _case(api, c)["acts"][0])
    assert "그 금액은 합계 30만 원이다." in s and "생활관에서 생활관" not in s


def test_alteration_frame(api):
    """변조: 문서, 변조 전 내용, 변경된 내용, 제출·사용처(사용자 결정 2026-12-01)."""
    c = _new(api)
    say(api, c, "휴가증 날짜를 고쳐서 냈어요")
    seen = []
    m = say(api, c, "2026년 11월 3일 9시예요")
    seen.append(q(m)["slot"])
    m = say(api, c, "행정반이요")
    seen.append(q(m)["slot"])
    assert "document" not in seen and seen[-1] == "before_text"
    m = say(api, c, "11월 3일이었어요")
    assert q(m)["slot"] == "after_text"
    m = say(api, c, "11월 5일로 고쳤어요")
    assert q(m)["slot"] == "used_for"
    say(api, c, "중대장에게 제출했어요")
    a = f(api, c)
    assert a["before_text"]["value"] == "11월 3일" and a["after_text"]["value"] == "11월 5일"
    s = AL.compose_act(_case(api, c), _case(api, c)["acts"][0])
    assert "휴가증에 기재된 ‘11월 3일’을 ‘11월 5일’로 고쳐 변조하였고, 중대장에게 제출하였다." in s


def test_forgery_frame(api):
    """위조: 작성권자, 작성권자의 허락 부재, 문서명, 제출·사용처."""
    from app.dialogue import concrete
    assert concrete.kind("외출증을 몰래 만들었어요") == "forgery"
    c = _new(api)
    say(api, c, "외출증을 몰래 만들었어요")
    say(api, c, "2026년 11월 3일 9시예요")
    m = say(api, c, "행정반이요")
    assert q(m)["slot"] == "doc_author"
    m = say(api, c, "중대장이요")
    assert q(m)["slot"] == "doc_permission"
    m = say(api, c, "아니요, 허락받지 않았어요")
    assert q(m)["slot"] == "used_for"
    say(api, c, "위병소 근무자에게 보여 주고 나갔어요")
    s = AL.compose_act(_case(api, c), _case(api, c)["acts"][0])
    assert "작성권자인 중대장의 허락 없이 외출증을 몰래 만들어 위조하였고, 위병소 근무자에게 보여 주고 나갔다." in s


def test_sexual_contact_asks_body_part(api):
    c = _new(api)
    say(api, c, "동료에게 ‘오늘 예쁘네’라고 말하고 몸을 만졌어요")
    slots = []
    assert len(_case(api, c)["acts"]) == 1  # '…라고 말하고 몸을 만졌어요'는 한 가지 일
    for t in ("동기 상병이요. 피해자 B로 할게요.", "2026년 11월 3일 20시예요", "행정반이요", "모름", "한 번이요"):
        m = say(api, c, t)
        slots.append(q(m)["slot"] if q(m) else None)
    assert "body_part" in slots
