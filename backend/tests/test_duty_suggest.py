"""의무 근거 문장 제안(2026-12-01): 군인복무기본법 제20~34조 원문을 그대로 옮긴다. 시행일을 지킨다."""
from __future__ import annotations

from app.dialogue import duty as D
from tests.test_dialogue_engine import _db


def test_absence_two_articles(api):
    s = D.suggest(_db(api), "복종의무위반(근무지이탈금지의무 위반)", "2026-11-03")
    assert s["text"] == ("군인의 지위 및 복무에 관한 기본법 제25조, 제29조에 따르면 군인은 직무를 수행할 때 상관의 직무상 명령에 복종하여야 하고, "
                         "상관의 허가 또는 정당한 사유 없이 직무를 이탈하여서는 아니 된다.")


def test_violence_and_sexual_item(api):
    assert "구타, 폭언, 가혹행위" in D.suggest(_db(api), "품위유지의무위반(폭행)", "2026-11-03")["text"]
    s = D.suggest(_db(api), "품위유지의무위반(성희롱)", "2026-11-03")["text"]
    assert s.endswith("제27조 제1항 제1호에 따르면 군인은 성희롱ㆍ성추행 및 성폭력 등의 행위를 하여서는 아니 된다.")


def test_drunk_driving_uses_road_traffic_act(api):
    """사용자 결정(2026-12-01): 음주운전은 도로교통법 제44조 제1항."""
    s = D.suggest(_db(api), "품위유지의무위반(음주운전)", "2026-11-03")
    assert s["text"] == "도로교통법 제44조(술에 취한 상태에서의 운전 금지) 제1항에 따라 누구든지 술에 취한 상태에서 자동차등을 운전하여서는 아니 된다."
    from app.retrieval import knowledge
    arts = knowledge.get_articles(_db(api), s["articles"])
    assert arts and "술에 취한 상태" in arts[0]["snippet"]


def test_effective_date_respected(api):
    assert D.suggest(_db(api), "법령준수의무위반", "2026-11-03") is None  # 제34조(헌법 및 국방 관계 법령 준수)는 2026. 12. 10. 시행
    s = D.suggest(_db(api), "법령준수의무위반", "2026-12-15")
    assert s and "「대한민국헌법」과 법령을 준수하며" in s["text"]


def test_no_match_no_suggestion(api):
    assert D.suggest(_db(api), "품위유지의무위반(기타)", "2026-11-03") is None


def test_step4_duty_question_offers_and_accepts(api):
    from app.dialogue import engine as E
    from tests.test_dialogue_engine import _case
    from tests.test_dialogue_script import run_steps_1_to_4  # noqa: F401
    from tests.test_dialogue_review import _new, say
    c = _new(api)
    say(api, c, "허가 없이 근무지를 이탈했어요")
    a = _case(api, c)["acts"][0]
    db = _db(api)
    E.A.apply_values(db, _case(api, c), [{"path": f"/acts/{a['id']}/charge_category", "value": "복종의무위반(근무지이탈금지의무 위반)"},
                                         {"path": f"/acts/{a['id']}/date_mode", "value": "exact"},
                                         {"path": f"/acts/{a['id']}/date_exact", "value": "2026-11-03"}], "t")
    from app.dialogue import plan
    q = plan.Question("duty", "x", None, a["id"])
    m = E._question_msg(db, _case(api, c), 4, q, None)
    assert "제25조, 제29조에 따르면" in m["payload"]["text"] and m["payload"]["sources"]
    st = E._state(db, c["id"], 4)
    st["started"] = True
    st["flags"] = []
    E._save(db, c["id"], 4, st)
    # 4단계 현재 질문을 duty로 만들기 위해 앞 질문 값을 채운다
    E.A.apply_values(db, _case(api, c), [{"path": "/case/allegation_change", "value": "none"},
                                         {"path": "/case/investigation_opinion", "value": "의견 없음"}], "t2")
    E.handle(db, _case(api, c), 4, "네, 그대로 해 주세요", lambda *a: [], None)
    assert _case(api, c)["acts"][0]["fields"]["duty_basis"]["value"].startswith("군인의 지위 및 복무에 관한 기본법 제25조, 제29조")
