"""조사 뒤 달라진 내용을 징계혐의사실에 반영한다(2026-12-06 사용자 요청).

4단계 '조사해 보니 처음 말씀과 달라진 점이 있나요?'의 답을 읽어, 그 일의 징계혐의사실(행위 칸과 만들어진 문장)에서
달라진 부분을 찾아 고칠 항목을 만든다. 문장 목록이 아니라 꼴로 읽는다.

- 값의 종류는 모양으로 안다: 날짜·시각·횟수·금액. 장소·부위·수단·상대방·동기 등은 칸 이름(프로그램의 칸 이름표)을 말했거나
  지금 적힌 값을 말했을 때('A가 아니라 B'의 A) 안다.
- 옛 값은 말하지 않아도 된다: 말한 값 가운데 지금 적힌 값과 같은 것은 옛 값, 다른 것이 새 값이다.
  옛 값을 말하지 않았으면 혐의사실 문장에 보이는 같은 종류의 값이 하나뿐일 때 그것을 바꾼다.
- 어느 일인지: 번호('두 번째 일') → 옛 값이 적힌 일 → 말 속 낱말이 가장 많이 든 일 → 일이 하나뿐이면 그 일.
  가릴 수 없으면 바꾸지 않고 묻는다(짐작하지 않음).
- 사용자가 말한 값만 넣는다. 읽지 못하면 아무것도 바꾸지 않는다(엔진이 어디가 달라졌는지 되묻는다).
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from ..services import allegation as A_
from . import frames as FR, shape as SH
from .revise_acts import Read, _KIND_OF_KEY, _base_date, _fmt, _pick_act, _put, _retime, _vals, sentence_of, spots
from .revise_text import _cue_value, _find_old, _split_contrast, _text_claim, _units
from .revise_values import Tok, _PERIOD, _pm, tokens
from .revise_words import CUES, OTHER_DT, SENT_KEYS, _CUE_RX, _LEAD, _PRED, _WEAK_CUES, _edge, _edge_after, _strip_josa
from . import polarity


_STYLE = {w[:2] for w in A_.STYLE_TEXT.split() if len(w) >= 2}


def _raw_words(work: dict[str, str], sentence: str = "") -> tuple[set[str], set[str]]:
    """(행위 글의 낱말 앞 두 글자, 상대방을 가리키는 낱말 앞 두 글자). 장소·동기 낱말은 행위 낱말로 치지 않는다.
    sentence: 혐의사실 문장 — 문장 틀이 더한 행위 낱말('이탈하여')도 넣는다(문체 낱말·다른 칸의 낱말 제외)."""
    two = lambda t: {w[:2] for w in re.findall(r"[가-힣]{2,}", t)}  # noqa: E731
    who = two(work.get("target", ""))
    other = two(" ".join(v for k, v in work.items() if k in ("location", "circumstance")))
    body = two(" ".join(work.get(k, "") for k in ("specific", "content")))
    frame = two(sentence) - _STYLE - two(" ".join(work.values()))
    return (body | frame) - who - other, who


def _cue_for(kind: str, tok: Tok, cues: list[tuple[int, int, str]]) -> str | None:
    """이 값 앞에서 그 종류의 칸 이름을 말했는가('시각은 …', '횟수만 …'). 말했으면 그 칸."""
    hit = None
    for _s, e, key in cues:
        k = _KIND_OF_KEY.get(key)
        if e <= tok.start and (k == kind or (k == "when" and kind in ("date", "time"))):
            hit = key
    return hit


# 알려 준 근거를 가리키는 낱말('조사 결과는', '진술은', '사실은'): 그 뒤 값은 행위의 값이다. '조사·면담'처럼 날짜·횟수가 따로 있는 일은 아니다
_EVIDENTIAL = {"결과", "사실", "실제", "진술", "확인", "처음", "원래"}


def _foreign_topic(sent: str, tok: Tok, work: dict[str, str], line: str) -> bool:
    """값 바로 앞의 주제어가 이 일의 것이 아닌가('피해자 조사는 12월 2일', '면담은 3회', '합의금은 100만원', '참고인 조사한 날은 …'):
    주제어의 중심어(값 바로 앞 낱말)가 칸 이름도, 그 일의 글(행위 칸·혐의사실 문장)의 낱말도 아니면 그 값은 주제어의 값이다
    (2026-12-07 감사: 조사·면담·합의의 날짜·횟수·금액을 행위 값으로 바꾸던 결함). 낱말 목록이 아니라 그 일의 글과 견준다."""
    m = re.search(r"(\S+)\s*$", sent[: tok.start])
    if not m:
        return False
    base, j = _strip_josa(m.group(1))
    if j not in ("은", "는", "이", "가") or not re.fullmatch(r"[가-힣]+", base):
        return False
    if base in CUES or base[:2] in _EVIDENTIAL or any(base == w or base.endswith(w) for w in CUES):
        return False
    own = " ".join([line] + [v for v in work.values() if isinstance(v, str)])
    words = {_strip_josa(w)[0] for w in re.findall(r"[가-힣]+", own)}
    if len(base) == 1:
        return base not in words
    return not any(w[:2] == base[:2] for w in words if len(w) >= 2)


@dataclass(slots=True)
class _Claim:
    """한 문장에서 말한 한 종류의 값(시각·날짜·횟수·금액)과 견줄 지금 값."""
    kind: str
    sent: str
    work: dict
    marker: "int | None"        # 견주어 말한 꼴('A가 아니라 B')에서 옛 값과 새 값이 갈리는 자리
    cues: list                  # 문장 속 칸 이름
    said: list                  # 말한 값
    spots: list                 # 지금 값이 적힌 자리(칸, 값, 글 속 위치)
    have: set                   # 지금 값
    line: str                   # 지금 혐의사실 문장
    seen: set                   # 그 문장에 보이는 값
    before: list                # 견주어 말한 앞쪽(옛 값)
    after: list                 # 뒤쪽(새 값)

    @property
    def shown(self) -> set:
        return {c for c in self.have if c in self.seen} or self.have  # 혐의사실 문장에 보이는 값이 지금 값이다(보이지 않는 칸의 값보다 먼저)


def _claim_of(kind: str, sent: str, work: dict[str, str], marker: int | None, case: dict, act: dict, cues: list) -> _Claim | None:
    said = tokens(sent, kind, _base_date(work))
    if not said:
        return None
    sp = spots(work, kind)
    have = {c for _k, c, _t in sp}
    line = sentence_of(case, act, work)
    return _Claim(kind, sent, work, marker, cues, said, sp, have, line,
                  seen={t.canon for t in tokens(line, kind)} if kind != "date" else have,
                  before=[t for t in said if marker is not None and t.end <= marker],
                  after=[t for t in said if marker is not None and t.start >= marker])


def _as_afternoon(before: list, after: list, have: set) -> None:
    """12시간 꼴로 말한 옛 시각('복귀를 2시 40분에 한 게 아니라')이 기록의 오후 시각(14:40)과 맞으면 새 시각도 오후다."""
    hit = [b for b in before if b.canon not in have and _pm(b.canon) in have and not _PERIOD.match(b.raw)]
    if hit:
        for b in hit:
            b.canon = _pm(b.canon)
        for a in after:
            if not _PERIOD.match(a.raw) and _pm(a.canon) != a.canon:
                a.canon = _pm(a.canon)
                a.raw = f"{int(a.canon[:2])}시" + (f" {int(a.canon[3:])}분" if a.canon[3:] != "00" else "")


def _about_the_act(c: _Claim, t: Tok, body: set, who: set) -> bool:
    """횟수·금액·시각 바로 뒤의 낱말이 행위 글에 있는가('3회 때렸다고')."""
    if c.kind not in ("count", "amount", "time"):
        return False
    ws = re.findall(r"[가-힣]{2,}", re.sub(r"^\s*(?:정도|가량|씩|이나|을|를|의|에|쯤|경에|경|부터|까지)\s*(?:부터|까지)?", " ", c.sent[t.end:]))[:2]
    ws = [w for w in ws if w[:2] not in who][:1]
    return bool(ws) and ws[0][:2] in body


def _fix_stale_fields(c: _Claim) -> bool:
    """문장에는 이미 새 값이 있는데 값 칸('횟수 1회')만 옛 값이면 그 칸을 고친다(문장과 칸이 어긋난 기록)."""
    new = c.after[0]
    stale = [s for s in c.spots if s[0] not in SENT_KEYS and s[1] == c.before[-1].canon and s[1] != new.canon]
    for k, _c, t in sorted(stale, key=lambda s: -(s[2].start if s[2] else 0)):
        _put(c.work, k, t if c.kind == "amount" else None, _fmt(c.kind, k, c.work.get(k), new))
    return bool(stale)


def _new_values(c: _Claim, ok_time: set[int] | None) -> list[tuple[Tok, str, str | None]]:
    """말한 값 가운데 이 일의 새 값으로 볼 근거가 있는 것: (값, 근거 갈래, 칸 이름)."""
    kind, sent, work, marker, before, after = c.kind, c.sent, c.work, c.marker, c.before, c.after
    body, who = _raw_words(work, c.line)
    shown = c.shown
    news: list[tuple[Tok, str, str | None]] = []
    for t in c.said:
        if t.canon in shown or (marker is not None and t.end <= marker):
            continue                                # 견주어 말한 앞쪽은 옛 값이다
        cue = _cue_for(kind, t, c.cues)
        if marker is not None and after and t is after[0] and before:
            if t.weak and not (cue or any(b.canon in c.have for b in before)):
                continue
            news.append((t, "contrast", cue))
        elif cue:
            news.append((t, "cue", cue))
        elif t.weak:
            continue
        elif (_PRED.match(sent[t.end:]) or _about_the_act(c, t, body, who)) and not _foreign_topic(sent, t, work, c.line):
            news.append((t, "plain", None))
        elif kind == "time" and (e := _edge_after(sent, t)) and work.get(e):
            news.append((t, "plain", None))        # '15시 20분에 복귀했습니다': 이탈 종료 시각을 말했다
        elif kind == "date" and ok_time and any(re.fullmatch(r"[\s,]*", sent[t.end: s_]) for s_ in ok_time):
            news.append((t, "plain", None))        # 바로 뒤의 시각이 새 값이면 그 앞의 날짜도('11. 4. 22:10경으로 달라졌습니다')
    return news


def _only_target(c: _Claim, new: Tok, cue: str | None) -> tuple[list | None, bool]:
    """옛 값을 말하지 않은 새 값이 바꿀 자리. 돌려줌: (자리 또는 None, None이면 물어야 하는가)."""
    vis = [s for s in c.spots if s[1] in c.seen]
    if len({s[1] for s in vis}) == 1:
        return vis, False                       # 혐의사실 문장에 보이는 그 종류의 값이 하나뿐이다
    if not vis:
        # 문장에 그 종류의 값이 없다: 값을 적는 칸에 넣는다(시각·횟수). 금액은 엔진의 기존 규칙(낱말 앞에 넣기)에 맡긴다
        dflt = {"time": "time_text", "count": "count_text"}.get(c.kind)
        key = cue if cue in ("time_text", "leave_from", "leave_to", "count_text") else dflt
        if not key or len(c.have) > 1:
            return None, c.kind != "amount"
        return c.spots or [(key, None, None)], False
    # 보이는 값이 여럿: 뒤따르는 낱말이 같은 자리로 하나를 가린다
    nxt = re.match(r"\s*(?:경|쯤|씩|에|을|를|이나)?\s*([가-힣]{2})", c.sent[new.end: new.end + 8])
    same = [s for s in vis if s[2] is not None and nxt and re.match(
        r"\s*(?:경|쯤|씩|에|을|를|이나)?\s*" + re.escape(nxt.group(1)), c.work[s[0]][s[2].end:])]
    if len({s[1] for s in same}) == 1:
        return [s for s in vis if s[1] == same[0][1]], False
    return None, True


def _old_spots(c: _Claim) -> list:
    """말한 옛 값이 적힌 자리('2회가 아니라 3회'의 2회). '14시부터 15시까지였습니다'의 14시는 옛 값이 아니다."""
    olds = [t for t in c.before if t.canon in c.have]
    return [s for s in c.spots if olds and s[1] == olds[-1].canon]


def _several_claims(kind: str, sent: str, work: dict[str, str], news: list) -> tuple[bool, bool, set[int]]:
    """새 값이 둘 이상: 시각 두 개가 '부터'·'까지'로 갈리면 이탈 시작·종료를 함께 고친다. 그 밖에는 어느 값인지 묻는다
    (날짜 여러 개는 기간·여러 날이라 엔진의 기존 규칙이 읽는다)."""
    edges = {_edge(sent, t): t for t, _h, _c in news} if kind == "time" else {}
    if len(edges) == len(news) and None not in edges and all(work.get(k) for k in edges):
        for key, t in edges.items():
            _retime(work, key, t)
        return True, False, {t.start for t, _h, _c in news}
    return False, kind != "date", set()


def _typed_claim(kind: str, sent: str, work: dict[str, str], marker: int | None, case: dict, act: dict,
                 cues: list[tuple[int, int, str]], ok_time: set[int] | None = None) -> tuple[bool, bool, set[int]]:
    """한 문장에서 말한 한 종류의 값으로 그 일을 고친다. 반환: (고쳤는가, 가릴 수 없어 물어야 하는가, 새 값으로 본 자리).
    새 값으로 보는 근거: 지금 값과 견주어 말함('2회가 아니라 3회') / 그 종류의 칸 이름을 말함('횟수만 3회') /
    값 바로 뒤에 서술이 옴('22시경이었다고 합니다') / 횟수·금액 뒤의 낱말이 행위 글에 있음('3회 때렸다고').
    조사한 날짜·시각처럼 근거 없는 값은 건드리지 않는다."""
    c = _claim_of(kind, sent, work, marker, case, act, cues)
    if c is None:
        return False, False, set()
    if kind == "time" and c.before and c.after:
        _as_afternoon(c.before, c.after, c.have)
    if marker is not None and c.after and c.before and c.after[0].canon in c.shown:
        if _fix_stale_fields(c):
            return True, False, {c.after[0].start}
        return "same", False, set()                 # '3회라고 했는데 실제로는 2회': 지금 적힌 값이 맞다
    news = _new_values(c, ok_time)
    if not news:
        return False, False, set()
    if len({t.canon for t, _h, _c in news}) > 1:
        return _several_claims(kind, sent, work, news)
    new, how, cue = news[-1]
    if kind == "date" and work.get("date_mode") not in ("exact", "range"):
        return False, False, set()
    if how == "contrast":
        targets, ask = _old_spots(c), True          # 말한 옛 값이 지금 값과 다르면 짐작하지 않고 묻는다
    else:
        edge = _edge(sent, new) if kind == "time" else None
        if edge and work.get(edge):
            _retime(work, edge, new)                # 이탈 시작·종료를 가리켜 말했다
            return True, False, {new.start}
        targets, ask = _only_target(c, new, cue)
    if not targets:
        return False, ask or targets is not None, set()
    # 뒤에서부터 바꿔야 같은 글 안의 위치가 어긋나지 않는다
    for key, _v, tok in sorted(targets, key=lambda s: (s[0], -(s[2].start if s[2] else 0))):
        _put(work, key, tok, _fmt(kind, key, tok.raw if tok else work.get(key), new))
    return True, False, {new.start}


_NUMERIC = ("time", "date", "count", "amount")


def _has(sent: str, kind: str) -> bool:
    return bool(tokens(sent, kind, "2000-01-01" if kind == "date" else None))


@dataclass(slots=True)
class _Page:
    """읽는 동안의 혐의사실: 일마다 칸 값(고치면 바로 바뀐다)과 결과."""
    case: dict
    acts: list
    works: dict
    out: Read


def _read_units(text: str, n: int | None) -> list[tuple[int | None, str, bool]]:
    """말을 고침 하나씩의 마디로 나눈다: (몇 번째 일, 마디, 다른 칸의 날짜를 말하는가)."""
    # 흔한 오타('이엇음')를 고치고, 조사 바로 뒤에 붙은 숫자는 띄운다('장소가2생활관이아니고' → '장소가 2생활관이아니고')
    text = re.sub(r"(?<=[가-힣])(?<=이|가|은|는|을|를|도|로|에|의|과|와|서)(?=\d)", " ", SH.norm(text))
    units = []
    for raw in SH.sentences(text):
        whole = _LEAD.sub("", raw.strip()).strip()
        sn0 = _nth(whole) or n
        other = bool(OTHER_DT.search(whole))     # 다른 칸의 날짜('…신청일을 12월 4일로 잘못 적었는데 12월 3일로 고쳐 주세요')
        units += [(sn0, _LEAD.sub("", u.strip()).strip(), other) for u in _units(whole)]
    return units


def _holders(pg: _Page, kind: str, sent: str, sn: int | None) -> list | None:
    """이 값을 고칠 수 있는 일의 id."""
    acts, works = pg.acts, pg.works
    # 지금 값과 같은 값을 말했으면 그 값이 적힌 일
    holders = [a["id"] for a in acts if any(t.canon in {c for _k, c, _t in spots(works[a["id"]], kind)}
                                           for t in tokens(sent, kind, _base_date(works[a["id"]])))]
    if not holders and sn is None:
        # 고칠 수 있는 일만: 금액은 금액이 적힌 일, 이탈 시작·종료를 가리킨 시각은 그 칸이 있는 일
        edges = {_edge(sent, t) for t in tokens(sent, "time")} - {None} if kind == "time" else set()
        if edges:
            holders = [a["id"] for a in acts if all(works[a["id"]].get(k) for k in edges)]
        elif kind in ("amount", "count"):
            holders = [a["id"] for a in acts if spots(works[a["id"]], kind)] or None
    return holders


def _read_values(pg: _Page, sent: str, sn: int | None, other: bool, cues: list, marker: int | None) -> tuple[bool, bool]:
    """마디 속 시각·날짜·횟수·금액으로 고친다. 돌려줌: (고쳤거나 이미 같은가, 물어야 하는가)."""
    case, acts, works, out = pg.case, pg.acts, pg.works, pg.out
    done = asked = False
    ok_time: set[int] = set()
    for kind in _NUMERIC:
        if not _has(sent, kind):
            continue
        if other and kind in ("date", "time"):
            continue
        holders = _holders(pg, kind, sent, sn)
        act = _pick_act(acts, works, sn, sent, holders)
        if act is None:
            # 어느 일인지 모른다: 한 일을 골라 읽어 보고, 새 값을 말한 꼴이면 묻는다
            probe = dict(works[acts[0]["id"]])
            ok, ask, _ = _typed_claim(kind, sent, probe, marker, case, acts[0], cues, ok_time)
            if (ok and ok != "same") or ask:
                out.said, out.ask, out.kind, asked = True, "act", kind, True
            continue
        ok, ask, pos = _typed_claim(kind, sent, works[act["id"]], marker, case, act, cues, ok_time)
        if ok == "same":
            out.said = out.same = done = True
            continue
        if ok and kind == "time":
            ok_time = pos
        done = done or ok
        if ok:
            out.said = True
        elif ask:
            out.said, asked = True, True
            out.ask, out.kind = out.ask or "spot", out.kind or kind
    return done, asked


def _word_cue(sent: str, cues: list, sp) -> tuple[str, int, bool] | None:
    """값을 말한 칸 이름 (칸, 이름이 끝난 자리, 약한 이름인가). 고쳐 말한 꼴이면 그 앞의 마지막 이름,
    아니면 뒤에 값을 말한 꼴('…는 ○○였습니다')이 오는 첫 이름."""
    named = [(key, e, any(sent[s_: e].startswith(w) for w in _WEAK_CUES)) for s_, e, key in cues if key not in _KIND_OF_KEY]
    if sp:
        return next((c for c in reversed(named) if c[1] <= len(sp[0])), None)
    return next((c for c in named if _cue_value(sent[c[1]:], c[0])), None)


def _read_words(pg: _Page, sent: str, sn: int | None, cues: list, sp) -> None:
    """마디 속 글로 된 값(장소·부위·수단·상대방·동기)으로 고친다."""
    acts, works, out = pg.acts, pg.works, pg.out
    # 글로 된 값: 칸 이름(첫 번째)과 고쳐 말한 꼴
    cue = _word_cue(sent, cues, sp)
    holders = None
    if sp:
        pre = sp[0][cue[1]:] if cue and cue[1] <= len(sp[0]) else sp[0]
        holders = [a["id"] for a in acts if _find_old(pre.strip(), works[a["id"]])]
    # 어느 일인지는 새 값 앞의 말로 가린다(새 값의 낱말이 다른 일의 장소 등과 겹쳐도 그 일로 가지 않게)
    ctx = sp[0] if sp else sent[: cue[1]] if cue else sent
    act = _pick_act(acts, works, sn, ctx, holders)
    if act is None:
        if sp or (cue and not cue[2]):
            out.said, out.ask = True, out.ask or "act"
        return
    if cue and not works[act["id"]].get(cue[0]) and cue[0] not in FR.frame_keys(act):
        cue = None  # 이 일에 없는 요소의 칸('폭행' 사건의 '거리'): 그 칸의 값으로 넣지 않는다(2026-12-07 감사)
    got = _text_claim(sent, works[act["id"]], cue)
    if got:
        out.said = True
    elif got is None:
        out.said, out.ask = True, out.ask or "spot"


def read(case: dict, text: str, n: int | None = None) -> Read:
    """달라진 점을 말한 답 → 혐의사실에서 고칠 항목."""
    acts = [a for a in case.get("acts") or [] if _vals(a)]
    out = Read()
    if not acts or not (text or "").strip():
        return out
    works = {a["id"]: _vals(a) for a in acts}
    orig = {a["id"]: dict(works[a["id"]]) for a in acts}
    pg = _Page(case, acts, works, out)
    for sn, sent, other in _read_units(text, n):
        if not sent or SH.conjecture(sent):
            continue                              # 짐작·가능성으로 말한 값('70만원일 수도 있어요')은 고치지 않는다(2026-12-07 감사)
        sn = _nth(sent) or sn
        if other and (_has(sent, "date") or _has(sent, "time")):
            continue                              # 다른 칸의 날짜·시각을 고친 말: 혐의사실 해석기는 건드리지 않는다
        cues = [(m.start(), m.end(), CUES[m.group(1)]) for m in _CUE_RX.finditer(sent)]
        sp = _split_contrast(sent)
        marker = sp[2] if sp else None
        done, asked = _read_values(pg, sent, sn, other, cues, marker)
        if asked:
            continue
        # 견주어 말한 옛 값이 글로 된 값이면('손바닥이 아니라 주먹으로 3회') 수를 고친 뒤에도 글 값을 고친다
        if done and not (sp and not any(_has(sp[0], k) for k in _NUMERIC)):
            continue
        _read_words(pg, sent, sn, cues, sp)
    for a in acts:
        w, o = works[a["id"]], orig[a["id"]]
        for k in w:
            if w[k] != o.get(k):
                out.items.append({"path": f"/acts/{a['id']}/{k}", "value": w[k], "knowledge_state": "known"})
    return out


_ORD = {"첫": 1, "두": 2, "세": 3, "네": 4, "다섯": 5}
_NTH = re.compile(r"(첫|두|세|네|다섯|\d)\s*번째\s*(?:일|행위|건|사실)?")


def _nth(text: str) -> int | None:
    """말이 가리킨 일의 번호. 뺐거나 그대로라고 한 일은 건너뛴다('두 번째 일 말고 첫 번째 일', '첫 번째는 그대로고 두 번째 …')."""
    for m in _NTH.finditer(text or ""):
        if polarity.rejected_after(text, m.end()) or polarity.unchanged_after(text, m.end()):
            continue
        return int(m.group(1)) if m.group(1).isdigit() else _ORD[m.group(1)]
    return None
