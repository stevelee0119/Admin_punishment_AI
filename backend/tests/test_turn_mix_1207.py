"""한 말에 답과 다른 질문의 답·고쳐 말하기·이유가 섞인 꼴(2026-12-07, 개발 세트에서 찾은 일반 결함) — 한 턴씩 사건 전체를 전후 비교한다.

문장 목록이 아니라 꼴로 고친다(가상 문장, AI 없음).
- 갈림길 너머 질문: 건의(요구 → 확인서·집행 여건 / 불요구 → 사유·서면경고)처럼 다음 질문이 지금 답의 값에 달리면 선택지마다
  미리 보고(interpret.upcoming), 그 질문은 지금 답(또는 이미 정한 값)과 맞을 때만 주제어로 받는다(engine._cond_holds: 값이 정해지지 않았으면 그 갈림길 칸이 지금 질문의 칸일 때만).
- 이유 문장: 둘째 문장 뒤가 이유 끝맺음('…어서요')이고 주제어가 없으면, 이름표에 '사유·이유'가 든 곧 물을 질문 하나로.
- 고쳐 말하기 + 답: 고쳤다고 밝힌 말(옛 값·'…라고 했는데'·'모른다고 한')과 지금 질문의 답을 각각 읽는다.
아래 문장은 개발 세트(split=dev)의 문장이다(D015는 이 묶음에서 이름이 겹쳐 생긴 회귀를 고정한다).
"""
from __future__ import annotations

import pytest

from app.dialogue import engine as E
from app.dialogue import interpret as R
from app.dialogue import engine_slots
from app.dialogue import read_act
from app.dialogue import read_topic
from app.dialogue import targets
from tests.flow24 import EV, flow  # noqa: F401

