"""규칙이 떼어 내지 못한 고치는 말을 AI가 읽는다(2027-01-01): AI는 항목과 새 값만 고르고(fixread) 반영 여부는 여기서 원문과 대조해 정한다."""
from __future__ import annotations

import copy
import re

from ..domain import fields as F
from ..domain.util import known
from . import cells, copy as C, late_when, questions as QS, shape as SH
from .amend_targets import (
    AI_FROM, _acts, _by_name, _kind, _mine, _most, _names_other, _narrow, _now, _own_ts, _which, answered, hits, label, shown,
)
from .amend_values import Amend, _set
from .amend_words import _MAY_FIX, _asks, _asks_fix, _dotted, _old_part, _sq, _swap, _value
from .engine_interp import _member_resize


def _dated_from_said(new: str, now: str, text: str) -> list[str] | None:
    """일시: 지금 값과 달라진 수가 모두 말에 있으면 그 수들. 오후 시각·'반'·두 자리 연도는 풀어서 견준다."""
    d, n = late_when.dt_parts(_dotted(new)), late_when.dt_parts(_dotted(now))
    diff = [k for k in ("y", "md", "hm") if d[k] is not None and d[k] != n[k]]
    nums = {int(x) for x in re.findall(r"\d+", text)}
    nums |= {x + 12 for x in nums if x < 12} if re.search(r"오후|저녁|밤|낮", text) else set()
    nums |= {0} | ({30} if re.search(r"시\s*반", text) else set()) | {x + 2000 for x in nums if 20 <= x < 100}
    was = [int(x) for x in re.findall(r"\d+", str(n["md"] or ""))]
    got = [int(x) for k in diff for i, x in enumerate(re.findall(r"\d+", str(d[k]))) if not (k == "md" and was[i: i + 1] == [int(x)])]
    return [str(x) for x in got] if diff and all(x in nums for x in got) else None


def from_said(t: str, new: str, now: str, text: str) -> list[str] | None:
    """AI가 낸 새 값에서 지금 값과 달라진 부분들. 말에 없는 것이 섞였거나 달라진 것이 없으면 None.
    AI는 말한 부분을 지금 값과 합쳐 내기도 한다('같은 날 16:20' → '2026. 12. 8. 16:20') — 합친 것은 받아들이고 지어낸 것은 버린다."""
    if _kind(t) == "dated":
        return _dated_from_said(new, now, text)
    ws = [w for w in new.split() if w not in now.split()]
    return ws if ws and all(_sq(w) in _sq(text) for w in ws) else None


def _best(t: str, ts: list[str], text: str, case: dict, act: dict | None, step: int) -> list[str]:
    """AI가 고른 항목, 또는 말이 더 뚜렷이 가리킨 같은 종류의 항목. 똑같이 가리키는 항목이 더 있으면 모두(묻는다). 가리킨 낱말이 없으면 []."""
    why = {o: hits(o, case, text) for o in ts if _kind(o) == _kind(t)}
    if not why[t]:
        return []
    more = [o for o in why if why[o] > why[t]]
    if more:
        top = [o for o in more if all(why[o] >= why[x] for x in more)]
        return top if len(top) == 1 else more
    same = [o for o in why if why[o] == why[t]]
    return _narrow(same, "", case, act, step) if len(same) > 1 else same


def _ai_fix(res: Amend, t: str, ts: list[str], new: str, parts: list[str], said_all: str, blank: bool, act: dict | None, case: dict, step: int,
            st: dict, extractor) -> set[int]:
    """AI가 고른 항목·새 값을 확인해 반영하거나 묻는다. 돌려줌: 그 값이 든 문장의 순번(받아들이지 않았으면 빈 집합)."""
    cands = _best(t, ts, said_all, case, act, step)
    bits = from_said(cands[0], new, shown(cands[0], case, act), said_all) if cands else None
    where = {i for i, p in enumerate(parts) if bits and any(re.search(rf"(?<!\d){b}(?!\d)", p) if b.isdigit() else _sq(b) in _sq(p) for b in bits if b != "0")}
    if not bits or any(SH.conjecture(parts[i]) for i in where):
        return set()  # 그 항목을 가리킨 낱말이 말에 없거나, 말에 없는 값이거나, 짐작일 뿐이면 넣지 않는다
    if blank and res.ask and res.ask.get("target") in (*cands, None):
        res.ask = None  # 새 값을 찾았다
    if len(cands) > 1:
        res.ask = res.ask or _which(sorted(cands, key=ts.index), "·".join(sorted(hits(t, case, said_all))), act, new, case)
        return where
    t, now = cands[0], str(_now(cands[0], case, act)[0] or "")
    merged = any(_sq(w) not in _sq(said_all) for w in new.split())  # AI가 지금 값과 합쳐 낸 값
    sent = next((p for p in parts if bits[0] in p), "")
    old = "" if _kind(t) == "dated" or merged else _old_part(now, sent[: sent.find(bits[0])])
    said = _swap(now, old, new) if old else _value(new)[0]
    if not _set(res, t, act, said, case, st, extractor):
        res.ask = res.ask or {"target": t, "act": act["id"] if act else None, "text": C.AMEND_UNREAD.format(said=said, label=label(t, case))}
    return where


