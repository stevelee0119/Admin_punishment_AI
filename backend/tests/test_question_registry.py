"""질문 정의 묶음(app/dialogue/questions)의 구조 시험(2026-12-27 질문 단위 재편).

질문 하나의 동작이 여러 파일의 표와 분기로 흩어지는 것을 막는다. 항목마다 그 구조가 만들어진 단계에서 켠다
(설계서 docs/superpowers/specs/2026-12-27-질문단위재편-design.md §4.6).
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from app.dialogue import copy as C
from app.dialogue import questions as QS
from app.dialogue import turn_state

DIALOGUE = Path(__file__).resolve().parents[1] / "app" / "dialogue"
_NAME = re.compile(r"[a-z_0-9]+")
TEXT_IN_CODE = {"material_dates"}  # 질문 글을 코드가 만든다(작성일이 빠진 자료 이름을 넣어서)


def _strings(node) -> list[str]:
    return [c.value for c in ast.walk(node) if isinstance(c, ast.Constant) and isinstance(c.value, str)]


def _results(node) -> list[str]:
    """식이 낼 수 있는 글자 값: 조건식은 두 갈래의 결과만(조건 속 상수는 질문 이름이 아니다)."""
    if isinstance(node, ast.Constant):
        return [node.value] if isinstance(node.value, str) else []
    if isinstance(node, ast.IfExp):
        return _results(node.body) + _results(node.orelse)
    if isinstance(node, ast.BoolOp):
        return [r for v in node.values for r in _results(v)]
    return []


def _left_names(n) -> list[str]:
    """빈 칸 차례대로 묻기의 질문 이름: _first_left(cf, (칸, 질문), …)·_pair_left(cf, 질문, (칸, 글), …)."""
    f = getattr(n.func, "id", "")
    if f == "_first_left":
        return [t.elts[1].value for t in n.args[1:]]
    return [n.args[1].value] if f == "_pair_left" else []


def _part_names() -> set[str]:
    """비위 유형별 요소 질문(step1._KIND_PARTS의 둘째 칸)."""
    from app.dialogue.questions import step1  # noqa: PLC0415
    return {part[1] for parts in step1._KIND_PARTS.values() for part in parts}  # noqa: SLF001


def made_names() -> dict[str, set[str]]:
    """코드가 만드는 질문 이름: Question(…)·_q(…)의 첫 인수(조건식 속 상수 포함)와 slot에 넣는 글자 값."""
    out: dict[str, set[str]] = {s: {"step1.py"} for s in _part_names()}
    for p in sorted(DIALOGUE.rglob("*.py")):
        for n in ast.walk(ast.parse(p.read_text("utf-8"))):
            if isinstance(n, ast.Call) and n.args:
                for c in _left_names(n):
                    out.setdefault(c, set()).add(p.name)
                f = n.func
                name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
                if name in ("Question", "_q"):
                    for c in _results(n.args[0]):
                        if _NAME.fullmatch(c):
                            out.setdefault(c, set()).add(p.name)
            if isinstance(n, ast.Assign) and re.search(r"(^|\.)slot$", ast.unparse(n.targets[0])):
                for c in _strings(n.value):
                    if _NAME.fullmatch(c):
                        out.setdefault(c, set()).add(p.name)
    return out


def test_every_question_the_code_makes_is_defined():
    made = made_names()
    assert len(made) >= 90  # 못 찾으면 시험이 비어 통과한다
    missing = {s: sorted(where) for s, where in made.items() if s not in QS.QUESTIONS}
    assert not missing, f"questions/에 정의가 없는 질문 이름: {missing}"


def test_asked_questions_have_their_text_in_copy():
    """단계에서 묻는 질문은 copy.ASK에 글이 있다(코드가 글을 만드는 질문 제외). 정의에는 문구를 복사하지 않는다."""
    no_text = sorted(s.slot for s in QS.QUESTIONS.values() if s.asked and s.steps and s.slot not in C.ASK and s.slot not in TEXT_IN_CODE)
    assert not no_text, no_text
    assert not set(C.WHY) - set(QS.QUESTIONS), "copy.WHY에 정의가 없는 질문 이름"


def test_definitions_are_all_collected_and_statically_imported():
    """questions/의 모듈은 모두 __init__이 이름을 적어 불러온다 — 설치본 묶음(PyInstaller)이 빠뜨리지 않게, 정의가 조용히 빠지지 않게."""
    files = {p.stem for p in (DIALOGUE / "questions").glob("*.py")} - {"__init__", "spec"}
    helpers = {"common_late", "ask", "registry", "act_details"}  # 정의가 없는 모듈(여러 질문이 함께 쓰는 읽기 함수, 질문 만들기 도우미, 등록부)
    assert files - helpers == {m.__name__.rsplit(".", 1)[1] for m in QS._MODULES}  # noqa: SLF001
    src = (DIALOGUE / "questions" / "__init__.py").read_text("utf-8")
    assert all(re.search(rf"^from \. import .*\b{f}\b|^from \.{f} import ", src, re.M) for f in files)
    assert all(s.slot == k for k, s in QS.QUESTIONS.items())


def test_unknown_names_read_as_blank_definition():
    """예전 판이 저장한 대화의 질문 이름 등 등록되지 않은 이름은 성질이 모두 꺼진 빈 정의(오류로 턴을 끝내지 않는다)."""
    blank = QS.of("예전_질문")
    assert (blank.guide, blank.verbatim, blank.read_skip, blank.reask_free, blank.date_only, blank.reread) == (None, False, False, False, None, None)
    assert (blank.read, blank.unknown, blank.unknown_act, blank.unknown_flags, blank.late, blank.takes_filler) == (None, None, None, (), False, False)
    assert QS.of(None).slot == ""
    with pytest.raises(KeyError):
        QS.spec("예전_질문")


def test_tables_moved_into_definitions_do_not_come_back():
    """정의로 옮긴 표가 예전 자리에 다시 생기지 않는다."""
    from app.dialogue import engine_base, engine_interp, engine_msgs, engine_public, plan  # noqa: PLC0415
    gone = [(plan, "SLOT_GUIDE"), (plan, "WHY_ID"), (engine_base, "_LEGACY"), (engine_base, "_ADVICE_ONLY"),
            (engine_public, "_VERBATIM_SLOTS"), (engine_public, "_INDIRECT_SLOTS"), (engine_public, "_DATE_ONLY_SLOTS"),
            (engine_interp, "_READ_SKIP_SLOTS"), (engine_interp, "_REREAD_SLOTS"), (engine_interp, "_REASK_FREE"),
            (engine_msgs, "_PRIOR_EXAMPLE")]
    from app.dialogue import late  # noqa: PLC0415
    gone += [(late, "SLOTS"), (late, "_STEP6_LATER"), (late, "_TRACK_DATES"), (late, "answer"), (late, "unknown"), (late, "_e")]  # 과제 3
    from app.dialogue import engine, engine_read, engine_slots  # noqa: PLC0415
    gone += [(engine_slots, "_answer"), (engine_slots, "_unknown_items"), (engine, "_answer"), (engine, "_unknown_items"),
             (engine_slots, "_NOT_A_COUNT"), (engine_read, "_CREATES"), (engine_slots, "_CREATES"), (engine, "_slot_labels"),
             (engine_read, "_ONE_FIELD"), (engine_read, "_FREE_SLOTS")]  # 과제 4
    back = [f"{m.__name__.rsplit('.', 1)[1]}.{name}" for m, name in gone if hasattr(m, name)]
    assert not back, back


def test_reread_order_is_kept():
    """'앞서 답한 질문으로 다시 읽기'는 순서가 뜻이 있다(가까운 질문부터): 옮기기 전의 순서 그대로."""
    assert QS.ordered("reread") == ("service_number", "position", "at_act", "notice", "decision", "not_required_reason", "warning",
                                    "execution", "number", "violation", "duty", "charge")


def _trees(root: Path):
    for p in sorted(root.rglob("*.py")):
        yield p, ast.parse(p.read_text("utf-8"))


def test_questions_do_not_call_the_engine():
    """정의는 엔진(턴 흐름)을 거꾸로 부르지 않는다 — 아래 층(engine_text·late의 읽기 도우미 등)만 쓴다.
    멈추기 신호(BaseException)를 삼키는 except도 두지 않는다."""
    bad = []
    for p, tree in _trees(DIALOGUE / "questions"):
        for n in ast.walk(tree):
            if isinstance(n, ast.ImportFrom):
                mods = {(n.module or "").split(".")[0]} | ({a.name for a in n.names} if not n.module else set())
                if n.level >= 2 and (mods & {"engine", "engine_interp"} or any(m.startswith("turn_") for m in mods)):
                    bad.append((p.name, n.lineno, "엔진을 부름"))
            if isinstance(n, ast.ExceptHandler) and (n.type is None or (isinstance(n.type, ast.Name) and n.type.id == "BaseException")):
                bad.append((p.name, n.lineno, "모든 예외를 잡음"))
    assert not bad, bad


# 함수 안 import로 서로를 부르는 대화 모듈 묶음(설계서 §2). 묶음 안에서 '누가 누구를 함수 안에서 부르는가'의 짝 수가 늘지 않아야 한다.
_CYCLE = {"change", "engine", "engine_base", "engine_text", "engine_ctx", "engine_read", "engine_slots", "engine_msgs", "engine_public",
          "engine_interp", "interpret", "late", "place", "plan", "revise", "questions",
          "turn_send", "turn_finish", "turn_state", "turn_edit", "turn_open", "turn_interpret", "turn_answer", "turn_apply", "read_common", "read_fix", "read_topic",
          "read_base", "read_place", "read_act", "read_change", "targets", "fix_resolve", "change_words", "change_check", "polarity",
          "early_material", "early_victim", "late_when", "late_members", "late_recusal", "late_attend",
          "revise_values", "revise_words", "revise_acts", "revise_text"}
_LAZY_PAIRS_MAX = 0  # 시작할 때 12 → 과제 3·5에서 8 → 과제 8에서 0(change↔revise는 한자어 수 읽기를 revise로, interpret↔engine_interp는
# 앞 질문 도우미를 interpret로, place·engine_read·interpret는 도우미가 정의된 아래 모듈을 맨 위에서 바로 부름). 허용 목록 없음


def test_lazy_imports_inside_the_cycle_do_not_grow():
    pairs = set()
    for p, tree in _trees(DIALOGUE):
        me = p.stem if p.parent == DIALOGUE else p.parent.name
        if me not in _CYCLE:
            continue
        for fn in ast.walk(tree):
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for n in ast.walk(fn):
                    if isinstance(n, ast.ImportFrom) and n.level >= 1:
                        for t in ([n.module.split(".")[0]] if n.module else [a.name for a in n.names]):
                            if t in _CYCLE and t != me:
                                pairs.add((me, t))
    assert len(pairs) <= _LAZY_PAIRS_MAX, sorted(pairs)


# 질문 정의가 가져다 쓰는 아래 층(읽기 도우미). 이 모듈들은 맨 위 import로 위 층(질문·순서·턴 흐름)에 닿지 않아야 한다 —
# 닿으면 questions/가 이 모듈을 불러오는 순간 서로를 기다리다 실패한다.
_LOWER = ("read_base", "read_place", "read_act", "read_change", "change_reply", "cells", "frames", "engine_text", "engine_base", "engine_ctx", "engine_read", "engine_slots", "late", "place", "early", "revise", "change",
          "polarity", "early_material", "early_victim", "late_when", "late_members", "late_recusal", "late_attend", "revise_values", "revise_words",
          "revise_acts", "revise_text", "change_words", "change_check")
_UPPER = {"questions", "plan", "interpret", "engine_msgs", "engine_public", "engine_interp", "engine",
          "turn_send", "turn_finish", "turn_state", "turn_edit", "turn_open", "turn_interpret", "turn_answer", "turn_apply", "read_common", "read_fix", "read_topic",
          "targets", "fix_resolve"}


def test_lower_layer_does_not_reach_the_question_layer():
    top: dict[str, set[str]] = {}
    for p, tree in _trees(DIALOGUE):
        if p.parent != DIALOGUE:
            continue
        deps: set[str] = set()
        for n in tree.body:
            if isinstance(n, ast.ImportFrom) and n.level == 1:
                deps |= {n.module.split(".")[0]} if n.module else {a.name for a in n.names}
        top[p.stem] = deps

    def reach(m: str, seen: set[str]) -> set[str]:
        for d in top.get(m, ()):
            if d not in seen:
                seen.add(d)
                reach(d, seen)
        return seen
    bad = {m: sorted(reach(m, set()) & _UPPER) for m in _LOWER}
    assert not {m: v for m, v in bad.items() if v}, bad


def test_late_questions_are_read_by_their_definition():
    """질문은 모두 정의에 답 읽기가 있고(엔진이 직접 받는 되묻기·끝 표시와 삭제된 이름만 예외), 등록되지 않은 이름은 아무것도 읽지 않는다(오류 없이)."""
    no_reader = {"done", "sentence_gap", "which_act", "confirm_place", "confirm_answer",   # 단계 끝 표시와 되묻기: 엔진의 대기 처리가 답을 받는다
                 "changes", "points"}                                      # 지금은 만들지 않는 이름
    assert {s.slot for s in QS.QUESTIONS.values() if s.read is None} == no_reader
    empty = {"case_fields": {}, "members": [], "parties": [], "acts": []}
    assert tuple(QS.answer("예전_질문", None, empty, "네", {})) == ([], [], None, [])

    class _Q:
        slot = "예전_질문"
    assert QS.unknown_items(_Q(), empty, {}) == ([], [])


# 질문 이름이 여럿 든 표 가운데 questions/ 밖에 두는 것과 그 까닭. 여기에 없는 표가 생기면 정의의 성질로 옮긴다.
_TABLES_ALLOWED = {
    "copy.ASK", "copy.EXAMPLE", "copy.WHY", "copy.RECOMMENDING",   # 문구: 화면에 보이는 말은 copy.py 한 파일에 질문 이름으로 둔다
    "change_check.ANCHOR_KEYS", "change_check._WHOLE_KEYS",                    # 행위 칸 이름(질문 이름과 글자가 같을 뿐)
    "edit._ACT_SLOT",                                              # 행위 칸 → 그 칸을 묻는 질문(칸에 관한 표)
}


def _literal_keys(node) -> tuple[list[str], int]:
    if isinstance(node, (ast.Set, ast.Tuple, ast.List)):
        return [e.value for e in node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)], len(node.elts)
    if isinstance(node, ast.Dict):
        return [k.value for k in node.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)], len(node.keys)
    return [], 0


def test_no_new_question_tables_outside_definitions():
    """질문 이름을 모은 표(집합·묶음·사전의 열쇠)가 questions/ 밖에 새로 생기지 않는다: 질문의 성질은 그 질문의 정의에 적는다."""
    found = set()
    for p, tree in _trees(DIALOGUE):
        if p.parent != DIALOGUE:
            continue
        for n in ast.walk(tree):
            if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
                name, value = n.targets[0].id, n.value
            elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.value is not None:
                name, value = n.target.id, n.value
            else:
                continue
            got, total = _literal_keys(value)
            hit = [x for x in got if x in QS.QUESTIONS]
            if total >= 2 and len(hit) >= 2 and len(hit) >= total * 0.6:
                found.add(f"{p.stem}.{name}")
    assert found <= _TABLES_ALLOWED, sorted(found - _TABLES_ALLOWED)


_ORDER_FUNCS = ("_act_question", "_frame_question", "_kind_question", "_forgery_question", "_order_warning", "_order_legality", "_order_approval")


def ordered_names() -> set[str]:
    """순서 함수(단계 모듈의 order…와 일 단위 질문 고르기)가 돌려줄 수 있는 질문 이름."""
    out = _part_names()
    for p, tree in _trees(DIALOGUE / "questions"):
        for fn in ast.walk(tree):
            if isinstance(fn, ast.FunctionDef) and (fn.name.startswith("order") or fn.name in _ORDER_FUNCS):
                for n in ast.walk(fn):
                    if isinstance(n, ast.Call):
                        out.update(_left_names(n))
                    if isinstance(n, ast.Call) and n.args and getattr(n.func, "id", "") in ("Question", "_q"):
                        out.update(c for c in _results(n.args[0]) if _NAME.fullmatch(c))
    return out


def test_every_ordered_question_has_a_reader():
    """순서 함수가 돌려주는 이름은 모두 정의에 있고, 묻는 질문이며, 답 읽기가 있다. 단계마다 순서 함수가 하나씩 있다."""
    names = ordered_names()
    assert len(names) >= 85  # 못 찾으면 시험이 비어 통과한다
    bad = sorted(n for n in names if n not in QS.QUESTIONS or not QS.of(n).asked or QS.of(n).read is None)
    assert not bad, bad
    assert sorted(QS.ORDER) == list(range(1, 11))


def test_plan_is_a_thin_front():
    """plan.py에는 next_question 하나만 정의한다(순서는 단계 모듈에, 나머지는 다시 내보내기)."""
    tree = ast.parse((DIALOGUE / "plan.py").read_text("utf-8"))
    defined = [n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))]
    defined += [t.id for n in tree.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)]
    assert defined == ["next_question"], defined


# ---- questions/ 밖의 질문 이름 비교(설계서 §4.4)
# 턴 흐름 자체를 가리키는 이름: 엔진이 직접 비교해도 된다(단계 끝 표시·되묻기·고치기)
_FLOW_NAMES = {"done", "which_act", "confirm_answer", "confirm_place", "confirm_snapshot", "correction"}
# 그 밖에 남긴 비교: (모듈.함수, 질문 이름) → 횟수와 까닭. 줄어들기만 한다 — 새 비교가 필요하면 정의의 성질로 적는다.
_COMPARES_ALLOWED = {
    # '달라진 점': 턴의 여러 지점(읽기 전 거르기·AI 읽기·'변경 있음' 표시)에 걸친 그 질문만의 처리. 한 자리에서 부를 수 없고,
    # 쓰는 곳이 하나뿐인 훅을 만들지 않기로 해 엔진에 남긴다
    ("turn_edit._asking_change", "change"): 1, ("turn_interpret._take_corrections", "change"): 1,
    ("turn_interpret._judge_intent", "change"): 1, ("turn_answer._turn_slot", "change"): 1, ("turn_answer._take_fix", "change"): 1,
    ("turn_answer._heard_unknown", "change"): 1,
    # 추천 질문 꾸미기(후보 목록·기다림 예상): 질문 메시지를 만드는 곳(turn_send)의 일
    ("turn_send._question_msg", "duty"): 1, ("turn_send._question_msg", "charge"): 1, ("turn_send._rec_wait", "duty"): 1,
    ("fix_resolve._reread_as", "duty"): 1,    # 앞 질문 다시 읽기: 의무 조항은 문장을 그대로 적지 않고 번호·조문으로만 읽는다
    ("turn_interpret._judge_intent", "acts"): 1,  # 행위 구조 해석(AI)은 행위 질문 전용 경로
    ("turn_answer._heard_unknown", "subject"): 1,  # 대상자를 하나도 듣지 못했으면 '모름'으로 넘기지 않는다
    ("engine_interp._fully_read", "subject"): 1, ("engine_interp._fully_read", "position"): 1,  # 규칙이 남김없이 읽은 대상자·직책 답(AI 미호출, 12-09)
    ("targets._slot_paths", "victim_prefs"): 2, ("targets._slot_paths", "victim_request"): 1,  # 피해자 질문의 칸 전체(이미 답한 칸 포함)
    ("engine_interp._takes_date", "when"): 1,    # 일시 질문은 칸 이름에 날짜 낱말이 없어도 날짜를 받는다
    ("read_topic._next_items", "duty"): 1, ("fix_resolve._prev_items", "duty"): 1,  # 의무 조항 칸으로 간 조각도 번호·조문으로만 읽는다
    ("engine_public._place_step", "record"): 1,  # 의결서 진술란 AI 나누기
}


# 질문 이름과 글자가 같은 낱말('when'·'amount'·'location' …)을 견주지만 질문이 아닌 식: 행위·사건 칸 이름, 값의 종류, 경로 첫 마디, 되묻기 종류
_NOT_A_QUESTION = {
    "k", "key", "keys", "spec.key", "cmd.key", "FIELDS[k][1]", "FIELDS[labs[l2]][1]", "kinds.get(lab)",    # 칸 이름과 그 종류
    "kind", "c.kind", "cat", "scope", "s.scope", "cmd.scope", "parts[0]", "m['type']",
    "pend.get('need')", "tn.pend0.get('need')", "(tn.st.get('pending') or {}).get('need')",
}


def name_compares() -> dict[tuple[str, str], int]:
    """questions/ 밖에서 질문 이름(slot)을 글자 값과 비교하는 자리: (모듈.함수, 질문 이름) → 횟수."""
    out: dict[tuple[str, str], int] = {}
    for p, tree in _trees(DIALOGUE):
        if p.parent != DIALOGUE:
            continue
        for fn in ast.walk(tree):
            if not isinstance(fn, ast.FunctionDef):
                continue
            for n in ast.walk(fn):
                if not isinstance(n, ast.Compare):
                    continue
                sides = [n.left, *n.comparators]
                # 질문 이름과 견주는 식: 이름이 무엇이든(slot·q_name …) 질문 이름 글자와 견주면 센다. 질문이 아닌 것(칸·값 종류·범위)을
                # 가리키는 식만 _NOT_A_QUESTION에 적어 뺀다
                if any(ast.unparse(x) in _NOT_A_QUESTION for x in sides):
                    continue
                for x in sides:
                    # 견주는 글자 값만 센다(a["position"]처럼 칸을 꺼내는 글자는 견주는 값이 아니다)
                    for v in [r for e in x.elts for r in _results(e)] if isinstance(x, (ast.Tuple, ast.Set, ast.List)) else _results(x):
                        if v in QS.QUESTIONS:
                            k = (f"{p.stem}.{fn.name}", v)
                            out[k] = out.get(k, 0) + 1
    return out


def test_engine_compares_question_names_only_where_allowed():
    """엔진이 질문 이름으로 갈라지는 곳은 턴 흐름 이름과 허용 목록뿐이다. 질문마다 다른 동작은 정의의 성질·읽기·claim에 적는다."""
    got = name_compares()
    assert sum(got.values()) >= 20  # 못 찾으면 시험이 비어 통과한다
    over = {k: n for k, n in got.items() if k[1] not in _FLOW_NAMES and n > _COMPARES_ALLOWED.get(k, 0)}
    assert not over, f"허용 목록에 없는 질문 이름 비교: {over}"
    stale = {k: n for k, n in _COMPARES_ALLOWED.items() if got.get(k, 0) < n}
    assert not stale, f"줄어든 비교는 허용 목록에서도 줄인다: {stale}"


def test_per_act_marks_match_the_order_functions():
    """일마다 묻는 질문 표시(per_act)는 순서 함수가 일을 붙여 만드는 질문과 같다(1단계 행위 요소, 2단계 의무 조항·건명)."""
    made = _part_names()
    for p, tree in _trees(DIALOGUE / "questions"):
        for fn in ast.walk(tree):
            if isinstance(fn, ast.FunctionDef) and (fn.name in _ORDER_FUNCS[:4] or (p.stem == "step2" and fn.name == "order")):
                for n in ast.walk(fn):
                    if isinstance(n, ast.Call) and n.args and getattr(n.func, "id", "") == "_q":
                        made.update(c for c in _results(n.args[0]) if _NAME.fullmatch(c))
    assert made == {s.slot for s in QS.QUESTIONS.values() if s.per_act and s.asked}


def test_special_answers_live_in_the_definition():
    """그 질문만의 답 받기(의무 조항 고르기)와 '모른다'는 답의 특례(일시·피해자 의사·자료 작성일)는 정의에 있다."""
    assert [s.slot for s in QS.QUESTIONS.values() if s.claim] == ["duty"]
    assert sorted(s.slot for s in QS.QUESTIONS.values() if s.unknown_said) == ["material_dates", "victim_prefs", "when"]
    assert sorted(s.slot for s in QS.QUESTIONS.values() if s.own_fix) == ["change", "changes"]


# ---- 턴 상태(설계서 §4.5)
_TURN_FIELDS_MAX = 47  # 입력 14 + 단계가 넣는 값 33. 한 단계 안에서만 쓰는 값은 지역 변수로 둔다 — 늘리지 않는다


def test_turn_state_is_a_fixed_set_of_named_fields():
    """턴 객체는 이름·형이 적힌 칸만 담는다(아무 이름이나 붙일 수 없다). 단계 함수가 쓰는 이름은 모두 정의에 있고, 안 쓰는 칸은 없다."""
    import dataclasses  # noqa: PLC0415
    names = [f.name for f in dataclasses.fields(turn_state._Turn)]  # noqa: SLF001
    assert hasattr(turn_state._Turn, "__slots__") and len(names) <= _TURN_FIELDS_MAX  # noqa: SLF001
    turn = [n for p in sorted(DIALOGUE.glob("turn_*.py")) for n in ast.parse(p.read_text("utf-8")).body]
    used = {n.attr for fn in turn if isinstance(fn, ast.FunctionDef) for n in ast.walk(fn)
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "tn"}
    assert used == set(names), (sorted(used - set(names)), sorted(set(names) - used))
    tn = turn_state._Turn(db=None, case={}, step=1, text="", extractor=None, rid=None)  # noqa: SLF001
    with pytest.raises(AttributeError):
        tn.anything_else = 1
    with pytest.raises(AttributeError):
        tn.items  # 단계가 넣기 전에는 읽을 수 없다


# ---- 함수 안 import(설계서 §6 8단계)
APP = Path(__file__).resolve().parents[1] / "app"


def test_imports_inside_functions_each_have_a_reason():
    """함수 안에서 부르는 import는 까닭(무거운 모듈·순환·선택 기능 등)을 그 줄에 적은 것만 둔다. 까닭이 없으면 맨 위로 올린다."""
    bare = []
    for p, tree in _trees(APP):
        lines = p.read_text("utf-8").split("\n")
        for fn in ast.walk(tree):
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for n in ast.walk(fn):
                    if isinstance(n, (ast.Import, ast.ImportFrom)):
                        if not re.search(r"PLC0415\s*\S", " ".join(lines[n.lineno - 1:n.end_lineno])):
                            bare.append(f"{p.relative_to(APP)}:{n.lineno}")
    assert not bare, bare
