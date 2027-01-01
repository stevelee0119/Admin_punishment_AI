"""2026-12-06 사용자 점검 반영(2). 가상 자료만.
- 4단계 징계사실조사결과보고 '증거요지': 증거가 1건이면 글머리 줄도 1개(서식의 두 번째 빈 글머리 줄을 남기지 않음), 증거 수만큼 글머리.
"""
from __future__ import annotations

import io
import re
import zipfile

from app.documents import service as S
from app.dialogue import read_base
from app.dialogue import read_change
from app.documents import common
from app.dialogue import late_members
from app.documents import templates
from app.documents import versions
from tests.test_b2 import _add, _case_with_act, _patch
from tests.test_dialogue_engine import _case, _db

BULLET = ""


def _evidence_lines(api, c):
    ctx = versions._with_context(_db(api), _case(api, c))
    T = templates.CATALOG["D09"]
    vals, _ = T.build_values(ctx)
    x = zipfile.ZipFile(io.BytesIO(versions._render(T, vals))).read("Contents/section0.xml").decode()
    paras = ["".join(re.findall(r"<hp:t>([^<]*)</hp:t>", p)) for p in re.findall(r"<hp:p [^>]*>.*?</hp:p>", x, re.S)]
    i = next(k for k, p in enumerate(paras) if "증거요지" in p)
    j = next(k for k, p in enumerate(paras) if "정상자료" in p)
    return [p for p in paras[i + 1:j] if BULLET in p]


def test_one_evidence_one_bullet(api):
    _, c = _case_with_act(api)
    mid, c = _add(api, c, "material")
    c = _patch(api, c, [{"path": f"/materials/{mid}/name", "value": "피해자 김00 진술서"},
                        {"path": f"/materials/{mid}/made_date", "value": "2026-12-01"}])
    lines = _evidence_lines(api, c)
    assert len(lines) == 1 and lines[0].strip() == f"{BULLET} 피해자 김00 진술서(2026. 12. 1.)"


def test_three_evidence_three_bullets(api):
    _, c = _case_with_act(api)
    for name in ("피해자 김00 진술서", "목격자 이00 진술서", "CCTV 영상 캡처"):
        mid, c = _add(api, c, "material")
        c = _patch(api, c, [{"path": f"/materials/{mid}/name", "value": name}])
    lines = _evidence_lines(api, c)
    assert [x.strip() for x in lines] == [f"{BULLET} 피해자 김00 진술서", f"{BULLET} 목격자 이00 진술서", f"{BULLET} CCTV 영상 캡처"]


def _act(pos, specific, loc):
    return {"id": f"a{pos}", "position": pos, "fields": {"specific": {"value": specific, "knowledge_state": "known"},
                                                         "location": {"value": loc, "knowledge_state": "known"}}}


def test_place_change_sentence_reads_location():
    """4단계 '달라진 점': '…한 장소가 인사기획과 앞 복도였대' → 그 일의 장소를 바꾼다(사용자 점검 문장)."""
    case = {"acts": [_act(1, "피해자 A에게 합의를 해달라고 요구했어", "인사참모부 회의실")]}
    got = read_change._place_change(case, "피해자에게 합의서를 사용해달라고 한 장소가 인사기획과 앞 복도였대.", None)
    assert [(i["path"], i["value"]) for i in got] == [("/acts/a1/location", "인사기획과 앞 복도")]
    # 일이 여럿이면 말 속 낱말이 든 일 하나만
    case["acts"].append(_act(2, "부소대장에게 돈을 빌려 도박을 했어", "생활관"))
    got = read_change._place_change(case, "도박을 한 장소가 사실은 행정반이었어.", None)
    assert [(i["path"], i["value"]) for i in got] == [("/acts/a2/location", "행정반")]
    assert read_change._place_change(case, "장소가 화장실이었어.", None) == []  # 어느 일인지 모르면 짐작하지 않음
    assert read_change._place_change(case, "두 번째 일 장소가 화장실이었어.", 2)[0]["value"] == "화장실"


