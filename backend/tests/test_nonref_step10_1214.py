"""징계의결불요구 경로도 10단계 결과 정리를 거친다(2026-12-14 사용자 결정·요청). 가상 자료만.

- 불요구: 4 → 10단계(5~9단계 해당 없음), 서면경고: 6·9단계 건너뜀, 철회하면 8단계도 건너뜀. 4·7·8단계 종결(보관)도 그대로.
- 징계권자 결정 반영 알림에 내부 값('warning')을 보이지 않는다. '서면경고 후 철회'라고 말하면 철회도 함께 적는다.
- 10단계 징계사건기록(D38)을 불요구 사건도 만들고, 의결 칸은 빠진 값으로 알리지 않으며 비고 앞에 징계권자 결정을 적는다.
- 기한·확인사항: '징계의결요구일' 칸은 '다음' 대신 '종결(불요구)'·'불요구(서면경고)', 서면경고는 '처분서 교부'에 수여일 + '(서면경고)'.
"""
from __future__ import annotations

from app.documents import service as S
from app.documents.catalog_c import case_record
from app.services import reminders
from app.documents import versions
from tests.test_b2 import _patch
from tests.test_c import _advance
from tests.test_dialogue_engine import _case, _db
from tests.test_dialogue_s5_10 import say
from tests.test_warning_path_1213 import _docs, _to_step4


def _row(api, c):
    return next(r for r in reminders.overview(_db(api))["rows"] if r["id"] == c["id"])


def _cell(row, key):
    return next(x for x in row["cells"] if x["key"] == key)


def test_plain_nonref_goes_from_step4_to_step10(api):
    _act, c = _to_step4(api, warning="no")
    row = _row(api, c)
    assert _cell(row, "referral") == {"key": "referral", "step": 5, "value": None, "state": "route", "label": "종결(불요구)"}
    assert not _cell(row, "referral").get("next")
    assert [x["key"] for x in row["cells"] if x["state"] == "na"] == ["attend", "notice", "victim", "hearing", "action", "delivered", "order"]
    assert _cell(row, "report").get("next") is True  # 다음 할 일은 결과보고
    r, c = _advance(api, c, "가상 시험")
    assert r.status_code == 200, r.text
    assert c["current_step"] == 10 and r.json()["data"]["skipped_steps"] == [5, 6, 7, 8, 9]
    d = _docs(api, c, 10)["D38"]
    assert d["available"] is True
    _pv, vals, missing = case_record(versions._with_context(_db(api), _case(api, c)))
    labels = {m["label"] for m in missing}
    assert not labels & {"의결요구일", "의결 결과", "징계권자 조치 일자"}, labels
    assert vals["note"].startswith("징계의결불요구")


def test_warning_path_reaches_step10_with_record_and_reminders(api):
    _act, c = _to_step4(api)
    assert _cell(_row(api, c), "referral")["label"] == "불요구(서면경고)"
    c = _patch(api, c, [{"path": "/case/prenotice_date", "value": "2026-12-10"}, {"path": "/case/opinion_deadline", "value": "2026-12-21"},
                        {"path": "/case/warning_decision", "value": "keep"}, {"path": "/case/warning_decision_date", "value": "2026-12-22"},
                        {"path": "/case/warning_date", "value": "2026-12-23"}])
    row = _row(api, c)
    assert _cell(row, "action")["value"] == "2026-12-22" and _cell(row, "action")["sub"] == "(서면경고 유지)"
    assert _cell(row, "delivered") == {"key": "delivered", "step": 8, "value": "2026-12-23", "state": "done", "sub": "(서면경고)"}
    assert _cell(row, "order")["state"] == "na" and _cell(row, "report").get("next")
    _pv, vals, _m = case_record(versions._with_context(_db(api), _case(api, c)))
    assert vals["action"] == "서면경고" and vals["action_date"] == "2026. 12. 22."
    assert vals["note"].startswith("징계의결불요구(서면경고)")


def test_withdrawn_reminder_and_record(api):
    _act, c = _to_step4(api)
    c = _patch(api, c, [{"path": "/case/warning_decision", "value": "withdraw"}, {"path": "/case/warning_decision_date", "value": "2026-12-22"}])
    row = _row(api, c)
    assert _cell(row, "action")["sub"] == "(서면경고 철회)" and _cell(row, "delivered")["state"] == "na"
    _pv, vals, _m = case_record(versions._with_context(_db(api), _case(api, c)))
    assert vals["action"] == "서면경고 철회" and vals["note"].startswith("징계의결불요구(서면경고) 후 철회")


def test_authority_answer_shows_words_not_internal_value_and_reads_withdrawal(api):
    _act, c = _to_step4(api, decide=False)
    from app.dialogue import engine as E
    E.start_step(_db(api), _case(api, c), 4, None)
    m = say(api, c, "징계권자는 서면경고를 했다가 철회하기로 했어요", 4)
    texts = " ".join(str(x["payload"].get("text") or "") for x in m)
    assert "warning" not in texts and "withdraw" not in texts, texts
    c = api.get(f"/v1/cases/{c['id']}").json()["data"]
    assert c["case_fields"]["authority_referral"]["value"] == "warning"
    assert c["case_fields"]["warning_decision"]["value"] == "withdraw"
    assert "징계의결불요구(서면경고)" in texts