def _fixes(p: str, text: str, ts: list[str], mine: set[str], cur: cells.Question | None, case: dict, st: dict, extractor) -> bool:
    """AI에게 보일 문장인가: 고쳐 달라는 말이거나, 고치는 말일 수 있거나 다른 항목을 가리키는데 지금 질문의 답으로 읽히지 않는 말."""
    if _asks_fix(p):
        return True
    free = any(t in F.FIELDS and F.FIELDS[t].kind in ("text", "free") for t in mine)  # 글 칸은 무슨 말이든 답으로 읽혀 가르는 근거가 못 된다
    if _MAY_FIX.search(p) and (free or _asks_fix(text)):
        return True
    return bool(_MAY_FIX.search(p) or _names_other(p, ts, mine, case)) and not _answers(p, cur, case, st, extractor)


def _answers(p: str, cur: cells.Question | None, case: dict, st: dict, extractor) -> bool:
    """지금 질문의 규칙이 이 문장을 답으로 읽는가('교육대로 통보해요'): 읽으면 다른 항목을 고치는 말로 보지 않는다."""
    if cur is None or not QS.of(cur.slot).late:
        return False
    return bool(QS.answer(cur.slot, cur, case, p, copy.deepcopy(st), extractor)[0])


def _on_old_value(res: Amend, p: str, case: dict) -> bool:
    """방금 고친 항목의 옛 값이 틀렸다는 말뿐인 문장('15일은 잘못 넣은 겁니다'): 더 고칠 것이 없다."""
    nums = re.findall(r"\d+", p)
    was = [known(case["case_fields"].get(i["path"].rsplit("/", 1)[-1])) for i in res.items if i["path"].startswith("/case/")]
    return bool(nums and _asks_fix(p) and any(isinstance(v, str) and {int(x) for x in nums} <= {int(x) for x in re.findall(r"\d+", v)} for v in was))


def _ask_unread(res: Amend) -> Amend:
    """새 값을 읽지 못한 마디를 떼고 그 항목의 새 값을 묻는다."""
    for clause, ask in res.unread:
        res.ask = res.ask or ask
        res.rest = res.rest.replace(clause, "", 1).strip(" .,")
    return res


def _take_read(res: Amend, got: list, ts: list[str], parts: list[str], fixing: list[str], mine: set[str], said_all: str, blank: bool, act: dict | None,
               case: dict, step: int, st: dict, extractor) -> set[int]:
    """AI가 고른 항목·새 값마다 확인해 반영하거나 묻는다. 돌려줌: 그 값들이 든 문장의 순번."""
    used: set[int] = set()
    for n, quote in got:
        within = [p for p in parts if quote in p]
        if any(p not in fixing or mine & set(_most([ts[n], *_own_ts(mine)], p, case)) for p in within):
            continue  # 그 값은 지금 질문의 항목을 말한 문장에 있다
        used |= _ai_fix(res, ts[n], ts, quote, parts, said_all, blank, act, case, step, st, extractor)
    return used


def _tell_left(res: Amend, left: set[int], parts: list[str], ts: list[str], picked: list[str], case: dict) -> None:
    """고친 것 말고 다른 항목을 고치는 말인데 읽지 못한 문장을 알린다."""
    for i in left:
        if any(hits(t, case, parts[i]) for t in ts) and not any(hits(t, case, parts[i]) for t in picked):
            res.notes.append(C.AMEND_LEFT.format(t=parts[i].rstrip(" .")))