_CASES = [
    # 회귀 고정: 행위 서술 뒤 쉼표 마디 전체가 동기('청소를 안 했다는 이유로') — 같은 이름의 정규식을 덮어써 목적어가 잘렸던 결함
    ("D015", "base", 1, "acts", 1, "2026년 11월 3일 21시 30분경 2생활관에서 피해자 A(후임 일병)의 뺨을 손바닥으로 2회 때렸는데, 청소를 안 했다는 이유로 그랬대요.",
     {"act/count": "1", "act1/content": "~", "act1/date_exact": "2026-11-03", "act1/date_mode": "exact", "act1/location": "*2생활관",
      "act1/specific": "~", "act1/target": "*피해자 A", "act1/time_text": "21:30", "act1/title": "~", "party/count": "1",
      "party1/alias": "*피해자 A", "party1/linked_act_ids": "~", "party1/relation": "피해자", "party1/known_context": "일등병",
      "act1/circumstance": "*청소"}),
    # 이유 문장
    ("D079", "notreq", 4, "decision", 1, "불요구로 건의하고요, 이유는 피해자 처벌불원서가 있어서예요",
     {"case/referral_decision": "not_required", "case/warning_planned": "no", "case/not_required_reason": "*처벌불원"}),
    ("G4-021", "base", 4, "decision", 1, "서면경고 없이 그냥 징계의결불요구로 건의할게요. 피해자 A와 원만히 화해했고 부대 지휘관도 선도를 원하고 있어서요.",
     {"case/referral_decision": "not_required", "case/warning_planned": "no", "case/not_required_reason": "*화해|선도"}),
    # 갈림길 너머 질문(요구 → 확인서·집행 여건)
    ("K4-029", "multi", 4, "decision", 1, "건의는 잠시만요. 확인서 쪽 먼저 말씀드리면 직무태만에 해당하고 형사처벌이나 변상은 없습니다.",
     {"case/violation_types": "[\"neglect\"]", "case/criminal_status": "없음"}),
    ("K4-030", "money", 4, "decision", 1, "징계의결요구로 건의합니다. 참고로 집행 여건은 지장 될 게 없습니다.",
     {"case/referral_decision": "request", "case/execution_check": "ok"}),
    ("G4-031", "money", 4, "decision", 1, "징계의결요구로 건의하고요, 확인서 항목은 부정청탁에 해당하고 받은 50만 원은 전액 반환 완료했습니다.",
     {"case/referral_decision": "request", "case/violation_types": "[\"solicitation\"]", "case/criminal_status": "*반환"}),
    # 고쳐 말하기 + 지금 답
    ("K3-004", "base", 3, "victim_prefs", 1, "피해자 A는 진술 희망, 일정이랑 결과도 다 안내받겠답니다. 참, 아까 모른다고 한 사건번호는 2026-45로 나왔어요.",
     {"party1/statement_intent": "yes", "party1/schedule_notice": "yes", "party1/result_notice": "yes", "case/official_number": "2026-45"}),
    ("K3-005", "base", 3, "victim_prefs", 1, "피해자 진술은 안 하겠답니다. 그리고 앞에서 장소를 2생활관이라고 했는데 제가 잘못 적었네요, 2생활관 앞 복도입니다. 고쳐 주세요.",
     {"party1/statement_intent": "no", "act1/location": "*2생활관|복도", "act1/content": "?", "act1/specific": "?", "act1/title": "?"}),
    ("G3-008", "base", 3, "victim_prefs", 1, "아까 사건 발생 시각을 21시 30분으로 적었는데 다시 확인해 보니 22시 15분이었어요. 그거 고쳐 주시고, 피해자는 권리 안내받았고 진술이랑 일정 안내, 결과 통보 전부 다 원하지 않는답니다.",
     {"act1/time_text": "22:15", "act1/content": "?", "act1/specific": "?", "act1/title": "?", "party1/rights_notified": "yes",
      "party1/statement_intent": "no", "party1/schedule_notice": "no", "party1/result_notice": "no"}),
    ("K4-049", "officer", 4, "violation", 1, "성희롱 해당, 형사처벌·변상은 없어요. 그리고 아까 건의를 징계의결요구라고 했는데 징계의결불요구(서면경고)로 바꿔 주세요.",
     {"case/violation_types": "[\"harassment\"]", "case/criminal_status": "없음", "case/referral_decision": "not_required", "case/warning_planned": "yes"}),
    ("G4-051", "multi", 4, "violation", 1, "아까 담당자 건의를 징계의결요구로 했는데 징계의결불요구(서면경고)로 바꿀게요. 그리고 확인서 비위 유형은 직무태만이고 형사나 변상은 없습니다.",
     {"case/referral_decision": "not_required", "case/warning_planned": "yes", "case/violation_types": "[\"neglect\"]", "case/criminal_status": "없음"}),
    ("G2-011", "officer", 2, "duty", 1, "기본법 제27조 제1항 제4호로 넣어 주시고요, 아까 비워 둔 사건 공문 번호가 방금 나왔는데 제2026-114호입니다.",
     {"act1/duty_basis": "*제27조 제1항 제4호", "case/official_number": "*2026-114"}),
]


@pytest.mark.parametrize("cid,variant,step,slot,nth,text,expect", _CASES, ids=[c[0] for c in _CASES])
def test_mixed_turn(flow, cid, variant, step, slot, nth, text, expect):  # noqa: F811
    t = flow.turn(variant, step, slot, text, nth)
    verdict, why = EV.judge(t.before, t.after, expect, text, slot)
    assert verdict == "ok", (cid, text, why, t.diff)


# ---- 갈림길: 지금 답과 어긋나는 쪽 질문에는 넣지 않는다 ----
def test_branch_question_against_answer_is_not_filled(flow):  # noqa: F811
    t = flow.turn("base", 4, "decision", "징계의결요구로 건의합니다. 사유는 피해가 커서요.")
    assert t.after.get("case/referral_decision") == "request", t.diff
    assert "case/not_required_reason" not in t.diff, t.diff  # 불요구 사유 질문은 요구로 답한 이 사건에서 묻지 않는다


