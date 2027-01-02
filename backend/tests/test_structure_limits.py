"""구조 부채가 다시 쌓이는 것을 막는 시험(2026-12-27 구조 부채 2차). 동작이 아니라 코드의 꼴을 본다.

상한은 지금 값 가까이에 두었다. 넘으면 상한을 올리지 말고 하는 일별로 나눈다 — 줄 수를 맞추려고 뜻 없이 쪼개지도 않는다.
"""
from __future__ import annotations

import ast
import re
from collections import defaultdict
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1] / "app"
TREES = {p: ast.parse(p.read_text("utf-8")) for p in sorted(APP.rglob("*.py"))}
FILE_MAX = 600       # 한 파일의 줄 수
FUNC_MAX = 65        # 한 함수의 줄 수(설명 글 포함)
BRANCH_MAX = 25      # 한 함수의 갈림(if·for·while·except·and/or·조건식·내포)
_BRANCH = (ast.If, ast.For, ast.While, ast.ExceptHandler, ast.IfExp, ast.comprehension)


def _funcs(tree):
    return [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]


def _name(p: Path) -> str:
    return ".".join(("app", *p.relative_to(APP).with_suffix("").parts)).removesuffix(".__init__")


def branches(fn) -> int:
    """함수의 갈림 수. 안에 정의한 함수의 것은 그 함수에서 센다."""
    inner = {id(y) for x in _funcs(fn) if x is not fn for y in ast.walk(x)}
    n = 0
    for x in ast.walk(fn):
        if id(x) in inner:
            continue
        n += isinstance(x, _BRANCH) + (len(x.values) - 1 if isinstance(x, ast.BoolOp) else 0)
        n += len(x.ifs) if isinstance(x, ast.comprehension) else 0
    return n


def own_lines(fn) -> int:
    """함수의 줄 수. 안에 정의한 함수(경로 모듈의 엔드포인트 등)는 저마다 따로 세므로 뺀다."""
    inner = [x for x in _funcs(fn) if x is not fn]
    outer = [x for x in inner if not any(x is not y and y.lineno <= x.lineno and x.end_lineno <= y.end_lineno for y in inner)]
    return fn.end_lineno - fn.lineno + 1 - sum(x.end_lineno - x.lineno + 1 for x in outer)


def test_the_scan_sees_the_code():
    assert len(TREES) > 150 and sum(len(_funcs(t)) for t in TREES.values()) > 1500


def test_files_stay_small():
    big = {_name(p): n for p in TREES if (n := p.read_text("utf-8").count("\n")) > FILE_MAX}
    assert not big, big


def test_functions_stay_small():
    long, tangled = {}, {}
    for p, t in TREES.items():
        for fn in _funcs(t):
            key = f"{_name(p)}.{fn.name}"
            if (n := own_lines(fn)) > FUNC_MAX:
                long[key] = n
            if (b := branches(fn)) > BRANCH_MAX:
                tangled[key] = b
    assert not long, f"긴 함수: {long}"
    assert not tangled, f"갈림이 많은 함수: {tangled}"


def _targets(p: Path, n: ast.ImportFrom) -> list[str]:
    """import 문이 가리키는 app 모듈."""
    if n.level:
        base = _name(p).split(".")
        base = base if p.name == "__init__.py" else base[:-1]
        base = base[: len(base) - n.level + 1]
        root = ".".join([*base, *([n.module] if n.module else [])])
    else:
        root = n.module or ""
    mods = {_name(q) for q in TREES}
    return [m for a in n.names for m in ([f"{root}.{a.name}"] if f"{root}.{a.name}" in mods else [root] if root in mods else [])]


def cycles(edges: dict[str, set[str]]) -> list[list[str]]:
    """서로를 부르는 모듈 묶음(강하게 이어진 성분)."""
    reach: dict[str, set[str]] = {}
    for m in edges:
        seen, todo = set(), [m]
        while todo:
            for d in edges.get(todo.pop(), ()):
                if d not in seen:
                    seen.add(d)
                    todo.append(d)
        reach[m] = seen
    return sorted({tuple(sorted(x for x in reach[m] if m in reach.get(x, ()))) for m in edges if m in reach[m]})