def _drop_old_value_talk(res: Amend, case: dict) -> list[str]:
    """남은 말의 문장들. 방금 고친 항목의 옛 값이 틀렸다는 말뿐인 문장은 뺀다."""
    parts = SH.sentences(res.rest.strip())
    left = [p for p in parts if not _on_old_value(res, p, case)]
    if len(left) < len(parts):
        res.rest = " ".join(left)
    return left


def _ask_which_item(res: Amend, parts: list[str], fixing: list[str], clear: set[int], others: set[int]) -> None:
    """AI도 읽지 못한 고치는 말: 고쳐 달라는 말이 뚜렷하면 어느 항목인지 묻고 그 문장들을 뗀다. 뚜렷하지 않으면 지금 질문의 답으로 둔다."""
    if any(_asks_fix(p) for p in fixing):
        res.ask = res.ask or {"text": C.AMEND_WHICH_ITEM}
        _keep_only(res, parts, clear | others)


def _keep_only(res: Amend, parts: list[str], used: set[int]) -> None:
    """처리한 문장을 뗀 나머지를 지금 질문의 답으로 남긴다."""
    res.rest = " ".join(p for i, p in enumerate(parts) if i not in used)


def _left_to_ai(res: Amend, blank: bool, case: dict, step: int) -> bool:
    """AI가 읽을 것이 남았는가. 위원 수를 다시 말한 것은 그 질문이 읽는다."""
    return step >= AI_FROM and bool(res.rest.strip()) and (blank or not res.ask) and not _member_resize(case, step, res.rest)


def _places(parts: list[str], picked: list[str]) -> set[int]:
    """고른 문장들의 순번(같은 문장이 두 번 있으면 둘 다)."""
    return {i for i, p in enumerate(parts) if p in picked}


def _ask_fixer(fixer, ts: list[str], cur: cells.Question | None, said: str, case: dict, act: dict | None) -> list[tuple[int, str]]:
    """AI에게 이미 답한 항목들을 보이고 고칠 항목의 순번과 새 값을 받는다. AI가 없거나 답을 읽지 못하면 빈 목록."""
    if not fixer:
        return []
    return fixer([(label(t, case), shown(t, case, act)) for t in ts], cur.text if cur else "", said, lambda name: _by_name(name, ts, case)) or []


def read_rest(res: Amend, said_all: str, case: dict, step: int, st: dict, cur: cells.Question | None, extractor, fixer) -> Amend:
    """규칙이 떼어 내지 못한 말 가운데 고치는 말을 AI가 읽는다. 읽지 못하면: 고쳐 달라는 말이 뚜렷할 때만 저장하지 않고 묻고, 아니면 그대로 둔다."""
    blank = bool(res.ask and "value" not in res.ask and "cands" not in res.ask)  # 무엇을 고칠지만 말하고 새 값은 다른 문장에 있다
    if not _left_to_ai(res, blank, case, step):
        return _ask_unread(res)
    parts = _drop_old_value_talk(res, case)
    text, mine, act = res.rest, _mine(case, step, st, cur), (_acts(case)[0] if len(_acts(case)) == 1 else None)
    ts = [t for t in answered(case) if t not in mine]
    fixing = [p for p in parts if not _asks(p) and _fixes(p, text, ts, mine, cur, case, st, extractor)]
    if not fixing and not res.unread:
        return res
    got = _ask_fixer(fixer, ts, cur, said_all if blank else text, case, act)
    used = _take_read(res, got, ts, parts, fixing, mine, said_all, blank, act, case, step, st, extractor)
    clear = _places(parts, [p for p in fixing if _asks_fix(p) or _MAY_FIX.search(p)])
    if used:
        _tell_left(res, clear - used, parts, ts, [ts[n] for n, _q in got], case)
        _keep_only(res, parts, used | clear)
        return res
    if res.unread:
        return _ask_unread(res)
    near = _places(parts, [p for p in fixing if any(late_when.dt_parts(p).values()) and _names_other(p, ts, mine, case)])  # 고칠 항목을 말한 이웃 문장
    if blank:
        _keep_only(res, parts, clear | near)  # 무엇을 고칠지는 이미 묻는다
    else:
        _ask_which_item(res, parts, fixing, clear, near)
    return res