def test_upcoming_tags_branch_questions(flow):  # noqa: F811
    """건의 질문 다음은 값에 따라 갈린다: 한쪽 갈래에서만 묻는 질문에는 ((칸, 그 값들), …)이 붙는다
    (계획상 확인서·집행 여건은 요구일 때만, 사유·서면경고는 불요구일 때만; 임무·근무자세는 8단계로 옮김 2026-12-13)."""
    cid, _asked = flow.at("base", 4, "decision")
    case = flow.case(cid)
    from app.dialogue import plan  # noqa: PLC0415
    st = {"flags": [], "asked_acts": []}
    cur = plan.next_question(case, 4, st)
    assert cur is not None and cur.slot == "decision", cur
    ups = {q.slot: getattr(q, "cond", "없음") for q in targets.upcoming(case, 4, st, cur, 8)}
    assert ups.get("not_required_reason") == (("/case/referral_decision", ("not_required",)),), ups
    assert "subject_duty" not in ups, ups  # 임무·근무자세는 8단계 경고장 질문(2026-12-13)
    assert ups.get("violation") == (("/case/referral_decision", ("request",)),), ups  # 계획상 요구일 때만 묻는다


def test_branch_question_without_decision_is_not_filled(flow):  # noqa: F811
    """건의를 정하기 전(달라진 점 질문)에 '이유는 …'이라고 해도 불요구 사유로 넣지 않는다(달라진 점의 답이다)."""
    t = flow.turn("base", 4, "change", "이유는 청소를 안 해서였습니다")
    assert "case/not_required_reason" not in t.diff, t.diff


def test_branch_questions_are_not_ai_targets(flow):  # noqa: F811
    """AI 해석기의 자리 목록은 예전 그대로(갈림길 너머 질문은 보이지 않는다)."""
    cid, _asked = flow.at("base", 4, "decision")
    case = flow.case(cid)
    from app.dialogue import plan  # noqa: PLC0415
    st = {"flags": [], "asked_acts": []}
    cur = plan.next_question(case, 4, st)
    keys = [t.key for t in targets.targets_for(case, 4, st, cur) if t.kind == "next"]
    assert not {"violation", "execution", "not_required_reason", "warning"} & set(keys), keys


# ---- 동기 마디(이름이 겹치지 않게: 이유로 끝나는 동기 마디 / 이유 끝맺음 문장은 다른 정규식) ----
@pytest.mark.parametrize("text,want", [
    ("21시 30분경 피해자 A의 뺨을 2회 때렸는데, 청소를 안 했다는 이유로 그랬대요", "청소를 안 했다는 이유로"),
    ("후임병을 때렸어요", None),
])
def test_reason_clause(text, want):
    assert read_act._reason_clause(text) == want  # noqa: SLF001


@pytest.mark.parametrize("text,ok", [
    ("피해자 처벌불원서가 있어서예요", True), ("부대 지휘관도 선도를 원하고 있어서요.", True), ("반성하고 있기 때문입니다", True),
    ("청소를 안 했다는 이유로", False), ("징계의결요구로 건의합니다", False),
])
def test_reason_sentence_shape(text, ok):
    assert bool(read_topic._REASON_SENT.search(text)) is ok  # noqa: SLF001


# ---- 2차(2026-12-07): 질문·보류·혼잣말·다른 칸 문장을 지금 칸 값으로 저장하지 않는다 / '모름'·'미정'은 모름으로 ----
_CASES2 = [
    ("K4-036", "notreq", 4, "not_required_reason", 1, "불요구 사유는 보통 몇 줄 정도로 쓰는지 예시 좀 보여 주세요", {}),
    ("K4-040", "notreq", 4, "not_required_reason", 1, "사유는 좀 이따 쓰고 집행 여건 먼저요. 1월 초에 전역이라 처분 집행이 빠듯합니다.", {}),
    ("K2-028", "money", 2, "duty", 1, "청렴의무라... 상사쯤 되신 분이 왜 그러셨을까요 참", {}),
    ("K3-045", "money", 3, "materials", 1, "납품업체 직원 진술서 하나만 넣겠습니다. 그리고 사건번호 2026-52로 부여받았어요.",
     {"material/count": "1", "material1/name": "*납품업체|진술서", "case/official_number": "?"}),
    ("G4-026", "officer", 4, "decision", 1, "징계의결요구로 올릴지 서면경고 불요구로 올릴지 지휘관 사전 의중을 아직 못 여쭤봐서 미정입니다.",
     {"case/referral_decision": "<모름>"}),
    ("G4-067", "officer", 4, "confirm_snapshot", 1,
     "잠깐만요, 확정하기 전에 하나만 고칠게요. 방금 집행에 지장 없다고 했는데 확인해 보니 2026년 12월 21일부터 24일까지 연가가 잡혀 있습니다.",
     {"case/execution_check": "issue", "case/leave_note|case/schedule_note": "*연가"}),
    ("K3-059", "money", 3, "material_dates", 1, "진술서는 2026년 11월 3일에 작성됐고, 계좌 거래 내역은 2026년 11월 10일에 은행에서 발급받은 거예요",
     {"material1/made_date": "2026-11-03", "material2/made_date": "2026-11-10"}),
]


