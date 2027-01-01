"""말 해석기(AI) 연결과 판정 도우미.

대화 엔진(engine.py)을 나눈 조각(2026-12-15 구조 정리, 동작 변경 없음). engine이 이 이름들을 그대로 다시 내보낸다.
"""
from __future__ import annotations

import re
from ..domain import fields as F
from ..domain import ranks as _ranks
from ..inference import extract as X
from . import concrete, late, plan, when  # noqa: F401
from . import morph as MO  # noqa: E402
from . import early as EY
from . import intent as I
from . import place as P
from . import revise as RV
from .revise import _sq
from . import interpret as R
from . import shape as SH
from . import copy as C
from .engine_base import (  # noqa: F401
    Extractor,
    _FIX,
    _LABEL_PATH,
    _QUESTION,
    _REQUEST,
)
from .engine_text import (  # noqa: F401
    _PAST_SYL,
)
from .engine_ctx import (  # noqa: F401
    _act,
)
from .engine_read import (  # noqa: F401
    _AGREE,
    _AGREE_MAX,
    _CORRECTS,
    _FREE_SLOTS,
    _HEAD_JOSA,
    _NOT_BUT,
    _STEM_JOSA,
    _V_KEYS,
    _WORD2,
    _ap,
    _bare,
    _is_unknown,
    _it,
    _nth,
    _question_words,
    _short_no,
    _slot_labels,
)
from .engine_slots import (  # noqa: F401
    _CHANGE_REQ,
    _SERVICE_NO,
    _answer,
    _unknown_items,
)
from .engine_msgs import (  # noqa: F401
    _DUTY_NORM,
    _ITEM_PICK,
    _duty_cite_any,
    _duty_cited,
    _duty_pick,
    _duty_pick_any,
    _duty_statement,
    _show,
)
from .engine_public import (  # noqa: F401
    ROUTE_FIELDS,
    _SHAPE_OF,
    _label,
    _label_items,
    _route_fits,
)


# ---------- 말 해석기(P3, 2026-12-06) 연결 ----------
# 되묻기의 답은 그 되묻기 규칙으로 받는다(해석기를 부르지 않는다)
_READ_SKIP = {"q_or_a", "confirm_answer", "confirm_place", "place_dt", "which_act", "year", "time", "dt_year", "dt_time", "recusal_check", "sentence_gap"}


_READ_SKIP_SLOTS = {"which_act", "correction", "confirm_place", "confirm_snapshot"}


# 스스로 할 일을 말하는 끝맺음('…올게요', '…보낼게요', '…하겠습니다'): 기다려 달라는 말일 수도, 다른 칸의 답일 수도 있다
_INTEND = re.compile(r"(?:([가-힣])게(?:요|여)?|겠(?:습니다|어요|어|음))\s*[.!~…]*\s*$")


_DATE_KEY = re.compile(r"date|time|_at$|when")


def _intends(text: str) -> bool:
    m = _INTEND.search(I.last_sentence(text))
    if not m:
        return False
    ch = m.group(1)
    return ch is None or (ord(ch) - 0xAC00) % 28 == 8  # 'ㄹ게요': 앞 음절 받침이 ㄹ


def _unread_ask(cur: plan.Question, case: dict, st: dict, said: str) -> str:
    """읽은 것이 없는 말에 같은 문구로 되묻지 않고, 그 말과 찾지 못한 칸을 짚어 묻는다(2026-12-14 감사)."""
    from ..services import allegation as AL  # noqa: PLC0415
    labs = list(dict.fromkeys(_slot_labels(cur, case, st)))[:3]
    s = re.sub(r"\s+", " ", said or "").strip()
    if not s or not labs:
        return C.NOTHING + " " + cur.text
    s = s if len(s) <= 30 else s[:29] + "…"
    return f"말씀하신 ‘{s}’에서 {AL.josa('·'.join(labs), '을/를')} 찾지 못해 넣지 않았어요. " + cur.text


def _takes_date(q: plan.Question, case: dict, st: dict) -> bool:
    try:
        paths = [i["path"] for i in R.slot_items(q, case, st)[0]]
    except Exception:  # noqa: BLE001
        return True
    return q.slot == "when" or any(_DATE_KEY.search(p.rsplit("/", 1)[-1]) for p in paths)


def _cued(labels: list[str], text: str, own: str) -> bool:
    """말에 그 자리 이름표의 낱말(두 글자 이상)이 있는가. 지금 질문·지금 칸 이름에 나온 낱말은 단서가 아니다."""
    return any(g in text and g not in own for lab in labels for g in P._grams(lab))  # noqa: SLF001


def _read_wanted(case: dict, step: int, st: dict, cur: plan.Question, ftext: str) -> bool:
    """'규칙 먼저' 방식에서 말 해석기(AI)에게 보일 말인가. 문장 목록이 아니라 꼴로 본다:
    딴말·스스로 할 일을 말하는 끝맺음 / 답 속의 고쳐 말하기 / 다른 자리 이름표 낱말 / 날짜를 받지 않는 질문에 날짜.
    (끝맺음이 모호한 말·행위 질문의 짧은 답·단계가 끝난 뒤의 말은 예전 조건 그대로 아래에서 부른다.)"""
    bare = _bare(ftext)
    if len(bare.strip()) > I._MAX_CHARS or _label(ftext) or _FIX.match(bare) or _fully_read(cur, ftext):  # noqa: SLF001
        return False
    if P.is_chatter(bare) or _intends(bare):
        return True
    if _CORRECTS.search(bare):
        return True
    if cur.slot in _FREE_SLOTS or cur.slot == "done":
        return False
    own = cur.text + " " + " ".join(_slot_labels(cur, case, st))
    if step >= 5:
        if P.other_cue(ftext, cur.text, case, step, P.asked(cur.slot)):
            return True
    elif step <= R.LABEL_STEP_MAX and _cued([lab for lab in ROUTE_FIELDS], bare, own):
        return True
    for q in R.upcoming(case, step, st, cur, R.NEXT_MAX):
        if getattr(q, "cond", None) is None and _cued(_slot_labels(q, case, st), bare, own):  # 갈림길 너머 질문은 예전처럼 보지 않는다
            return True
    return bool(P.has_dt(bare) and not _takes_date(cur, case, st))


def _fix_items(case: dict, step: int, st: dict, t: "R.Target", quote: str, extractor: Extractor) -> list[dict]:
    """이미 입력된 값을 고쳐 말한 조각 → 반영할 항목. 말로 고치기(edit)와 같은 길로 읽는다. 일시는 말한 부분만 바꾼다."""
    import copy as _copy  # noqa: PLC0415
    if t.key in P.FIELDS:  # 5~10단계 값 칸
        kind = P.FIELDS[t.key][1]
        if kind in ("date", "datetime", "delivery"):
            old = late.dt_parts(str(plan.val(case["case_fields"], t.key) or ""))
            new = late.dt_parts(quote)
            pp = {k: new[k] or old[k] for k in old}
            if not any(new.values()) or not pp["y"] or not pp["md"] or (kind != "date" and not pp["hm"]):
                return []
            return [_it(f"/case/{t.key}", f"{pp['y']:04d}-{pp['md']}" + (f" {pp['hm']}" if kind != "date" else ""))]
        pl = P.verify({"values": [{"field": t.label, "quote": quote}]}, quote, [t.key])
        return [_it(f"/case/{k}", v) for k, v in pl.items]
    if t.key in _LABEL_PATH:  # 인적사항·장소·상대방
        more, fol, _s = _label_items(case, plan.Question("done", ""), quote, t.key, quote, _copy.deepcopy(st))
        return [] if fol else more
    return []


# 스스로 묻는 끝맺음('…인가', '…할까', '…는지'): 해석기(AI)가 질문으로 표시한 조각을 확인할 때만 쓴다(규칙만으로는 질문으로 보지 않는다)
_ASK_END = re.compile(r"(?:(?:건|인|는|은|던|된|한|하는|되는)가|([가-힣])까|나요|(?:는|은|을|인|건|던|할|될)지)(?:요)?\s*[?.!~…]*$")


def _asks_form(quote: str) -> bool:
    b = _bare(quote)
    if MO.on("q") and MO.question_form(b):  # v8: 의문 종결·간접 의문이 있으면 AI의 '질문' 표시를 받는다(형태소 분석)
        return True
    if _QUESTION.search(b) or _REQUEST.search(b) or I.wonders(b):
        return True
    if _is_unknown(quote):
        return False
    if I.is_ambiguous(quote):
        return True
    m = _ASK_END.search(I.last_sentence(b))
    return bool(m and (m.group(1) is None or (ord(m.group(1)) - 0xAC00) % 28 == 8))  # '…ㄹ까': 앞 음절 받침이 ㄹ


def _vet(rd: "R.Reading | None", targets: list) -> "R.Reading | None":
    """해석기의 표시를 꼴로 확인한다(말의 종류는 AI가 아니라 코드가 정한다).
    묻는 꼴이 아닌데 '질문'으로, 기다려 달라는 꼴이 아닌데 '딴말'로 표시한 조각은 지금 질문의 답으로 되돌린다(지금 질문이 없으면 버린다)."""
    if rd is None:
        return None
    now = next((t for t in targets if t.kind == "now"), None)
    out = R.Reading(keywords=rd.keywords)
    seen: set[tuple[str, str]] = set()
    for p in rd.parts:
        b = _bare(p.quote)
        if p.to == R.ASK:
            ok = _asks_form(p.quote)
        elif p.to == R.CHAT:
            ok = bool((P.asks_wait(b) or _intends(b) or P.is_chatter(b)) and not _NOT_BUT.search(b) and not P.has_dt(b))
        else:
            ok = True
        q = p if ok else (R.Part(str(now.no), p.quote, now) if now else None)
        if q is not None and (q.to, q.quote) not in seen:
            seen.add((q.to, q.quote))
            out.parts.append(q)
    return out


_LAST_WORD = re.compile(r"(\S+?)[\s.!~…?]*$")


_SEEK_END = re.compile(SH.SEEK + r"[\s.!~…?]*$")  # 확인을 구하는 끝맺음('…는 건 아니죠', '…하잖아요')


def _ai_dissents(raw: "R.Reading | None", text: str = "") -> bool:
    """AI 해석기가 이 말에 지금 질문의 답이 없다고 읽었는가: 조각이 있고 모두 질문·딴말·모름·다른 칸이다(꼴 확인 전의 표시 그대로).
    질문 표시뿐이면 확인을 구하는 끝맺음일 때만 따른다 — 이 모델은 평범한 답('…이렇게 넣어 주세요')도 질문으로 표시한다(개발 세트 실측)."""
    if raw is None or not raw.parts or any(p.target is not None and p.target.kind in ("now", "asked") for p in raw.parts):
        return False
    kinds = {p.target.kind if p.target is not None else p.to for p in raw.parts}
    return kinds != {"Q"} or bool(_SEEK_END.search(_bare(text)))


def _verbatim_items(items: list[dict], text: str) -> bool:
    """규칙이 말을 풀어 읽지 않고 그대로 값으로 받았는가: 글 값이 말 속에 글자 그대로 있고 말의 마지막 서술어까지 들어 있다.
    조문 번호·선택지·날짜처럼 풀어 읽은 값, 말의 일부만 떼어 낸 값(이름·장소)은 아니다."""
    sq = lambda x: re.sub(r"[\s.,!~…?‘’'\"“”]", "", x)  # noqa: E731
    m = _LAST_WORD.search(_bare(text).strip())
    tail = sq(m.group(1)) if m else ""
    stem = tail[: max(2, len(tail) - 2)] if len(tail) >= 3 else ""
    past = re.match(rf"(.*?[{_PAST_SYL}])", tail)
    if past and len(past.group(1)) >= 2 and len(past.group(1)) < len(stem):
        stem = past.group(1)  # '들었습니다' → '들었'(기록 끝맺음 '들었음'으로 바뀐 값도 말 그대로 받은 값, 2026-12-15)
    if not stem:
        return False
    whole = sq(text)
    for i in items:
        v = i.get("value")
        if not (i.get("knowledge_state", "known") == "known" and isinstance(v, str)):
            continue
        core = re.sub(rf"(?<=[{_PAST_SYL}])음$", "", sq(v))  # 기록 끝맺음으로 바꾼 값('…들었습니다' → '…들었음')도 말 그대로 받은 값
        if len(core) >= 4 and core in whole and stem in core:
            return True
    return False


