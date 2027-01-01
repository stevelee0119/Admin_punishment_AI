"""한 말에 여러 답이 섞인 꼴(2026-12-07, 개발 세트에서 찾은 일반 결함) — 한 턴씩 사건 전체를 전후 비교한다.

문장 목록이 아니라 꼴로 고친다(가상 문장, AI 없음).
- 마디 단위 주제어: 쉼표 뒤 마디가 주제어로 시작하면 그 마디를 따로 본다('…없고요, 건의는 …'). 목록의 쉼표는 나누지 않는다.
- 주제어 꼴: '○○은·는·도', '○○부터·먼저 말하면', '○○도 미리 말씀드리면'. 뜻이 가벼운 중심어('항목·쪽')는 앞 낱말로 견준다.
- 일을 가리키는 말: 일이 둘 이상인 사건에서 '두 번째 (도박) 건은 …', '도박 건부터 말하면 …'은 그 일의 같은 질문의 답이다.
  지금 묻는 일에 넣지 않는다. 그 일의 질문이 곧 오지 않거나 나중에 답하겠다는 말이면 넣지 않는다.
"""
from __future__ import annotations

import pytest

from app.dialogue import read_common
from app.dialogue import read_topic
from tests.flow24 import flow  # noqa: F401


def _charges(t) -> dict:
    return {k: v for k, v in t.diff.items() if k.endswith("/charge_category")}


# ---- 일을 가리키는 말: 그 일의 같은 질문으로 ----
@pytest.mark.parametrize("text,want", [
    ("첫 번째는 1번, 두 번째 도박 건은 품위유지의무위반(그 밖의 비행사실)로 해 주세요.",
     {"act1/charge_category": "근무지이탈금지의무위반", "act2/charge_category": "품위유지의무위반(그 밖의 비행사실)"}),
    ("첫 번째 위병소 건은 근무지이탈금지의무위반으로 하고, 두 번째 도박 건 건명도 바로 법령준수의무위반으로 같이 정할게요.",
     {"act1/charge_category": "근무지이탈금지의무위반", "act2/charge_category": "법령준수의무위반"}),
    # 다른 일만 말했다: 지금 일(첫째)에는 넣지 않고 다시 묻는다
    ("두 번째 온라인 도박 한 건은 품위유지의무위반(그 밖의 비행사실)로 넣겠습니다.",
     {"act2/charge_category": "품위유지의무위반(그 밖의 비행사실)"}),
    ("도박 건부터 말하면 그건 법령준수의무위반으로 갈 겁니다. 근무지 이탈 건은 좀 더 볼게요.",
     {"act2/charge_category": "법령준수의무위반"}),
])
def test_named_act_goes_to_that_act(flow, text, want):  # noqa: F811
    t = flow.turn("multi", 2, "charge", text)
    assert _charges(t) == want, (text, t.diff)


def test_option_ordinal_is_not_an_act(flow):  # noqa: F811
    t = flow.turn("multi", 2, "charge", "두 번째 걸로 할게요")
    assert "act2/charge_category" not in t.diff, t.diff  # 추천 목록의 번호다: 둘째 일이 아니다


def test_other_act_deferred_is_not_stored(flow):  # noqa: F811
    t = flow.turn("multi", 2, "duty", "일단 제21조로 해 주세요. 두 번째 일은 그 질문 나올 때 답할게요.")
    assert "제21조" in (t.after.get("act1/duty_basis") or ""), t.diff
    assert "act2/duty_basis" not in t.diff, t.diff


def test_single_act_case_is_unchanged(flow):  # noqa: F811
    t = flow.turn("base", 2, "charge", "1번이요")
    assert t.diff.get("act1/charge_category") == "품위유지의무위반(영내 폭행·가혹행위)", t.diff


# ---- 마디 단위 주제어 ----
@pytest.mark.parametrize("variant,step,slot,text,want", [
    ("base", 4, "change", "달라진 건 없고요, 건의는 징계의결요구로 올릴 생각입니다.",
     {"case/allegation_change": "none", "case/referral_decision": "request"}),
    ("base", 4, "change", "처음 파악한 내용 그대로 달라진 점은 없고요, 담당자 의견은 징계의결요구로 건의하겠습니다.",
     {"case/allegation_change": "none", "case/referral_decision": "request"}),
    ("base", 2, "duty", "의무 근거는 1번 제26조로 하고요, 징계건명도 어차피 영내 폭행이니까 품위유지의무위반(영내 폭행·가혹행위)로 바로 잡아 주세요.",
     {"act1/charge_category": "품위유지의무위반(영내 폭행·가혹행위)"}),
])
def test_clause_topic(flow, variant, step, slot, text, want):  # noqa: F811
    t = flow.turn(variant, step, slot, text)
    for k, v in want.items():
        assert t.after.get(k) == v, (k, text, t.diff)


@pytest.mark.parametrize("text", [
    "건명부터 말하면 품위유지의무위반(영내 폭행·가혹행위)로 올릴 겁니다. 조항은 좀 더 보고요.",
    "1번이요. 건명도 미리 말씀드리면 품위유지의무위반(영내 폭행·가혹행위)로 갈 겁니다.",
])
def test_topic_by_order_phrase(flow, text):  # noqa: F811
    t = flow.turn("base", 2, "duty", text)
    assert t.after.get("act1/charge_category") == "품위유지의무위반(영내 폭행·가혹행위)", (text, t.diff)


@pytest.mark.parametrize("text,parts", [
    ("의무 근거는 1번으로 하고요, 징계건명도 2번이요", 2),
    ("피해자 A 진술서, 목격자 진술서요", 1),            # 목록의 쉼표는 나누지 않는다
    ("진술서, 진료기록, 근무일지 세 가지예요", 1),
    ("달라진 건 없고요, 건의는 요구로 할게요. 집행 여건은 없어요.", 3),
])
def test_topic_clauses_shape(text, parts):
    assert len(read_topic._topic_clauses(text)) == parts, read_topic._topic_clauses(text)  # noqa: SLF001


@pytest.mark.parametrize("text,ok", [
    ("확인서 항목은 부정청탁에 해당", "확인서"), ("확인서 쪽 먼저 말씀드리면 직무태만", "확인서"),
    ("건명부터 말하면 품위", "건명"), ("건명도 미리 말씀드리면 품위", "건명"), ("참고로 집행 여건은 지장 없어요", "집행 여건"),
])
def test_topic_forms(text, ok):
    m = read_common._TOPIC.match(text)  # noqa: SLF001
    assert m and m.group("topic").strip().startswith(ok), (text, m and m.group("topic"))
