"""앞서 답한 칸을 고쳐 말한 말 읽기('A가 아니라 B', '…라고 했는데', '…정정할게요', 일시의 일부만 고치기)."""
from __future__ import annotations

import copy as _copy
import dataclasses
import re

from ..domain import ranks as _ranks
from . import cells, intent as I, interpret as R, place as P, shape as SH
from .engine_base import Extractor, _LABEL_PATH
from .engine_ctx import _act
from .engine_public import _label_items
from .engine_text import _bare, _it
from .fix_resolve import _ADMIT, _NB_SPLIT, _acts_said, _fix_resolve, _new_text, _old_part
from .targets import _FIX_CUE
from .read_base import _ap
from .read_common import _KIND_WORDS
from .revise_values import _sq
from . import late_when
from . import polarity
from . import revise_text


_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+|\n")


def _fix_items(case: dict, step: int, st: dict, t: "R.Target", quote: str, extractor: Extractor) -> list[dict]:
    """이미 입력된 값을 고쳐 말한 조각 → 반영할 항목. 말로 고치기(edit)와 같은 길로 읽는다. 일시는 말한 부분만 바꾼다."""
    if t.key in P.FIELDS:  # 5~10단계 값 칸
        kind = P.FIELDS[t.key][1]
        if kind in ("date", "datetime", "delivery"):
            old = late_when.dt_parts(str(cells.val(case["case_fields"], t.key) or ""))
            new = late_when.dt_parts(quote)
            pp = {k: new[k] or old[k] for k in old}
            if not any(new.values()) or not pp["y"] or not pp["md"] or (kind != "date" and not pp["hm"]):
                return []
            return [_it(f"/case/{t.key}", f"{pp['y']:04d}-{pp['md']}" + (f" {pp['hm']}" if kind != "date" else ""))]
        pl = P.verify({"values": [{"field": t.label, "quote": quote}]}, quote, [t.key])
        return [_it(f"/case/{k}", v) for k, v in pl.items]
    if t.key in _LABEL_PATH:  # 인적사항·장소·상대방
        more, fol, _s = _label_items(case, cells.Question("done", ""), quote, t.key, quote, _copy.deepcopy(st))
        return [] if fol else more
    return []


_LEAD_IN = re.compile(r"^(?:(?:아|어|음|참|근데|그런데|그리고|그리구|참고로|다만|그리고요)[\s,]+)+")
_NEW_END = re.compile(r"\s*(?:(?:으)?로\s*(?:바뀌|변경|정정|수정|고쳐|바꿔)\S*(?:\s+주\S*)?|(?:이)?(?:었|였)(?:네요|군요|어요|습니다|음|다|대요|답니다|" + SH.RECALL + r"요|구요|고요|네|어)"
                      r"|이에요|예요|이야|입니다|이래요|이요|요|임|야)\s*[.!~…]*$")
_DAY_ONLY = re.compile(r"(?<![\d월])\s*(\d{1,2})\s*일(?![\d가-힣]*\s*(?:전|후|뒤|간|동안))")
_TEXT_KINDS = ("text", "place", "short", "authority", "committee")


def _dt_old_matches(value: str, pre: str) -> bool:
    """고치기 전 값으로 말한 날짜·시각이 지금 값과 맞는가(말한 부분은 모두 같아야 한다)."""
    p = late_when.dt_parts(pre)
    day = None if p["md"] else next((int(m.group(1)) for m in _DAY_ONLY.finditer(pre)), None)
    said_any = bool(p["md"] or p["hm"] or day)
    return (said_any and (not p["y"] or value[:4] == f"{p['y']:04d}") and (not p["md"] or value[5:10] == p["md"])
            and (not p["hm"] or value[11:16] == p["hm"]) and (day is None or value[8:10] == f"{day:02d}"))


def _dt_merge(value: str, post: str, with_time: bool) -> str | None:
    """새로 말한 부분만 바꾼 날짜(·시각). 새로 말한 것이 없거나 시각이 필요한데 없으면 None."""
    n = late_when.dt_parts(post)
    day = None if n["md"] else next((int(m.group(1)) for m in _DAY_ONLY.finditer(post)), None)
    if not (n["y"] or n["md"] or n["hm"] or day):
        return None
    y = f"{n['y']:04d}" if n["y"] else value[:4]
    md = n["md"] or (value[5:8] + f"{day:02d}" if day else value[5:10])
    hm = n["hm"] or value[11:16]
    if len(y) != 4 or len(md) != 5 or (with_time and len(hm) != 5):
        return None
    return f"{y}-{md}" + (f" {hm}" if with_time else "")