@pytest.mark.parametrize("cid,variant,step,slot,nth,text,expect", _CASES2, ids=[c[0] for c in _CASES2])
def test_mixed_turn_2(flow, cid, variant, step, slot, nth, text, expect):  # noqa: F811
    t = flow.turn(variant, step, slot, text, nth)
    verdict, why = EV.judge(t.before, t.after, expect, text, slot)
    assert verdict == "ok", (cid, text, why, t.diff)


def test_confirm_not_taken_after_fix(flow):  # noqa: F811
    """'확정하기 전에 하나만 고칠게요 …': 고친 값만 넣고 확정으로 받지 않는다(확정 질문은 2026-12-13부터 묻지 않음 — 단계가 끝난 자리)."""
    t = flow.turn("officer", 4, "confirm_snapshot",
                  "잠깐만요, 확정하기 전에 하나만 고칠게요. 방금 집행에 지장 없다고 했는데 확인해 보니 2026년 12월 21일부터 24일까지 연가가 잡혀 있습니다.")
    assert t.diff.get("case/execution_check") == "issue", t.diff
    assert not any(k.startswith("allegation_snapshot") for k in t.diff), t.diff


def test_deferred_other_topic_is_not_hold(flow):  # noqa: F811
    """미룬 주제어가 지금 질문의 것이 아니면 보류가 아니다: '피해자는 나중에 진술하고 싶대요'는 피해자 의사 답."""
    t = flow.turn("base", 3, "victim_prefs", "피해자는 나중에 진술하고 싶대요")
    assert t.diff, t.diff


@pytest.mark.parametrize("text,topic", [
    ("사유는 좀 이따 쓰고 집행 여건 먼저요.", "사유"), ("건명은 나중에 정하고 의무 조항은 1번이요", "건명"),
    ("작성일은 나중에 확인하고 알려 드릴게요", "작성일"),
    ("사유는 피해자와 합의하고 재발 방지를 서약한 점입니다.", None), ("피해자는 나중에 진술하고 싶대요", None),
])
def test_deferred_topic_shape(text, topic):
    from app.dialogue import shape as SH  # noqa: PLC0415
    assert SH.deferred_topic(text) == topic


@pytest.mark.parametrize("text,ok", [("청렴의무라...", True), ("2번인가…", True), ("그게 맞으려나...", True),
                                     ("1번이요...", False), ("청렴의무요", False), ("없어요...", False)])
def test_trails_off_shape(text, ok):
    from app.dialogue import shape as SH  # noqa: PLC0415
    assert SH.trails_off(text) is ok


@pytest.mark.parametrize("text,ok", [
    ("불요구 사유는 보통 몇 줄 정도로 쓰는지 예시 좀 보여 주세요", True), ("예시 보여 줘", True), ("하나 여쭤볼게요", True),
    ("여쭤봐도 될까요", True), ("결과 알려 주세요", True),
    ("지휘관 사전 의중을 아직 못 여쭤봐서 미정입니다.", False), ("대대장님께 여쭤봤는데 요구래요", False),
    ("인사과장님께 여쭤보고 올게요", False), ("CCTV를 보여 줬어요", False), ("결과는 알려 달라고 하셨어요", False),
    ("위병소 근무자에게 보여 주고 나갔어요", False), ("예시 보여 주실 수 있나요", True),
])
def test_asking_shape(text, ok):
    from app.dialogue import intent as I  # noqa: PLC0415
    assert bool(I._ASKING.search(text)) is ok  # noqa: SLF001


