"""결정 기록(dialogue/trace, 2026-12-15 구조 부채 해소 2단계): 켜면 턴마다 갈림길(함수·줄)과 AI 호출을 모으고, 끄면 아무것도 모으지 않는다.
사건 내용·말은 담지 않는다. 가상 값만."""
from __future__ import annotations

from tests.flow24 import flow  # noqa: F401

from app.dialogue import trace as TR


def test_trace_collects_exits_without_case_text(flow):  # noqa: F811
    cid, _q = flow.at("base", 1, "position")
    sink: list = []
    TR.enable(sink)
    try:
        flow.say(cid, 1, "운전병입니다")
    finally:
        TR.enable(None)
    assert len(sink) == 1
    t = sink[0]
    assert any(name == "_handle" for name, _line in t.exits)
    assert all(isinstance(n, str) and isinstance(line, int) for n, line in t.exits)
    assert "운전병" not in repr(t)


def test_trace_off_by_default(flow):  # noqa: F811
    assert not TR.on()
    cid, _q = flow.at("base", 1, "position")
    flow.say(cid, 1, "운전병입니다")
    assert not TR.on()


def test_prompt_names_are_module_constants():
    from app.dialogue import interpret as I
    assert TR.prompt_name(I.SYSTEM) == "interpret.SYSTEM"
    assert len(TR.prompt_name("처음 보는 지시문")) == 8