def _fixable(case: dict, step: int, act: dict | None) -> list[tuple[str, str, object, set]]:
    """고쳐 말할 수 있는 지금 값: (종류, 열쇠, 지금 값, 그 칸을 가리키는 낱말)."""
    cands: list[tuple[str, str, object, set]] = []  # (종류, 열쇠, 지금 값, 단서 낱말)
    for lab in ("소속", "계급", "성명", "직책", "군번"):
        v = cells.val(case["subject"], _LABEL_PATH[lab].rsplit("/", 1)[1])
        if v not in (None, ""):
            cands.append(("rank" if lab == "계급" else "subject", lab, v, {lab} | ({"이름"} if lab == "성명" else set())))
    for k, (_lab, kind, s_) in P.FIELDS.items():
        v = cells.val(case["case_fields"], k)
        if s_ == step and isinstance(v, str) and v:
            cands.append((kind, k, v, P.label_grams(k) | set(_KIND_WORDS.get(kind, ()))))
    if act:
        loc = cells.val(act["fields"], "location")
        if loc:
            cands.append(("location", act["id"], loc, set(_KIND_WORDS["location"])))
        if cells.val(act["fields"], "date_mode") == "exact" and cells.val(act["fields"], "date_exact"):
            tt = cells.val(act["fields"], "time_text") or ""
            cands.append(("when", act["id"], cells.val(act["fields"], "date_exact") + (f" {tt}" if re.fullmatch(r"\d{2}:\d{2}", tt) else ""),
                          set(_KIND_WORDS["when"])))
    return cands


def _old_said(kind: str, v: object, pre: str) -> bool:
    """'A가 아니라 B'의 A가 지금 값과 맞는가."""
    if kind in ("date", "datetime", "delivery", "when"):
        return _dt_old_matches(str(v), pre)
    if kind == "rank":
        return any(_ranks.canonical(t) == v for t in re.findall(r"[가-힣()<>]+", pre))
    return len(_sq(v)) >= 2 and _sq(v) in _sq(pre)


def _fixed_items(case: dict, st: dict, kind: str, key: str, v: object, post: str) -> list[dict]:
    """'A가 아니라 B'의 B로 그 칸을 고칠 항목. 새 값으로 읽을 수 없으면 빈 목록."""
    if kind in ("date", "datetime", "delivery"):
        nv = _dt_merge(str(v), post, kind != "date")
        return [_it(f"/case/{key}", nv)] if nv and nv != v else []
    if kind == "when":
        nv = _dt_merge(str(v), post, False)
        nt = late_when.dt_parts(post)["hm"]
        return ([_it(_ap(key, "date_exact"), nv)] if nv and nv != str(v)[:10] else []) + (
            [_it(_ap(key, "time_text"), nt)] if nt and nt != str(v)[11:16] else [])
    new = _NEW_END.sub("", re.split(r"(?<=[.!?])\s+", post.strip())[0]).strip(" .!~,")
    if not new or len(new) > 40 or _sq(new) == _sq(v):
        return []
    if kind in ("subject", "rank"):
        more, fol, _s = _label_items(case, cells.Question("done", ""), new, key, new, _copy.deepcopy(st))
        return [] if fol else more
    if kind == "location":
        a = _act(case, key)
        return [_it(_ap(key, k), c["value"].replace(str(v), new)) for k, c in a["fields"].items()
                if isinstance(c, dict) and c.get("knowledge_state") == "known" and isinstance(c.get("value"), str) and str(v) in c["value"]]
    if kind in _TEXT_KINDS:
        pl = P.verify({"values": [{"field": P.FIELDS[key][0], "quote": new}]}, new, [key])
        return [_it(f"/case/{k}", x) for k, x in pl.items]
    return []


