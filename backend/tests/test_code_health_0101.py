"""부채가 다시 쌓이지 않게 막는 검사(2027-01-01 리팩토링 1단계, docs/리팩토링_검토와_실현방안_2027-01-01.md).

- 쓰지 않는 import와, 함수 안에서 모듈 이름을 다른 뜻으로 덮는 것을 막는다.
- 함수의 갈림길 수에 상한을 둔다: 새 함수는 CEILING까지, 이미 넘은 함수는 지금 수보다 늘 수 없다(줄이면 표도 낮춘다).
- AI 지시문은 확인값을 잠근다: 바꾸면 이 시험이 실패하고, 그 과업의 평가를 다시 한 뒤 표를 고쳐야 통과한다.
"""
import ast
import hashlib
import importlib
import json
import pkgutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "backend/app"
CEILING = 50
LOCKS = ROOT / "tests/eval/prompt_locks.json"


def _files():
    return sorted([*APP.rglob("*.py"), *(ROOT / "scripts").glob("*.py")])


def _names(node):
    return [(a.asname or a.name.split(".")[0], a) for a in node.names]


def _bound(tree, lines):
    """모듈 맨 바깥에서 import한 이름(다시 내보내려고 noqa를 단 줄은 뺀다)."""
    out = {}
    for n in tree.body:
        if isinstance(n, (ast.Import, ast.ImportFrom)) and not any("noqa: F401" in lines[i] for i in range(n.lineno - 1, n.end_lineno)):
            out.update({nm: n.lineno for nm, _ in _names(n) if nm not in ("annotations", "*")})
    return out


def test_no_unused_imports():
    bad = []
    for f in _files():
        src = f.read_text("utf-8")
        if f.name == "__init__.py":
            continue
        tree = ast.parse(src)
        used = {x.id for x in ast.walk(tree) if isinstance(x, ast.Name)}
        quoted = " ".join(x.value for x in ast.walk(tree) if isinstance(x, ast.Constant) and isinstance(x.value, str) and len(x.value) < 200)
        bad += [f"{f.relative_to(ROOT)}:{ln} {nm}" for nm, ln in _bound(tree, src.splitlines()).items() if nm not in used and nm not in quoted]
    assert not bad, "쓰지 않는 import:\n" + "\n".join(bad)


def test_functions_do_not_reuse_a_module_name_for_something_else():
    bad = []
    for f in sorted(APP.rglob("*.py")):
        tree = ast.parse(f.read_text("utf-8"))
        outer = {nm: ast.dump(a) + str(getattr(n, "module", "")) for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom)) for nm, a in _names(n)}
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for x in ast.walk(fn):
                if isinstance(x, (ast.Import, ast.ImportFrom)):
                    bad += [f"{f.relative_to(ROOT)}:{x.lineno} {nm}" for nm, a in _names(x) if nm in outer and a.name != _outer_name(tree, nm)]
                elif isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store) and x.id in outer:
                    bad.append(f"{f.relative_to(ROOT)}:{x.lineno} {x.id}")
    assert not bad, "모듈 이름을 함수 안에서 다른 뜻으로 씀:\n" + "\n".join(bad)


def _outer_name(tree, nm):
    return next(a.name for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom)) for k, a in _names(n) if k == nm)


def branches(fn) -> int:
    n = 1
    for x in ast.walk(fn):
        if isinstance(x, (ast.If, ast.For, ast.While, ast.ExceptHandler, ast.IfExp, ast.comprehension, ast.Assert)):
            n += 1
        elif isinstance(x, ast.BoolOp):
            n += len(x.values) - 1
    return n


def test_branch_count_only_goes_down():
    limits = json.loads((ROOT / "backend/tests/branch_limits.json").read_text("utf-8"))
    now = {}
    for f in sorted(APP.rglob("*.py")):
        for fn in ast.walk(ast.parse(f.read_text("utf-8"))):
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                key = f"{f.relative_to(APP).as_posix()}:{fn.name}"
                now[key] = max(now.get(key, 0), branches(fn))
    over = {k: n for k, n in now.items() if n > limits.get(k, CEILING)}
    assert not over, f"갈림길이 늘었음(새 함수 상한 {CEILING}, 나머지는 branch_limits.json): {over}"
    loose = {k: (v, now.get(k, 0)) for k, v in limits.items() if now.get(k, 0) < v}
    assert not loose, f"줄었으니 branch_limits.json도 낮춘다(표, 지금): {loose}"


def _prompts() -> dict[str, str]:
    """모델에 보내는 지시문: dialogue·inference 모듈의 이름에 SYSTEM이 든 글 상수와 덧붙이는 글."""
    import app.dialogue
    import app.inference
    out = {}
    for pkg in (app.dialogue, app.inference):
        for m in pkgutil.iter_modules(pkg.__path__):
            mod = importlib.import_module(f"{pkg.__name__}.{m.name}")
            for k, v in vars(mod).items():
                if isinstance(v, str) and ("SYSTEM" in k or k in ("REF_RULE", "FIX_JSON")):
                    out[f"{m.name}.{k}"] = hashlib.sha256(v.encode("utf-8")).hexdigest()[:16]
    return out


def test_ai_prompts_match_the_evaluated_ones():
    locks = json.loads(LOCKS.read_text("utf-8"))["prompts"]
    now = _prompts()
    assert set(now) == set(locks), "지시문이 늘거나 없어짐 — 평가하고 tests/eval/prompt_locks.json에 적는다"
    changed = [f"{k}: 다시 재기 `{locks[k]['eval']}` (마지막 {locks[k]['measured']}: {locks[k]['score']})" for k in now if now[k] != locks[k]["sha"]]
    assert not changed, "지시문이 바뀜 — 실제 모델로 평가한 뒤 확인값·날짜·점수를 함께 고친다:\n" + "\n".join(changed)
    assert all(v["eval"] and v["measured"] and v["score"] for v in locks.values())
