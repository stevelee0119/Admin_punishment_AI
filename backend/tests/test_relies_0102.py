"""법령 자료만 먼저 바뀌면 프로그램은 옛 기준으로 판정하지 않는다(2027-01-02 사용자 결정: 판정은 새 자료 기준).
개정 내용은 모두 가상이다."""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

from app.dialogue import duty as DU, recommend as RC
from app.repositories.db import Database
from app.retrieval import knowledge, relies
from app.rules import engine

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "packages/content/dev-package"
AMENDED = {
    "LAW_MPA:제60조의3": ("3. 그 밖의 징계 사유에 해당하는 경우: 3년", "3. 그 밖의 징계 사유에 해당하는 경우: 4년"),
    "DEC_MDD:제9조": ("개최일 3일 전에", "개최일 7일 전에"),
    "DEC_MDD:제5조": ("3명 이상 7명 이하", "5명 이상 9명 이하"),
    "ADM_3084:제27조": ("개최일 3일 전에", "개최일 5일 전에"),
    "LAW_MSB:제27조": ("4. 그 밖에 군기를 문란하게 하는 행위", "4. 근무 중 음주하거나 음주 상태로 근무하는 행위\n5. 그 밖에 군기를 문란하게 하는 행위"),
}


def _db(path: Path, pkg: Path) -> Database:
    db = Database(path / "v.db", b"k" * 32)
    knowledge.install_package(db, pkg)
    return db


@pytest.fixture(scope="module")
def now(tmp_path_factory):
    db = _db(tmp_path_factory.mktemp("now"), PKG)
    yield db
    db.close()


