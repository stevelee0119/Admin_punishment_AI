"""서식 문단·표시 칸 채우기: 머리글 뒤 글, 글머리 줄, 확인란."""
from __future__ import annotations

import copy
import re
import unicodedata

from . import hwpx
from .official_xml import FormMappingError, HP, Ops, _BOX, _PLACEHOLDER, _cells, _drop_linesegs, _norm, _para_of, _parents, _plain, _set_text, _text


def _text_follows(t) -> bool:
    """같은 문단에서 이 글자 노드 뒤에 보이는 글자가 더 있는지."""
    p = _para_of(t)
    if p is None:
        return False
    seen = False
    for x in p.iter(HP + "t"):
        if x is t:
            seen = True
            continue
        if seen and "".join(x.itertext()).strip():
            return True
    return False


def _width(s: str) -> int:
    """서식 글꼴 기준 글자 너비(반각 빈칸 = 1, 한글·전각 = 2). 빈칸으로 맞춘 서식의 자리 계산용."""
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in s)


def _blankish(p) -> bool:
    return _PLACEHOLDER.match(_norm(_text(p))) is not None


def _fill_paras(root, ops: Ops) -> None:
    paras = [p for p in root.iter(HP + "p") if not any(True for _ in p.iter(HP + "tbl"))]
    seed = [1_900_000_000]
    for heading, lines in ops.paras:
        hits = [p for p in paras if _norm(_text(p)).startswith(_norm(heading))]
        if not hits:
            raise FormMappingError(f"서식에서 '{heading}' 머리말을 찾지 못했습니다.")
        head = hits[0]
        container = _parents[head]
        sibs = list(container)
        body = []
        for p in sibs[sibs.index(head) + 1:]:
            if p.tag != HP + "p" or not _blankish(p) or any(True for _ in p.iter(HP + "tbl")):
                break
            body.append(p)
        if not body:
            raise FormMappingError(f"'{heading}' 아래에 쓸 빈 문단이 없습니다.")
        if not lines:
            continue  # 값이 없으면 서식의 빈 문단을 그대로 둔다
        # 빈 문단이 여럿이면 마지막 하나는 다음 머리말과의 간격으로 남긴다. 줄이 더 많으면 첫 빈 문단을 복제해 잇는다.
        usable = body[:-1] if len(body) > 1 else body
        prefix = re.match(r"^([\s\ue000-\uf8ff]*)", _text(body[0])).group(1)  # 들여쓰기·글머리 기호는 그대로 둔다
        if prefix.strip() and not prefix[-1].isspace():
            prefix += " "  # 글머리 기호 바로 뒤에 값을 붙이지 않는다(서식의 다른 글머리 줄처럼 한 칸 띄움)
        last = None
        for i, line in enumerate(lines):
            if i < len(usable):
                target = usable[i]
            else:
                target = copy.deepcopy(usable[0])
                seed[0] += 1
                target.set("id", str(seed[0]))
                container.insert(list(container).index(last) + 1, target)
            _set_text(target, prefix + line)
            last = target
        # 쓰지 않고 남은 글머리 줄(기호만 있는 줄)은 지운다: 증거가 1건이면 글머리 줄도 1개(2026-12-06 사용자 점검).
        # 기호 없는 빈 줄(간격)은 그대로 둔다.
        for p in usable[len(lines):]:
            if re.search(r"[\ue000-\uf8ff]", _text(p)):
                container.remove(p)


def _t_nodes(root, para: str = "", within: str = ""):
    """글자 노드 목록. para: 그 문단 글자에 이 문구가 있는 것만, within: 그 칸(표 칸, 없으면 문단)에 이 문구가 있는 것만."""
    out = [t for t in root.iter(HP + "t")]
    if para:
        out = [t for t in out if _norm(para) in _norm(_text(_para_of(t)))]
    if within:
        def box(t):
            p = _parents.get(t)
            while p is not None and p.tag != HP + "tc":
                p = _parents.get(p)
            return p if p is not None else _para_of(t)
        out = [t for t in out if _norm(within) in _norm(_text(box(t)))]
    return out


