"""직접 고친 혐의사실 문장(act_sentence)을 사건 정보와 맞춘다(2027-01-01 사용자 결정: 옛 값을 찾아 바꾸는 안).

한글이나 말로 혐의사실 문장을 직접 고치면 그 문장이 그대로 문서에 쓰인다. 그 뒤 일시·장소·횟수 등을 고쳐 말하면 사건 정보만 바뀌고
문장에는 옛 값이 남던 결함을 고친다. 칸마다 규칙을 두지 않는다: 고치기 전과 뒤의 사건 정보로 프로그램 문장을 각각 만들어
달라진 낱말을 찾고, 직접 고친 문장에서 그 옛 낱말을 새 낱말로 바꾼다. 찾지 못하거나 어느 것인지 정할 수 없으면 바꾸지 않고
돌려준다(대화가 담당자에게 묻는다). 값을 저장하는 한 곳(apply.apply_values)에서 부르므로 어느 길로 고쳐 말해도 같다.
"""
from __future__ import annotations

import difflib
import re

from ..domain.util import known
from ..services import allegation as AL
from .revise_words import _JOSA_ALL, _strip_josa, josa_for

_DATE = r"\d{4}\.\s\d{1,2}\.\s\d{1,2}\."
_TOKEN = re.compile(rf"{_DATE}|\S+")
_EDGE = r"(?<![0-9A-Za-z가-힣])"
_SUFFIX = re.compile(r"(?<=\d)경$|[.,]$")


def _diff(old: str, new: str) -> list[tuple[str, str]]:
    """두 문장에서 달라진 낱말 묶음 (옛, 새). 낱말 수가 같으면 하나씩 짝짓는다."""
    a, b = _TOKEN.findall(old), _TOKEN.findall(new)
    out: list[tuple[str, str]] = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        if i2 - i1 == j2 - j1:
            out += list(zip(a[i1:i2], b[j1:j2]))
        else:
            out.append((" ".join(a[i1:i2]), " ".join(b[j1:j2])))
    return out


def _core(old: str, new: str) -> tuple[str, str]:
    """뒤에 붙은 말('경'·마침표·같은 자리의 조사)을 뗀 값."""
    if re.fullmatch(_DATE, old):
        return old, new
    o, n = _SUFFIX.sub("", old), _SUFFIX.sub("", new)
    (ob, oj), (nb, nj) = _strip_josa(o), _strip_josa(n)
    return (ob, nb) if oj and nj else (o, n)


def _pattern(value: str) -> re.Pattern:
    """문장에서 그 값을 찾는 꼴. 날짜는 '2026년 11월 3일'로 적은 것도 같은 값이다."""
    if re.fullmatch(_DATE, value):
        y, m, d = re.findall(r"\d+", value)
        return re.compile(rf"(?<!\d){y}(?P<y>\.|년)\s*0?{m}(?P<m>\.|월)\s*0?{d}(?P<d>\.|일)")
    return re.compile(_EDGE + re.escape(value) + (r"(?!\d)" if value[-1:].isdigit() else ""))


def _put(m: re.Match, new: str) -> str:
    if "y" in (m.groupdict() or {}) and re.fullmatch(_DATE, new):
        y, mo, d = re.findall(r"\d+", new)
        return f"{y}{m['y']} {mo}{m['m']} {d}{m['d']}"
    return new


def _swap(sentence: str, old: str, new: str) -> str | None:
    """값 하나를 바꾼 문장. 없거나 둘 이상이면(어느 것인지 정할 수 없으면) None."""
    hits = list(_pattern(old).finditer(sentence))
    if len(hits) != 1:
        return None
    m = hits[0]
    tail, put = sentence[m.end():], _put(m, new)
    j = re.match(r"(" + "|".join(map(re.escape, _JOSA_ALL)) + r")(?=[\s,.]|$)", tail)
    if j:
        tail = josa_for(put, j.group(1)) + tail[j.end():]
    return sentence[: m.start()] + put + tail


