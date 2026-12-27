"""1단계 행위 요소 질문(부위·수단·농도·거리·금액·문서 등)의 답 읽기."""
from __future__ import annotations

import re

from .. import copy as C, when
from ..engine_slots import _COUNTISH
from ..engine_text import _NEG, _is_no, _it, clean
from ..read_act import _TIMES, _count
from ..read_base import _ap
from ..read_change import _MONEY
from .spec import Answer, AnswerCtx, ans


def read_circumstance(c: AnswerCtx) -> Answer:
    text = c.text
    items = [c.put("circumstance", clean(text))]
    cnt = _TIMES.search(text)
    if cnt:
        items.append(c.put("count_text", _count(cnt.group(0))))
        if items[0]["value"]:
            items[0]["value"] = clean(re.split(r"[.]\s*", text)[0])
    return ans(items)


def read_count(c: AnswerCtx) -> Answer:
    text = c.text
    items: list[dict] = []
    follow = None
    if _COUNTISH.search(text):
        items.append(c.put("count_text", _count(text)))
    elif re.search(r"없|모르|몰라|모름|글쎄|확인\s*(?:안|못)", text):  # '없어'·'모르겠어요'는 모름(값으로 적지 않음)
        items.append(c.put("count_text", None, "unknown"))
    else:  # 횟수의 꼴이 없는 말('음', '네')은 횟수로 적지 않는다(2026-12-13 실측에서 찾음)
        follow = C.NOTHING + " " + C.ASK["count"]
    return ans(items, follow)


def read_body_part(c: AnswerCtx) -> Answer:
    return ans([c.put("body_part", clean(re.sub(r"(?:을|를)\s*(?:때렸|맞았|쳤)\S*", "", c.text)))])


def read_bac(c: AnswerCtx) -> Answer:
    items: list[dict] = []
    m = re.search(r"(\d+(?:\.\d+)?)\s*%?", c.text)
    if m:
        items.append(c.put("bac", m.group(1)))
    return ans(items)


def read_means(c: AnswerCtx) -> Answer:
    return ans([c.put("means", clean(c.text))])


def read_force(c: AnswerCtx) -> Answer:
    text = c.text
    return ans([c.put("means", re.sub(r"\s*(?:으로|로)(?:요)?$", "", clean(text)).strip() or clean(text))])


def read_leave_time(c: AnswerCtx) -> Answer:
    items: list[dict] = []
    follow = None
    ts = [t for t in (when.parse(x).time_text for x in re.split(r"부터|에서|~|-", c.text, maxsplit=1)) if t]
    if len(ts) == 2:
        items += [c.put("leave_from", ts[0]), c.put("leave_to", ts[1])]
    else:
        follow = C.ASK["leave_time"]
    return ans(items, follow)


def read_distance(c: AnswerCtx) -> Answer:
    d = clean(re.sub(r"(?:쯤|정도|가량)", "", c.text)).strip()
    return ans([c.put("distance", d if "까지" in d or d.startswith("약") else f"약 {d}")])


def read_classified(c: AnswerCtx) -> Answer:
    text = c.text
    parts = [clean(p).strip() for p in re.split(r"\s*,\s*", text) if clean(p).strip()]
    grade = next((p for p in parts if "비밀" in p and re.search(r"\d\s*급|대외비", p)), None)
    rest = [p for p in parts if p != grade]
    return ans([c.put("classified", f"{rest[0]}({grade})" if grade and rest else (grade or clean(text)))])


def read_amount(c: AnswerCtx) -> Answer:
    text = c.text
    m = _MONEY.search(text)
    return ans([c.put("amount", re.sub(r"(\d)\s*(만|천|백)?\s*원", lambda x: x.group(1) + (x.group(2) or "") + " 원", m.group(0)) if m else clean(text))])


def read_document(c: AnswerCtx) -> Answer:
    return ans([c.put("document", clean(c.text))])


def read_doc_author(c: AnswerCtx) -> Answer:
    return ans([c.put("doc_author", clean(c.text))])


def read_doc_permission(c: AnswerCtx) -> Answer:
    text = c.text
    return ans([c.put("doc_permission", "허락 없음" if _NEG.search(text) else clean(text))])


def read_doc_text(c: AnswerCtx) -> Answer:
    aid = c.act_id
    v = re.sub(r"\s*(?:으로|로)\s*(?:고쳤|바꿨|바꾸었|수정했|고쳐)\S*$", "", c.text.strip().rstrip(".!~ "))
    v = re.sub(r"\s*(?:이었|였|이에|예)?(?:어요|어|습니다|요)$", "", v).strip(" ‘’'\"")
    return ans([_it(_ap(aid, c.slot), v)])


def read_used_for(c: AnswerCtx) -> Answer:
    text = c.text
    items: list[dict] = []
    if _is_no(text):
        items.append(c.put("used_for", None, "explicitly_none"))
    else:
        items.append(c.put("used_for", clean(text)))
    return ans(items)
