"""이미 답한 항목을 항목 이름으로 다시 말한 마디를 떼어 그 항목만 고친다(2027-01-01 사용자 지시: 기존에 입력한 것과 다른 정보의 수정을 정교하게).

'위원회 장소는 여단 소회의실로 변경되었습니다', '처분일 2026. 12. 19.', '본관 2층입니다. 계급은 병장으로 수정해 주세요.'
① 말을 문장·마디로 나눈다 ② 마디 첫머리의 항목 이름을 칸 약속 표(domain.fields.called)에서 **글자 그대로** 찾는다 — 이름의 일부만 맞는
것은 찾은 것이 아니다('위원회 장소'는 '장소'가 아니다) ③ 그 항목의 값 꼴로 읽고 검사한다. 날짜·일시는 말한 부분만 바꾼다
④ 둘 이상의 항목을 가리키는 이름('장소')이면 짐작하지 않고 묻는다 ⑤ 떼고 남은 말은 지금 질문의 답으로 돌려준다.
지금 질문이 묻는 항목과 아직 묻지 않은 항목은 대상이 아니다(예전 흐름이 읽는다). 모든 단계에 같은 규칙을 쓴다.
말의 꼴 amend_words · 항목 찾기 amend_targets · 값 읽기 amend_values · 이유·사유 amend_reasons · AI amend_ai · 개조식 amend_prose.
"""
from __future__ import annotations

import copy
import re

from ..domain import fields as F
from . import cells, copy as C, place as P, questions as QS, shape as SH
from .amend_ai import read_rest
from .amend_reasons import _reasons
from .amend_targets import (
    AI_FROM, _acts, _contradicts, _described, _kind, _mine, _narrow, _nouns, _now, _passed, _pick_act, _targets, _typed, _which, label, words,
)
from .amend_values import Amend, _fix_one, _set
from .amend_words import _ANNOUNCE, _ONLY, _as_typed, _asks, _clauses, _heads, _join, _memo_ok, _sq, _value
from .engine_base import _ORD
from .engine_msgs import _show
from .engine_slots import _FILLER
from .engine_text import _SHORT_YES, _bare


_NO = re.compile(r"(?:아니(?:요|오|에요|예요|야)?|아뇨|아닙니다)(?:[,.]?(?:그대로|고치지|바꾸지|수정하지)\S*)?")  # '고칠까요?'에 아니라고 한 말(띄어쓰기 뺌)


def take(case: dict, step: int, st: dict, cur: cells.Question | None, text: str, extractor, fixer=None) -> Amend:
    """말에서 이미 답한 항목을 고친 마디를 떼어 낸다."""
    return read_rest(_take(case, step, st, cur, text, extractor), text, case, step, st, cur, extractor, fixer)


def _take(case: dict, step: int, st: dict, cur: cells.Question | None, text: str, extractor) -> Amend:
    mine = _mine(case, step, st, cur)
    near: str | None = None

    def find(clause: str):
        if "각각" in clause:
            return None  # '조치일과 처분일을 각각 …, …로': 값과 항목의 짝을 규칙으로 짓지 않는다
        d = _described(clause, case)
        if d:
            return d[0], _acts(case)[0] if len(_acts(case)) == 1 else None, d[1], d[2], d[3]
        for name, rest, josa in _heads(clause):
            act, nm = _pick_act(case, name, cur)
            if nm in F.GENERIC_WHY:
                v = _value(rest, josa)  # '이유는 …' 또는 고치는 말·옛 값이 함께 있는 말만('이유도 없이 …'·'사유가 생겨서 …'는 이름이 아니다)
                ts = _reasons(case, step, st, cur, mine, text, clause, v) if josa in ("은", "는", ":", "：") or (josa and josa != "도" and (v[1] or v[2])) else []
                return (ts, act, rest, josa, nm) if ts else None
            pair = re.split(r"(?:과|와|및|·)", nm) if _ONLY.match(rest.rstrip(".!~ ")) else []
            if len(pair) > 1 and all(_targets(x, case, step, near, mine) for x in pair):  # '소속과 직책이 변경되었습니다'
                return pair, None, rest, josa, nm
            if nm in F.GENERIC_PLACE | F.GENERIC_WHEN and not near and not _value(rest, josa)[1]:
                return None  # '날짜는 2026. 11. 28.입니다': 무엇의 날짜인지 알 수 없다 — 지금 질문의 답으로 둔다(고치는 말이 있을 때만 고침)
            ts = [t for t in _targets(nm, case, step, near, mine) if t.split("/")[0] != "act" or _acts(case)]
            if ts:
                return ts, act, rest, josa, nm
        return None

    keep: list[str] = []
    res, cut = Amend(""), False
    starts = lambda c: find(c) is not None or any(nm in F.GENERIC_PLACE | F.GENERIC_WHEN for nm, _r, _j in _heads(c))  # noqa: E731
    parts = _clauses(text, lambda c: starts(SH.lead_off(c))) if "각각" not in text else SH.sentences(text.strip())
    for clause in parts:
        hit = None if _asks(clause) else find(SH.lead_off(clause))
        if hit is None:
            keep.append(clause)
            near = None
            continue
        if hit[4] in F.GENERIC_PLACE | F.GENERIC_WHEN and not _value(hit[2], hit[3])[0] and len(parts) > 1:
            keep.append(clause)  # '…24일이었네요. 일자 정정 부탁드리고': 무엇의 일자인지는 다른 마디가 말했다
            continue
        near = hit[0][0] if len(hit[0]) == 1 else near
        other = hit[4] in F.GENERIC_WHY and cur is not None and QS.of(cur.slot).new_act  # '이유는 …'만으로는 새 일이 아니다: 적힌 일의 동기
        left = _clause(res, clause, hit, mine - set(hit[0]) if other else mine, case, step, st, extractor)
        cut = cut or left != clause
        if left:
            keep.append(left)
    if res.items:
        keep = [x for x in keep if not _ANNOUNCE.match(x.strip())]  # '하나만 고칠게요': 고칠 것을 이미 고쳤다
    res.rest = text if not cut else _join(keep, text)
    res.rest = _own(res.rest, mine, case, step)  # 떼어 낸 것이 없으면 말을 바꾸지 않는다(글 한 칸을 묻는 질문의 이름표·요청 말끝만 뗀다)
    return res