def resync(sentence: str, old_rule: str, new_rule: str, before: str | None = None) -> tuple[str, list[tuple[str, str]]]:
    """(맞춘 문장, 찾지 못해 남긴 (옛 값, 새 값)). 문장이 이미 새 값을 말하면 그대로 둔다.
    before: 이 말로 고치기 전의 문장. 새 값이 그때보다 늘었으면 말한 구절을 이미 바꾼 것이라 다른 같은 값은 건드리지 않는다."""
    said = sentence
    left: list[tuple[str, str]] = []
    for old, new in _diff(old_rule, new_rule):
        o, n = _core(old, new)
        if o == n or (n and before and len(_pattern(n).findall(said)) > len(_pattern(n).findall(before))):
            continue
        got = _swap(sentence, o, n) if o else None
        if got is not None:
            sentence = got
        elif not (n and _pattern(n).search(sentence)) and (o, n) not in left:
            left.append((o, n))
    return sentence, left


def _clock(sentence: str, before: str, rule: str) -> str:
    """고쳐 말한 시각이 말한 꼴('22시 10분')로 들어왔으면 그 문장이 쓰던 꼴('22:10')로 적는다."""
    if re.search(r"\d시(?!간)", before):
        return sentence
    for h, m in re.findall(r"\b(\d{2}):(\d{2})", rule):
        mm = rf"\s*{int(m)}분" if int(m) else r"(?:\s*0{1,2}분)?"
        sentence = re.sub(rf"(?<!\d)0?{int(h)}시(?!간){mm}", f"{h}:{m}", sentence)
    return sentence


def rule(case: dict, act: dict, fields: dict) -> str:
    """직접 고친 글을 빼고 지금 사건 정보로 만든 프로그램 문장."""
    return AL.rule_sentence(case, {**act, "fields": {k: v for k, v in fields.items() if k != "act_sentence"}}) or ""


def shown(left: list) -> str:
    return ", ".join(f"‘{o}’→‘{n}’" if o and n else f"‘{n or o}’" for o, n in left)


def _stay(case: dict, act: dict, mine: dict, base: str) -> tuple[str, list, str, str]:
    """(맞춘 문장, 찾지 못해 남긴 것, 고치기 전 프로그램 문장, 고친 뒤 프로그램 문장). 직접 고친 문장이 없던 일이면 말한 문장 그대로."""
    f, was = act["fields"], known(act["fields"].get("act_sentence"))
    after = {**f, **{k: {"value": it.get("value"), "knowledge_state": it.get("knowledge_state", "known")} for k, it in mine.items()}}
    old, new = rule(case, act, f), rule(case, act, after)
    if not was or not set(mine) - {"act_sentence"}:
        return base, [], old, new
    return *resync(_clock(base, was, new), old, new, before=was), old, new


def sync_items(case: dict, items: list[dict]) -> tuple[list[dict], list[dict]]:
    """저장할 항목에 직접 고친 문장을 맞춘 항목을 더한다. 돌려주는 값: (항목, 남은 것 [{"act_id","left"}]).
    sentence_from에는 '문장이 사건 정보와 맞았던 때의 프로그램 문장'을 적어 둔다 — 작성 완료 때 남은 불일치를 여기서부터 계산한다."""
    gaps: list[dict] = []
    for act in case.get("acts") or []:
        pre, f = f"/acts/{act['id']}/", act["fields"]
        mine = {it["path"][len(pre):]: it for it in items if it["path"].startswith(pre)}
        said, was = mine.get("act_sentence"), known(f.get("act_sentence"))
        base = (said or {}).get("value") or was
        if not base or not mine or "sentence_from" in mine:
            continue
        fixed, left, old, new = _stay(case, act, mine, base)
        if fixed != base:
            items = [it for it in items if it is not said] + [{"path": pre + "act_sentence", "value": fixed, "knowledge_state": "known"}]
            base = fixed
        if left:
            gaps.append({"act_id": act["id"], "left": [list(x) for x in left]})
        src = known(f.get("sentence_from")) or (old if was else new)
        if not resync(base, src, new)[1]:
            src = new  # 남은 것이 없다: 지금 사건 정보와 맞는 문장
        if src != known(f.get("sentence_from")):
            items = [*items, {"path": pre + "sentence_from", "value": src, "knowledge_state": "known"}]
    return items, gaps
