"""한 모듈에서 같은 이름을 두 번 정의하지 않는다(2026-12-31 구조 점검).

뒤 정의가 앞 정의를 덮어써, 앞 정의는 적혀만 있고 한 번도 쓰이지 않았다(읽는 사람은 앞 정의가 쓰인다고 믿게 된다):
- `engine_slots._CHANGE_REQ`: '고쳐 달라는 끝맺음'(앞)과 '…(으)로 바꿔'(뒤)
- `engine_read._CORRECTS`: 4단계 달라진 점의 '고치는 말'(앞: 빼·지워·삭제·대신·아니었 포함)과 고쳐 말하는 표지(뒤)
덮인 정의를 지웠다. 살리지 않은 까닭: 살리면 동작이 바뀌고(골든 기록 2건), 그중 개발 사례 1건은 짐작을 '모름'으로 잘못 적었다.
"""
import ast
from pathlib import Path

from app.dialogue import engine as E
from app.dialogue import engine_read as ER
from app.dialogue import engine_slots as ES

APP = Path(__file__).resolve().parents[1] / "app"


def test_no_module_defines_a_top_level_name_twice():
    twice = []
    for f in sorted(APP.rglob("*.py")):
        seen: dict[str, int] = {}
        for n in ast.parse(f.read_text(encoding="utf-8")).body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names = [n.name]
            elif isinstance(n, ast.Assign):
                names = [x.id for x in n.targets if isinstance(x, ast.Name)]
            elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.value is not None:
                names = [n.target.id]
            else:
                names = []
            for nm in names:
                if nm in seen:
                    twice.append(f"{f.relative_to(APP)}: {nm} ({seen[nm]}행, {n.lineno}행)")
                seen[nm] = n.lineno
    assert not twice, "같은 이름을 두 번 정의함(뒤 정의가 앞 정의를 덮어쓴다):\n" + "\n".join(twice)


def test_fix_request_in_material_answer_is_not_a_material_name():
    assert ES._not_material_sentence("피해자 A의 진술서는 진술조서로 바꿔 주세요")


def test_guess_with_negation_stays_unconfirmed():
    # 덮여 있던 넓은 정의('아니었' 포함)를 살리면 이 짐작이 고침으로 읽힌다 — 지금 동작을 고정한다
    assert ER._unconfirmed_change("때린 곳이 생활관이 아니었을지도 모르겠어요")
    assert ER._unconfirmed_change("차종이 트럭이었을 수도 있는데 아직 확인하는 중이에요")
    assert E._CORRECTS.search("장소는 2생활관이 아니라 3생활관이에요")