def _inline_fixes(case: dict, step: int, st: dict, cur: cells.Question, ftext: str) -> tuple[str, list[dict]]:
    """답에 섞인 고쳐 말하기 문장을 떼어 반영할 항목으로 만든다. 반환: (남은 말, 항목)."""
    sents = [x for x in _SENT_SPLIT.split(ftext.strip()) if x.strip()]
    keep: list[str] = []
    items: list[dict] = []
    for sent in sents:
        m = _NB_SPLIT.match(_LEAD_IN.sub("", _bare(sent).strip()))
        got: list[dict] = []
        if m:
            pre = m.group("pre")
            hit = [(kind, key, v) for kind, key, v, cues in _fixable(case, step, _acts_said(case, cur, pre))
                   if any(c in pre for c in cues) and _old_said(kind, v, pre)]
            if len(hit) == 1:
                got = _fixed_items(case, st, *hit[0], m.group("post"))
        have = {i["path"] for i in items}
        got = [i for i in got if i["path"] not in have]
        if got:
            items += got
        else:
            keep.append(sent)
    return " ".join(keep), items


_FIX_REQ_END = re.compile(r"(?:고쳐|수정|정정|바꿔|변경)\s*(?:을\s*)?(?:해\s*)?(?:주시고|주고|부탁드리고|부탁하고|하시고|드리고|하고)(?:요)?(?=[\s,]|$)")


def _fix_split(text: str) -> list[str]:
    """문장 → 마디. 고쳐 달라는 말 뒤에 이어진 말('…고쳐 주시고 의무 조항은 …')과 쉼표 뒤는 따로."""
    out: list[str] = []
    for sent in _SENT_SPLIT.split((text or "").strip()):
        rest = sent.strip()
        while rest:
            m = _FIX_REQ_END.search(rest)
            if not m or not rest[m.end():].strip(" ,."):
                break
            out.append(rest[:m.end()].strip())
            rest = rest[m.end():].lstrip(" ,")
        out += [x.strip() for x in re.split(r"(?<=,)\s+", rest) if x.strip()]
    return out


_FIX_VERB = re.compile(r"수정|고치|고칠|고쳐|고친|바꾸|바꿀|바꿔|정정|변경")


def _no_fix(clause: str) -> bool:
    """고칠 것이 없다는 마디('진술서는 수정할 게 없고요', '바꿀 필요 없어요'): 고치는 동사가 있어도 마디의 서술어가 부정이고
    견주어 말한 꼴('A가 아니라 B')이 아니면 앞 답을 고친 말이 아니다(2026-12-07 감사)."""
    b = _bare(clause)
    return bool(_FIX_VERB.search(b)) and polarity.neg_end(b) and revise_text._split_contrast(b) is None  # noqa: SLF001


_ADMIT_ONLY = re.compile(r"잘못|틀렸|틀린|착오|오타|실수")
_HAS_VALUE = re.compile(r"\d|[일이삼사오육칠팔구십]\s*(?:번|회|월|일|시)")
_NOT_SO = re.compile(r"(?:^|\s)(?:아닌|아니|아닙|아니에|아니예|아녜|아녔|아니었)\S*[\s.!~]*$")


def _admits_only(piece: str) -> bool:
    """앞 답이 틀렸다·고쳐야 한다고만 한 말(새 값 없음): '제가 잘못 적었네요', '고쳐야 할 것 같아요', '아닌 것 같아요'.
    꼴: 값(숫자)·'…로 (고쳐)'의 새 값·견준 꼴('A가 아니라 B')이 없고, 서술어가 잘못을 밝힌 말·고치는 동사·'아니다'다."""
    b = _bare(piece).strip()
    if not b or _HAS_VALUE.search(b) or _new_text(b) or revise_text._split_contrast(b) is not None:  # noqa: SLF001
        return False
    core = SH.unhedge(b)
    return bool(_ADMIT_ONLY.search(core) or _FIX_VERB.search(core) or _NOT_SO.search(core))


def _guessed_fix(clause: str) -> bool:
    """고쳐 넣을 값을 가능성으로만 말한 마디인가('09-123465일 수도 있어요', '22시일지도 몰라요'). 넣지 않고 알린다.
    누그러뜨린 끝맺음('…로 고쳐야 할 것 같아요', '70만원인 것 같습니다')은 단정을 부드럽게 한 말이라 고친다(2026-12-07 3차 점검)."""
    return SH.conjecture(clause)