@pytest.fixture(scope="module")
def later(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("later")
    shutil.copytree(PKG, tmp / "pkg")
    p = tmp / "pkg/articles.json"
    arts = json.loads(p.read_text("utf-8"))
    for a in arts:
        if a["id"] in AMENDED:
            old, new = AMENDED[a["id"]]
            assert old in a["text"]
            a["text"] = a["text"].replace(old, new)
    p.write_text(json.dumps(arts, ensure_ascii=False), "utf-8")
    db = _db(tmp, tmp / "pkg")
    yield db
    db.close()


def _k(d: dict) -> dict:
    return {a: {"value": b, "knowledge_state": "known"} for a, b in d.items()}


def _case(acts=(), rank="상등병", members=(), **cf) -> dict:
    return {"id": "c", "revision": 1, "case_fields": _k(cf), "acts": list(acts), "parties": [], "materials": [], "votes": [], "subject": _k({"rank": rank}),
            "members": [{"id": str(i), "fields": _k(m)} for i, m in enumerate(members)], "settings": {}, "service": "army", "subject_type": "enlisted", "current_step": 1}


def _act(day: str, **f) -> dict:
    return {"id": "a", "position": 1, "fields": _k({"date_mode": "exact", "date_exact": day, **f})}


def _judge(db, rule: str, case: dict) -> tuple[str, str]:
    r = next(x for x in engine.REGISTRY if x.rule_id == rule)
    ctx = engine.settings_ctx(db)
    return engine.shown(r, r.evaluate(case, ctx), ctx)


OLD = _case([_act("2023-06-01", content="후임병에게 욕설하였다", charge_category="품위유지의무위반(영내 폭행·가혹행위)")])
LATE = _case([_act("2026-12-01", content="x")], hearing_datetime="2027-01-20 14:00", attend_received_at="2027-01-16 10:00")
THREE = _case([_act("2026-12-01", content="x")], members=[
    {"role": r, "rank": k, "recusal": "없음", "attendance": "출석", "gender": "남"} for r, k in (("위원장", "대위"), ("위원", "중위"), ("위원", "상사"))])


@pytest.mark.parametrize("rule,case,law", [("R01_LIMITATION", OLD, "군인사법 제60조의3제1항"), ("R05_NOTICE_PERIOD", LATE, "군인 징계령 제9조제1항"),
                                           ("R06_QUORUM", THREE, "군인 징계령 제5조제1항")])
def test_rule_does_not_judge_when_its_article_changed(now, later, rule, case, law):
    assert _judge(now, rule, case)[0] in ("pass", "fail")
    status, text = _judge(later, rule, case)
    assert status == "needs_confirmation" and law in text and "바뀌" in text
    assert not re.search(r"\d년|\d일|\d명|맞습니다|도달했습니다", text)  # 옛 기준으로 계산한 말을 남기지 않는다


def test_blocking_mark_on_past_steps_follows(now, later):
    assert "행위별 시효" in engine.open_items(OLD, 1, engine.settings_ctx(now))
    assert "행위별 시효" not in engine.open_items(OLD, 1, engine.settings_ctx(later))


def test_rule_on_an_untouched_article_still_judges(later):
    c = _case([_act("2026-12-01")], authority_title="중대장", rank="중위")
    assert _judge(later, "R01_JURISDICTION", c)[0] == "fail"


def test_duty_item_is_found_by_its_words_not_its_number(now, later):
    """새 호가 끼어 번호가 밀려도 도박 사건에 '근무 중 음주' 호를 권하지 않는다."""
    was = DU.recommend(now, "품위유지의무위반(도박)", "2026-12-20")[0]
    got = DU.recommend(later, "품위유지의무위반(도박)", "2026-12-20")[0]
    assert "제4호" in was["text"] and "군기를 문란" in was["text"]
    assert "제5호" in got["text"] and "군기를 문란" in got["text"] and "음주" not in got["text"]
    last = RC.duty_options(later, [], None, "2026-12-20")[-1]
    assert "제5호" in last["text"] and "음주" not in last["text"]


def test_changed_articles_and_their_places(now, later):
    assert relies.changed(now) == {}
    got = relies.changed(later)
    assert set(got) == set(AMENDED)
    assert got["DEC_MDD:제9조"] == ("①",) and got["LAW_MPA:제60조의3"] == ("①3",)


def test_future_version_counts_only_from_its_day(tmp_path):
    """아직 시행되지 않은 개정은 그날이 되어야 판정을 멈춘다."""
    shutil.copytree(PKG, tmp_path / "pkg")
    p = tmp_path / "pkg/articles.json"
    arts = json.loads(p.read_text("utf-8"))
    a = next(x for x in arts if x["id"] == "DEC_MDD:제9조")
    a["effective_to"] = "2027-05-31"
    arts.append({**a, "id": "DEC_MDD:제9조@2027-06-01", "effective_from": "2027-06-01", "effective_to": None,
                 "text": a["text"].replace("3일 전에", "7일 전에")})
    p.write_text(json.dumps(arts, ensure_ascii=False), "utf-8")
    db = _db(tmp_path, tmp_path / "pkg")
    assert relies.changed(db, "2027-05-31") == {} and set(relies.changed(db, "2027-06-01")) == {"DEC_MDD:제9조"}
    db.close()


def test_article_taken_away_is_a_change(tmp_path):
    shutil.copytree(PKG, tmp_path / "pkg")
    p = tmp_path / "pkg/articles.json"
    p.write_text(json.dumps([x for x in json.loads(p.read_text("utf-8")) if x["id"] != "DEC_MDD:제14조"], ensure_ascii=False), "utf-8")
    db = _db(tmp_path, tmp_path / "pkg")
    assert relies.changed(db)["DEC_MDD:제14조"] == ("",)
    assert _judge(db, "R06_QUORUM", THREE)[0] == "needs_confirmation"
    db.close()


def test_amendment_marks_are_not_a_change():
    """'<개정 2027. 1. 1.>' 표시나 띄어쓰기만 달라진 것은 같은 글이다."""
    t = "① 군인은 그러하다. <개정 2020. 1. 1.>\n1. 가나다\n2. 라마바"
    assert relies.units(t) == relies.units("① 군인은  그러하다.<개정 2020. 1. 1., 2027. 1. 1.>\n1. 가나다\n2. 라마바 [본조신설 2027. 1. 1.]")
    assert list(relies.units(t)) == ["①", "①1", "①2"]


def test_messages_say_when_their_article_changed(now, later):
    from app.dialogue import copy as C, turn_send as TS  # noqa: PLC0415 — 이 시험만 대화 층을 쓴다
    period = {"text": "출석통지서는 개최일 3일 전까지 도달해야 해요(군인 징계령 제9조제1항)."}
    assert TS.law_changed(now, period) == [] and TS.law_changed(later, period) == ["군인 징계령 제9조제1항"]
    assert TS.law_changed(later, {"text": "교부하지 못하면 소속 부대장을 통해 교부해요(군인 징계령 제9조제2항)."}) == []  # 바뀌지 않은 항
    assert TS.law_changed(later, {"text": C.ASK["victim_prefs"]}, "victim_prefs")[0].endswith("훈령 제27조제1항")  # 조문을 적지 않은 질문도 근거로 안다
    assert TS.law_changed(later, {"text": "어디서 있었던 일인가요?"}, "location") == []


def test_law_status_api(api):
    assert api.get("/v1/knowledge/law-status").json()["data"] == {"changed": []}
