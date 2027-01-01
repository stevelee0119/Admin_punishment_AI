"""한글에서 고쳐 저장한 HWPX를 읽어 무엇이 바뀌었는지 찾는다(2026-12-12 사용자 요청: 한글에서 저장하면 우측 초안·사건 정보에 반영).

방법: 프로그램이 만들어 연 파일(원본)과 한글에서 저장한 파일의 글을 줄 단위로 견준다(`difflib`). 바뀐 줄마다
- 혐의사실 문장 줄 → 그 행위의 '사용자가 직접 고친 문장'(act_sentence), 의무 문장 줄 → 의무 근거(duty_basis)
- 프로그램이 채운 칸 값이 든 줄 → 그 칸의 새 값(앞뒤 서식 글자는 그대로일 때만)
- 비워 둔 칸 → 그 칸에 표지 글자를 넣어 한 번 더 만든 파일로 자리를 찾아 새 값
- 그 밖(서식 글자를 고침·줄을 더하거나 지움)은 '서식 칸 밖 수정'으로 센다(free) — 저장한 파일을 그 문서로 쓴다.
값을 짐작하지 않는다: 앞뒤 글자로 자리를 확정하지 못하면 칸 값으로 옮기지 않는다(파일에는 남음).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from . import layout

MARK_L, MARK_R = "", ""  # 비워 둔 칸 자리 찾기용 표지(사용자가 쓰지 않는 사용자 정의 영역 글자)
_MARK = re.compile(re.escape(MARK_L) + r"([^" + MARK_R + r"]+)" + re.escape(MARK_R))


def _n(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def lines(data: bytes) -> list[str]:
    """문서 글을 읽는 순서대로 줄 목록으로(표 안 문단 포함, 문단 안 줄바꿈도 나눔)."""
    out: list[str] = []
    for b in layout.walk(layout.extract(data)):
        if b["type"] == "p":
            out += "".join(r["text"] for r in b["runs"]).split("\n")
    return out


@dataclass
class Readback:
    values: dict[str, str] = field(default_factory=dict)       # 칸 키 → 새 값(바뀐 것만)
    sentences: dict[str, str] = field(default_factory=dict)    # 행위 id → 새 혐의사실 문장
    duties: dict[str, str] = field(default_factory=dict)       # 행위 id → 새 의무 문장
    free: list[str] = field(default_factory=list)              # 칸으로 옮기지 못한 바뀐 줄(새 글)
    changed: bool = False                                       # 글이 하나라도 달라졌는가


def _pairs(a: list[str], b: list[str]) -> tuple[dict[int, int], list[tuple[int | None, int | None]]]:
    """원본 줄 번호 → 저장한 파일 줄 번호(같거나 자리가 대응하는 줄), 그리고 바뀐 줄 쌍(원본, 새)."""
    sm = SequenceMatcher(None, [_n(x) for x in a], [_n(x) for x in b], autojunk=False)
    where: dict[int, int] = {}
    changes: list[tuple[int | None, int | None]] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            where.update({i1 + k: j1 + k for k in range(i2 - i1)})
            continue
        if tag == "replace" and i2 - i1 == j2 - j1:  # 같은 수의 줄이 바뀜: 자리대로 짝
            for k in range(i2 - i1):
                where[i1 + k] = j1 + k
                changes.append((i1 + k, j1 + k))
            continue
        # 줄 수가 다름(더하거나 지움): 비슷한 줄끼리 짝짓고 나머지는 더함·지움
        rest_b = list(range(j1, j2))
        for i in range(i1, i2):
            best = max(rest_b, key=lambda j: SequenceMatcher(None, _n(a[i]), _n(b[j])).ratio(), default=None)
            if best is not None and SequenceMatcher(None, _n(a[i]), _n(b[best])).ratio() >= 0.6:
                where[i] = best
                changes.append((i, best))
                rest_b.remove(best)
            else:
                changes.append((i, None))
        changes += [(None, j) for j in rest_b]
    return where, changes


def _between(old_line: str, value: str, new_line: str) -> str | None:
    """old_line 안의 value 자리에 new_line이 넣은 글. 앞뒤 글자가 그대로일 때만(아니면 None)."""
    k = old_line.find(value)
    if k < 0:
        return None
    pre, suf = old_line[:k], old_line[k + len(value):]
    if not (new_line.startswith(pre) and new_line.endswith(suf)) or len(new_line) < len(pre) + len(suf):
        # 띄어쓰기만 달라졌을 수 있다: 앞뒤를 띄어쓰기 없이 견준다
        np_, ns = _n(pre), _n(suf)
        nl = _n(new_line)
        if not (nl.startswith(np_) and nl.endswith(ns)) or len(nl) < len(np_) + len(ns):
            return None
        return nl[len(np_): len(nl) - len(ns) if ns else None].strip()
    return new_line[len(pre): len(new_line) - len(suf) if suf else None].strip()


def _frame(marked_line: str, key: str, values: dict[str, str]) -> tuple[str, str]:
    """표지 줄에서 이 칸 앞뒤 글(다른 칸 표지는 원래 값으로 되돌림)."""
    ph = MARK_L + key + MARK_R
    k = marked_line.find(ph)
    back = lambda t: _MARK.sub(lambda m: values.get(m.group(1)) or "", t)  # noqa: E731
    return back(marked_line[:k]), back(marked_line[k + len(ph):])


def _marked_keys(marked: bytes | None, count: int) -> tuple[list[str], dict[int, list[str]]]:
    """비워 둔 칸에 넣은 표지로 줄마다 어느 칸인지 안다. 표지를 넣어도 줄 구조가 같을 때만 자리로 쓴다."""
    m = lines(marked) if marked is not None else []
    if len(m) != count:
        return [], {}
    return m, {i: _MARK.findall(t) for i, t in enumerate(m) if _MARK.search(t)}


def _act_line(out: Readback, act_lines: list[tuple[str, str, str, str]], old: str, new: str) -> bool:
    """혐의사실 줄을 고친 것이면 그 행위의 문장·의무 문장으로 옮긴다."""
    hits = [(aid, kind, term) for aid, kind, text, term in act_lines if _n(text) == _n(old)]
    if not hits:
        return False
    aid, kind, _t = hits[-1]
    term = next(t for x, k, t in hits if x == aid and k == kind)
    text = _n(new).replace(term, "징계혐의자") if term and term != "징계혐의자" else _n(new)
    if text:
        (out.sentences if kind == "sentence" else out.duties)[aid] = text
    return True


def _cell_line(out: Readback, values: dict[str, str], keys: list[str], marked_line: str, old: str, new: str) -> bool:
    """고친 줄이 어느 칸의 값인지 알면 그 칸 값으로 옮긴다."""
    took = False
    for key in keys:  # 표지로 자리를 아는 칸: 앞뒤 서식 글자가 그대로면 그 사이가 새 값
        pre, suf = _frame(marked_line, key, values)
        got = _between(pre + "\u0002" + suf, "\u0002", new)
        if got is not None and _n(got) != _n(values.get(key) or ""):
            out.values[key] = got
        took = took or got is not None
    if keys:
        return took
    for key, val in values.items():  # 여러 줄 값(줄 목록 칸): 원래 줄이 든 줄을 찾음
        for part in val.split("\n") if "\n" in (val or "") else []:
            if part and _n(part) == _n(old):
                out.values[key] = out.values.get(key, val).replace(part, _n(new), 1)
                took = True
    return took


def read_back(orig: bytes, edited: bytes, values: dict[str, str], marked: bytes | None,
              act_lines: list[tuple[str, str, str, str]]) -> Readback:
    """values: 칸 키 → 원본에 채운 글(여러 줄이면 줄바꿈으로 이음). marked: 비워 둔 칸에 표지를 넣어 만든 파일(없으면 None).
    act_lines: (행위 id, 'sentence'|'duty', 원본 문서에 보인 줄, 문서 용어) — 혐의사실 줄을 행위 칸으로 옮길 때 쓴다."""
    a, b = lines(orig), lines(edited)
    out = Readback()
    where, changes = _pairs(a, b)
    out.changed = bool(changes)
    if not changes:
        return out
    marked_lines, key_at = _marked_keys(marked, len(a))
    for i, j in changes:
        if i is None or j is None:
            if j is not None and _n(b[j]):
                out.free.append(b[j])
            elif i is not None and _n(a[i]):
                out.free.append(f"(지움) {a[i]}")
            continue
        keys = key_at.get(i, [])
        if not _act_line(out, act_lines, a[i], b[j]) and not _cell_line(out, values, keys, marked_lines[i] if keys else "", a[i], b[j]):
            out.free.append(b[j])
    return out