def _fill_after(root, ops: Ops) -> None:
    for entry in ops.after:
        label, value, tail = entry[0], entry[1], entry[2]
        para, within, newline = (entry[3], entry[4], entry[5]) if len(entry) > 5 else ("", "", False)
        lead = " " * (1 + (entry[6] if len(entry) > 6 else 0))  # 머리글과 값 사이 빈칸(앵커 'lead': 더 띄울 칸 수)
        hits = [t for t in _t_nodes(root, para, within) if t.text and label in t.text]
        if len(hits) != 1:
            raise FormMappingError(f"서식에서 '{label}' 표지를 {'찾지 못했습니다' if not hits else '여러 곳에서 찾았습니다'}.")
        t = hits[0]
        if value in (None, ""):
            continue
        i = t.text.index(label) + len(label)
        rest = t.text[i:]
        gap = len(rest) - len(rest.lstrip(" "))
        after = rest[gap:]
        if newline and _plain(t) and not after:
            hwpx.set_t(t, t.text[:i] + "\n" + value)
        else:
            v = value.replace("\n", " ")
            filler = (tail if after else "") or ""
            if tail and (after or _text_follows(t)):
                # 같은 줄에 다음 머리글·글자가 이어지는 칸(예: '계급 : ____ 군번 :', 다음 글자 묶음의 '○ ○ ○'):
                # 값이 차지한 만큼만 빈칸을 줄여 뒤 글자가 원래 서식의 자리에 그대로 있게 한다. 값이 빈칸보다 길면 최소 간격(tail)만 둔다.
                room = gap - len(lead) - _width(v)
                filler = " " * room if room > len(tail) else tail
            t.text = t.text[:i] + lead + v + filler + after
        _drop_linesegs(t)


def _fill_substr(root, ops: Ops) -> None:
    for entry in ops.substr:
        needle, value = entry[0], entry[1]
        para = entry[2] if len(entry) > 2 else ""
        within = entry[3] if len(entry) > 3 else ""
        cands = [t for t in _t_nodes(root, para, within) if t.text and needle in t.text]
        if not cands:
            raise FormMappingError(f"서식에서 '{needle}' 문구를 찾지 못했습니다.")
        if value is None:
            continue  # 값이 없으면 서식의 자리 표시 문구를 그대로 둔다
        t = cands[0]
        head, _, rest = t.text.partition(needle)
        if "\n" in str(value) and _plain(t):
            hwpx.set_t(t, head + str(value) + rest)
        else:
            t.text = head + str(value) + rest
        _drop_linesegs(t)


def _slots(scope):
    """글자 칸 목록: (요소, 'text'|'tail'). 고정폭 빈칸 요소 뒤 글자(tail)도 포함한다."""
    for t in scope.iter(HP + "t"):
        yield t, t, "text"
        for c in t:
            yield t, c, "tail"


def _fill_boxes(root, tables, ops: Ops) -> None:
    for anchor, index in ops.boxes:
        scope = None
        for tbl in tables:
            for tc in _cells(tbl).values():
                if _norm(anchor) in _norm(_text(tc)) and not any(True for _ in tc.iter(HP + "tbl")):
                    scope = tc
                    break
            if scope is not None:
                break
        if scope is None:
            raise FormMappingError(f"서식에서 '{anchor}' 선택란을 찾지 못했습니다.")
        boxes = [(t, el, attr, m) for t, el, attr in _slots(scope) for m in _BOX.finditer(getattr(el, attr) or "")]
        if len(boxes) < 2:
            raise FormMappingError(f"'{anchor}' 선택란에 [ ] 칸이 없습니다.")
        if index is None:
            continue
        t, el, attr, m = boxes[index]
        txt = getattr(el, attr)
        setattr(el, attr, txt[:m.start()] + "[√]" + txt[m.end():])
        _drop_linesegs(t)


def _fill_gaps(root, ops: Ops) -> None:
    paras = [p for p in root.iter(HP + "p") if not any(True for _ in p.iter(HP + "tbl"))]
    seed = [1_950_000_000]
    for heading, n in ops.gaps:
        hits = [p for p in paras if _norm(_text(p)).startswith(_norm(heading))]
        if not hits:
            raise FormMappingError(f"서식에서 '{heading}' 머리말을 찾지 못했습니다.")
        head = hits[0]
        container = _parents[head]
        sibs = list(container)
        i = sibs.index(head)
        blanks = []
        for p in reversed(sibs[:i]):
            if p.tag != HP + "p" or _norm(_text(p)) or any(True for _ in p.iter(HP + "tbl")):
                break
            blanks.append(p)
        for _ in range(n - len(blanks)):  # 모자라면 머리말 문단을 복제해 글자를 지운 빈 문단을 넣는다(같은 문단·글자 모양)
            blank = copy.deepcopy(head)
            seed[0] += 1
            blank.set("id", str(seed[0]))
            _set_text(blank, "")
            container.insert(list(container).index(head), blank)
        for p in blanks[n:]:  # 많으면 줄인다
            container.remove(p)