def test_modules_do_not_call_each_other_in_circles():
    """모듈은 한 방향으로만 부른다 — 맨 위 import뿐 아니라 함수 안 import까지 넣어서."""
    edges: dict[str, set[str]] = defaultdict(set)
    for p, t in TREES.items():
        for n in ast.walk(t):
            if isinstance(n, ast.ImportFrom):
                edges[_name(p)] |= {m for m in _targets(p, n) if m != _name(p)}
    # 묶음(패키지)의 __init__이 제 조각을 모으고, 조각이 묶음 안의 다른 조각을 부르는 것은 순환이 아니다: 조각끼리만 본다
    assert not cycles(dict(edges)), cycles(dict(edges))


def test_cycle_finder_finds_cycles():
    assert cycles({"a": {"b"}, "b": {"c"}, "c": {"a"}, "d": {"a"}}) == [("a", "b", "c")]


def test_names_are_defined_once_per_module():
    """같은 모듈에서 같은 이름을 두 번 정하지 않는다(뒤 것이 앞 것을 말없이 덮는다)."""
    twice = []
    for p, t in TREES.items():
        seen: set[str] = set()
        for n in t.body:
            names = [n.name] if isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)) else \
                [x.id for x in n.targets if isinstance(x, ast.Name)] if isinstance(n, ast.Assign) else []
            twice += [f"{_name(p)}.{x}" for x in names if x in seen]
            seen |= set(names)
    assert not twice, twice


def test_a_rule_pattern_is_written_in_one_place():
    """긴 정규식(20자 이상)을 두 곳에 적지 않는다: 한쪽만 고치면 같은 말을 자리마다 다르게 읽는다."""
    where = defaultdict(set)
    for p, t in TREES.items():
        for n in ast.walk(t):
            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) and n.func.value.id == "re"
                    and n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str) and len(n.args[0].value) >= 20):
                where[n.args[0].value].add(f"{_name(p)}:{n.lineno}")
    dup = {k: sorted(v) for k, v in where.items() if len(v) > 1}
    assert not dup, dup


def pattern_groups(p: str) -> set[str]:
    """정규식의 괄호 묶음마다 갈래(가나다순, 순서만 다른 것은 같은 묶음)."""
    out, st, i, cls = set(), [], 0, False
    while i < len(p):
        c = p[i]
        if c == "\\":
            i += 2
            continue
        if cls:
            cls = c != "]"
        elif c == "[":
            cls = True
            i += p[i + 1: i + 2] == "^"
        elif c == "(":
            st.append(i)
        elif c == ")" and st:
            body = re.sub(r"^\?(?:P<\w+>|<?[=!]|:)", "", p[st.pop() + 1:i])
            if "(" not in body and "|" in body:
                out.add("|".join(sorted(set(body.split("|")))))
        i += 1
    return out


def test_a_word_list_inside_patterns_is_written_in_one_place():
    """정규식 속 낱말 묶음(18자 이상)을 두 정규식에 적지 않는다: 이름을 붙여 함께 쓴다."""
    where = defaultdict(set)
    for p, t in TREES.items():
        for n in ast.walk(t):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and "|" in n.value and len(n.value) < 4000:
                for g in pattern_groups(n.value):
                    if len(g) >= 18:
                        where[g].add(f"{_name(p)}:{n.lineno}")
    dup = {k: sorted(v) for k, v in where.items() if len(v) > 1}
    assert not dup, dup


def test_hangul_syllables_are_taken_apart_in_one_place():
    """받침·첫소리 계산(0xAC00, 28)은 domain/hangul에만 둔다."""
    bad = [f"{_name(p)}:{n.lineno}" for p, t in TREES.items() if _name(p) != "app.domain.hangul"
           for n in ast.walk(t) if isinstance(n, ast.Constant) and n.value in (0xAC00, 0xD7A3, 11172, 588)]
    assert not bad, bad


SAME_BLOCK_MAX = 50  # 글자까지 같은 코드 묶음의 크기(구문 마디 수) 상한


def test_code_blocks_are_not_copied():
    """이어진 문장 두 줄~다섯 줄이 두 곳에 똑같이 있지 않다."""
    size = {}

    def big(n) -> int:
        if id(n) not in size:
            size[id(n)] = 1 + sum(big(x) for x in ast.iter_child_nodes(n))
        return size[id(n)]
    where = defaultdict(set)
    for p, t in TREES.items():
        for n in ast.walk(t):
            for body in ([getattr(n, "body", None), getattr(n, "orelse", None)] if not isinstance(n, ast.Module) else []):
                for i in range(len(body) if isinstance(body, list) else 0):
                    for w in range(2, 6):
                        g = body[i:i + w]
                        if len(g) == w and sum(map(big, g)) > SAME_BLOCK_MAX * 2:
                            where["|".join(map(ast.dump, g))].add(f"{_name(p)}:{g[0].lineno}")
    dup = sorted({tuple(sorted(v)) for v in where.values() if len(v) > 1})
    assert not dup, dup