@pytest.mark.parametrize("text,ok", [
    ("그리고 사건번호 2026-52로 부여받았어요.", True), ("참고로 조사는 어제 끝났어요", True),
    ("납품업체 직원 진술서 하나만 넣겠습니다.", False), ("CCTV 영상도 있어요", False), ("그리고 피해자 휴대폰 메시지 캡처도 넣을게요", False),
    ("당직사관 근무상황보고서 하나만 올릴 예정입니다.", False), ("카카오톡 대화 내용이요", False),
])
def test_not_material_sentence(text, ok):
    assert engine_slots._not_material_sentence(text) is ok  # noqa: SLF001


# ---- 프로그램의 질문·선택지 글을 되풀이한 구절 속 낱말은 새 사실이 아니다(AI 판정 뒤 코드 검사, 2026-12-07) ----
# K2-033(개발 세트): 건명 질문의 보기 '품위유지의무위반(영내 폭행·가혹행위)'를 되풀이하며 설명을 부탁한 말에서
# AI가 '영내'를 장소로 골랐고(intent edit), 판정 규칙이 '새 정보 → 입력'으로 행위 장소를 '영내'로 바꿨다.
_CHARGE_Q = ("이 일의 징계건명을 정해 볼게요. 어울리는 유형을 골라 봤어요. 결정은 직접 해 주세요. "
             "1. 품위유지의무위반(영내 폭행·가혹행위) — 부대 안이나 군인 사이에서 폭행·가혹행위를 한 일이에요. / "
             "2. 품위유지의무위반(그 밖의 비행사실) — 사람을 때리는 등 유형력을 쓴 일이에요.")
_K2_033 = "영내 폭행·가혹행위 건명으로 하면 강화된 양정기준이 적용된다는데 그게 뭔지 설명해 주세요."


@pytest.mark.parametrize("quote,text,ok", [
    ("영내", _K2_033, True),
    ("폭행", "그 밖의 비행사실이랑 폭행·가혹행위는 뭐가 달라요", True),
    # 질문 글에 같은 낱말이 있어도 사용자 말에서 다른 구절로 쓰였으면 되풀이가 아니다
    ("영내", "영내에서 있었던 일인데 그래도 1번인가요", False),
    ("3생활관", "3생활관에서 때렸는데 이것도 영내 폭행인가요", False),
    ("영내", "영내", False),  # 한 낱말뿐인 말은 구절이 아니다
])
def test_echoed_words(quote, text, ok):
    from app.dialogue import intent as I  # noqa: PLC0415
    assert I.echoed(quote, text, _CHARGE_Q) is ok


def test_decide_skips_echoed_values():
    from app.dialogue import intent as I  # noqa: PLC0415
    r = I.Route("edit", "장소", "영내", [("장소", "영내")], ["양정기준"])
    assert I.decide(r, [], _K2_033, ["장소"], _CHARGE_Q).kind == "question"
    r2 = I.Route("edit", "장소", "3생활관", [("장소", "3생활관")])
    d = I.decide(r2, [], "3생활관에서 때렸는데 이것도 영내 폭행인가요", ["장소"], _CHARGE_Q)
    assert (d.kind, d.field, d.quote) == ("edit", "장소", "3생활관")  # 새 사실은 예전처럼 그 항목에(12-03 사용자 결정)


def _routed_turn(flow, text, route, at=("base", 2, "charge")):  # noqa: F811
    from app.dialogue import intent as I  # noqa: PLC0415
    from tests.test_dialogue_review import fake_extractor  # noqa: PLC0415
    cid, _asked = flow.at(*at)
    before = EV.flatten(flow.case(cid))
    calls = []

    def router(t, question, step, fields):
        calls.append(question)
        return I.Route(*route)
    db = flow.api.c.app.state.da.require(flow.api.session).db
    E.handle(db, flow.case(cid), at[1], text, fake_extractor, None, router=router)
    after = EV.flatten(flow.case(cid))
    return calls, {k: v for k, v in after.items() if before.get(k) != v and not k.endswith("_at")}


def test_echoed_option_word_does_not_change_case(flow):  # noqa: F811
    calls, diff = _routed_turn(flow, _K2_033, ("edit", "장소", "영내", [("장소", "영내")], ["양정기준"]))
    assert calls, "AI 판정까지 가야 한다"
    assert "act1/location" not in diff, diff