def _fix_run(clauses: list[str], i: int, j: int, res) -> tuple[list[dict] | None, int, str | None]:
    """고쳐 말한 마디 묶음(clauses[i:j])에서 고칠 곳과 새 값. 반환: (항목 | None, 읽은 끝, 짐작으로 말해 넣지 않은 마디 | None)."""
    grp = " ".join(clauses[i:j])
    if j < len(clauses) and _admits_only(_ADMIT.split(grp)[-1]):
        if SH.conjecture(clauses[j]):
            # 고쳐야 한다고만 하고 새 값은 짐작으로 말했다('…고쳐야 할 것 같아요. 12월 22일부터 휴가일 수도 있어요'): 넣지 않는다
            return None, j + 1, clauses[j].strip()
        # '장소를 2생활관이라고 했는데 제가 잘못 적었네요, 2생활관 앞 복도입니다' — 잘못을 밝힌 말 뒤 마디가 새 값.
        # 잘못을 밝힌 말('제가 잘못 적었네요')은 값이 아니라 빼고 읽는다
        ms = list(_ADMIT.finditer(grp))
        got = res(grp[:ms[-1].end()] + clauses[j]) if ms else res(" ".join(clauses[i:j + 1]))
        if got:
            return got, j + 1, None
    got = res(grp)
    if got is None and j < len(clauses):  # 고친다고만 하고 새 값은 다음 마디에('…없다고 한 거 정정할게요. 어제 … 기소했답니다')
        got = res(" ".join(clauses[i:j + 1]))
        j += 1 if got else 0
    return got, j, None


def _fix_each(run: list[str], res, found: bool) -> tuple[list[dict] | None, list[str]]:
    """여러 마디를 한꺼번에 가릴 수 없으면 마디마다. 반환: (항목 | None, 지금 질문의 답으로 남길 마디).
    가린 마디가 있으면(found: 앞에서 이미 가림), 값 없이 고친다고만 한 마디('그거 수정해 주시고', '…잘못 답했네요')는 버린다."""
    got: list[dict] = []
    left: list[str] = []
    for c in run:
        g = res(c)
        if g:
            got += g
        else:
            left.append(c)
    return got or None, [c for c in left if _HAS_VALUE.search(c)] if got or found else run


def _fix_back(clauses: list[str], i: int, j: int, keep: list[str], res) -> list[dict] | None:
    """값 없이 고쳐 달라고만 한 말('그거 고쳐 주시고')은 바로 앞 마디를 가리킨다('…21시 30분으로 적었는데 22시 15분이었어요. 그거 고쳐 주시고').
    그 마디만으로 고칠 곳을 가릴 수 있으면('두 번째 자료는 진술서가 아니라 진술조서예요') 앞 마디(지금 질문의 답)를 끌어오지 않는다."""
    if (keep and keep[-1] == clauses[i - 1] and not any(_HAS_VALUE.search(c) for c in clauses[i:j])
            and _HAS_VALUE.search(clauses[i - 1]) and res(" ".join(clauses[i:j])) is None):
        return res(" ".join(clauses[i - 1:j]))
    return None


def _value_fixes(case: dict, step: int, st: dict, cur: cells.Question, ftext: str, fields_only: bool = False,
                 prior: bool = False, db=None) -> tuple[str, list[dict]]:
    """앞 답을 고쳐 말한 마디를 떼어 반영할 항목으로 만든다. 반환: (지금 질문의 답으로 남은 말, 항목).
    fields_only: 옛 값으로만 가린다(달라진 점 질문 — 행위 칸 고치기는 그 질문의 해석기가 한다).
    prior: 이 말의 다른 문장에서 이미 고칠 곳을 찾았다(값 없이 고친다고만 한 마디는 그 고침을 가리킨다)."""
    res = lambda u: _fix_resolve(case, step, st, cur, u, fields_only, db)  # noqa: E731
    clauses = _fix_split(ftext)
    keep: list[str] = []
    items: list[dict] = []
    fixing = lambda c: bool(_FIX_CUE.search(_bare(c))) and not _no_fix(c)  # noqa: E731

    def add(got: list[dict]) -> None:
        have = {x["path"] for x in items}
        items.extend(x for x in got if x["path"] not in have)
    i = 0
    while i < len(clauses):
        if not fixing(clauses[i]):
            keep.append(clauses[i])
            i += 1
            continue
        j = i + 1
        while j < len(clauses) and fixing(clauses[j]):
            j += 1
        run, start = clauses[i:j], i
        if any(_guessed_fix(c) for c in run):
            # 짐작·가능성으로 말한 고침('09-123465일 수도 있어요', '22시일지도 몰라요')은 넣지 않고, 지금 질문의 답으로도 읽지 않는다.
            # 말없이 버리지 않는다: 넣지 않았다고 알린다(handle이 st["guessed_fix"]를 꺼내 안내)
            st.setdefault("guessed_fix", []).append(" ".join(run).strip())
            i = j
            continue
        back = _fix_back(clauses, i, j, keep, res)
        if back:
            keep.pop()
            add(back)
            i = j
            continue
        got, i, guessed = _fix_run(clauses, i, j, res)
        if guessed is not None:
            st.setdefault("guessed_fix", []).append(guessed)
            continue
        left: list[str] = []
        if got is None and len(run) > 1:
            got, left = _fix_each(run, res, bool(prior or items))
        if got:
            add(got)
            keep += left
        elif not (prior or items) or any(_HAS_VALUE.search(c) for c in run):
            keep += clauses[start:i]
        # 그 밖은 앞 문장에서 찾은 고침을 가리키는 말('그거 수정해 주시고', '…잘못 답했네요', '고쳐 주세요')
    return " ".join(keep), items


