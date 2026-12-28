"""한 턴 시험 도우미: 평가 도구(scripts/eval_dialogue.py)와 같은 방식으로 정상 답(tests/eval/dialogue_canon.json)으로
앞을 채운 뒤, 시험할 한 문장만 처리하고 사건이 어떻게 바뀌었는지 본다(규칙만, AI 없음).

    def test_x(flow):
        t = flow.turn("base", 2, "duty", "1번으로 할게요")
        assert "제26조" in t.diff["act1/duty_basis"] and t.next == "charge"

모듈마다 서버 하나를 쓰고 턴마다 새 사건을 만든다(가상 데이터만).
"""
from __future__ import annotations

import importlib.util
import json
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from tests.conftest import close_client

ROOT = Path(__file__).resolve().parents[2]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


EV = _load("eval_dialogue")
CANON = json.loads((ROOT / "tests/eval/dialogue_canon.json").read_text(encoding="utf-8"))["variants"]


@dataclass
class Turn:
    diff: dict            # 바뀐 칸(펼친 이름 → 값, 지워진 칸은 None). 모름은 "<모름>"
    msgs: list
    asked: dict           # 답한 질문
    cid: str
    before: dict = field(default_factory=dict)
    after: dict = field(default_factory=dict)

    @property
    def next(self) -> str | None:
        """이 턴 뒤에 묻는 질문 칸(없으면 None)."""
        q = EV._last_question(self.msgs)  # noqa: SLF001
        return q["slot"] if q else None

    @property
    def held(self) -> bool:
        """아무것도 바꾸지 않고 같은 질문을 다시 물었는가."""
        return not self.diff and self.next == self.asked["slot"]

    @property
    def types(self) -> list[str]:
        return [m.get("type") for m in self.msgs]

    def text(self) -> str:
        return " ".join(str((m.get("payload") or {}).get("text", "")) for m in self.msgs)


class Flow:
    def __init__(self, tmp: Path):
        from app.inference.mock import MockInferenceAdapter  # noqa: PLC0415
        self.api = EV.make(MockInferenceAdapter(), tmp)

    def at(self, variant: str, step: int, slot: str, nth: int = 1) -> tuple[str, dict]:
        return EV.position(self.api, CANON[variant], step, slot, nth=nth)

    def case(self, cid: str) -> dict:
        return self.api.get(f"/v1/cases/{cid}")

    def say(self, cid: str, step: int, text: str, asked: dict | None = None) -> Turn:
        before = EV.flatten(self.case(cid))
        msgs = EV._say(self.api, cid, step, text)  # noqa: SLF001
        after = EV.flatten(self.case(cid))
        diff = {k: v for k, v in after.items() if before.get(k) != v}
        diff.update({k: None for k in before if k not in after})
        return Turn(diff, msgs, asked or {}, cid, before, after)

    def turn(self, variant: str, step: int, slot: str, text: str, nth: int = 1) -> Turn:
        cid, q = self.at(variant, step, slot, nth)
        return self.say(cid, step, text, q)


@pytest.fixture(scope="module")
def flow(tmp_path_factory):
    f = Flow(tmp_path_factory.mktemp("flow24"))
    yield f
    close_client(f.api.c)
