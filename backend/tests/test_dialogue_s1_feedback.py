"""1단계 사용자 점검(2026-11-30) 반영: 순서·시효 안내 시점·기재례식 문장·말로 수정·자연스러운 반응. 가상 문장만."""
from __future__ import annotations

from unittest import mock

from tests.test_dialogue_engine import _case
from tests.test_dialogue_review import _new, f, q, say


def _listed(api, c):
    return api.get(f"/v1/cases/{c['id']}/messages?step=1").json()["data"]


# ③ 같은 요청에서 만든 메시지는 만든 순서대로 보여야 한다(밀리초가 같아도)
def test_listed_order_is_creation_order(api):
    c = _new(api, subject=False)
    with mock.patch("app.services.conversation.now_utc", return_value="2026-11-30T00:00:00.000Z"):
        m = say(api, c, "제3보병대대 1중대 상병 김가상이고 운전병이에요.")
    made = [x["id"] for x in m]
    listed = [x["id"] for x in _listed(api, c) if x["id"] in made]
    assert listed == made


# ④ 징계시효 안내는 일시를 물을 때 함께, 그다음 장소 질문(일시 답 뒤에는 다시 나오지 않음)
def test_limitation_advice_comes_with_time_question(api):
    c = _new(api)
    m = say(api, c, "허가 없이 30분간 자리를 비웠어요.")
    types = [x["type"] for x in m]
    assert q(m)["slot"] == "when"
    adv = [i for i, x in enumerate(m) if x["type"] == "advice" and "시효" in x["payload"]["title"] + x["payload"]["text"]]
    assert adv and adv[0] < types.index("question")
    m2 = say(api, c, "2026년 11월 3일 21시예요")
    assert not any(x["type"] == "advice" and "시효" in x["payload"]["title"] + x["payload"]["text"] for x in m2)
    assert q(m2)["slot"] == "location"


# ⑥ 구어 답을 기재례 문체로: 주어 정리, 끝맺음, 행위 성격
from app.dialogue import style as S  # noqa: E402
from app.services import allegation as AL  # noqa: E402
from app.dialogue import engine_msgs  # noqa: E402
from tests.tone import lint


def _act(**kw):
    return {"id": "a1", "position": 1, "fields": {k: {"value": v, "knowledge_state": "known"} for k, v in kw.items()}}


def test_written_violence_sentence():
    assert S.written("가해자가 피해자를 주먹으로 한 대 때렸어.") == "피해자를 주먹으로 한 대 때려 폭행하였다."
    assert S.written("후임의 어깨를 밀쳤어요") == "후임의 어깨를 밀쳐 폭행하였다."
    assert S.written("주먹으로 때렸음") == "주먹으로 때려 폭행하였다."


def test_written_keeps_users_label_for_speech():
    assert S.written("‘그것도 모르냐 바보야’라고 했어요", label="폭언") == "‘그것도 모르냐 바보야’라고 말하여 폭언하였다."
    assert S.written("‘그것도 모르냐 바보야’라고 했어요") == "‘그것도 모르냐 바보야’라고 말하였다."


def test_written_no_label_when_unclear():
    assert S.written("허가 없이 PX에 가서 30분간 자리를 비웠어") == "허가 없이 PX에 가서 30분간 자리를 비웠다."
    assert S.written("징계혐의자는 피해자를 때려 폭행하였다.") == "피해자를 때려 폭행하였다."


def test_written_other_actor_words_become_subject_title():
    assert S.written("피해자가 가해자에게 사과를 요구하자 ‘꺼져’라고 했어").startswith("피해자가 징계혐의자에게")


def test_compose_uses_target_in_place():
    a = _act(date_mode="exact", date_exact="2026-11-03", time_text="21:30", location="2생활관",
             content="가해자가 피해자를 주먹으로 한 대 때렸어", specific="가해자가 피해자를 주먹으로 한 대 때렸어",
             target="후임 일병(피해자 A)", circumstance="점호 준비가 늦었다는 이유로")
    s = AL.compose_act({"acts": [a]}, a)
    assert "징계혐의자는 2026. 11. 3. 21:30경 2생활관에서 점호 준비가 늦었다는 이유로 피해자 A(후임 일병)를 주먹으로 한 대 때려 폭행하였다." in s
    assert "가해자" not in s and "때렸어" not in s


def test_dialogue_asks_target_for_hitting(api):
    c = _new(api)
    m = say(api, c, "가해자가 피해자를 주먹으로 한 대 때렸어.")
    assert q(m)["slot"] == "target"
    say(api, c, "후임 일병이요. 피해자 A로 할게요.")
    say(api, c, "2026년 11월 3일 21시 30분쯤이요")
    say(api, c, "2생활관이요")
    m = say(api, c, "점호 준비가 늦었다는 이유로요")
    assert q(m)["slot"] == "body_part"  # 횟수 질문은 묻지 않음(2026-12-14 사용자 결정) → 폭행 틀의 부위
    assert f(api, c)["circumstance"]["value"] == "점호 준비가 늦었다는 이유로"


# ② 자연스러운 반응: 값을 담아 말하고, 남은 것만 묻고, 혐의사실 문장을 미리 보여 준다
def _applied(m):
    return next(x for x in m if x["type"] == "applied")["payload"]


def test_ack_mentions_value_and_asks_only_missing(api):
    c = _new(api, subject=False)
    m = say(api, c, "이름은 김가상이에요")
    t = _applied(m)["text"]
    assert "김가상" in t and not t.startswith("반영했어요:")
    m = say(api, c, "소속은 제3보병대대 1중대예요")
    assert "1중대" in _applied(m)["text"]