# 앞서 답한 일시의 일부만 고쳐 말하기(2026-12-25): '시간은 15시로 바뀌었습니다', '위원회 날짜는 12월 16일로 변경됐어요'
_DT_PART_FIX = re.compile(r"^\s*(?P<lab>[가-힣 ]{0,14}?)\s*(?P<what>시간|시각|날짜|일자|일시)(?:은|는|이|가|만)\s+(?P<post>.+?)\s*(?:으로|로)\s*"
                          r"(?:바뀌|바꼈|바뀐|변경|정정|수정|옮기|옮겼|옮겨|고쳐|고쳤|조정)")


def _dt_part_fix(case: dict, step: int, cur: cells.Question, text: str) -> list[dict] | None:
    """이 단계에 이미 적힌 일시 칸 하나의 말한 부분만 바꾼다(나머지는 그대로). 지금 질문의 칸은 대상이 아니다.
    대상을 하나로 가릴 수 없으면 None(저장하지 않고 예전 흐름에 맡긴다 — 짐작하지 않음)."""
    b = _bare(text).strip()
    if len([x for x in I._SENT.split(b) if x.strip()]) != 1:  # noqa: SLF001
        return None
    m = _DT_PART_FIX.match(b)
    if not m:
        return None
    timed = m.group("what") in ("시간", "시각")
    mine = P.asked(cur.slot)
    cands = []
    for k, (_label, _kind, st_) in P.FIELDS.items():
        v = cells.val(case.get("case_fields") or {}, k)
        if st_ != step or k in mine or P._vtype(k) == "text" or not isinstance(v, str) or len(v) < 10:  # noqa: SLF001
            continue
        if timed and len(v) < 16:
            continue
        cands.append((k, v))
    lab = m.group("lab").strip()
    if len(cands) > 1 and lab:
        cands = [(k, v) for k, v in cands if any(g in lab for g in P.label_grams(k))]
    if len(cands) != 1:
        return None
    k, v = cands[0]
    new = _dt_merge(v, m.group("post"), with_time=len(v) >= 16)
    if not new or new == v:
        return None
    return [_it(f"/case/{k}", new)]


_FROM_OLD = re.compile(r"^(?P<a>.+?)에서\s+(?P<b>\S.*)$")


def _without_old_side(case: dict, act: dict | None, cmd):
    """'장소는 2생활관에서 흡연장으로 바꿔 줘': 'A에서 B'의 A가 그 칸에 지금 적힌 값이면 새 값은 B다(A가 지금 값이 아니면 그대로 —
    '본부에서 떨어진 창고'는 한 값이다). 옛 값은 `_old_part`로 견준다(값 전체 또는 낱말, 2026-12-07 3차 점검)."""
    m = _FROM_OLD.match(cmd.value.strip())
    if not m:
        return cmd
    box = act["fields"] if act else (case.get("subject") if cmd.scope == "subject" else case.get("case_fields")) or {}
    cur = cells.val(box, cmd.key)
    if cmd.key == "act_sentence" or not isinstance(cur, str) or not cur or len(cur) > 40:
        return cmd                       # 문장을 통째로 고치는 말의 '…에서'는 옛 값이 아니다
    a = m.group("a").strip()
    same_rank = _ranks.is_rank(cur) and _ranks.canonical(a) == _ranks.canonical(cur)   # '상병' = '상등병'
    if same_rank or _sq(a) == _sq(cur) or _old_part(a, cur):
        return dataclasses.replace(cmd, value=m.group("b"))
    return cmd