def test_place_change_in_step4_dialogue(api):
    from tests.test_feedback_1205 import _step1, _talk
    from tests.test_dialogue_script import _advance
    from app.services import allegation as AL
    c, _ = _step1(api)
    _talk(api, c, 1, ["없어", "없어", "없어"])
    _advance(api, c)
    _talk(api, c, 2, [])
    _talk(api, c, 2, ["1", "1", "1", "1"])
    _advance(api, c)
    _talk(api, c, 3, [])
    _talk(api, c, 3, ["없어"])
    _advance(api, c)
    _talk(api, c, 4, ["부소대장에게 돈을 빌린 장소가 행정반 앞 복도였대."])
    cs = _case(api, c)
    assert cs["acts"][1]["fields"]["location"]["value"] == "행정반 앞 복도"
    assert "행정반 앞 복도에서" in AL.compose_act(cs, cs["acts"][1])


def test_committee_from_unit_settings_not_staff_title(api):
    """2026-12-06 사용자 결정: 위원회 이름·문서 하단 부대 이름은 설정 › 부대 정보의 부대명 기준('참모차장' → '참모차 징계위원회' 오류)."""
    from app.dialogue import late
    assert common.command_unit("참모차장") is None and common.command_unit("인사처장") is None and common.command_unit("정보본부장") == "정보본부"
    assert late.committee_of("참모차장") is None
    assert late.committee_of("참모차장", "육군본부") == "육군본부 징계위원회"
    assert late.committee_of("3대대장") == "3대대 징계위원회"  # 부대명이 없으면 지휘관 직위에서(예전 그대로)
    assert late.auto_committee("참모차 징계위원회", "참모차장", "육군본부")
    from tests.test_dialogue_feedback_1202 import _s5, _say5, cfv
    r = api.patch("/v1/settings", {"values": {"unit.name": "육군본부"}})
    assert r.status_code == 200, r.text
    c, _ = _s5(api)
    _say5(api, c, "참모차장이 징계권자입니다")
    assert (cfv(api, c, "committee_name"), cfv(api, c, "authority_title")) == ("육군본부 징계위원회", "참모차장")
    # 설정에 징계권자도 있으면 묻지 않고 부대명으로
    r = api.patch("/v1/settings", {"values": {"authority.title": "참모차장"}})
    c, _ = _s5(api)
    assert cfv(api, c, "committee_name") == "육군본부 징계위원회"
    # 예전 규칙으로 저장된 '참모차 징계위원회'는 5단계 시작 때 고친다
    from tests.test_b2 import _patch
    c2 = _patch(api, _case(api, c), [{"path": "/case/committee_name", "value": "참모차 징계위원회"}])
    from app.dialogue import engine as E
    E.start_step(_db(api), _case(api, c2), 5, None)
    assert cfv(api, c2, "committee_name") == "육군본부 징계위원회"


def test_report_bottom_unit_uses_settings(api):
    _, c = _case_with_act(api)
    api.patch("/v1/settings", {"values": {"unit.name": "육군본부", "authority.title": "참모차장"}})
    ctx = versions._with_context(_db(api), _case(api, c))
    _p, fields, _m = templates.ROLES[templates.CATALOG["D09"].role](ctx)
    assert fields["authority_unit"] == "육군본부"


def _sexual_with_victim(api, specific):
    from tests.test_dialogue_s5_10 import start
    c = _case(api, {"id": _patch_new_sexual(api, specific)})
    return start(api, 6, c)


def _patch_new_sexual(api, specific):
    from tests.conftest import new_case
    c = new_case(api)
    act, c = _add(api, c, "act")
    _patch(api, c, [{"path": f"/acts/{act}/charge_category", "value": "품위유지의무위반(성폭력등)"},
                    {"path": f"/acts/{act}/specific", "value": specific}])
    return c["id"]


ACT_F = "회식을 하다가 같은 과에 근무하는 여성 주무관 피해자 A에게 어깨 동무를 하였다."