def test_subject_question_names_missing_items(api):
    c = _new(api, subject=False)
    m = say(api, c, "이름은 김가상이에요")
    assert "계급" in q(m)["text"] and "소속" in q(m)["text"] and "성명" not in q(m)["text"]
    m = say(api, c, "계급은 상병이에요")
    assert "소속" in q(m)["text"] and "계급" not in q(m)["text"]


def test_act_answer_shows_allegation_preview(api):
    c = _new(api)
    m = say(api, c, "가해자가 피해자를 주먹으로 한 대 때렸어.")
    p = _applied(m)
    assert "때려 폭행하였다" in p.get("preview", "")
    assert "때렸어" not in p["text"]


def test_ack_copy_passes_lint():
    from app.dialogue import copy as C
    assert not [t for t in C.ACKS + C.ALL if lint(t)]


# ⑤ 말로 고치기·지우기(되돌리기 버튼 없이). 모든 단계 공통 엔진
def _full_act(api):
    c = _new(api)
    say(api, c, "허가 없이 30분간 자리를 비웠어요.")
    say(api, c, "2026년 11월 3일 21시예요")
    say(api, c, "2생활관이요")
    return c


def test_change_by_command(api):
    c = _full_act(api)
    m = say(api, c, "장소를 3생활관으로 바꿔 줘")
    assert f(api, c)["location"]["value"] == "3생활관"
    assert "2생활관" in _applied(m)["text"] and "3생활관" in _applied(m)["text"]


def test_change_time_by_command(api):
    c = _full_act(api)
    say(api, c, "일시를 2026년 11월 4일 22시로 수정해 주세요")
    a = f(api, c)
    assert a["date_exact"]["value"] == "2026-11-04" and a["time_text"]["value"] == "22:00"


def test_change_subject_by_command(api):
    c = _full_act(api)
    say(api, c, "계급을 병장으로 변경해 줘")
    assert _case(api, c)["subject"]["rank"]["value"] == "병장"


def test_clear_by_command_and_undo(api):
    c = _full_act(api)
    m = say(api, c, "장소는 지워 주세요")
    assert "location" not in f(api, c) or f(api, c)["location"].get("value") in (None, "")
    assert "지웠" in _applied(m)["text"]
    say(api, c, "취소해 주세요")
    assert f(api, c)["location"]["value"] == "2생활관"


def test_delete_act_by_command(api):
    c = _new(api)
    say(api, c, "허가 없이 30분간 자리를 비웠고, 후임에게 ‘바보야’라고 했어요")
    assert len(_case(api, c)["acts"]) == 2
    m = say(api, c, "두 번째 일은 삭제해 줘")
    assert len(_case(api, c)["acts"]) == 1
    assert "삭제" in _applied(m)["text"]


def test_change_in_late_step(api):
    from tests.test_dialogue_s5_10 import start  # noqa: PLC0415
    c = start(api, 5)
    say(api, c, "대대 징계위원회요, 징계권자는 대대장이에요", step=5)
    say(api, c, "2026년 12월 1일에 요구했어요", step=5)
    say(api, c, "2026년 12월 10일 14시, 대대 본부 회의실이요", step=5)
    say(api, c, "개최 장소를 대대 회의실로 바꿔 주세요", step=5)
    assert _case(api, c)["case_fields"]["hearing_place"]["value"] == "대대 회의실"


def test_written_colloquial_particle():
    assert S.written("후임한테 폭언을 했음") == "후임에게 폭언을 하였다."


def test_ack_shows_readable_values():
    assert engine_msgs._show("2026-12-15 09:00") == "2026. 12. 15. 09:00"
    assert engine_msgs._show("2026-11-03") == "2026. 11. 3."
    assert engine_msgs._show("delivered") == "교부함"


# 6단계 표결·위원 반영 문장: 칸 이름을 나열하지 않고 자연스럽게(사용자 요청 2026-12-01)
def test_vote_ack_natural():
    ch = [{"path": "/votes/v1/disposition", "label": "의견(처분 종류)", "old": None, "new": "근신"},
          {"path": "/votes/v1/count", "label": "표 수", "old": None, "new": "3"},
          {"path": "/votes/v1/period", "label": "기간", "old": None, "new": "10일"},
          {"path": "/votes/v2/disposition", "label": "의견(처분 종류)", "old": None, "new": "견책"},
          {"path": "/votes/v2/count", "label": "표 수", "old": None, "new": "1"}]
    t = engine_msgs._ack(ch, [], {})
    assert "근신 10일 3표, 견책 1표" in t and "의견(처분 종류)" not in t and "표 수" not in t


def test_member_ack_natural():
    ch = [{"path": "/members/m1/role", "label": "역할", "old": None, "new": "위원장"},
          {"path": "/members/m1/position", "label": "직위", "old": None, "new": "부대대장"},
          {"path": "/members/m1/rank", "label": "계급(직급)", "old": None, "new": "중령"},
          {"path": "/members/m1/attendance", "label": "출석", "old": None, "new": "출석"},
          {"path": "/members/m2/role", "label": "역할", "old": None, "new": "위원"},
          {"path": "/members/m2/position", "label": "직위", "old": None, "new": "군수과장"},
          {"path": "/members/m2/rank", "label": "계급(직급)", "old": None, "new": "대위"},
          {"path": "/members/m2/attendance", "label": "출석", "old": None, "new": "불참"}]
    t = engine_msgs._ack(ch, [], {})
    assert "위원장 부대대장 중령" in t and "군수과장 대위(불참)" in t and "역할" not in t and "직위" not in t
