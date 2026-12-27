"""1단계 행위 요소 질문(부위·수단·농도·거리·금액·문서 등)의 답 읽기."""
from __future__ import annotations

import re

from ...inference.base import Candidate
from .. import copy as C, when
from ..engine_ctx import _act
from ..engine_slots import _COUNTISH
from ..engine_text import _NEG, _is_no, _it, clean
from ..read_act import _TIMES, _count
from ..read_base import _ap
from ..read_change import _MONEY
from .spec import Answer, AnswerCtx


def read_circumstance(c: AnswerCtx) -> Answer:
    q, case, text = c.q, c.case, c.text
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    items.append(_it(_ap(aid, "circumstance"), clean(text)))
    cnt = _TIMES.search(text)
    if cnt:
        items.append(_it(_ap(aid, "count_text"), _count(cnt.group(0))))
        if items[0]["value"]:
            items[0]["value"] = clean(re.split(r"[.]\s*", text)[0])
    return Answer(items, cands, follow, flags)


def read_count(c: AnswerCtx) -> Answer:
    q, case, text = c.q, c.case, c.text
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    if _COUNTISH.search(text):
        items.append(_it(_ap(aid, "count_text"), _count(text)))
    elif re.search(r"없|모르|몰라|모름|글쎄|확인\s*(?:안|못)", text):  # '없어'·'모르겠어요'는 모름(값으로 적지 않음)
        items.append(_it(_ap(aid, "count_text"), None, "unknown"))
    else:  # 횟수의 꼴이 없는 말('음', '네')은 횟수로 적지 않는다(2026-12-13 실측에서 찾음)
        follow = C.NOTHING + " " + C.ASK["count"]
    return Answer(items, cands, follow, flags)


def read_body_part(c: AnswerCtx) -> Answer:
    q, case, text = c.q, c.case, c.text
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    items.append(_it(_ap(aid, "body_part"), clean(re.sub(r"(?:을|를)\s*(?:때렸|맞았|쳤)\S*", "", text))))
    return Answer(items, cands, follow, flags)


def read_bac(c: AnswerCtx) -> Answer:
    q, case, text = c.q, c.case, c.text
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    m = re.search(r"(\d+(?:\.\d+)?)\s*%?", text)
    if m:
        items.append(_it(_ap(aid, "bac"), m.group(1)))
    return Answer(items, cands, follow, flags)


def read_means(c: AnswerCtx) -> Answer:
    q, case, text = c.q, c.case, c.text
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    items.append(_it(_ap(aid, "means"), clean(text)))
    return Answer(items, cands, follow, flags)


def read_force(c: AnswerCtx) -> Answer:
    q, case, text = c.q, c.case, c.text
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    items.append(_it(_ap(aid, "means"), re.sub(r"\s*(?:으로|로)(?:요)?$", "", clean(text)).strip() or clean(text)))
    return Answer(items, cands, follow, flags)


def read_leave_time(c: AnswerCtx) -> Answer:
    q, case, text = c.q, c.case, c.text
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    ts = [t for t in (when.parse(x).time_text for x in re.split(r"부터|에서|~|-", text, maxsplit=1)) if t]
    if len(ts) == 2:
        items += [_it(_ap(aid, "leave_from"), ts[0]), _it(_ap(aid, "leave_to"), ts[1])]
    else:
        follow = C.ASK["leave_time"]
    return Answer(items, cands, follow, flags)


def read_distance(c: AnswerCtx) -> Answer:
    q, case, text = c.q, c.case, c.text
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    d = clean(re.sub(r"(?:쯤|정도|가량)", "", text)).strip()
    items.append(_it(_ap(aid, "distance"), d if "까지" in d or d.startswith("약") else f"약 {d}"))
    return Answer(items, cands, follow, flags)


def read_classified(c: AnswerCtx) -> Answer:
    q, case, text = c.q, c.case, c.text
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    parts = [clean(p).strip() for p in re.split(r"\s*,\s*", text) if clean(p).strip()]
    grade = next((p for p in parts if "비밀" in p and re.search(r"\d\s*급|대외비", p)), None)
    rest = [p for p in parts if p != grade]
    items.append(_it(_ap(aid, "classified"), f"{rest[0]}({grade})" if grade and rest else (grade or clean(text))))
    return Answer(items, cands, follow, flags)


def read_amount(c: AnswerCtx) -> Answer:
    q, case, text = c.q, c.case, c.text
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    m = _MONEY.search(text)
    items.append(_it(_ap(aid, "amount"), re.sub(r"(\d)\s*(만|천|백)?\s*원", lambda x: x.group(1) + (x.group(2) or "") + " 원", m.group(0)) if m else clean(text)))
    return Answer(items, cands, follow, flags)


def read_document(c: AnswerCtx) -> Answer:
    q, case, text = c.q, c.case, c.text
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    items.append(_it(_ap(aid, "document"), clean(text)))
    return Answer(items, cands, follow, flags)


def read_doc_author(c: AnswerCtx) -> Answer:
    q, case, text = c.q, c.case, c.text
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    items.append(_it(_ap(aid, "doc_author"), clean(text)))
    return Answer(items, cands, follow, flags)


def read_doc_permission(c: AnswerCtx) -> Answer:
    q, case, text = c.q, c.case, c.text
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    items.append(_it(_ap(aid, "doc_permission"), "허락 없음" if _NEG.search(text) else clean(text)))
    return Answer(items, cands, follow, flags)


def read_doc_text(c: AnswerCtx) -> Answer:
    slot, q, case, text = c.slot, c.q, c.case, c.text
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    v = re.sub(r"\s*(?:으로|로)\s*(?:고쳤|바꿨|바꾸었|수정했|고쳐)\S*$", "", text.strip().rstrip(".!~ "))
    v = re.sub(r"\s*(?:이었|였|이에|예)?(?:어요|어|습니다|요)$", "", v).strip(" ‘’'\"")
    items.append(_it(_ap(aid, slot), v))
    return Answer(items, cands, follow, flags)


def read_used_for(c: AnswerCtx) -> Answer:
    q, case, text = c.q, c.case, c.text
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    if _is_no(text):
        items.append(_it(_ap(aid, "used_for"), None, "explicitly_none"))
    else:
        items.append(_it(_ap(aid, "used_for"), clean(text)))
    return Answer(items, cands, follow, flags)
