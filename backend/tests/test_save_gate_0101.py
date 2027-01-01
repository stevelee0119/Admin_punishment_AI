"""사건 정보를 쓰는 길을 한곳에 모은다(2027-01-01 사용자 승인: 저장 경로 통합, 동작 변경 없음).

- 값은 정해진 함수로만 쓴다. 아래 표에 없는 곳에서 부르면 이 시험이 실패한다: 새 길을 내기 전에 이미 있는 길로 보낼 수 있는지 먼저 보고,
  꼭 필요하면 까닭과 함께 표에 적는다.
- 부르는 곳마다 값의 출처(apply.SOURCES)를 밝힌다. 로그에는 출처와 칸 수만 남는다(사건 내용 없음).
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from app.dialogue import apply as A
from app.dialogue import trace as TR

from .flow24 import flow  # noqa: F401

APP = Path(__file__).resolve().parents[1] / "app"
GATES = {"apply_values", "apply_now", "clear_values", "archive_act", "apply_changes", "patch_facts", "archive_entity", "_insert_entity"}
# (파일, 함수) → 그 안에서 부르는 저장 함수. 횟수까지 같아야 한다
CALLERS = {
    ("dialogue/engine.py", "_group_acts"): ["apply_values"],
    ("dialogue/engine.py", "_polish_acts"): ["apply_values"],
    ("dialogue/engine.py", "_auto_surcharge"): ["apply_values"],
    ("dialogue/engine.py", "_prefill_from_settings"): ["apply_values", "apply_values"],
    ("dialogue/engine.py", "_turn_amend"): ["apply_values"],
    ("dialogue/engine.py", "_turn_gap"): ["apply_values", "apply_values", "clear_values"],
    ("dialogue/engine.py", "_turn_pending"): ["apply_values"],
    ("dialogue/engine.py", "_turn_apply"): ["apply_values"],
    ("dialogue/engine.py", "_reask"): ["apply_values"],
    ("dialogue/engine.py", "_swap_phrase"): ["apply_values"],
    ("dialogue/engine.py", "_edit"): ["apply_values", "archive_act", "clear_values"],
    ("dialogue/apply.py", "apply_now"): ["apply_values"],
    ("dialogue/apply.py", "apply_values"): ["_insert_entity", "apply_changes"],
    ("dialogue/apply.py", "undo"): ["apply_changes"],
    ("api/routes_documents.py", "_apply_copy"): ["apply_values"],
    ("api/routes_cases.py", "cases_patch"): ["patch_facts"],
    ("api/routes_cases.py", "entity_archive"): ["archive_entity"],
    ("services/cases.py", "add_entity"): ["_insert_entity"],
    ("services/cases.py", "patch_facts"): ["apply_changes"],
}


def _calls():
    """app 전체에서 저장 함수를 부르는 곳: (파일, 가장 바깥 함수들 가운데 안쪽 이름 있는 함수, 저장 함수, 호출)."""
    for f in sorted(APP.rglob("*.py")):
        rel = f.relative_to(APP).as_posix()

        def walk(node, fn):
            for ch in ast.iter_child_nodes(node):
                here = ch.name if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef)) and ch.name != "run" else fn
                if isinstance(ch, ast.Call):
                    name = ch.func.attr if isinstance(ch.func, ast.Attribute) else getattr(ch.func, "id", "")
                    if name in GATES:
                        yield rel, here, name, ch
                yield from walk(ch, here)
        yield from walk(ast.parse(f.read_text("utf-8")), "")


def test_case_values_are_written_only_from_listed_places():
    got: dict = {}
    for rel, fn, name, _c in _calls():
        got.setdefault((rel, fn), []).append(name)
    assert {k: sorted(v) for k, v in got.items()} == {k: sorted(v) for k, v in CALLERS.items()}


def test_case_tables_are_written_only_by_the_gate_files():
    """사건 정보 표에 바로 쓰는 SQL은 저장 함수가 있는 파일에만 둔다(행위 순서 매기기 하나만 예외)."""
    sql = re.compile(r"(?:INSERT INTO|UPDATE|DELETE FROM)\s+(case_facts|case_entities|fact_history)\b")
    got = {(f.relative_to(APP).as_posix(), m.group(1)) for f in APP.rglob("*.py") for m in sql.finditer(f.read_text("utf-8"))}
    assert got == {("dialogue/apply.py", "case_facts"), ("dialogue/apply.py", "case_entities"), ("dialogue/apply.py", "fact_history"),
                   ("services/cases.py", "case_facts"), ("services/cases.py", "case_entities"), ("services/cases.py", "fact_history"),
                   ("dialogue/engine_msgs.py", "case_entities")}


def test_every_caller_says_where_the_value_came_from():
    for rel, fn, name, call in _calls():
        if name not in ("apply_values", "clear_values", "archive_act"):
            continue
        src = next((k.value for k in call.keywords if k.arg == "source"), None)
        assert src is not None, f"{rel} {fn}: {name}에 source가 없다"
        said = [x.value for x in ast.walk(src) if isinstance(x, ast.Constant) and isinstance(x.value, str)]
        assert all(s in A.SOURCES for s in said), f"{rel} {fn}: {said}"


def test_unknown_source_is_refused():
    with pytest.raises(ValueError):
        A.apply_values(None, {"revision": 1}, [{"path": "/case/x", "value": "1"}], "m", source="어딘가")


@pytest.fixture
def saved(monkeypatch):
    got = []
    monkeypatch.setattr(TR, "saved", lambda source, n: got.append((source, n)))
    return got


def test_sources_of_a_turn(flow, saved):  # noqa: F811
    """규칙으로 읽은 답 / 되물은 것에 확인한 값 / 세 번 물어도 답이 없어 모름으로 둔 칸."""
    t = flow.turn("base", 5, "committee", "제3보병여단 징계위원회이고 징계권자는 여단장입니다")
    assert t.diff and saved[-1][0] == "rule"
    t = flow.turn("base", 5, "directions", "위원회 장소는 연대 회의실이 아니라 여단 소회의실입니다.")  # 옛 값이 달라 확인받는다
    n = len(saved)
    flow.say(t.cid, 5, "네")
    assert [s for s, _n in saved[n:]] == ["confirm"]


def test_a_turn_that_called_the_model_is_marked_ai(flow, saved, monkeypatch):  # noqa: F811
    """모델을 부른 턴의 값은 'ai'다(AI가 읽는 데 관여함). 다음 턴은 다시 규칙부터 센다."""
    from app.dialogue import engine as E
    real, once = E._split_question, []

    def spy(text):
        if not once:
            once.append(1)
            TR.ai_call("시험 지시문", 0.0, 0.1)
        return real(text)
    cid, q = flow.at("base", 5, "committee")
    monkeypatch.setattr(E, "_split_question", spy)
    flow.say(cid, 5, "제3보병여단 징계위원회이고 징계권자는 여단장입니다", q)
    assert saved[-1][0] == "ai"
    flow.say(cid, 5, "2026년 12월 3일이요")
    assert saved[-1][0] == "rule"


def test_log_line_has_no_case_content(caplog):
    with caplog.at_level("INFO", logger="da"):
        TR.saved("rule", 3)
    assert caplog.messages == ["사건 정보 저장 [rule] 3칸"]
