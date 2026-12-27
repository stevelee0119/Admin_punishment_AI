"""4단계 '달라진 점'의 되묻는 글: 읽은 값과 못 읽은 값을 가려 그것만 짚어 묻는다(사건 정보는 바꾸지 않음)."""
from __future__ import annotations

from . import cells as CL, copy as C, revise_acts, revise_values
from .engine_ctx import _ORD_KO
from .read_base import _eul, _eun, _short


def _said_acts(case: dict, n: int | None) -> list[dict]:
    """번호로 가리킨 일. 가리키지 않았으면 모든 일."""
    return [a for a in case["acts"] if a["position"] == n] or case["acts"]


def _acts_lines(case: dict) -> str:
    acts = [a for a in case["acts"] if revise_acts.sentence_of(case, a)]
    if len(acts) == 1:
        return revise_acts.sentence_of(case, acts[0])
    return "\n".join(f"{_ORD_KO.get(a['position'], str(a['position']) + ' 번째')} 일: {revise_acts.sentence_of(case, a)}" for a in acts)


def _record_text(case: dict, n: int | None) -> str:
    """그 일(가리키지 않았으면 모든 일)에 적힌 값을 이은 글."""
    return " ".join(str(CL.val(a["fields"], k) or "") for a in _said_acts(case, n) for k in a["fields"])


def _values_text(items: list[dict]) -> str:
    return " ".join(str(i.get("value") or "") for i in items)


def _left_values(case: dict, text: str, items: list[dict], n: int | None) -> list[str]:
    """말 속 값(시각·금액·횟수) 가운데 반영한 값에도, 지금 기록에도 없는 것(오후로 읽은 시각도 같은 값으로 본다)."""
    blob = _record_text(case, n) + " " + _values_text(items)
    out = []
    for kind in ("time", "amount", "count"):
        have = {x.canon for x in revise_values.tokens(blob, kind)}
        for t in revise_values.tokens(text, kind):
            if t.weak or t.canon in have or (kind == "time" and (revise_values._pm(t.canon) in have or str(t.canon) in blob)):  # noqa: SLF001
                continue
            out.append(t.raw)
    return out


def _rule_covers(case: dict, text: str, items: list[dict], n: int | None) -> bool:
    """규칙이 읽은 결과가 말 속 값(시각·금액·횟수)을 모두 썼는가. 쓰지 않은 값이 지금 기록에도 없으면(옛 값도 아님) False."""
    rec, got = _record_text(case, n), _values_text(items)
    for kind in ("time", "amount", "count"):
        for t in revise_values.tokens(text, kind):
            if t.weak:
                continue
            seen_in = lambda blob: any(x.canon in (t.canon, revise_values._pm(t.canon) if kind == "time" else t.canon)  # noqa: E731, SLF001
                                       for x in revise_values.tokens(blob, kind)) or (kind == "time" and str(t.canon) in blob)
            if not seen_in(got) and not seen_in(rec):
                return False
    return True


_VAL_NAMES = (("location", "장소"), ("target", "상대방"), ("means", "수단"), ("amount", "금액"), ("count_text", "횟수"),
              ("time_text", "시각"), ("leave_from", "이탈 시작"), ("leave_to", "이탈 종료"), ("circumstance", "이유"))


def _partial_reply(case: dict, text: str, items: list[dict], n: int | None) -> str:
    """규칙이 말의 일부만 읽은 때: 읽은 것을 보이고, 남은 값을 짚어 그것만 묻는다(저장하지 않음)."""
    read = []
    for it in items:
        aid, _, key = it["path"].removeprefix("/acts/").partition("/")
        name = dict(_VAL_NAMES).get(key)
        if name and it.get("value"):
            read.append(f"{name} ‘{it['value']}’")
    rec, got = _record_text(case, n), _values_text(items)
    left = [t.raw for kind in ("time", "amount", "count") for t in revise_values.tokens(text, kind)
            if not t.weak and not any(x.canon == t.canon for x in revise_values.tokens(got + " " + rec, kind))]
    head = f"{', '.join(read)}(으)로 읽었지만 " if read else ""
    return C.CHANGE_PARTIAL.format(said=_short(text), read=head, left="’, ‘".join(left) or "나머지")


def _unread_reply(case: dict, said: str, n: int | None) -> str:
    """읽지 못한 '달라진 점'에 대한 응답: 그 말을 되짚고 이 사건 기록의 실제 값을 보여 준다(같은 문구 되풀이 대신)."""
    acts = _said_acts(case, n)
    parts, example = [], ""
    for a in acts:
        vals = []
        for key, name in _VAL_NAMES:
            v = CL.val(a["fields"], key)
            if isinstance(v, str) and v.strip() and len(v) <= 30:
                vals.append(f"{name} ‘{v.strip()}’")
                if not example and key in ("location", "means", "target"):
                    example = f"{name}{_eun(name)} ○○였어요"
        if vals:
            head = f"{_ORD_KO.get(a['position'], str(a['position']) + ' 번째')} 일의 " if len(acts) > 1 else "지금 기록의 "
            parts.append(head + ", ".join(vals[:6]))
    if not parts:
        return C.CHANGE_HOW.format(acts=_acts_lines(case))
    short = _short(said)
    return (C.CHANGE_UNREAD.format(said=short, eul=_eul(short), acts_vals="; ".join(parts), example=example or "장소는 ○○였어요")
            + "\n" + C.CHANGE_NOW.format(acts=_acts_lines(case)))