def _rule_reads(case: dict, st: dict, cur: plan.Question, text: str) -> bool:
    """해석기(AI)가 딴말로 표시한 말을 지금 질문의 규칙이 답으로 읽는가(2026-12-06, 'AI 표시보다 규칙이 읽은 답이 먼저').
    '요구로 갈게요'처럼 스스로 할 일을 말하는 끝맺음은 딴말일 수도, 결정을 말한 답일 수도 있다. 규칙이 그 말에서 값을 읽고
    그 값에 말의 끝맺음(마지막 어절)이 들어 있지 않을 때만 답으로 본다 — 말을 그대로 받는 칸은 무엇이든 '읽어' 값에 끝맺음이 남는다.
    미리 읽기에는 AI 추출을 쓰지 않는다(규칙만). 기다려 달라는 꼴·딴말 꼴이 뚜렷한 말은 답으로 보지 않는다."""
    import copy as _copy  # noqa: PLC0415
    b = _bare(text)
    if cur.slot == "done" or cur.slot in _FREE_SLOTS or P.asks_wait(b) or P.is_chatter(b):
        return False
    try:
        its, _c, fol, _fl = _answer(cur.slot, cur, case, text, _copy.deepcopy(st), lambda *_a, **_k: [])
    except Exception:  # noqa: BLE001 — 미리 읽기는 실패해도 대화를 막지 않는다
        return False
    if cur.slot in late.SLOTS:
        its, bad = P.drop_misfits(its, False, text)
        if bad:
            return False
    its = [i for i in its if i.get("knowledge_state", "known") == "known" and i.get("value") not in (None, "")]
    if fol or not its:
        return False
    m = _LAST_WORD.search(b.strip())
    tail = m.group(1) if m else ""
    # 말을 그대로 받는 칸은 끝의 '요'를 떼고 적기도 한다('적을게요' → '적을게'): 마지막 어절이 그대로 남았는지만 보면
    # 그대로 받은 값을 '풀어 읽은 값'으로 잘못 본다. 어간까지 견주는 검사(_verbatim_items)도 함께 본다(2026-12-09)
    return bool(tail) and not any(isinstance(i["value"], str) and tail in i["value"] for i in its) and not _verbatim_items(its, text)


# ---- 답 속의 고쳐 말하기(2026-12-06): '한 번이요. 근데 장소가 2생활관이 아니라 3생활관이에요.' ----
# 한 문장이 'A가 아니라 B' 꼴이고 (1) 그 문장에 이미 입력된 칸의 이름표 낱말(또는 그 칸 종류를 가리키는 말)이 있으며
# (2) A가 그 칸의 지금 값(날짜·시각은 말한 부분)과 맞을 때만 그 칸을 B로 고친다. 둘 중 하나라도 아니면 건드리지 않는다(그 문장은 답으로 남는다).
_NB_SPLIT = re.compile(r"^(?P<pre>.+?)(?:이|가|은|는)?\s*(?:아니라|아니고|말고)\s*,?\s*(?P<post>.+)$")


_LEAD_IN = re.compile(r"^(?:(?:아|어|음|참|근데|그런데|그리고|그리구|참고로|다만|그리고요)[\s,]+)+")


_NEW_END = re.compile(r"\s*(?:(?:으)?로\s*(?:바뀌|변경|정정|수정|고쳐|바꿔)\S*(?:\s+주\S*)?|(?:이)?(?:었|였)(?:네요|군요|어요|습니다|음|다|대요|답니다|" + SH.RECALL + r"요|구요|고요|네|어)"
                      r"|이에요|예요|이야|입니다|이래요|이요|요|임|야)\s*[.!~…]*$")


_DAY_ONLY = re.compile(r"(?<![\d월])\s*(\d{1,2})\s*일(?![\d가-힣]*\s*(?:전|후|뒤|간|동안))")


_KIND_WORDS = {"date": ("날짜", "일자", "일시"), "datetime": ("날짜", "일자", "일시", "시각", "시간"), "delivery": ("날짜", "일자", "일시", "시각", "시간"),
               "place": ("장소", "위치"), "when": ("날짜", "일자", "일시", "시각", "시간"), "location": ("장소", "위치")}


_TEXT_KINDS = ("text", "place", "short", "authority", "committee")


def _dt_old_matches(value: str, pre: str) -> bool:
    """고치기 전 값으로 말한 날짜·시각이 지금 값과 맞는가(말한 부분은 모두 같아야 한다)."""
    p = late.dt_parts(pre)
    day = None if p["md"] else next((int(m.group(1)) for m in _DAY_ONLY.finditer(pre)), None)
    said_any = bool(p["md"] or p["hm"] or day)
    return (said_any and (not p["y"] or value[:4] == f"{p['y']:04d}") and (not p["md"] or value[5:10] == p["md"])
            and (not p["hm"] or value[11:16] == p["hm"]) and (day is None or value[8:10] == f"{day:02d}"))


def _dt_merge(value: str, post: str, with_time: bool) -> str | None:
    """새로 말한 부분만 바꾼 날짜(·시각). 새로 말한 것이 없거나 시각이 필요한데 없으면 None."""
    n = late.dt_parts(post)
    day = None if n["md"] else next((int(m.group(1)) for m in _DAY_ONLY.finditer(post)), None)
    if not (n["y"] or n["md"] or n["hm"] or day):
        return None
    y = f"{n['y']:04d}" if n["y"] else value[:4]
    md = n["md"] or (value[5:8] + f"{day:02d}" if day else value[5:10])
    hm = n["hm"] or value[11:16]
    if len(y) != 4 or len(md) != 5 or (with_time and len(hm) != 5):
        return None
    return f"{y}-{md}" + (f" {hm}" if with_time else "")


def _inline_fixes(case: dict, step: int, st: dict, cur: plan.Question, ftext: str) -> tuple[str, list[dict]]:
    """답에 섞인 고쳐 말하기 문장을 떼어 반영할 항목으로 만든다. 반환: (남은 말, 항목)."""
    import copy as _copy  # noqa: PLC0415
    sents = [x for x in re.split(r"(?<=[.!?])\s+|\n", ftext.strip()) if x.strip()]
    acts = case.get("acts") or []
    keep: list[str] = []
    items: list[dict] = []
    for sent in sents:
        m = _NB_SPLIT.match(_LEAD_IN.sub("", _bare(sent).strip()))
        got: list[dict] = []
        if m:
            pre, post = m.group("pre"), m.group("post")
            n = _nth(pre)
            act = (next((a for a in acts if a["position"] == n), None) if n else
                   _act(case, cur.act_id) if cur.act_id else (acts[0] if len(acts) == 1 else None))
            cands: list[tuple[str, str, object, set]] = []  # (종류, 열쇠, 지금 값, 단서 낱말)
            for lab in ("소속", "계급", "성명", "직책", "군번"):
                v = plan.val(case["subject"], _LABEL_PATH[lab].rsplit("/", 1)[1])
                if v not in (None, ""):
                    cands.append(("rank" if lab == "계급" else "subject", lab, v, {lab} | ({"이름"} if lab == "성명" else set())))
            for k, (_lab, kind, s_) in P.FIELDS.items():
                v = plan.val(case["case_fields"], k)
                if s_ == step and isinstance(v, str) and v:
                    cands.append((kind, k, v, P.label_grams(k) | set(_KIND_WORDS.get(kind, ()))))
            if act:
                loc = plan.val(act["fields"], "location")
                if loc:
                    cands.append(("location", act["id"], loc, set(_KIND_WORDS["location"])))
                if plan.val(act["fields"], "date_mode") == "exact" and plan.val(act["fields"], "date_exact"):
                    tt = plan.val(act["fields"], "time_text") or ""
                    cands.append(("when", act["id"], plan.val(act["fields"], "date_exact") + (f" {tt}" if re.fullmatch(r"\d{2}:\d{2}", tt) else ""),
                                  set(_KIND_WORDS["when"])))
            hit = []
            for kind, key, v, cues in cands:
                if not any(c in pre for c in cues):
                    continue
                if kind in ("date", "datetime", "delivery", "when"):
                    old_ok = _dt_old_matches(str(v), pre)
                elif kind == "rank":
                    old_ok = any(_ranks.canonical(t) == v for t in re.findall(r"[가-힣()<>]+", pre))
                else:
                    old_ok = len(_sq(v)) >= 2 and _sq(v) in _sq(pre)
                if old_ok:
                    hit.append((kind, key, v))
            if len(hit) == 1:
                kind, key, v = hit[0]
                new = _NEW_END.sub("", re.split(r"(?<=[.!?])\s+", post.strip())[0]).strip(" .!~,")
                if kind in ("date", "datetime", "delivery"):
                    nv = _dt_merge(str(v), post, kind != "date")
                    got = [_it(f"/case/{key}", nv)] if nv and nv != v else []
                elif kind == "when":
                    nv = _dt_merge(str(v), post, False)
                    nt = late.dt_parts(post)["hm"]
                    got = ([_it(_ap(key, "date_exact"), nv)] if nv and nv != str(v)[:10] else []) + (
                        [_it(_ap(key, "time_text"), nt)] if nt and nt != str(v)[11:16] else [])
                elif not new or len(new) > 40 or _sq(new) == _sq(v):
                    got = []
                elif kind in ("subject", "rank"):
                    more, fol, _s = _label_items(case, plan.Question("done", ""), new, key, new, _copy.deepcopy(st))
                    got = [] if fol else more
                elif kind == "location":
                    a = _act(case, key)
                    got = [_it(_ap(key, k), x.replace(str(v), new)) for k, x in RV._vals(a).items() if str(v) in x]  # noqa: SLF001
                elif kind in _TEXT_KINDS:
                    pl = P.verify({"values": [{"field": P.FIELDS[key][0], "quote": new}]}, new, [key])
                    got = [_it(f"/case/{k}", x) for k, x in pl.items]
        have = {i["path"] for i in items}
        got = [i for i in got if i["path"] not in have]
        if got:
            items += got
        else:
            keep.append(sent)
    return " ".join(keep), items


# ---- 앞 답을 고쳐 말한 마디(2026-12-07, 제안 3 '고쳐 말하기 한 경로') ----
# 지금 질문의 답과 함께 앞서 답한 칸을 고쳐 말한 꼴('1번으로 하고, 군번을 잘못 불렀어요. 09-123456이 아니라 09-123465입니다').
# 고쳐 말한 마디를 떼어 어느 칸인지 가린다 — 문장 목록이 아니라 다음 근거로만:
#  ① 옛 값: 이미 기록된 값(인적사항·사건·자료·관련자 칸)이 마디에 그대로 있다(날짜는 날짜로 견줌). 새 값은 같은 꼴의 다른 값.
#  ② 혐의사실: 행위 칸의 값을 고친 말(혐의사실 해석기 revise.read). 그 값의 종류를 가리키는 낱말('시각·금액·횟수')이 있을 때만.
#  ③ 칸 이름: 고쳤다고 밝힌 마디('…없다고 했는데', '…정정할게요') 뒤의 말을, 그 칸 이름이 든 앞 질문의 규칙으로 다시 읽는다.
# 가릴 수 없으면 떼지 않는다(예전처럼 '어떤 내용을 어떻게 고칠까요?').
_FIX_CUE = re.compile(r"아니라|아니고|말고|잘못|정정|수정|고쳐|고치|고칠|고친|고쳤|바꿔|바꾸|바꿀|바꾼|바꿨|오타|틀렸|틀린|착오|"
                      r"(?:[다라]고|으로|로)\s*(?:했|말씀드렸|말했|답했|적었|썼|불렀|넣었|알려\s*드렸)\S*?(?:는데|지만)|"
                      # 앞서 모른다고·비워 둔 칸을 채우는 말('아까 모른다고 한 사건번호는 …', '비워 둔 공문 번호가 나왔는데 …')
                      r"모른다고|모르겠다고|비워\s*(?:둔|뒀|놓은|놨)|미정이라고")


_FILL_CUE = re.compile(r"모른다고|모르겠다고|없다고|비워\s*(?:둔|뒀|놓은|놨)|미정이라고")


_FIX_REQ_END = re.compile(r"(?:고쳐|수정|정정|바꿔|변경)\s*(?:을\s*)?(?:해\s*)?(?:주시고|주고|부탁드리고|부탁하고|하시고|드리고|하고)(?:요)?(?=[\s,]|$)")


