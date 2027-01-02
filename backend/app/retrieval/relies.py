"""프로그램이 기대는 조문(2027-01-02 근본 검토: 자료만 먼저 바뀌면 화면의 원문과 판정·문구가 서로 다른 법을 말하던 결함).

기한·정족수·호 번호·안내 문구는 코드에 있고 조문 원문은 자료 묶음으로 바뀐다. 코드가 기대는 조문마다 확인한 글의 지문(relies_table)을
항·호 단위로 적어 두고, 지금 시행 중인 글이 다르면 그 기준으로 판정하지 않는다. 지문은 `scripts/law_links.py`가 만들고,
코드가 말하는 조문이 표에 없거나 자료와 다르면 시험이 실패한다(개정되면 코드를 확인한 사람이 지문을 새로 적는다).
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import re
from functools import lru_cache
from typing import Iterable

from ..repositories.db import Database
from .passages import in_force
from .relies_table import KNOWN

_NOTE = re.compile(r"<[^<>]*\d{4}\.[^<>]*>|\[[^\[\]]*(?:\d{4}\.|이동|종전)[^\[\]]*\]")  # <개정 …>·[본조신설 …]
_HANG, _HO, _MOK = re.compile(r"[①-⑳]"), re.compile(r"(\d+(?:의\d+)?)\\?\.\s"), re.compile(r"([가-하])\.\s")
_REF = re.compile(r"(?P<article>[A-Z]+_[A-Z0-9]+:[^①-⑳]+?)(?P<unit>[①-⑳].*)?")
_CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"


def _squash(s: str) -> str:
    return re.sub(r"[\s·ㆍ‧･・]+", "", _NOTE.sub("", s))


def units(text: str) -> dict[str, str]:
    """조문을 항·호·목으로 나눈 글: {'①': …, '①3': …, '①3가': …}. 항이 없으면 ''로 시작한다."""
    hang = ho = ""
    out: dict[str, str] = {}
    for line in re.sub(r"(?<!^)(?=[①-⑳])", "\n", text or "").split("\n"):
        line = line.strip()
        if m := _HANG.match(line):
            hang, ho, line = m.group(0), "", line[1:]
            key = hang
        elif m := _HO.match(line):
            ho, line = m.group(1), line[m.end():]
            key = hang + ho
        elif m := _MOK.match(line):
            key, line = hang + ho + m.group(1), line[m.end():]
        else:
            key = hang + ho
        got = _squash(line)
        if got or key not in out:
            out[key] = out.get(key, "") + got
    return {k: v for k, v in out.items() if v}


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


@lru_cache(maxsize=512)
def prints(text: str) -> tuple[tuple[str, str], ...]:
    return tuple((k, digest(v)) for k, v in units(text).items())


def _now_texts(db: Database, article: str, day: str) -> list[str]:
    """그날 시행 중인 글(같은 번호를 두 조문이 쓰는 경우가 있어 여럿일 수 있다)."""
    doc, _, loc = article.partition(":")
    return [r["text"] for r in db.q("SELECT text, effective_from, effective_to FROM source_articles WHERE doc_id = ? AND article_locator = ? ORDER BY id",
                                    (doc, loc)) if in_force(r, day)]


def _diff(known: tuple[dict, ...], text: str) -> tuple[str, ...]:
    """지금 글에서 아는 판과 다른 자리(항·호). 아는 판 가운데 가장 가까운 것과 견준다."""
    now = dict(prints(text))
    gaps = [tuple(k for k in dict.fromkeys([*was, *now]) if was.get(k) != now.get(k)) for was in known]
    return min(gaps, key=len)


def changed(db: Database, day: str | None = None) -> dict[str, tuple[str, ...]]:
    """프로그램이 기대는 조문 가운데 그날(기본 오늘) 시행 중인 글이 확인한 글과 다른 것 → 달라진 자리. 조문이 없어졌으면 ('',)."""
    day = day or _dt.date.today().isoformat()
    key = (str([tuple(r) for r in db.q("SELECT id, digest FROM content_packages ORDER BY id")]), day)
    if (hit := _CACHE.get(key)) is not None:
        return hit
    out: dict[str, tuple[str, ...]] = {}
    for article, known in KNOWN.items():
        texts = _now_texts(db, article, day)
        gap = tuple(dict.fromkeys(u for t in texts for u in _diff(known, t))) if texts else ("",)
        if gap:
            out[article] = gap
    _CACHE.clear()
    _CACHE[key] = out
    return out


_CACHE: dict[tuple, dict[str, tuple[str, ...]]] = {}


def split(ref: str) -> tuple[str, str]:
    """'DEC_MDD:제9조①3' → ('DEC_MDD:제9조', '①3')."""
    m = _REF.fullmatch(ref.partition("@")[0])
    return (m.group("article"), m.group("unit") or "") if m else (ref, "")


def lapsed(db: Database, refs: Iterable[str], day: str | None = None) -> list[str]:
    """기대는 자리(refs) 가운데 글이 달라진 것. 항까지 적었으면 그 항(딸린 호 포함)만 본다."""
    gone = changed(db, day)
    out = []
    for ref in refs if gone else ():
        article, unit = split(ref)
        hit = [u for u in gone.get(article, ()) if not u or not unit or u.startswith(unit)]
        out += [article + u for u in hit]
    return list(dict.fromkeys(out))


def knows(article: str, unit: str) -> bool:
    return any(unit in v for v in KNOWN.get(article, ()))


def moved(db: Database, article: str, unit: str, day: str | None = None) -> str | None:
    """이 자리에 있던 글이 지금 있는 자리. 글이 없어졌거나 둘 이상이면 None(짐작하지 않는다)."""
    day = day or _dt.date.today().isoformat()
    was = {v[unit] for v in KNOWN.get(article, ()) if unit in v}
    found = [k for t in _now_texts(db, article, day) for k, d in prints(t) if d in was]
    return unit if unit in found else found[0] if len(found) == 1 else None


def unit_name(unit: str) -> str:
    """'①3가' → '제1항제3호가목'."""
    m = re.fullmatch(r"([①-⑳])?(\d+(?:의\d+)?)?([가-하])?", unit)
    if not m:
        return ""
    ho = (m.group(2) or "").split("의")
    return ((f"제{_CIRCLED.index(m.group(1)) + 1}항" if m.group(1) else "")
            + (f"제{ho[0]}호" + (f"의{ho[1]}" if len(ho) > 1 else "") if ho[0] else "") + (f"{m.group(3)}목" if m.group(3) else ""))


def names(db: Database, refs: list[str]) -> list[str]:
    """달라진 자리의 이름('군인 징계령 제9조제1항')."""
    out = []
    for ref in refs:
        article, unit = split(ref)
        doc, _, loc = article.partition(":")
        r = db.q1("SELECT document_name FROM source_articles WHERE doc_id = ? LIMIT 1", (doc,))
        out.append(f"{r['document_name'] if r else doc} {loc}{unit_name(unit)}")
    return list(dict.fromkeys(out))