def test_gender_short_warns_unlawful_composition(api):
    """징계령 제5조③: 피해자(여성)와 같은 성별 위원 3분의 1 미만 → 위법 소지·추가 임명 또는 사전 승인 안내(사용자 점검 문장)."""
    from tests.test_dialogue_s5_10 import say
    from tests.test_dialogue_s5_10_gaps import MEMBERS
    c = _sexual_with_victim(api, ACT_F)
    say(api, c, MEMBERS, 6)
    m = say(api, c, "모두 남성이에요", 6)
    n = [x for x in m if x["type"] == "notice" and "3분의 1" in x["payload"].get("text", "")]
    assert len(n) == 1
    p = n[0]["payload"]
    assert p["level"] == "warning" and p.get("procedural") and "위법 소지" in p["text"] and "사전 승인" in p["text"]
    assert "피해자(여성)" in p["text"] and any(s["id"] == "DEC_MDD:제5조" for s in p["sources"])


def test_gender_enough_is_info(api):
    from tests.test_dialogue_s5_10 import say
    from tests.test_dialogue_s5_10_gaps import MEMBERS
    from app.dialogue import late
    c = _sexual_with_victim(api, ACT_F)
    say(api, c, MEMBERS, 6)
    m = say(api, c, "인사과장과 군수과장이 여성이고 나머지는 남성이에요", 6)  # 5명 중 2명(3분의 1 이상)
    n = [x for x in m if x["type"] == "notice" and "3분의 1" in x["payload"].get("text", "")]
    assert len(n) == 1 and n[0]["payload"]["level"] == "info" and "전체 5명 중 2명" in n[0]["payload"]["text"] and "위법" not in n[0]["payload"]["text"]
    assert late_members.victim_gender({"acts": [{"fields": {"specific": {"value": "피해자 A에게"}}}]}) is None  # 성별을 짐작하지 않음


STATEMENT = ("친하다고 생각해서 어깨동무를 했을 뿐 성적 의도는 없었고, 피해자에게 진심으로 사과하여 용서를 받았으며, 진심어린 사과를 받아들이는 것 같아 "
             "합의서를 요청하였을 뿐 괴롭히려고 한 행동은 아니지만 피해자가 괴로웠다면 진심으로 사죄한다고 진술함.")


def test_statement_with_conditional_clause_is_record_not_question(api):
    """의결서 진술란 답 속 '괴로웠다면'(가정 끝맺음)을 가정 질문으로 보던 오류(2026-12-06 사용자 점검 문장)."""
    from tests.test_dialogue_s5_10 import MEMBERS, cf, q, say, start
    assert read_base._split_question(STATEMENT)[0] is None
    assert read_base._split_question("통지서를 늦게 받았다면 위원회를 연기해야 하나")[0]  # 가정 질문은 그대로 질문
    c = start(api, 6)
    for t in (MEMBERS, "해당 없어요", "2026년 12월 10일 14시에 열렸어요", "본인이 출석했고 변호인은 없었어요", "모두 인정했어."):
        m = say(api, c, t, 6)
    assert q(m)["slot"] == "record"
    m = say(api, c, STATEMENT, 6)
    assert not any(x["type"] in ("answer", "answer_highlight") for x in m)
    v = cf(api, c, "main_qa")["value"]
    assert "어깨동무를 했을 뿐" in v and v.endswith("진술함.")


def test_reduce_advice_lists_decree_articles_only():
    """7단계 '징계 감경 및 유예': 훈령 제45·46조는 징계령 제20·21조와 같은 내용이라 징계령만(2026-12-06 사용자 요청)."""
    from app.services import advice as ADV
    a = next(x for x in ADV.ADVICE if x.id == "a07_reduce")
    assert a.source_ids == ("DEC_MDD:제20조", "DEC_MDD:제21조")


def test_disposition_date_in_top_right(api):
    """8단계 처분일 '2026년 12월 5일' → 징계처분서 우측 상단 날짜란(2026-12-06 사용자 요청)."""
    _, c = _case_with_act(api)
    c = _patch(api, c, [{"path": "/case/disposition_date", "value": "2026-12-05"}])
    ctx = versions._with_context(_db(api), _case(api, c))
    T = templates.CATALOG["D21"]
    vals, _ = T.build_values(ctx)
    x = zipfile.ZipFile(io.BytesIO(versions._render(T, vals))).read("Contents/section0.xml").decode()
    line = next(p for p in re.findall(r"<hp:t>([^<]*)</hp:t>", x) if "제" in p and "호" in p and "2026" in p)
    assert line.rstrip().endswith("2026. 12. 5.") and ".        .         ." not in x