_ADMIT = re.compile(r"(?:는데요?|지만|정정할게요|정정합니다|고칠게요|수정할게요|바로잡을게요)[.,]?\s+")


_CODE = re.compile(r"(?<![\dA-Za-z-])[\dA-Za-z]+(?:-[\dA-Za-z]+)+(?![\dA-Za-z-])")


_NEW_ANCHOR = re.compile(r"\s*(?:으로|로)\s*(?:수정|정정|고쳐|바꿔|변경|바꾸|이름이|잘못|들어가|넣어)"
                         # 부탁하는 끝맺음은 동사를 가리지 않는다('…로 표기해 주세요', '…로 적어 주십시오', '…로 올려 주시기 바랍니다')
                         r"|(?<=[가-힣A-Za-z0-9])(?:으로|로)\s+\S+(?:\s+\S+)?\s*(?:주세요|줘요?|주십시오|주시고|주시기|주시면|드립니다|부탁\S*|바랍니다|바라요)[\s.!~]*$")


_NEW_EDGE = re.compile(r"[.,!?]|(?:는데요?|지만|했고|하고|라고|이라고)\s")


def _new_text(text: str) -> str:
    """고쳐 달라는 말('…로 바꿔 주시고') 바로 앞의 새 값. 고쳐 달라는 말이 여럿이면 마지막 것."""
    ms = list(_NEW_ANCHOR.finditer(text))
    if not ms:
        return ""
    head = text[:ms[-1].start()]
    cut = max((m.end() for m in _NEW_EDGE.finditer(head)), default=0)
    seg = re.sub(r"^(?:아까|그|이름을|이름은|이름이|자료는|자료\s*이름은)\s+", "", head[cut:].strip())
    return " ".join(seg.split()[-4:]).strip()


_REREAD_SLOTS = ("service_number", "position", "at_act", "notice", "decision", "not_required_reason", "warning", "execution",
                 "number", "violation", "duty", "charge")


PREV_MAX = 8  # 지시문에 보일 '앞에서 답한 질문' 수(가까운 것부터)


def _slot_paths(q: plan.Question, case: dict) -> list[str]:
    """그 질문이 채우는 칸 경로(이미 답한 칸 포함). 피해자 질문은 _unknown_items가 빈 칸만 돌려주므로 칸 전체를 적는다."""
    if q.slot in ("victim_prefs", "victim_request"):
        v = next((p for p in case["parties"] if plan.val(p["fields"], "relation") == "피해자"), None)
        keys = list(_V_KEYS.values()) if q.slot == "victim_prefs" else ["schedule_request_date", "schedule_request_method"]
        return [f"/parties/{v['id']}/{k}" for k in keys] if v else []
    return [i["path"] for i in _unknown_items(q, case)[0]]


def _prev_targets(case: dict, step: int, st: dict, cur: plan.Question) -> list[tuple]:
    """말 해석기(AI)에 보일 '앞에서 이미 답한 질문'(이름표, 질문 칸, 현재 값, 일, 질문 글). 고쳐 말한 조각을 그 질문의 규칙으로 다시 읽는다."""
    acts = case.get("acts") or []
    out: list[tuple] = []
    for slot in reversed(_REREAD_SLOTS):
        for act in (acts if slot in ("duty", "charge") else [None]):
            if slot == cur.slot and (act["id"] if act else None) == cur.act_id:
                continue
            q = plan.Question(slot, C.ASK.get(slot, ""), None, act["id"] if act else None)
            try:
                fields = _slot_paths(q, case)
            except Exception:  # noqa: BLE001
                continue
            if not fields or not all(_known_path(case, pth) for pth in fields if not pth.endswith("criminal_status")):
                continue
            labs = _slot_labels(q, case, st)
            if not labs:
                continue
            lab = "·".join(labs[:2]) + (f"({C.NTH[act['position']]} 일)" if act and len(acts) > 1 and act["position"] in C.NTH else "")
            v = _path_value(case, fields[0])
            now_v = f"현재 값: {R._show(v)}" if v not in (None, "") else "이미 답함"  # noqa: SLF001
            out.append((lab, slot, now_v, q.act_id, q.text))
            if len(out) >= PREV_MAX:
                return out
    return out


def _path_value(case: dict, path: str):
    parts = path.strip("/").split("/")
    try:
        if parts[0] == "subject":
            return plan.val(case["subject"], parts[1])
        if parts[0] == "case":
            return plan.val(case["case_fields"], parts[1])
        if parts[0] == "acts":
            return plan.val(_act(case, parts[1])["fields"], parts[2])
    except Exception:  # noqa: BLE001
        return None
    return None


def _prev_items(db, case: dict, st: dict, t: "R.Target", quote: str) -> list[dict]:
    """앞에서 답한 질문(prev)을 고쳐 말한 조각 → 그 질문의 규칙이 읽은 항목(읽지 못하면 넣지 않는다)."""
    import copy as _copy  # noqa: PLC0415
    q = plan.Question(t.key, t.text, None, t.act_id)
    if t.key == "duty":
        tm = _TOPIC.match(quote)
        v = _duty_read(db, case, t.act_id, tm.group("rest") if tm else quote) if t.act_id else None
        return [_it(_ap(t.act_id, "duty_basis"), v)] if v else []
    try:
        fields = _slot_paths(q, case)
        its, _c, fol, _fl = _answer(t.key, q, case, quote, _copy.deepcopy(st), lambda *_a, **_k: [])
    except Exception:  # noqa: BLE001
        return []
    its = [i for i in its if i["path"] in fields or i["path"].startswith(("/case/", "/subject/"))]
    if fol or not its or not all(_route_fits(_SHAPE_OF.get(i["path"].rsplit("/", 1)[-1], ""), str(i["value"])) for i in its):
        return []
    return its


def _says_unknown(text: str) -> bool:
    """모른다·아직 정하지 못했다는 마디가 있는가(AI의 '모름' 표시를 꼴로 확인)."""
    b = _bare(text)
    return any(SH.undecided(c) or _is_unknown(c) for x in SH.sentences(b) or [b] for c in SH.clauses(x) or [x])


def _decides_later(text: str) -> bool:
    """앞으로 정하겠다·확인하겠다는 마디가 있는가('…는 조사 끝나고 정할게요'): 지금은 값이 없다는 말(AI의 '모름' 표시를 꼴로 확인)."""
    b = _bare(text)
    return any(SH.inquires(c) and SH.intends(c) for x in SH.sentences(b) or [b] for c in SH.clauses(x) or [x])


def _decided_rest(text: str) -> str:
    """모른다·앞으로 정하겠다는 마디를 뺀 나머지 말(그 나머지에서 값이 읽히면 값을 말한 답이다)."""
    b = _bare(text)
    keep = [c for x in SH.sentences(b) or [b] for c in SH.clauses(x) or [x]
            if not (SH.undecided(c) or _is_unknown(c) or (SH.inquires(c) and SH.intends(c)))]
    return " ".join(keep)


def _fix_split(text: str) -> list[str]:
    """문장 → 마디. 고쳐 달라는 말 뒤에 이어진 말('…고쳐 주시고 의무 조항은 …')과 쉼표 뒤는 따로."""
    out: list[str] = []
    for sent in re.split(r"(?<=[.!?])\s+|\n", (text or "").strip()):
        rest = sent.strip()
        while rest:
            m = _FIX_REQ_END.search(rest)
            if not m or not rest[m.end():].strip(" ,."):
                break
            out.append(rest[:m.end()].strip())
            rest = rest[m.end():].lstrip(" ,")
        out += [x.strip() for x in re.split(r"(?<=,)\s+", rest) if x.strip()]
    return out


def _fix_fields(case: dict) -> list[tuple[str, str, int | None]]:
    """옛 값과 견줄 기록(행위 칸 제외): (경로, 값, 자료 순번)."""
    out: list[tuple[str, str, int | None]] = []
    for scope, d in (("subject", case.get("subject") or {}), ("case", case.get("case_fields") or {})):
        for k, c in d.items():
            if isinstance(c, dict) and c.get("knowledge_state") == "known" and isinstance(c.get("value"), str) and c["value"]:
                out.append((f"/{scope}/{k}", c["value"], None))
    for n, m in enumerate(case.get("materials") or [], 1):
        for k in ("name", "made_date"):
            v = plan.val(m["fields"], k)
            if isinstance(v, str) and v:
                out.append((f"/materials/{m['id']}/{k}", v, n))
    for p in case.get("parties") or []:
        for k, c in (p.get("fields") or {}).items():
            if isinstance(c, dict) and c.get("knowledge_state") == "known" and isinstance(c.get("value"), str) and c["value"]:
                out.append((f"/parties/{p['id']}/{k}", c["value"], None))
    return out


_OLD_MARK = re.compile(r"(?:은|는|이|가|을|를|도|만|에|에서|으로|로|께|한테|에게)$")


_SAID_BEFORE = {"아까", "앞서", "방금", "원래", "처음", "분명", "분명히"}  # 앞서 한 말을 가리키는 부사(닫힌 부류) — 옛 값의 일부가 아니다


def _old_part(pre: str, v: str) -> str | None:
    """견주어 말한 옛 값이 적힌 값 v에 낱말째 그대로 있으면 그 구절. 말한 옛 값은 A쪽 끝에서 조사가 붙지 않은 낱말이 이어진
    구절 전체다('장소는 연대 회의실' → '연대 회의실'): 그 구절 전체가 v에 있어야 한다 — 끝 낱말만 같은 것('회의실')은 다른 값을
    말한 것이다(2026-12-07 감사, 2026-12-06 규칙 '고치기 전 값이 지금 값과 맞을 때만'). 마지막 낱말은 말한 꼴과 조사를 뗀 꼴을
    차례로 본다('보급과'의 '과'는 조사가 아니라 부서 이름의 끝일 수 있다). 다른 낱말의 일부('보급'과 '보급담당관')는 옛 값이 아니다."""
    words = pre.split()
    i = len(words) - 1
    while i > 0 and not _OLD_MARK.search(words[i - 1]) and words[i - 1] not in _SAID_BEFORE:
        i -= 1
    tail = words[i:]
    if not tail:
        return None
    for last in dict.fromkeys((tail[-1], RV._strip_josa(tail[-1])[0])):  # noqa: SLF001
        cand = " ".join([*tail[:-1], last])
        if len(_sq(cand)) >= 2 and re.search(r"(?<![가-힣A-Za-z0-9])" + re.escape(cand) + r"(?![가-힣A-Za-z0-9])", v):
            return cand
    return None


def _field_named(case: dict, path: str, clause: str) -> bool:
    """마디에 그 칸을 가리키는 말이 있는가: 칸 이름표의 낱말(프로그램 이름표에서 읽음), 사람 칸은 그 사람을 가리키는 말(관계·별칭)."""
    k = path.rsplit("/", 1)[-1]
    words = {w for lab in R.field_labels([path]) for w in _WORD2.findall(lab)}
    if path.startswith("/case/") and k in P.FIELDS:
        words |= set(P.label_grams(k)) | set(_KIND_WORDS.get(P.FIELDS[k][1], ()))
    if path.startswith("/subject/"):
        words |= {"이름"} if k == "name" else set()
        words |= {w for lab in R.field_labels([re.sub(r"_at_act$", "", path)]) for w in _WORD2.findall(lab)}
    if path.startswith("/parties/"):
        pid = path.split("/")[2]
        p = next((x for x in case.get("parties") or [] if x["id"] == pid), None)
        if p:
            words |= {w for key in ("relation", "alias") for w in _WORD2.findall(str(plan.val(p["fields"], key) or ""))}
    return any(_word_occurs(w, clause) for w in words if len(w) >= 2)


_OWN_WORDS: dict[str, set[str]] | None = None


def _label_owners() -> dict[str, set[str]]:
    """칸 이름표 낱말 → 그 낱말을 쓰는 칸들(프로그램 칸 이름표에서 읽음). 여러 칸에 두루 나오는 낱말('확인·여부·일시')은 한 칸을 가리키지 못한다."""
    global _OWN_WORDS  # noqa: PLW0603
    if _OWN_WORDS is None:
        own: dict[str, set[str]] = {}
        for key, spec in F.FIELDS.items():
            for w in _WORD2.findall(spec.label):
                own.setdefault(w, set()).add(re.sub(r"_at_act$", "", key.split("/", 1)[-1]))
        _OWN_WORDS = own
    return _OWN_WORDS


