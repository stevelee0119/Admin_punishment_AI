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


def test_body_part_unknown_is_not_written(api):
    c = _new(api)
    say(api, c, "후임을 주먹으로 때렸어요")
    for t in ("후임 일병이요. 피해자 A로 할게요.", "2026년 11월 3일 21시예요", "2생활관이요", "모름", "한 번이요"):
        say(api, c, t)
    m = say(api, c, "모르겠어요")
    assert q(m)["slot"] != "body_part"
    s = AL.compose_act(_case(api, c), _case(api, c)["acts"][0])
    assert "불상" not in s.split("\n")[0] or "일시불상" in s


def test_drunk_driving_frame():
    a = _act(date_mode="exact", date_exact="2026-11-03", time_text="23:15", location="○○네거리 부근 도로",
             content="휴가 중에 술 마시고 차를 운전했어", specific="휴가 중에 술 마시고 차를 운전했어", bac="0.08", means="승용차량")
    s = AL.compose_act({"acts": [a]}, a)
    assert "혈중알코올농도 0.08%의 술에 취한 상태로 승용차량을 운전하였다." in s


def test_dialogue_drunk_asks_bac(api):
    c = _new(api)
    m = say(api, c, "휴가 중에 술 마시고 차를 운전했어")
    asked = [q(m)["slot"]]
    for t in ("2026년 11월 3일 23시 15분이요", "○○네거리 부근 도로요"):
        m = say(api, c, t)
        asked.append(q(m)["slot"])
    assert "bac" in asked
    say(api, c, "0.08%였어요")
    assert f(api, c)["bac"]["value"] == "0.08"


def test_absence_asks_duration(api):
    c = _new(api)
    say(api, c, "허락 없이 부대 밖 편의점에 다녀왔어요")
    say(api, c, "2026년 11월 3일 14시요")
    m = say(api, c, "위병소요")
    assert q(m)["slot"] == "count"
    assert "얼마 동안" in q(m)["text"]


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