def test_new_fact_in_question_is_still_stored(flow):  # noqa: F811
    """질문 꼴이어도 보기 글에 없는 새 사실은 예전처럼 그 항목에 넣는다(2026-12-03 사용자 결정 '입력되지 않은 정보 → 그 항목')."""
    calls, diff = _routed_turn(flow, "3생활관에서 때렸으니 영내 폭행 기준도 설명해 주세요", ("edit", "장소", "3생활관", [("장소", "3생활관")]))
    assert calls and diff.get("act1/location") == "3생활관", diff


# ---- 안긴 물음('…인지 알고 싶다') 속 낱말은 주장한 사실이 아니다 / AI가 고른 값은 그 항목의 꼴이어야 한다(2026-12-07) ----
# G3-028·G2-039(개발 세트): 묻는 말인데 AI가 '구두'(신청 방법)·'어깨동무 신체 접촉 건'(소속)을 골라 저장했다.
_G3_028 = "피해자가 구두로 중대장한테 말한 것도 개최일시 안내 신청 방법으로 인정되는지 알고 싶습니다"
_G2_039 = "어깨동무 신체 접촉 건인데 왜 보기에 청렴의무위반(기타)가 같이 뜨는지 이유를 좀 알고 싶네요"


@pytest.mark.parametrize("quote,text,ok", [
    ("구두", _G3_028, True),
    ("일병", "피해자가 일병인지 알고 싶어요", True),
    ("3생활관", "3생활관에서 있었던 일도 영내 폭행인지 궁금합니다", True),
    # 안긴 물음 밖(앞 마디)에서 말한 사실은 주장이다
    ("일병", "피해자가 일병인데 진술권이 있는지 궁금해요", False),
    ("구두", "피해자가 구두로 말했는데 그것도 인정되는지 알고 싶습니다", False),
    ("구두", "피해자가 구두로 신청했어요", False),
    ("어깨동무 신체 접촉 건", _G2_039, False),
])
def test_embedded_question_words(quote, text, ok):
    from app.dialogue import intent as I  # noqa: PLC0415
    assert I.embedded_only(quote, text) is ok


def test_decide_skips_embedded_values():
    from app.dialogue import intent as I  # noqa: PLC0415
    r = I.Route("edit", "", "", [("방법", "구두")], ["신청", "방법"])
    assert I.decide(r, [], _G3_028, ["장소"]).kind == "question"


@pytest.mark.parametrize("morph", [True, False])
def test_embedded_question_does_not_change_case(flow, monkeypatch, morph):  # noqa: F811
    """묻는 마디 하나뿐인 말: 형태소 판정(2026-12-25)이 있으면 규칙이 AI 없이 질문으로 답하고, 없으면 AI 판정 뒤 코드 검사가 막는다.
    어느 쪽도 사건 정보를 바꾸지 않는다."""
    from app.dialogue import morph as MO  # noqa: PLC0415
    if not morph:
        monkeypatch.setattr(MO, "_OFF", True)
    calls, diff = _routed_turn(flow, _G3_028, ("edit", "", "", [("방법", "구두")], ["신청", "방법", "구두"]), ("base", 3, "victim_request"))
    assert bool(calls) is (not morph), "분석기가 없으면 AI 판정까지 가야 한다"
    assert not any(k.endswith("schedule_request_method") for k in diff), diff


@pytest.mark.parametrize("route", [
    ("edit", "소속", "어깨동무 신체 접촉 건", [("소속", "어깨동무 신체 접촉 건")], ["청렴의무위반(기타)"]),
    ("edit", "계급", "신체 접촉", [("계급", "신체 접촉")], []),
])
def test_routed_value_must_fit_field(flow, route):  # noqa: F811
    calls, diff = _routed_turn(flow, _G2_039, route, ("officer", 2, "charge"))
    assert calls, "AI 판정까지 가야 한다"
    assert not any(k.startswith("subject/") for k in diff), diff


def test_routed_value_that_fits_is_stored(flow):  # noqa: F811
    calls, diff = _routed_turn(flow, "3중대 소속인데 이 건명이 왜 보기에 나오는지 설명해 주세요",
                               ("edit", "소속", "3중대", [("소속", "3중대")]))
    assert calls and diff.get("subject/unit") == "3중대", diff