def _names_other_field(case: dict, path: str, side_a: str, old: str) -> bool:
    """견주어 고친 말의 A 쪽에서 옛 값 앞에 주제어('○○은/는/을/를/이/가')가 있고, 그 ○○이 이 칸이 아닌 다른 칸 하나의 이름인가
    ('집행 여건은 없음에서 휴가 예정으로' — 옛 값 '없음'이 우연히 같은 형사처벌 칸을 고치지 않는다, 2026-12-07 3차 점검).
    주제어가 어느 칸의 이름도 아니면(사람 이름·가리키는 말) 예전처럼 옛 값만 본다."""
    head = side_a[: side_a.rfind(old)] if old in side_a else ""
    m = re.search(r"(\S(?:.*\S)?)(?:은|는|을|를|이|가)\s*$", head.strip())
    if not m or _field_named(case, path, m.group(1)):
        return False
    own = _label_owners()
    return any(len(ks) == 1 and _word_occurs(w, m.group(1)) for w, ks in own.items())


def _fix_by_old_value(case: dict, unit: str) -> list[dict] | None:
    """① 옛 값이 마디에 그대로 있는 칸 하나 → 새 값."""
    nth = _nth(unit)
    bare = _bare(unit)
    sp = RV._split_contrast(bare)  # noqa: SLF001
    # 견주어 말했으면('A가 아니라 B', 'A라고 했는데 B') 옛 값은 A 쪽에 있어야 한다: 새 값 B가 우연히 다른 칸의 값과 같다고
    # 그 칸을 A로 되돌리지 않는다(날짜·번호·계급 공통, 2026-12-07 2차 점검).
    # 'A가 아니라 B'는 지금 답 안의 설명일 수도 있다('대대 본부 회의실이 아니라 그 옆이에요'): 그 칸을 가리키는 말이 있을 때만 고친다.
    # 앞서 한 말을 가리킨 꼴('A라고 했는데 B')은 옛 값이 맞으면 된다(2026-12-06 규칙의 두 근거, 2026-12-07 감사)
    named = (lambda path: _field_named(case, path, bare)) if RV.contrast_kind(bare) == "nb" else (lambda _path: True)
    hits: list[tuple[str, str]] = []
    act_days = {plan.val(a["fields"], k) for a in case.get("acts") or [] for k in ("date_exact", "date_start", "date_end")}
    for path, v, pos in _fix_fields(case):
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
            if v in act_days and not RV.OTHER_DT.search(bare):
                continue
            ds = when.parse(bare, int(v[:4])).dates
            if v in ds and len(set(ds)) == 2 and (not sp or v in when.parse(sp[0], int(v[:4])).dates):
                hits.append((path, next(d for d in ds if d != v)))
            continue
        if re.fullmatch(r"[\dA-Za-z]+(?:-[\dA-Za-z]+)+", v):
            codes = _CODE.findall(bare)
            if v in codes and (not sp or v in _CODE.findall(sp[0])):
                new = [c for c in codes if c != v and c.count("-") == v.count("-")]
                if len(set(new)) == 1:
                    hits.append((path, new[0]))
            continue
        if _ranks.is_rank(v):  # 계급은 줄임말과 정식 명칭이 같은 값이다('상병' = '상등병', 2026-12-07 감사)
            said = [r for r in (_ranks.canonical(m.group(0)) for m in re.finditer(_ranks.ALT, bare)) if r]
            new = {r for r in said if r != _ranks.canonical(v)}
            old_side = not sp or _ranks.canonical(v) in [_ranks.canonical(m.group(0)) for m in re.finditer(_ranks.ALT, sp[0])]
            if _ranks.canonical(v) in said and len(new) == 1 and old_side and named(path):
                hits.append((path, new.pop()))
            continue
        if sp and named(path) and not (pos is not None and nth is not None and pos != nth):
            # 견주어 말한 고침('소속을 보급과라고 했는데 정비과예요', '두 번째 자료는 진술서가 아니라 진술조서예요'):
            # 옛 값 A가 적힌 값의 낱말(전체 또는 일부)이면 그 낱말만 B로 바꾼다(2026-12-07 감사 — 값 전체를 다시 말하지 않아도 됨)
            a = _old_part(sp[0], v)
            if a and _names_other_field(case, path, sp[0], a):
                continue
            if a:
                b = _new_text(sp[1]) or RV.new_value(sp[1])  # '…로 바꿔 주세요'·'…로 잘못 들어갔어요'면 그 앞, 아니면 서술어를 뗀 값
                if b and _sq(b) != _sq(a) and len(b) <= 40 and _sq(b) not in _sq(v):
                    hits.append((path, v.replace(a, b, 1)))
                continue
        if len(_sq(v)) >= 4 and _sq(v) in _sq(bare):
            new = _new_text(bare)
            if new and _sq(new) != _sq(v) and len(new) <= 40:
                hits.append((path, new))
    # 같은 사실을 두 칸에 적은 것(지금 소속과 비위 당시 소속이 같았던 경우)은 함께 고친다
    groups = {re.sub(r"_at_act$", "", p) for p, _n in hits}
    if len(groups) == 1 and len({n for _p, n in hits}) == 1 and len({p for p, _n in hits}) == len(hits):
        return [_it(p, n) for p, n in hits]
    return None


def _duty_read(db, case: dict, act_id: str, text: str) -> str | None:
    """의무 조항 답을 지금 질문일 때와 같은 차례로 읽는다(번호로 고름 → 조문 번호 → 문장 속 번호 → 문장 속 조문)."""
    if db is None or not act_id:
        return None
    return (_duty_pick(db, case, act_id, text) or _duty_cited(db, case, act_id, text)
            or (None if _DUTY_NORM.search(text) else _duty_pick_any(db, case, act_id, text) or _duty_cite_any(db, case, act_id, text)))


def _fix_reread(case: dict, step: int, st: dict, cur: plan.Question, unit: str, db=None) -> list[dict] | None:
    """③ 고쳤다고 밝힌 뒤의 말을, 그 칸 이름이 든 앞 질문 하나의 규칙으로 다시 읽는다."""
    import copy as _copy  # noqa: PLC0415
    parts = _ADMIT.split(unit)
    if len(parts) >= 2 and parts[-1].strip():
        tail, head = parts[-1].strip(), " ".join(parts[:-1])
    else:  # '(앞에서 고른) 의무 조항은 제26조 말고 제27조로 바꿔 주세요': 주제어가 칸 이름, 나머지가 새 값
        m = _TOPIC.match(unit.strip())
        if not m or not (_CHANGE_REQ.search(m.group("rest")) or _FILL_CUE.search(m.group("topic"))):
            return None
        head, tail = m.group("topic"), m.group("rest").strip()
        nb = _NB_SPLIT.match(tail)  # 'A 말고 B로' — 새 값은 B
        moved = None if nb or RV.contrast_kind(tail) != "moved" else RV._split_contrast(tail)  # noqa: SLF001 — 'A에서 B로 바꿔' — 새 값은 B
        tail = nb.group("post") if nb else (moved[1] if moved else tail)
        tail = tail[:_CHANGE_REQ.search(tail).start()].strip() if _CHANGE_REQ.search(tail) else tail
    acts = case.get("acts") or []
    n = _nth(unit)
    act = (next((a for a in acts if a["position"] == n), None) if n else
           _act(case, cur.act_id) if cur.act_id else (acts[0] if len(acts) == 1 else None))
    found = []
    for slot in _REREAD_SLOTS:
        if slot == cur.slot:
            continue
        q = plan.Question(slot, C.ASK.get(slot, ""), None, act["id"] if act and slot in ("duty", "charge") else None)
        if slot in ("duty", "charge") and not q.act_id:
            continue
        try:
            fields = [i["path"] for i in _unknown_items(q, case)[0]]
        except Exception:  # noqa: BLE001
            continue
        if not fields or not all(_known_path(case, pth) for pth in fields if not pth.endswith("criminal_status")):
            continue
        words = {w for lab in _slot_labels(q, case, st) for w in _WORD2.findall(lab)} | _question_words(q.text)
        # 붙여 쓴 이름표 낱말은 띄어 말해도 같은 낱말이다('비위유형' ↔ '비위 유형'). 더 길게 맞은 이름이 더 구체적인 단서다
        got = [w for w in words if len(w) >= 2 and (_word_occurs(w, head) or _compound_head(w, head)
                                                    or (len(w) >= 4 and w in re.sub(r"\s+", "", head)))]
        if got:
            found.append(((len(got), sum(map(len, got))), q, fields))
    # 칸 이름이 든 앞 질문 가운데 그 질문의 규칙이 뒤의 말을 읽어 내는 것만(여럿이면 칸 이름 낱말이 가장 많이 겹친 하나)
    read: list[tuple[int, list[dict]]] = []
    for hits, q, fields in found:
        if q.slot == "duty":  # 의무 조항은 추천 번호·조문 번호로 고른다(문장을 그대로 적지 않음)
            v = _duty_read(db, case, q.act_id, tail)
            if v:
                read.append((hits, [_it(_ap(q.act_id, "duty_basis"), v)]))
            continue
        try:
            its, _cands, fol, _fl = _answer(q.slot, q, case, tail, _copy.deepcopy(st), lambda *_a, **_k: [])
        except Exception:  # noqa: BLE001
            continue
        # 그 질문의 규칙이 함께 정하는 사건 칸(건의 → 서면경고 여부)도 받는다. 행위 칸은 그 질문의 칸만
        its = [i for i in its if i["path"] in fields or i["path"].startswith(("/case/", "/subject/")) or any(
            i["path"].startswith(f.rsplit("/", 1)[0] + "/") and i["path"].endswith(f.rsplit("/", 1)[1]) for f in fields)]
        # 항목 꼴이 아닌 값(소속에 '갑질로 넣어 주세')은 그 칸을 고친 말이 아니다
        if its and not fol and all(_route_fits(_SHAPE_OF.get(i["path"].rsplit("/", 1)[-1], ""), str(i["value"])) for i in its):
            read.append((hits, its))
    if not read:
        return None
    best = max(h for h, _i in read)
    top = [its for h, its in read if h == best]
    return top[0] if len(top) == 1 else None


def _compound_head(w: str, text: str) -> bool:
    """붙여 쓴 합성 명사의 앞 낱말('의무조항'의 '의무', '건명번호'의 '건명'): 낱말 첫머리에 있고 뒤에 두 글자 이상 이어진다
    ('의무대'처럼 한 글자가 붙은 말은 다른 낱말이라 보지 않는다)."""
    for t in _WORD2.findall(text):
        t = _HEAD_JOSA.sub("", _STEM_JOSA.sub("", t))
        if t.startswith(w) and len(t) - len(w) >= 2:
            return True
    return False


def _known_path(case: dict, path: str) -> bool:
    """그 칸에 이미 값이 있는가(앞서 답한 칸만 고친다)."""
    try:
        parts = path.strip("/").split("/")
        if parts[0] == "subject":
            return plan.rec(case["subject"], parts[1])
        if parts[0] == "case":
            return plan.rec(case["case_fields"], parts[1])
        if parts[0] == "acts":
            a = _act(case, parts[1])
            return bool(a) and plan.rec(a["fields"], parts[2])
        if parts[0] in ("parties", "materials") and len(parts) == 3:  # 피해자 의사·자료(칸 계약 모드의 앞 질문)
            e = next((x for x in case.get(parts[0]) or [] if x["id"] == parts[1]), None)
            return bool(e) and plan.rec(e["fields"], parts[2])
    except Exception:  # noqa: BLE001
        return False
    return False


def _fix_resolve(case: dict, step: int, st: dict, cur: plan.Question, unit: str, fields_only: bool = False, db=None) -> list[dict] | None:
    got = _fix_by_old_value(case, unit)
    if fields_only:
        return got
    # ② 행위 칸: 그 값의 종류를 가리키는 낱말이 있거나, 견주어 말한 옛 값이 행위 칸의 값일 때만.
    # ①에서 사람 칸(피해자 계급 등)을 고쳤어도 같은 사실이 혐의사실 글에 적혀 있으면 함께 고친다('피해자가 일병이 아니라 이병')
    if RV._CUE_RX.search(_bare(unit)) or RV.old_in_acts(case, _bare(unit)):  # noqa: SLF001
        rv = RV.read(case, unit, _nth(unit))
        if rv.items and not rv.ask:
            have = {i["path"] for i in got or []}
            return (got or []) + [i for i in rv.items if i["path"] not in have] + (
                [_it("/case/allegation_change", "changed")] if step == 4 and plan.rec(case["case_fields"], "allegation_change") else [])
    return got or _fix_reread(case, step, st, cur, unit, db)


