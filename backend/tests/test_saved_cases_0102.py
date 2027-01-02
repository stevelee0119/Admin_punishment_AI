"""배포한 판이 저장한 처리 중인 사건을 지금 프로그램으로 열어 끝까지 쓸 수 있는가(2027-01-02 사용자 결정: 새 절차를 처리 중인 사건에도 적용).
묶음은 릴리스마다 scripts/make_saved_cases.py로 한 번 만들고 고치지 않는다. 이 시험이 깨지면 묶음이 아니라 프로그램을 고친다(마이그레이션·이름 이어 주기)."""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from app.domain import fields as F
from app.inference.mock import MockInferenceAdapter
from tests.conftest import close_client
from tests.flow24 import EV

SAVED = sorted((Path(__file__).resolve().parents[2] / "tests/fixtures/saved-cases").glob("*.zip"))


@pytest.fixture(scope="module", params=SAVED, ids=lambda p: p.stem)
def saved(request, tmp_path_factory):
    tmp = tmp_path_factory.mktemp("saved")
    with zipfile.ZipFile(request.param) as z:
        z.extractall(tmp)
    info = json.loads((tmp / "cases.json").read_text("utf-8"))
    api = EV.open_saved(MockInferenceAdapter(), tmp, info["password"])
    yield api, info["cases"]
    close_client(api.c)


def _each(saved):
    api, cases = saved
    for x in cases:
        yield api, x, f"{x['variant']} {x['step']}단계 {x['slot']}"


def test_every_step_opens_and_has_a_way_on(saved):
    """지난 단계와 지금 단계를 모두 열 수 있고, 지금 단계는 질문이 있거나 마무리되어 있다."""
    for api, x, name in _each(saved):
        c = api.get(f"/v1/cases/{x['case']}")
        assert c["current_step"] == x["step"], name
        for s in range(1, x["step"] + 1):
            api.post(f"/v1/cases/{x['case']}/dialogue/start", {"step": s})
            api.get(f"/v1/cases/{x['case']}/steps/{s}")
        after = api.get(f"/v1/cases/{x['case']}")
        assert not any(s.get("resume") for s in after["steps"]), name
        msgs = api.get(f"/v1/cases/{x['case']}/messages?step={x['step']}")
        assert EV._last_question(msgs if isinstance(msgs, list) else msgs["items"]), name  # noqa: SLF001


def test_stored_values_still_have_a_place(saved):
    """저장된 칸이 지금 칸 목록에 있고, 고르는 칸의 값은 지금 선택지에 있다."""
    for api, x, name in _each(saved):
        db = api.c.app.state.da.require(api.session).db
        for r in db.q("SELECT scope, field_key, value_json FROM case_facts WHERE case_id = ?", (x["case"],)):
            spec = F.FIELDS.get(f"{r['scope']}/{r['field_key']}")
            assert spec is not None, f"{name}: 없어진 칸 {r['scope']}/{r['field_key']}"
            v = json.loads(r["value_json"] or "null")
            if spec.choices and v is not None:
                assert set(v if isinstance(v, list) else [v]) <= set(spec.choices), f"{name}: 없어진 선택 {r['field_key']}={v}"


def test_judgement_and_documents_work_with_the_new_program(saved):
    for api, x, name in _each(saved):
        ev = api.post(f"/v1/cases/{x['case']}/evaluate", {"step": x["step"], "purpose": "transition"})
        assert not any("오류가 발생해" in r["message"] for r in ev["results"]), name
        for d in api.get(f"/v1/cases/{x['case']}/steps/{x['step']}")["documents"]:
            if d["available"] and d["origin"] != "pending_form":
                api.get(f"/v1/cases/{x['case']}/documents/{d['type_id']}/layout")
                if d["latest_version"] and d["latest_version"]["status"] == "draft":
                    assert d["latest_version"]["review_required"], f"{name}: 예전 판의 초안 {d['type_id']}은 새로 만들어야 한다"