# 이름을 다시 내보내는 모듈: 묶음의 앞면(질문 정의)과 plan(질문 순서와 질문 자료형)만
_FRONTS = {"app.dialogue.questions", "app.dialogue.plan"}


def test_modules_do_not_reexport_names():
    """가져온 이름을 쓰지 않고 다시 내보내지 않는다 — 부르는 쪽은 정의한 모듈을 바로 부른다."""
    bad = []
    for p, t in TREES.items():
        if _name(p) in _FRONTS or p.name == "__init__.py":
            continue
        used = {x.id for x in ast.walk(t) if isinstance(x, ast.Name)}
        used |= {w for x in ast.walk(t) if isinstance(x, ast.Constant) and isinstance(x.value, str) and len(x.value) < 80 for w in re.findall(r"\w+", x.value)}
        bad += [f"{_name(p)}: {a.asname or a.name}" for n in t.body if isinstance(n, ast.ImportFrom) and n.level
                for a in n.names if (a.asname or a.name) not in used]
    assert not bad, bad


@pytest.mark.parametrize("src, slot", [
    ("def f(q_name):\n    return q_name == 'charge'\n", "charge"),
    ("def f(cur):\n    if cur.slot in ('duty', 'x'):\n        return 1\n", "duty"),
])
def test_question_name_compares_are_caught_whatever_the_variable_is(tmp_path, monkeypatch, src, slot):
    """질문 이름 비교를 찾는 구조 시험은 변수 이름에 기대지 않는다(2026-12-27 외부 검증: q_name == 'charge'를 놓침)."""
    from tests import test_question_registry as T  # noqa: PLC0415
    (tmp_path / "injected.py").write_text(src, "utf-8")
    monkeypatch.setattr(T, "DIALOGUE", tmp_path)
    assert T.name_compares() == {("injected.f", slot): 1}


def test_scripts_reach_the_app_and_its_names():
    """평가·빌드 도구(scripts/)는 경로를 잡은 뒤에 app을 부르고, 부르는 이름이 app에 있다(이름을 옮길 때 도구만 깨지는 것을 막는다)."""
    import importlib  # noqa: PLC0415
    bad = []
    for p in sorted((APP.parents[1] / "scripts").glob("*.py")):
        t = ast.parse(p.read_text("utf-8"))
        path_line = min((n.lineno for n in t.body if "sys.path" in ast.unparse(n)), default=10 ** 6)
        bad += [f"{p.name}:{n.lineno} 경로를 잡기 전에 app을 부름" for n in t.body
                if isinstance(n, ast.ImportFrom) and (n.module or "").startswith("app") and n.lineno < path_line]
        for n in ast.walk(t):
            if isinstance(n, ast.ImportFrom) and (n.module or "").split(".")[0] == "app":
                m = importlib.import_module(n.module)
                for a in n.names:
                    if not hasattr(m, a.name):
                        try:
                            importlib.import_module(f"{n.module}.{a.name}")
                        except ImportError:
                            bad.append(f"{p.name}:{n.lineno} {n.module}.{a.name} 없음")
    assert not bad, bad


def test_definitions_are_used_by_the_product():
    """제품이 부르지 않고 시험·도구만 부르는 정의를 app에 두지 않는다(그런 것은 시험·도구 쪽에 둔다)."""
    words = re.compile(r"[A-Za-z_]\w*")
    used: dict[str, int] = defaultdict(int)
    for p, t in TREES.items():
        for n in ast.walk(t):
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
                used[n.id] += 1
            elif isinstance(n, ast.Attribute):
                used[n.attr] += 1
            elif isinstance(n, ast.ImportFrom):
                for a in n.names:
                    used[a.name] += 1
            elif isinstance(n, ast.Constant) and isinstance(n.value, str) and len(n.value) < 200:
                for w in set(words.findall(n.value)):  # 글로 적은 형 표시·이름으로 찾아 부르는 것
                    used[w] += 1
    idle = [f"{_name(p)}.{n.name}" for p, t in TREES.items() for n in t.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and not n.decorator_list and not used[n.name]]
    assert not idle, idle