_FIX_VERB = re.compile(r"수정|고치|고칠|고쳐|고친|바꾸|바꿀|바꿔|정정|변경")


def _no_fix(clause: str) -> bool:
    """고칠 것이 없다는 마디('진술서는 수정할 게 없고요', '바꿀 필요 없어요'): 고치는 동사가 있어도 마디의 서술어가 부정이고
    견주어 말한 꼴('A가 아니라 B')이 아니면 앞 답을 고친 말이 아니다(2026-12-07 감사)."""
    b = _bare(clause)
    return bool(_FIX_VERB.search(b)) and EY.neg_end(b) and RV._split_contrast(b) is None  # noqa: SLF001


_ADMIT_ONLY = re.compile(r"잘못|틀렸|틀린|착오|오타|실수")


_HAS_VALUE = re.compile(r"\d|[일이삼사오육칠팔구십]\s*(?:번|회|월|일|시)")


_NOT_SO = re.compile(r"(?:^|\s)(?:아닌|아니|아닙|아니에|아니예|아녜|아녔|아니었)\S*[\s.!~]*$")


def _admits_only(piece: str) -> bool:
    """앞 답이 틀렸다·고쳐야 한다고만 한 말(새 값 없음): '제가 잘못 적었네요', '고쳐야 할 것 같아요', '아닌 것 같아요'.
    꼴: 값(숫자)·'…로 (고쳐)'의 새 값·견준 꼴('A가 아니라 B')이 없고, 서술어가 잘못을 밝힌 말·고치는 동사·'아니다'다."""
    b = _bare(piece).strip()
    if not b or _HAS_VALUE.search(b) or _new_text(b) or RV._split_contrast(b) is not None:  # noqa: SLF001
        return False
    core = SH.unhedge(b)
    return bool(_ADMIT_ONLY.search(core) or _FIX_VERB.search(core) or _NOT_SO.search(core))


def _guessed_fix(clause: str) -> bool:
    """고쳐 넣을 값을 가능성으로만 말한 마디인가('09-123465일 수도 있어요', '22시일지도 몰라요'). 넣지 않고 알린다.
    누그러뜨린 끝맺음('…로 고쳐야 할 것 같아요', '70만원인 것 같습니다')은 단정을 부드럽게 한 말이라 고친다(2026-12-07 3차 점검)."""
    return SH.conjecture(clause)


def _value_fixes(case: dict, step: int, st: dict, cur: plan.Question, ftext: str, fields_only: bool = False,
                 prior: bool = False, db=None) -> tuple[str, list[dict]]:
    """앞 답을 고쳐 말한 마디를 떼어 반영할 항목으로 만든다. 반환: (지금 질문의 답으로 남은 말, 항목).
    fields_only: 옛 값으로만 가린다(달라진 점 질문 — 행위 칸 고치기는 그 질문의 해석기가 한다).
    prior: 이 말의 다른 문장에서 이미 고칠 곳을 찾았다(값 없이 고친다고만 한 마디는 그 고침을 가리킨다)."""
    res = lambda u: _fix_resolve(case, step, st, cur, u, fields_only, db)  # noqa: E731
    clauses = _fix_split(ftext)
    keep: list[str] = []
    items: list[dict] = []
    i = 0
    fixing = lambda c: bool(_FIX_CUE.search(_bare(c))) and not _no_fix(c)  # noqa: E731
    while i < len(clauses):
        if not fixing(clauses[i]):
            keep.append(clauses[i])
            i += 1
            continue
        j = i + 1
        while j < len(clauses) and fixing(clauses[j]):
            j += 1
        if any(_guessed_fix(c) for c in clauses[i:j]):
            # 짐작·가능성으로 말한 고침('09-123465일 수도 있어요', '22시일지도 몰라요')은 넣지 않고, 지금 질문의 답으로도 읽지 않는다.
            # 말없이 버리지 않는다: 넣지 않았다고 알린다(handle이 st["guessed_fix"]를 꺼내 안내)
            st.setdefault("guessed_fix", []).append(" ".join(clauses[i:j]).strip())
            i = j
            continue
        if (keep and keep[-1] == clauses[i - 1] and not any(_HAS_VALUE.search(c) for c in clauses[i:j])
                and _HAS_VALUE.search(clauses[i - 1]) and res(" ".join(clauses[i:j])) is None):
            # 값 없이 고쳐 달라고만 한 말('그거 고쳐 주시고')은 바로 앞 마디를 가리킨다('…21시 30분으로 적었는데 22시 15분이었어요. 그거 고쳐 주시고').
            # 그 마디만으로 고칠 곳을 가릴 수 있으면('두 번째 자료는 진술서가 아니라 진술조서예요') 앞 마디(지금 질문의 답)를 끌어오지 않는다
            back = res(" ".join(clauses[i - 1:j]))
            if back:
                keep.pop()
                have = {x["path"] for x in items}
                items += [x for x in back if x["path"] not in have]
                i = j
                continue
        got = None
        admit = _ADMIT.split(" ".join(clauses[i:j]))[-1]
        if j < len(clauses) and _admits_only(admit) and SH.conjecture(clauses[j]):
            # 고쳐야 한다고만 하고 새 값은 짐작으로 말했다('…고쳐야 할 것 같아요. 12월 22일부터 휴가일 수도 있어요'): 넣지 않는다
            st.setdefault("guessed_fix", []).append(clauses[j].strip())
            i = j + 1
            continue
        if j < len(clauses) and _admits_only(admit):
            # '장소를 2생활관이라고 했는데 제가 잘못 적었네요, 2생활관 앞 복도입니다' — 잘못을 밝힌 말 뒤 마디가 새 값.
            # 잘못을 밝힌 말('제가 잘못 적었네요')은 값이 아니라 빼고 읽는다
            grp = " ".join(clauses[i:j])
            ms = list(_ADMIT.finditer(grp))
            got = res((grp[:ms[-1].end()] if ms else "") + clauses[j]) if ms else res(" ".join(clauses[i:j + 1]))
            j += 1 if got else 0
        got = got or res(" ".join(clauses[i:j]))
        if got is None and j < len(clauses):  # 고친다고만 하고 새 값은 다음 마디에('…없다고 한 거 정정할게요. 어제 … 기소했답니다')
            got = res(" ".join(clauses[i:j + 1]))
            j += 1 if got else 0
        left: list[str] = []
        if got is None and j - i > 1:  # 여러 마디를 한꺼번에 가릴 수 없으면 마디마다
            got = []
            for c in clauses[i:j]:
                g = res(c)
                if g:
                    got += g
                else:
                    left.append(c)
            # 가린 마디가 있으면, 값 없이 고친다고만 한 마디('그거 수정해 주시고', '…잘못 답했네요')는 버린다
            left = [c for c in left if _HAS_VALUE.search(c)] if got or prior or items else clauses[i:j]
            got = got or None
        if got:
            have = {x["path"] for x in items}
            items += [x for x in got if x["path"] not in have]
            keep += left
        elif (prior or items) and not any(_HAS_VALUE.search(c) for c in clauses[i:j]):
            pass  # 앞 문장에서 찾은 고침을 가리키는 말('그거 수정해 주시고', '…잘못 답했네요', '고쳐 주세요')
        else:
            keep += clauses[i:j]
        i = j
    return " ".join(keep), items


# 주제어로 다른 질문을 가리킨 말('처분서는 12월 18일 9시에 줬어요'): 문장 첫머리 '○○은/는'의 ○○이 곧 물을 질문 하나의
# 칸 이름 낱말로만 되어 있고 지금 질문·지금 칸 이름에는 없는 낱말이 있을 때, 그 문장을 그 질문의 답으로 '표시'한다
# (AI 없이, 2026-12-06 P3 빠른 길). 표시일 뿐이다: 넣을지는 _extra_items가 그 질문의 규칙으로 남김없이 읽히는지 보고 정한다.
# 주제어 표지: '은·는·도'와 '○○부터·먼저 말하면(말씀드리면)', '○○도 미리 말씀드리면'(이야기의 차례를 정하는 굳은 꼴, 2026-12-07).
# 첫머리 접속 부사('참고로·추가로·아울러·또')는 닫힌 품사라 목록으로 둔다.
_TOPIC_SAY = r"(?:말하면|말씀드리면|말씀드리자면|말하자면|얘기하면|이야기하면|말씀드릴게요|말할게요)"


_TOPIC = re.compile(r"^\s*(?:(?:아|참|음|그리고|그리고요|근데|그런데|참고로|추가로|덧붙여|아울러|또|또한|다음으로|그다음)[,\s]+)*"
                    r"(?P<topic>[가-힣A-Za-z0-9·\s]{2,24}?)"
                    r"(?:\s*(?:쪽\s*)?(?:부터|먼저)\s*(?:미리\s*)?" + _TOPIC_SAY + r"|도\s*(?:미리|먼저)\s*" + _TOPIC_SAY + r"|은|는|도)"
                    r"[,\s]+(?P<rest>\S.*)$", re.S)


_TOPIC_AHEAD = 8  # 이 단계에서 곧 물을 질문 가운데 살펴볼 수


# 뜻이 가벼운 중심어: 앞 낱말이 실제로 가리키는 것이다('확인서 항목은', '확인서 쪽 먼저' → '확인서')
_LIGHT_HEAD = {"항목", "쪽", "부분", "내용", "관련", "사항", "건", "것", "거"}


_AFTER_STEM = "하한해했할되된돼됐이가을를은는도만의에와과랑"


def _word_occurs(w: str, text: str) -> bool:
    """이름표 낱말 w가 말에 그 뜻으로 나왔는가: 말 속 낱말과 같거나, 그 낱말의 중심(끝)이거나, 낱말 첫머리에 조사·용언 어미가
    바로 붙은 꼴('진술이랑', '진술했대요'). 합성어 앞쪽의 일부('진술서'의 '진술', '청렴의무위반'의 '의무')는 다른 낱말이다(2026-12-07)."""
    for t in re.findall(r"[가-힣]+", text or ""):
        if t == w or t.endswith(w) or (t.startswith(w) and len(t) > len(w) and t[len(w)] in _AFTER_STEM):
            return True
    return False


# 관형사(지시·순서)와 의존 명사 '건'(…한 일): 닫힌 품사라 목록으로 둔다('이 건 징계건명은', '이번 건 자료는')
_DETERMINER = {"이", "그", "저", "이번", "그번", "해당", "본", "위", "각", "건", "이건", "그건"}


def _fact_words(case: dict) -> set[str]:
    """이 사건 행위 기록에 나온 낱말(조사 뗌, 두 글자 이상) — '이 위병소 건 …'의 '위병소'처럼 사건을 가리키는 꾸밈말."""
    out: set[str] = set()
    for a in case.get("acts") or []:
        for k in ("title", "content", "specific", "location"):
            v = plan.val(a["fields"], k)
            if isinstance(v, str):
                out |= {_HEAD_JOSA.sub("", _STEM_JOSA.sub("", w)) for w in _WORD2.findall(v)}
    return out


def _np_mods(mods: list[str], words: set[str], qwords: set[str], facts: set[str] | frozenset = frozenset()) -> bool:
    """주제어 중심어 앞 낱말들이 명사구의 꾸밈말인가: 그 질문의 이름표·질문 글 낱말(조사 뗌), 관형사·의존 명사('이 건'),
    이 사건 행위 기록의 낱말('위병소'), 끝 글자 받침이 ㄴ·ㄹ인 관형형('넣을', '들어갈', '정리한' — 받침이 ㄴ·ㄹ인 명사 '진술'도
    꾸밈말로 쓰일 수 있다). 조사 '로·를' 따위로 끝나거나 이음 어미('하고')로 끝난 낱말은 뒤에 서술어가 오는 절이므로 꾸밈말이 아니다."""
    for t in mods:
        stem = _HEAD_JOSA.sub("", _STEM_JOSA.sub("", t))
        if t in _DETERMINER or stem in qwords or (len(t) >= 2 and t in facts) or any(_same_head(stem, w) for w in words):
            continue
        last = t[-1]
        if "가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 in (4, 8) and len(t) >= 2:  # 받침 ㄴ(4)·ㄹ(8)
            continue
        return False
    return True