_PLEASE = re.compile(r"(?:으로|로|라고|고)\s*(?:적어|기재해?|기록해?|작성해?|표시해?|써|넣어|입력해?|해)\s*(?:주\S*|부탁\S*|바랍니다|바람|요망)\s*[.!]*$")


def _own(text: str, mine: set[str], case: dict, step: int) -> str:
    """글 한 칸을 묻는 질문의 답에서 그 칸의 이름('찾아오는 방법은 …')과 적어 달라는 말끝('…로 적어 주세요')을 뗀다 — 문서에 그대로 들어간다."""
    ts = [t for t in mine if t in F.FIELDS]
    if step < AI_FROM or len(ts) != 1 or len(mine) != 1 or F.FIELDS[ts[0]].type != "text" or len(SH.sentences(text.strip())) != 1:
        return text
    for name, rest, josa in _heads(text):
        if josa and name in F.names_of(ts[0]) and not _asks(text):
            text = rest
            break
    none = re.fullmatch(r"(.{2,20}?)(?:은|는|이|가)?\s*없(?:습니다|음|어요|었습니다|었음|었어요)[.!\s]*", text.strip())
    if none and _nouns(none.group(1)) and _nouns(none.group(1)) <= words(ts[0], case) | {"특이", "사항", "특이사항", "내용"}:
        return "없음"  # '통지 관련 특이사항은 없습니다'
    m = _PLEASE.search(text)
    return text[: m.start()].strip() if m and text[: m.start()].strip() and _memo_ok(text[: m.start()]) else text


def _for_question(clause: str, hit, mine: set[str], said: str, cue: bool, unsure: bool, step: int) -> str:
    """지금 질문이 묻는 항목을 말한 마디: 그 질문이 읽을 말. 항목 하나만 묻는 질문에 '통보처 인사과'처럼 적었으면 값만 남긴다."""
    ts, _act, rest, josa, nm = hit
    if nm in F.GENERIC_WHY:  # 사유를 묻는 질문의 답: '이유는'이라는 이름은 값이 아니다(문서에 그대로 들어간다)
        return clause if unsure or SH.deferred_topic(clause) else rest
    if cue and step >= 5 and said:  # '장소를 …로 바꿔 주세요'를 그 장소를 묻는 질문에 답했다: 새 값이 곧 답이다
        return said
    one = len({t for t in mine if t.startswith("case/") and _typed(t)}) == 1 and len(ts) == 1
    return said if one and not josa and not cue and _memo_ok(said) and not unsure else clause


def _amendable(ts: list[str], nm: str, old: str, cue: bool, case: dict, act: dict | None, step: int) -> list[str]:
    """고칠 수 있는 항목: 이미 적힌 칸, 지난 단계의 칸, 이 단계에서 곧 물을 칸(한 번에 여러 항목을 적은 말). 아직 오지 않은 단계의 항목은 아니다."""
    ts = [t for t in ts if t not in F.FIELDS or F.FIELDS[t].step <= step]
    if nm in F.GENERIC_WHY:
        return ts
    return _narrow([t for t in ts if cue or _now(t, case, act)[1] or _passed(t, step) or (_typed(t) and F.FIELDS[t].step == step)], old, case, act, step)


