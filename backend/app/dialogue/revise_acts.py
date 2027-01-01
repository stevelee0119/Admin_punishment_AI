"""달라진 점 읽기의 행위 기록: 값이 적힌 자리 찾기와 고쳐 적기, 어느 일인지 고르기."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..services import allegation as A_
from .revise_values import Tok, _sq, tokens
from .revise_words import CUES, SENT_KEYS, _strip_josa


_KIND_OF_KEY = {"time_text": "time", "leave_from": "time", "leave_to": "time", "count_text": "count", "amount": "amount", "when": "when"}


# ---------- 행위 보기 ----------
def _vals(act: dict) -> dict[str, str]:
    return {k: c["value"] for k, c in act["fields"].items()
            if k != "sentence_from" and isinstance(c, dict) and c.get("knowledge_state") == "known" and isinstance(c.get("value"), str) and c["value"]}


def _as_act(act: dict, work: dict[str, str]) -> dict:
    f = {k: v for k, v in act["fields"].items() if k not in work}
    f.update({k: {"value": v, "knowledge_state": "known"} for k, v in work.items()})
    return {**act, "fields": f}


def sentence_of(case: dict, act: dict, work: dict[str, str] | None = None) -> str:
    """그 일의 징계혐의사실 문장(의무 조항·결론 줄은 빼고)."""
    lines = A_.compose_act(case, _as_act(act, work) if work is not None else act).split("\n")
    return next((x for x in lines if x.startswith(("징계혐의자는", "그럼에도"))), "")


def _base_date(work: dict[str, str]) -> str | None:
    return work.get("date_exact") or work.get("date_start")


def spots(work: dict[str, str], kind: str) -> list[tuple[str, object, Tok | None]]:
    """그 종류의 값이 적힌 자리: (칸, 값, 글 속 위치 또는 None)."""
    out: list[tuple[str, object, Tok | None]] = []
    if kind == "date":
        mode = work.get("date_mode")
        keys = ("date_exact",) if mode == "exact" else ("date_start", "date_end") if mode == "range" else ()
        return [(k, work[k], None) for k in keys if work.get(k)]
    if kind == "time":
        for k in ("time_text", "leave_from", "leave_to"):
            for m in re.finditer(r"\d{2}:\d{2}", work.get(k, "")):
                out.append((k, m.group(0), Tok("time", m.group(0), m.start(), m.end(), m.group(0))))
    elif kind == "count":
        m = re.search(r"(\d+)\s*회", work.get("count_text", ""))
        if m:
            out.append(("count_text", int(m.group(1)), None))
    elif kind == "amount":
        for t in tokens(work.get("amount", ""), "amount"):
            out.append(("amount", t.canon, t))
    for k in SENT_KEYS:
        for t in tokens(work.get(k, ""), kind):
            out.append((k, t.canon, t))
    return out


def _fmt(kind: str, key: str, old_raw: str | None, new: Tok) -> str:
    """새 값을 그 자리의 적는 방식에 맞춘다."""
    if kind == "time":
        if key in ("time_text", "leave_from", "leave_to"):
            return new.canon
        c = str(new.canon)  # 글 칸은 기록 문체로('밤 열 시 반' → '22시 30분', '오후 6시 40분' → '18시 40분')
        return f"{int(c[:2])}시" + (f" {int(c[3:])}분" if c[3:] != "00" else "") if re.fullmatch(r"\d{2}:\d{2}", c) else re.sub(r"\s+", " ", new.raw)
    if kind == "count":
        if key == "count_text":
            return "1회" if new.canon == 1 else f"총 {new.canon}회"
        unit = re.search(r"회|번|차례", old_raw or "")
        return f"{new.canon}{unit.group(0) if unit else '회'}"
    if kind == "amount":
        return re.sub(r"\s+", " ", new.raw) if key == "amount" and " " in (old_raw or "") else _sq(new.raw)
    return str(new.canon)


def _put(work: dict[str, str], key: str, tok: Tok | None, value: str) -> None:
    if tok is None:
        work[key] = value
    else:
        cur = work[key]
        work[key] = cur[: tok.start] + value + cur[tok.end:]


def _retime(work: dict[str, str], key: str, new: Tok) -> None:
    """이탈 시작·종료 시각 칸을 고친다. 시작 시각은 일시 칸과 행위 글에도 적혀 있으므로 같은 값이 적힌 자리를 함께 고친다."""
    cur = work.get(key)
    if key == "leave_from" and cur:
        for k, c, tok in sorted(spots(work, "time"), key=lambda s: (s[0], -(s[2].start if s[2] else 0))):
            if c == cur and k not in ("leave_from", "leave_to"):
                _put(work, k, tok, _fmt("time", k, tok.raw if tok else work.get(k), new))
    work[key] = new.canon


@dataclass
class Read:
    items: list[dict] = field(default_factory=list)   # 고칠 항목(path·value)
    said: bool = False        # 달라진 값·고쳐 말하는 꼴을 읽었는가
    ask: str | None = None    # 'act': 어느 일인지 가릴 수 없음 / 'spot': 그 일의 어느 값인지 가릴 수 없음
    kind: str | None = None   # ask일 때 무엇을 물을지(값 종류)
    same: bool = False        # 말한 새 값이 지금 혐의사실의 값과 같다(고칠 것 없음)


_GENERIC = {"아니라", "아니고", "말고", "확인", "조사", "실제", "사실", "달라", "바뀌", "진술", "결과", "처음", "원래", "다시"}


def _content_words(text: str) -> list[str]:
    ws = [_strip_josa(w)[0] for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", text)]
    return [w for w in ws if len(w) >= 2 and w not in CUES and w[:2] not in _GENERIC]


def _pick_act(acts: list[dict], works: dict, n: int | None, sent: str, holders: list[str] | None) -> dict | None:
    """어느 일인가: 번호 → 하나뿐인 일 → 옛 값이 적힌 일(하나일 때) → 말 속 낱말이 가장 많이 든 일(하나일 때)."""
    if n is not None:
        return next((a for a in acts if a["position"] == n), None)
    if len(acts) == 1:
        return acts[0]
    if holders and len(set(holders)) == 1:
        return next(a for a in acts if a["id"] == holders[0])
    pool = [a for a in acts if not holders or a["id"] in holders]
    words = set(_content_words(sent))

    def score(a):
        w = works[a["id"]]
        body = " ".join(w.get(k, "") for k in ("content", "specific", "location", "target", "means"))
        return sum(1 for x in words if x in body)
    best = max((score(a) for a in pool), default=0)
    top = [a for a in pool if best and score(a) == best]
    return top[0] if len(top) == 1 else None