def _same_head(a: str, b: str) -> bool:
    """같은 것을 가리키는 낱말인가: 같거나, 한쪽이 다른 쪽으로 끝난다(우리말 합성어는 뒤 낱말이 중심 — '징계위원회'와 '위원회')."""
    return a == b or a.endswith(b) or b.endswith(a)


def _place_label(paths: list[str]) -> str:
    """알림에 쓸 자리 이름: AI에게 보이는 이름표(place.FIELDS)가 있으면 그것, 없으면 항목 이름(domain.fields)."""
    labs = []
    for path, lab in zip(paths, R.field_labels(paths), strict=False):
        k = path.rsplit("/", 1)[-1]
        labs.append(P.FIELDS[k][0] if path.startswith("/case/") and k in P.FIELDS else lab)
    labs = list(dict.fromkeys(x for x in labs if x))
    return "" if not labs else "·".join(labs) if len("·".join(labs)) <= 30 else labs[0]


def _topic_parts(case: dict, step: int, st: dict, cur: plan.Question, ftext: str, _allow_ec: bool = True) -> "list[tuple[str, R.Part | None]]":
    """문장마다 (문장, 주제어가 가리킨 곧 물을 질문의 조각 | None). 가리킨 문장이 하나도 없으면 빈 목록."""
    if cur.slot in _FREE_SLOTS or cur.slot == "done" or not ftext:
        return []
    born: list[int] = []
    sents = _topic_clauses(ftext, born if _allow_ec else None)
    if not born and not any(_TOPIC.match(x) or (k and _REASON_SENT.search(x)) for k, x in enumerate(sents)):
        return []
    mine = _slot_labels(cur, case, st)
    own = cur.text + " " + " ".join(mine)
    mine_words = {w for lab in mine for w in _WORD2.findall(lab)}
    facts = _fact_words(case)
    ahead = []
    for nq in R.upcoming(case, step, st, cur, _TOPIC_AHEAD):
        try:
            paths = [i["path"] for i in R.slot_items(nq, case, st)[0]]
        except Exception:  # noqa: BLE001
            continue
        labs = _slot_labels(nq, case, st)
        words = {w for lab in labs for w in _WORD2.findall(lab)}
        # 질문 글(묻는 문장)의 낱말: 칸 이름표에 없는 말로 가리킨 경우('증거요지에는 …' — 질문이 '증거요지에 포함할 핵심 자료')
        qwords = _question_words(nq.text)
        if words:
            ahead.append((nq, paths, labs, words, qwords))
    if not ahead:
        return []
    out: list = []
    for k, x in enumerate(sents):
        m = _TOPIC.match(x)
        named = []
        # 뒤따르는 말에 지금 칸 이름의 낱말이 있으면 지금 질문의 답도 섞인 문장이다: 나누지 않는다.
        # 단, 지금 질문의 규칙이 그 말에서 아무것도 읽지 못하면 낱말이 다른 낱말 속에 든 것뿐이다('진술 의사'의 '진술'과 '진술서', 2026-12-07)
        if m and not (any(_word_occurs(w, m.group("rest")) for w in mine_words) and not _reads_nothing(case, st, cur, m.group("rest"))):
            toks = m.group("topic").split()
            # 주제어는 중심어(마지막 낱말)로 견준다: 우리말 명사구는 뒤가 중심이고 앞은 꾸밈말이다
            # ('증거요지에 넣을 자료는', '핵심 자료로는' → '자료', 2026-12-07). 중심어에 붙은 조사('…로는'의 '로')는 떼고 본다.
            # 중심어 앞 낱말은 그 명사구의 꾸밈말이어야 한다: 이름표·질문 낱말이거나 관형형('넣을', '정리한').
            # '인사과로 통보하고 명령은'처럼 절을 이루는 말이 앞에 있으면 주제어가 아니다(2026-12-07).
            if len(toks) >= 2 and _HEAD_JOSA.sub("", toks[-1]) in _LIGHT_HEAD:
                toks = toks[:-1]
            head = _HEAD_JOSA.sub("", _STEM_JOSA.sub("", toks[-1])) if toks else ""
            fresh = any(t not in own for t in toks)
            named = [(nq, paths, labs) for nq, paths, labs, words, qwords in ahead
                     if head and fresh and any(_same_head(head, w) for w in words) and _np_mods(toks[:-1], words, qwords, facts)]
            if not named and k not in born:  # 칸 이름표로 가리킨 질문이 없으면 질문 글의 낱말로(연결어미에서 나눈 마디는 이름표로만) ('건명은' — 질문이 '이 일의 징계건명을 정해 볼게요')
                named = [(nq, paths, labs) for nq, paths, labs, words, qwords in ahead
                         if head and fresh and any(_same_head(head, w) for w in qwords) and _np_mods(toks[:-1], words, qwords, facts)]
        shaped = False
        if not named and k in born and m is None:
            named = _shape_named(case, step, cur, x, ahead)  # v8 4.1 나: 표지어가 없으면 값의 형태와 미입력 항목으로
            shaped = bool(named)
        if not named and k in born:
            # v8 적용 범위 축소: 연결어미에서 나눈 마디가 다른 질문을 가리키지 않으면 그 나눔은 쓰지 않는다(쉼표·문장 나눔만으로 다시 읽음)
            return _topic_parts(case, step, st, cur, ftext, _allow_ec=False)
        if not named and k and _REASON_SENT.search(x):
            # 주제어로 가리킨 질문이 없고 이유로 끝맺은 뒤 문장('…화해했고 선도를 원하고 있어서요'):
            # 칸 이름에 '사유·이유'가 든 곧 물을 질문이 하나면 그 질문의 답(문장 전체)
            named = [(nq, paths, labs) for nq, paths, labs, words, _qw in ahead if words & _REASON_WORDS]
            if len(named) == 1:
                nq, paths, labs = named[0]
                out.append((x.strip(), R.Part("0", x.strip(), R.Target(0, "next", _place_label(paths) or (labs[0] if labs else ""),
                                                                       nq.slot, "", nq.act_id, nq.text))))
                continue
            named = []
        if len(named) > 1:  # 갈림길 너머 질문('서면경고(경고장) 건의')과 그 앞 질문('건의')을 함께 가리키면 앞 질문 — 너머 질문은 앞 질문을 답해야 묻는다
            named = [n for n in named if getattr(n[0], "cond", None) is None] or named
        if len(named) > 1 and len({nq.slot for nq, _p, _l in named}) == 1:
            # 같은 질문이 일마다 있으면(일이 둘인 사건의 징계건명) 지금 묻는 일의 것만 — 다른 일의 질문은 고르지 않는다
            named = [n for n in named if n[0].act_id and n[0].act_id == cur.act_id] or named
        if k in born and (len(named) != 1 or (out and out[-1][1] is not None and out[-1][1].target is not None
                                              and out[-1][1].target.key == named[0][0].slot)):
            # 가리킨 질문이 하나가 아니거나 앞 마디와 같은 질문이면(한 질문의 두 칸을 이어 말함) 연결어미 나눔을 쓰지 않는다
            return _topic_parts(case, step, st, cur, ftext, _allow_ec=False)
        if len(named) == 1:  # 가리킨 질문이 하나일 때만(둘 이상이면 짐작하지 않는다)
            nq, paths, labs = named[0]
            quote = x.strip() if shaped or m is None else m.group("rest").strip()
            if MO.on("k") and k:
                quote = _inherit_day(quote, " ".join(sents[:k]))
            out.append((x.strip(), R.Part("0", quote,
                                          R.Target(0, "next", _place_label(paths) or (labs[0] if labs else ""), nq.slot, "", nq.act_id, nq.text))))
        else:
            out.append((x.strip(), None))
    return out if any(p for _x, p in out) else []


def _shape_named(case: dict, step: int, cur: plan.Question, clause: str, ahead: list) -> list:
    """v8 4.1 나: 주제어 없는 절을 값의 형태(일시 / 그 칸다운 모양)와 이 단계의 미입력 항목으로 견줘 곧 물을 질문 하나를 고른다.
    지금 질문도 같은 형태를 받으면 고르지 않는다(지금 답의 일부). 여럿이면 그 칸 이름표에만 있는 낱말이 절에 있는 것, 그래도 여럿이면 고르지 않는다."""
    c = _bare(clause)
    mine = [k for k in P.asked(cur.slot) if k in P.FIELDS]
    dt = P.has_dt(c)
    if dt and any(P._vtype(k) != "text" for k in mine):  # noqa: SLF001
        return []
    hits = []
    for nq, paths, labs, _words, _qw in ahead:
        keys = [k for k in P.asked(nq.slot) if k in P.FIELDS and not P._known(case, k)]  # noqa: SLF001
        if dt:
            ok = [k for k in keys if P._vtype(k) != "text"]  # noqa: SLF001
        else:
            ok = [k for k in keys if P.shape(k, c) and not any(P.shape(m_, c) for m_ in mine)]
        if ok:
            hits.append(((nq, paths, labs), ok))
    if len(hits) > 1:
        hits = [h for h in hits if any(P.cue(k, c, step) for k in h[1])]
    return [hits[0][0]] if len(hits) == 1 else []


def _inherit_day(quote: str, before: str) -> str:
    """v8 4.1 나: '같은 날·그날'은 앞 절의 날짜를 이어받는다(이 절에 날짜가 없고 앞 절에 날짜가 하나 있을 때)."""
    if not P._SAME_DAY.search(quote) or late.dt_parts(P._SAME_DAY.sub(" ", quote))["md"]:  # noqa: SLF001
        return quote
    d = late.dt_parts(before)
    if not d["md"]:
        return quote
    mm, dd = d["md"].split("-")
    day = (f"{d['y']}년 " if d["y"] else "") + f"{int(mm)}월 {int(dd)}일"
    return P._SAME_DAY.sub(day, quote, count=1)  # noqa: SLF001


_REASON_SENT = re.compile(r"(?:[아어여]서|해서|라서|이라서|니까|으니까)(?:요|예요|이에요|입니다)?\s*[.!]?\s*$|때문(?:입니다|이에요|이고요|이죠|이야|에요)\s*[.!]?\s*$")


_REASON_WORDS = {"사유", "이유"}


def _topic_clauses(text: str, born: "list[int] | None" = None) -> list[str]:
    """문장으로 나누고, 문장 안에서는 쉼표 뒤 마디가 주제어로 시작할 때만 나눈다
    ('의무 근거는 1번으로 하고요, 징계건명도 …' → 두 마디). 목록의 쉼표('진술서, 진료기록')는 나누지 않는다."""
    out: list[str] = []
    for sent in I._SENT.split((text or "").strip()):  # noqa: SLF001
        if not sent.strip():
            continue
        cur = ""
        pieces = [(piece, False) for piece in re.split(r"(?<=,)\s+", sent)]
        if MO.on("k") and born is not None:  # v8: 연결어미('-고·-며·-는데') 뒤에서도 마디를 나눈다(형태소 분석)
            pieces = [(c, bool(j)) for piece, _b in pieces for j, c in enumerate(MO.split_clauses(piece))]
        for piece, by_ec in pieces:
            if cur and (_TOPIC.match(piece) or by_ec):  # v8: 연결어미 뒤 마디는 주제어가 없어도 나눠 본다(값의 형태로 배정, 안 되면 되돌림)
                out.append(cur.strip())
                if by_ec:
                    born.append(len(out))  # 연결어미에서 나뉜 마디의 순번
                cur = piece
            else:
                cur = f"{cur} {piece}" if cur else piece
        if cur.strip():
            out.append(cur.strip())
    return out


# ---- 일을 가리키는 말(2026-12-07): 일이 둘 이상인 사건에서 '두 번째 (도박) 건은 …', '도박 건부터 말하면 …' ----
_NTH_ACT = re.compile(r"(?<![가-힣0-9])(첫|둘|두|셋|세|넷|네|다섯|[1-9])\s*(?:번\s*)?째(?P<tail>[가-힣]*)")