def _clause(res: Amend, clause: str, hit, mine: set[str], case: dict, step: int, st: dict, extractor) -> str | None:
    """항목 이름으로 시작한 마디 하나를 처리한다. 지금 질문의 답으로 남길 말(없으면 None)."""
    ts, act, rest, josa, nm = hit
    if "/" not in ts[0]:  # 값 없이 여러 항목이 바뀌었다고만 함
        res.ask = res.ask or {"text": C.AMEND_VALUES.format(label="·".join(ts), first=ts[0], second=ts[1])}
        return None
    own = any(t in mine for t in ts)
    if SH.conjecture(clause) and not own:  # '…변경될 수도 있습니다': 넣지 않고 넣지 않았다고 알린다
        res.notes.append(C.GUESS_SKIPPED.format(t=clause.rstrip(" .")))
        return None
    said, cue, old = _value(rest, josa, str(_now(ts[0], case, act)[0] or ""))
    unsure = SH.undecided(rest) or SH.defers(rest) or SH.waits(rest)
    if own:
        return _for_question(clause, hit, mine, said, cue, unsure, step)
    if unsure or not (josa or _memo_ok(said)):
        return clause
    ts = _amendable(ts, nm, old, cue, case, act, step)
    if not ts:
        return clause
    ask = _which(ts, _as_typed(clause, nm), act, said, case)
    if not ask and (_contradicts(old, ts[0], case, act) or (nm in F.GENERIC_WHY and not (cue or old))):  # '이유는 …'만으로는 그 항목을 고치는 말인지 뚜렷하지 않다
        ask = {"target": ts[0], "act": act["id"] if act else None, "value": said, "sure": False, "text": C.AMEND_OTHER_OLD.format(
            label=label(ts[0], case), now=_show(_now(ts[0], case, act)[0]), said=said)}
    if ask:
        res.ask = res.ask or ask
        return None
    return _fix_one(res, clause, ts[0], act, said, cue, old, case, st, extractor)


def _picked(a: dict, bare: str, case: dict) -> str | None:
    """번호나 이름으로 고른 항목."""
    n = re.match(r"^(\d)(?:번|번이요|번입니다|번이에요|이요)?$", bare)
    if n:
        return a["cands"][int(n.group(1)) - 1] if 0 < int(n.group(1)) <= len(a["cands"]) else None
    named = [x for x in a["cands"] if _sq(label(x, case)) in bare and len(bare) <= len(_sq(label(x, case))) + 6]
    return named[0] if len(named) == 1 else None


def _no_value(a: dict, text: str, case: dict) -> Amend | None:
    """'무엇으로 고칠까요?'에 값이 아닌 말로 답함: 기다려 달라는 말·군말·맞장구면 되물은 것을 그대로 두고, 모른다·아니라고 하면 고치지 않는다."""
    said, name = text.strip(), label(a["target"], case)
    if _SHORT_YES.fullmatch(_bare(said).strip()) or _FILLER.match(said) or P.asks_wait(said) or SH.defers(said) or SH.waits(said) or SH.looks_up(said):
        return Amend("", ask={**a, "text": C.HOLD + " " + C.AMEND_VALUE.format(label=name)})
    return Amend("", notes=[C.AMEND_KEPT.format(label=name)]) if SH.undecided(said) or _NO.fullmatch(_sq(_bare(said)).rstrip(".!")) else None


_NUMBER = re.compile(r"\d[\d.:\s]*(?:년도?|월|일|시|분|경|명|인)?")


def _for_current(t: str, text: str, case: dict, st: dict, cur: cells.Question | None, extractor) -> bool:
    """날짜·위원 수를 되물었는데 지금 질문의 답을 말했는가('근신 10일 3표, 견책 2표'): 날짜와 그 항목 이름 말고 다른 내용이 있고, 지금 질문이 읽는다."""
    if cur is None or (_kind(t) != "dated" and t != "member/count") or not _nouns(_NUMBER.sub(" ", text)) - words(t, case):
        return False
    return bool(QS.answer(cur.slot, cur, case, text, copy.deepcopy(st), extractor)[0])


def answer(case: dict, step: int, st: dict, text: str, extractor, cur: cells.Question | None = None) -> Amend | None:
    """되물은 것에 대한 답: 번호·이름으로 고르거나 새 값만 말함. 답이 아니면 None(되묻기는 한 번만 유지)."""
    a = st.pop("amend", None)
    if not a:
        return None
    acts = _acts(case)
    act = next((x for x in acts if x["id"] == a.get("act")), acts[0] if len(acts) == 1 else None)
    t, said = a.get("target"), a.get("value") or ""
    bare = _sq(_bare(text)).rstrip(".!")
    if a.get("which_act"):
        n = re.match(r"^(첫|두|세|네|다섯|\d)", bare)
        act = next((x for x in acts if n and x["position"] == _ORD.get(n.group(1))), None)
        t = a["which_act"] if act and len(bare) <= 10 else None
    elif a.get("cands"):
        t = _picked(a, bare, case)
    elif a.get("sure") is False:  # '…로 고칠까요?'
        if not _SHORT_YES.fullmatch(_bare(text).strip()):
            return Amend("", notes=[C.AMEND_KEPT.format(label=label(t, case))]) if _NO.fullmatch(bare) else None
    elif none := _no_value(a, text, case):
        return none
    else:
        said = "" if _asks(text) or _for_current(t, text, case, st, cur, extractor) else _value(text)[0]
        t = t if said else None
    if not t:
        return None
    res = Amend("")
    if not said:
        res.ask = {"target": t, "act": act["id"] if act else None, "text": C.AMEND_VALUE.format(label=label(t, case))}
        return res
    return res if _set(res, t, act, said, case, st, extractor) else None