_NTH_NUM = {"첫": 1, "1": 1, "둘": 2, "두": 2, "2": 2, "셋": 3, "세": 3, "3": 3, "넷": 4, "네": 4, "4": 4, "다섯": 5, "5": 5}


# 일을 가리키는 말 뒤의 풀이 괄호('두 번째 일(도박) …', '두 번째 건(온라인 도박)은')는 건너뛴다(2026-12-09)
_GEON = re.compile(r"^(?:건|일|행위)(?:\([^()]*\))?(?:은|는|도|이|을|를|만|부터|의|에|에서|으로|로|이요|요)?[,.]?$")


def _act_words(case: dict) -> dict[int, set[str]]:
    """일마다 그 일에만 나오는 낱말(행위 기록, 조사 뗌) — '도박 건', '위병소 건'처럼 일을 가리킬 때 쓰는 말."""
    per: dict[int, set[str]] = {}
    for a in case.get("acts") or []:
        ws: set[str] = set()
        for k in ("title", "content", "specific", "location"):
            v = plan.val(a["fields"], k)
            if isinstance(v, str):
                ws |= {_HEAD_JOSA.sub("", _STEM_JOSA.sub("", w)) for w in _WORD2.findall(v)}
        per[a["position"]] = ws
    return {p: ws - set().union(*(o for q, o in per.items() if q != p)) for p, ws in per.items()}


def _act_mentions(case: dict, text: str) -> list[tuple[int, int]]:
    """말 속에서 일을 가리키는 곳(글자 위치, 일 번호). 서수는 뒤에 '건·일'이나 그 일의 낱말이 오거나, 서수가 둘 이상
    나란히 나올 때('첫 번째는 1번, 두 번째 …')만 일로 본다 — '두 번째 걸로'는 추천 목록의 번호다."""
    positions = {a["position"] for a in case.get("acts") or []}
    words = _act_words(case)
    # 풀이 괄호는 같은 길이의 빈칸으로 가리고 본다(글자 위치는 그대로): '두 번째 건(온라인 도박)은'의 '건'·'은'이 이어지게
    text = re.sub(r"\([^()]*\)", lambda g: " " * len(g.group()), text)
    toks = [(m.start(), m.group()) for m in re.finditer(r"\S+", text)]
    nth = list(_NTH_ACT.finditer(text))
    out: list[tuple[int, int]] = []
    for m in nth:
        n = _NTH_NUM.get(m.group(1))
        if n not in positions:
            continue
        after = [t for st_, t in toks if st_ >= m.end()][:3]
        tail = m.group("tail")
        joined = [tail] + after if tail else after
        near = any(_GEON.match(t) for t in joined[:3]) or any(
            _HEAD_JOSA.sub("", _STEM_JOSA.sub("", t)) in ws for t in joined[:3] for ws in words.values())
        contrast = tail[:1] in ("는", "은", "도") and len(nth) >= 2
        if near or contrast:
            out.append((m.start(), n))
    for i, (st_, t) in enumerate(toks):
        stem = _HEAD_JOSA.sub("", _STEM_JOSA.sub("", t))
        for n, ws in words.items():
            if stem in ws and any(_GEON.match(x) for _s, x in toks[i + 1:i + 3]):
                out.append((st_, n))
    out.sort()
    merged: list[tuple[int, int]] = []
    for st_, n in out:  # 같은 일을 잇달아 가리키면('두 번째 도박 건') 한 번으로
        if merged and merged[-1][1] == n:
            continue
        merged.append((st_, n))
    return merged


def _act_parts(case: dict, step: int, st: dict, cur: plan.Question, ftext: str) -> "list[tuple[str, R.Part | None, bool]] | None":
    """일이 둘 이상인 사건에서 지금 질문(어느 한 일에 대한 질문)의 답에 다른 일을 가리킨 마디가 있으면
    (마디, 그 일의 같은 질문 조각 | None, 다른 일인가). 다른 일을 가리킨 마디가 없으면 None.
    다른 일의 같은 질문이 곧 물을 질문에 없으면 조각은 None이고 그 마디는 넣지 않는다(지금 일에 넣지 않는다)."""
    acts = case.get("acts") or []
    if len(acts) < 2 or not cur.act_id or cur.slot in _FREE_SLOTS or not ftext:
        return None
    by_pos = {a["position"]: a["id"] for a in acts}
    ms = _act_mentions(case, ftext)
    if not any(by_pos.get(n) != cur.act_id for _s, n in ms):
        return None
    segs: list[tuple[int | None, str]] = []
    start, who = 0, None
    for at, n in ms:
        if at > start:
            segs.append((who, ftext[start:at]))
        start, who = at, n
    segs.append((who, ftext[start:]))
    ups = R.upcoming(case, step, st, cur, _TOPIC_AHEAD)
    out: list = []
    for n, seg in segs:
        seg = seg.strip()
        if not seg:
            continue
        aid = by_pos.get(n) if n is not None else cur.act_id
        if aid == cur.act_id:
            out.append((seg, None, False))
            continue
        nq = next((q for q in ups if q.slot == cur.slot and q.act_id == aid), None)
        part = None
        if nq is not None:
            try:
                paths = [i["path"] for i in R.slot_items(nq, case, st)[0]]
            except Exception:  # noqa: BLE001
                paths = []
            labs = _slot_labels(nq, case, st)
            part = R.Part("0", seg, R.Target(0, "next", _place_label(paths) or (labs[0] if labs else ""), nq.slot, "", nq.act_id, nq.text))
        out.append((seg, part, True))
    return out


def _cond_holds(case: dict, st: dict, cur: plan.Question, text: str, cond: tuple) -> bool:
    """갈림길 너머 질문(어떤 칸이 어떤 값일 때만 묻는 질문)을 받아도 되는가. 조건마다:
    그 칸이 이미 정해졌으면 그 값일 때만 / 이 말에서 지금 질문의 규칙이 그 칸을 읽으면 그 값일 때만 /
    정해지지 않았으면 그 칸이 지금 질문의 칸일 때만(지금 갈림길 질문을 미루고 뒤 질문에 먼저 답한 말: '건의는 잠시만요. 확인서 쪽은 …').
    갈림길이 아직 묻지 않은 앞 질문에 있으면 받지 않는다('달라진 점' 질문에서 '이유는 …'을 불요구 사유로 넣지 않음)."""
    import copy as _copy  # noqa: PLC0415
    its = None
    own = None
    for path, values in cond:
        parts = path.strip("/").split("/")
        now = plan.val(case["subject" if parts[0] == "subject" else "case_fields"], parts[1]) if len(parts) == 2 else None
        if now is not None:
            if now not in values:
                return False
            continue
        if its is None:
            try:
                its = _answer(cur.slot, cur, case, text, _copy.deepcopy(st), lambda *_a, **_k: [])[0] if text.strip() else []
            except Exception:  # noqa: BLE001
                its = []
        said = [i.get("value") for i in its if i["path"] == path and i.get("value") not in (None, "")]
        if said:
            if not all(v in values for v in said):
                return False
            continue
        if own is None:
            try:
                own = {i["path"] for i in R.slot_items(cur, case, st)[0]}
            except Exception:  # noqa: BLE001
                own = set()
        if path not in own:
            return False
    return True


def _rule_settles(case: dict, st: dict, cur: plan.Question, text: str) -> bool:
    """v8 사전 판단용: 지금 질문의 규칙(AI 없이)이 그 말에서 값을 읽고 되물을 것이 없는가(5~10단계 값은 모양 검사도 통과)."""
    import copy as _copy  # noqa: PLC0415
    try:
        its, _c, fol, _fl = _answer(cur.slot, cur, case, text, _copy.deepcopy(st), lambda *_a, **_k: [])
    except Exception:  # noqa: BLE001
        return False
    if cur.slot in late.SLOTS:
        its, bad = P.drop_misfits(its, False, text)
        if bad:
            return False
    if _verbatim_items(its, text):
        return False  # 말을 그대로 값으로 받는 것은 '읽어 낸' 것이 아니다: AI가 답인지 보고, 아니라고 하면 넣기 전에 되묻는다(2026-12-09)
    return bool(its) and not fol


def _reads_nothing(case: dict, st: dict, cur: plan.Question, text: str) -> bool:
    """지금 질문의 규칙(AI 없이)이 그 말에서 아무 항목도 읽지 못하는가. 미리 읽기는 실패해도 대화를 막지 않는다(그때는 '읽는다'로 본다)."""
    import copy as _copy  # noqa: PLC0415
    try:
        its, cands, _fol, _fl = _answer(cur.slot, cur, case, text, _copy.deepcopy(st), lambda *_a, **_k: [])
    except Exception:  # noqa: BLE001
        return False
    return not its and not cands


def _rule_values(case: dict, st: dict, cur: plan.Question, text: str) -> dict:
    """지금 질문의 규칙(AI 없이)이 그 말에서 읽는 값: 칸 → (값, 상태). 읽지 못하거나 되물어야 하면 빈 것."""
    import copy as _copy  # noqa: PLC0415
    try:
        its, cands, fol, _fl = _answer(cur.slot, cur, case, text, _copy.deepcopy(st), lambda t, _c, sp, **_k: X.rule_extract(t, X.SPECS[sp], {}))
    except Exception:  # noqa: BLE001 — 미리 읽기는 실패해도 대화를 막지 않는다
        return {}
    return {} if fol else {**{c.path: (c.value, "known") for c in cands}, **{i["path"]: (i.get("value"), i.get("knowledge_state", "known")) for i in its}}


def _with_unmarked(case: dict, st: dict, cur: plan.Question, rd: "R.Reading", extra: tuple, said: str) -> str:
    """지금 질문의 답으로 읽을 말: AI가 답으로 고른 부분. 어느 자리에도 가지 못한 말(AI가 표시하지 않았거나 다른 자리로 표시했지만 근거가 없어 넣지 않은 말)이
    있으면 그것까지 더한다(2027-01-01 Windows 실측: '소속: …/계급: …/성명: …/군번: …'에서 소속·군번 줄만 표시해 계급·성명·직책이 버려짐).
    더한 말에서 지금 질문의 규칙이 앞 값을 그대로 둔 채 칸을 더 읽을 때만 — AI가 없을 때보다 덜 읽지 않게. extra: _extra_items의 결과."""
    mine = R.in_order([p.quote for p in rd.answers], said)
    if not mine or cur.slot in _FREE_SLOTS:
        return mine
    _items, placed, held, _loose = extra
    gone = [p.quote for p in rd.asks + rd.chats + rd.unknowns] + [q for _n, q in placed] + ([p.quote for p in rd.others + rd.fixes] if held is not None else [])
    # 값을 떼어 낸 마디는 통째로 뺀다: 남은 이름표·조사('군번:'·'명령은 에 냈어요')는 값이 아니다(2027-01-01 Windows 실측)
    taken = [(said.find(q), said.find(q) + len(q)) for q in gone if q in said]
    lines, pos = [], 0
    for ln in said.split("\n"):
        left = []
        for c in (c for p in re.split(r"(?<=,)\s+", ln) for c in MO.split_clauses(p)):
            a = said.find(c, pos)
            pos = a + len(c)
            left += [c] if not any(x < pos and a < y for x, y in taken) else []
        lines.append(" ".join(left))
    rest = "\n".join(x for x in lines if x.strip())
    less, more = _rule_values(case, st, cur, mine), _rule_values(case, st, cur, rest)
    return rest.strip() if len(more) > len(less) and all(more.get(k) == v for k, v in less.items()) else mine


def _topic_reading(case: dict, step: int, st: dict, cur: plan.Question, ftext: str) -> "R.Reading | None":
    """주제어 규칙의 표시를 말 해석기의 읽기(Reading)와 같은 모양으로: 가리킨 문장은 '곧 물을 질문', 나머지는 '지금 질문'."""
    pairs = _topic_parts(case, step, st, cur, ftext)
    if not pairs:
        return None
    now = R.Target(0, "now", R.first_sentence(cur.text), cur.slot, "", cur.act_id, cur.text)
    return R.Reading([p or R.Part("0", x, now) for x, p in pairs], [])


def _extra_items(db, case: dict, step: int, st: dict, cur: plan.Question, parts: list, said: str, extractor: Extractor,
                 cued: bool = False):
    """말 해석기가 지금 질문 밖의 자리로 고른 조각을 반영할 항목으로 만든다. 판정·검증은 코드가 한다.
    - 이 단계의 다른 빈 칸(open): 원문·날짜 재해석·모양 검사(place.verify) + 근거 검사(place.sift)
    - 곧 물을 질문(next): 그 질문의 규칙(_answer)으로 읽는다. 다 읽히지 않으면 넣지 않는다(곧 묻는다)
    - 항목 이름으로 받는 칸(label)·이미 입력된 값(filled): 말에 그 이름표 낱말이 있어야 하고, 고칠 때는 고쳐 말하는 표지도 있어야 한다
    cued: 주제어 규칙이 가리킨 조각 — 주제어가 곧 그 질문을 가리킨 단서라 이름표 낱말 검사(_cued)를 다시 하지 않는다.
    반환: (항목, 알림에 쓸 (자리 이름, 구절), 근거가 없어 되물을 배정 | None, 근거가 없어 버린 조각 수)"""
    import copy as _copy  # noqa: PLC0415
    items: list[dict] = []
    placed: list[tuple[str, str]] = []
    held = None
    loose = 0
    own = cur.text + " " + " ".join(_slot_labels(cur, case, st))
    opens = [p for p in parts if p.target.kind == "open"]
    if opens:
        pl = P.verify({"values": [{"field": p.target.label, "quote": p.quote} for p in opens]}, said, [p.target.key for p in opens])
        keep, held0 = P.sift(pl, said, step, P.asked(cur.slot))
        items += [_it(f"/case/{k}", v) for k, v in keep.items]
        placed += list(keep.placed)
        held = held0 if held0.items else None
        loose += len(opens) - len(keep.placed) - len(held0.placed)  # 검증(날짜 해석·모양)에서 빠진 조각
    for p in parts:
        t = p.target
        its: list[dict] = []
        lab = t.label
        if t.kind == "next":
            st2 = _copy.deepcopy(st)
            q2 = plan.Question(t.key, t.text, None, t.act_id)
            quote = p.quote
            try:
                if t.key == "duty" and t.act_id:
                    # 의무 조항은 지금 질문일 때와 같은 차례로 읽는다(번호·조문 번호로 고름, 문장을 그대로 적지 않음, 2026-12-07 감사).
                    # 일을 가리킨 주제어('두 번째 도박 건은')는 떼고 읽는다('두'를 2번으로 읽지 않게)
                    tm = _TOPIC.match(quote)
                    quote = tm.group("rest") if tm and _nth(tm.group("topic")) else quote
                    v = _duty_read(db, case, t.act_id, quote)
                    if v:
                        its, _c, fol, fl = [_it(_ap(t.act_id, "duty_basis"), v)], [], None, []
                    elif not _duty_statement(quote):
                        loose += 1
                        continue
                    else:
                        its, _c, fol, fl = _answer(t.key, q2, case, quote, st2, extractor)
                else:
                    its, _c, fol, fl = _answer(t.key, q2, case, quote, st2, extractor)
            except Exception:  # noqa: BLE001 — 미리 읽기는 실패해도 대화를 막지 않는다
                loose += 1
                continue
            if _c:  # 그 질문이 추출 후보로 읽는 칸(통보 등): 원문 근거가 확인된 후보만
                from ..services.conversation import _valid_candidate  # noqa: PLC0415
                have0 = {i["path"] for i in its}
                its = its + [_it(c.path, c.value) for c in _c if c.path not in have0 and _valid_candidate(p.quote, c)]
            if t.key in late.SLOTS:
                its, bad = P.drop_misfits(its, False, p.quote)
                its = [] if bad else its
            if not its or fol or st2.get("pending") != st.get("pending") or st2.get("after") != st.get("after"):
                loose += 1
                continue
            if not cued and not _cued(_slot_labels(q2, case, st), said, own):  # 주제어 규칙은 주제어가 곧 단서(cued)
                loose += 1
                continue
            st["flags"] = sorted(set(st.get("flags", [])) | set(fl))
            lab = _place_label([i["path"] for i in its]) or lab  # 알림에는 질문 글이 아니라 넣은 칸의 이름을 쓴다
        elif t.kind == "label":
            if not (_cued([t.label], said, own) or (t.label == "군번" and _SERVICE_NO.search(p.quote))
                    or (t.label == "계급" and _ranks.canonical(p.quote.strip()) in _ranks.ALL)):
                loose += 1
                continue
            its, fol, _s = _label_items(case, cur, said, t.label, p.quote, _copy.deepcopy(st))
            if fol:
                continue
        elif t.kind == "prev":
            # 앞 답 고치기는 고쳐 말하는 표지가 말에 있고, 같은 조각을 다른 자리에도 배정하지 않았을 때만(AI 표시를 꼴로 확인)
            dup = any(o is not p and o.quote == p.quote for o in parts)
            cue = _FIX_CUE.search(_bare(said)) or _CHANGE_REQ.search(_bare(said))
            its = [] if dup or not cue else _prev_items(db, case, st, t, p.quote)
            if not its:
                loose += 1
                continue
        elif t.kind == "filled":
            if not (_CORRECTS.search(said) and _cued([t.label], said, own)):
                loose += 1
                continue
            its = _fix_items(case, step, st, t, p.quote, extractor)
        else:
            continue
        have = {i["path"] for i in items}
        its = [i for i in its if i["path"] not in have]
        if its:
            items += its
            placed.append((lab if len(lab) <= 30 else lab[:30] + "…", p.quote))
    return items, placed, held, loose


def _plain_answer(text: str) -> bool:
    """겉모양이 뚜렷이 단순한 답인가(짧은 긍정·부정, 번호 고르기, 낱말 하나): 이런 말만 AI 없이 규칙으로 바로 읽는다(2026-12-07 'AI 적극 활용')."""
    b = _bare(text).strip(" .,!~")
    if len(b) <= _AGREE_MAX and (_short_no(b) or _AGREE.match(b) or _ITEM_PICK.match(b)):
        return True
    return len(b.split()) <= 1 and len(b) <= _AGREE_MAX


def _fully_read(cur: plan.Question, text: str) -> bool:
    """대상자·직책 질문의 답을 규칙이 남김없이 읽었는가(X.covered): 계급·성명·소속·직책 구절과 맺음뿐인 말.
    이런 말은 해석기(AI)도 추출 AI도 더 읽을 것이 없어 부르지 않는다(2026-12-09 사용자 요청: 1단계 AI 이중 호출 줄이기).
    남는 낱말이 하나라도 있으면(읽지 못한 이름·딴말·묻는 말·행위) 예전처럼 AI가 본다."""
    if cur.slot not in ("subject", "position") or not text.strip():
        return False
    spec = X.SPECS["s01_subject"]
    return X.covered(text, spec, X.rule_extract(text, spec, {}))


def _member_resize(case: dict, step: int, text: str) -> bool:
    """위원이 적힌 사건의 5·6단계에서 위원 수를 다시 말한 말인가(칸 고치기·'고쳐 주세요' 되묻기보다 먼저 읽는다)."""
    return step in (5, 6) and bool(case.get("members")) and late.resize_count(text) is not None


_REASK_FREE = {"done", "sentence_gap", "which_act", "confirm_answer", "confirm_place", "confirm_snapshot", "correction"}


def _slot_label(slot: str, items: list[dict]) -> str:
    """넘어간 질문을 부르는 이름: 채우려던 칸 이름들, 칸이 없는 질문은 C.SLOT_NAME. 이름이 없으면 빈 글."""
    return "·".join(R.field_labels([i["path"] for i in items])) or C.SLOT_NAME.get(slot, "")


_FROM_OLD = re.compile(r"^(?P<a>.+?)에서\s+(?P<b>\S.*)$")


def _without_old_side(case: dict, act: dict | None, cmd):
    """'장소는 2생활관에서 흡연장으로 바꿔 줘': 'A에서 B'의 A가 그 칸에 지금 적힌 값이면 새 값은 B다(A가 지금 값이 아니면 그대로 —
    '본부에서 떨어진 창고'는 한 값이다). 옛 값은 `_old_part`로 견준다(값 전체 또는 낱말, 2026-12-07 3차 점검)."""
    m = _FROM_OLD.match(cmd.value.strip())
    if not m:
        return cmd
    box = act["fields"] if act else (case.get("subject") if cmd.scope == "subject" else case.get("case_fields")) or {}
    cur = plan.val(box, cmd.key)
    if cmd.key == "act_sentence" or not isinstance(cur, str) or not cur or len(cur) > 40:
        return cmd                       # 문장을 통째로 고치는 말의 '…에서'는 옛 값이 아니다
    a = m.group("a").strip()
    same_rank = _ranks.is_rank(cur) and _ranks.canonical(a) == _ranks.canonical(cur)   # '상병' = '상등병'
    if same_rank or _sq(a) == _sq(cur) or _old_part(a, cur):
        import dataclasses  # noqa: PLC0415
        return dataclasses.replace(cmd, value=m.group("b"))
    return cmd


# 구절 바꾸기에서 고치지 않는 칸(날짜·시각·선택 값)
_SWAP_SKIP = {"date_mode", "date_exact", "date_start", "date_end", "date_text", "time_text", "leave_from", "leave_to"}


_FACTS_SKIP = {"act/title", "related_party/linked_act_ids", "case/writer_override", "case/doc_overrides"}


def facts_sections(case: dict) -> list[dict]:
    """사건 기록값으로 만든 정리(모름은 '모름', 없음은 '없음', 빈 칸은 뺌). AI를 쓰지 않는다."""
    def cell(scope: str, fields: dict) -> list[dict]:
        items = []
        for k, spec in F.FIELDS.items():
            sc, key = k.split("/")
            if sc != scope or k in _FACTS_SKIP or spec.type == "id_list":
                continue
            c = fields.get(key) or {}
            st = c.get("knowledge_state")
            if st == "known" and c.get("value") not in (None, "", []):
                items.append({"label": spec.label, "value": _show(c["value"])})
            elif st in ("unknown", "explicitly_none"):
                items.append({"label": spec.label, "value": "모름" if st == "unknown" else "없음"})
        return items
    out = [{"title": "대상자", "items": cell("subject", case["subject"])}]
    for a in case["acts"]:
        out.append({"title": f"{a['position']}번째 일", "items": cell("act", a["fields"])})
    for p in case["parties"]:
        out.append({"title": f"관련자 {plan.val(p['fields'], 'alias') or ''}".strip(), "items": cell("related_party", p["fields"])})
    out.append({"title": "사건 정보", "items": cell("case", case["case_fields"])})
    return [s for s in out if s["items"]]


def _shown_question(db, case_id: str, cur: plan.Question) -> str:
    """지금 질문으로 화면에 보낸 글(질문 글 + 붙인 보기·추천 목록). 보기는 질문 글(cur.text)에 없고 메시지에만 붙는다."""
    from ..domain.util import loads  # noqa: PLC0415
    try:
        rows = db.q("SELECT payload_json FROM chat_messages WHERE case_id = ? ORDER BY rowid DESC LIMIT 12", (case_id,))
    except Exception:  # noqa: BLE001 — 미리 보기 실패는 대화를 막지 않는다
        rows = []
    for r in rows:
        p = loads(r["payload_json"]) or {}
        if p.get("slot") == cur.slot and p.get("text") and (not cur.act_id or p.get("act_id") in (None, cur.act_id)):
            return f"{cur.text} {p['text']}"
    return cur.text


def _last_question(db, case_id: str, step: int) -> str | None:
    """이 단계에서 프로그램이 마지막으로 물은 질문 문장(숫자만 한 답의 뜻을 정할 때 씀)."""
    from ..domain.util import loads  # noqa: PLC0415
    r = db.q1("SELECT payload_json FROM chat_messages WHERE case_id = ? AND step = ? AND role = 'assistant' AND type = 'question' "
              "ORDER BY rowid DESC LIMIT 1", (case_id, step))
    return str((loads(r["payload_json"]) or {}).get("text") or "") if r else None


def _act_date(case) -> str | None:
    """규정 질문 근거 조문을 고를 기준일: 사건의 행위일(여러 건이면 가장 이른 날, dialogue/duty와 같음). 없으면 None(오늘)."""
    days = []
    for a in case.get("acts") or []:
        v = plan.val(a["fields"], "date_exact") or plan.val(a["fields"], "date_start")
        if isinstance(v, str) and re.match(r"^\d{4}-\d{2}-\d{2}", v):
            days.append(v[:10])
    return min(days) if days else None
