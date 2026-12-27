"""1단계(사건 접수): 대상자·행위·행위 유형별 요소·징계번호·수사기관 통보."""
from __future__ import annotations

import re

from ...domain import ranks as _ranks
from ...inference.base import Candidate
from ...services import allegation as A_
from .. import cells as CL
from .. import concrete
from .. import copy as C
from .. import frames as FR
from .. import intent as I
from .. import shape as SH
from .. import when
from ...inference.extract import ALIAS as _ALIAS
from ..engine_base import _NUMBER_FREE_MAX, _OFFICIAL_NO, _RANK
from ..engine_ctx import _act, _act_clauses
from ..read_act import (
    _act_items, _act_part, _ai_kind_items, _at_act_items, _count, _facts_from_sentence, _keep_other_clauses, _reason_not_person, _when_items,
)
from ..read_base import _ap, _is_unknown
from ..read_place import _act_place
from ..engine_slots import _COUNTISH, _ONLY_COUNT, _SERVICE_NO, _tells_act
from ..engine_text import _NEG, _SHORT_YES, _bare, _is_no, _it, _short_no, clean, formal
from ..cells import Question, rec, val
from ..frames import (
    _CONTACT,
    _HAS_AMOUNT,
    _HAS_BAC,
    _HAS_BODY,
    _HAS_CLASSIFIED,
    _HAS_DEVICE,
    _HAS_DOCUMENT,
    _HAS_FORCE,
    _HAS_GAME,
    _rule_kind,
    act_kind,
    ai_kinds,
    needs_ai_kind,
    needs_target,
    needs_time,
    yearless_md,
)
from .ask import _act_prefix, _q, _ra
from .spec import Answer, AnswerCtx, QuestionSpec as Q
from ..late import _YEAR
from ..read_act import _TIMES
from ..read_change import _MONEY


def read_person(c: AnswerCtx) -> Answer:
    slot, case, text, st, extractor = c.slot, c.case, c.text, c.st, c.extractor
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    cands = extractor(text, case, "s01_subject")
    if slot != "correction":  # 이미 들은 인적사항은 덮어쓰지 않는다(고칠 때는 '소속은 …'처럼 말함)
        cands = [c for c in cands if not (c.path.startswith("/subject/") and CL.rec(case["subject"], c.path.rsplit("/", 1)[1]))]
    got = {c.path.rsplit("/", 1)[1] for c in cands}
    miss = [k for k in ("unit", "rank", "name") if not CL.rec(case["subject"], k)]
    short = len(_bare(text).strip()) <= 30
    if slot == "subject" and miss == ["unit"] and "unit" not in got and short and not _is_unknown(text):
        items.append(_it("/subject/unit", clean(text)))  # 소속만 남았을 때의 짧은 답은 그대로 소속(예: '본부근무대요')
    if slot == "position" and not got and short:  # 다른 항목(군번 등)으로 읽은 말은 직책으로 한 번 더 넣지 않는다(한 값은 한 칸, 2026-12-14 감사)
        items.append(_it("/subject/position", clean(text)))
    act_part = _act_part(text) if slot == "subject" and not case["acts"] else None
    if act_part:  # 인적사항과 함께 행위까지 말한 경우: 행위도 바로 반영하고 나중에 다시 묻지 않는다
        more, _c, follow, _f = c.again("acts", CL.Question("acts", ""), case, act_part, st, extractor)
        items += more
    return Answer(items, cands, follow, flags)


def read_service_number(c: AnswerCtx) -> Answer:
    text = c.text
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    m = _SERVICE_NO.search(text)
    if m:
        items.append(_it("/subject/service_number", m.group(0)))
    return Answer(items, cands, follow, flags)


def read_at_act(c: AnswerCtx) -> Answer:
    case, text = c.case, c.text
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    items += _at_act_items(case, text)
    return Answer(items, cands, follow, flags)


def read_acts(c: AnswerCtx) -> Answer:
    case, text, st, extractor = c.case, c.text, c.st, c.extractor
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    split = _act_clauses(text)  # AI 구조 해석(나누기·끝맺음). 없거나 검사에 걸리면 규칙 결과
    clauses = [c for c, _r in split]
    if len(clauses) == 1 and concrete.kind(text) in ("violence", "drunk_driving", "security"):
        cands = extractor(text, case, "s01_act_detail")  # 부위·도구·농도(원문 구절 검증 후 반영)
    victims: dict[str, list[str]] = {}  # 행위 문장에 함께 말한 가명('피해자 A') → 그 행위들(2026-12-06, 상대방 질문 답과 같게 관련자 등록)
    for i, clause in enumerate(clauses, start=1):
        roles = split[i - 1][1]  # AI가 정한 날짜 역할(내용 속 날짜는 행위 일시로 읽지 않는다)
        tok = when.ROLES.set(roles)
        try:
            got, need_year = _act_items(clause)
        finally:
            when.ROLES.reset(tok)
        items += [{**it, "path": it["path"].replace("/acts/@/", f"/acts/+{i}/")} for it in got]
        items += _ai_kind_items(got, f"/acts/+{i}/")
        al = _ALIAS.search(clause)
        if al and any(it["path"].endswith("/target") for it in got):
            victims.setdefault(al.group(0), []).append(f"/acts/+{i}/")
        if need_year and not (st.get("pending") or {}).get("need"):
            # 월·일·시간은 적어 두고 연도만 묻는다(연도를 짐작하지 않음, 사용자 결정 2026-11-30)
            st["pending"] = {"need": "year", "act_pos": i, "text": clause, **({"roles": roles} if roles else {})}
            follow = C.YEAR_OF.format(md=need_year, eun=A_.josa(need_year, "은/는")[len(need_year):])
    for n, (alias, act_keys) in enumerate(victims.items(), start=1):
        if any(CL.val(p["fields"], "alias") == alias for p in case["parties"]):
            continue
        rel = "피해자" if alias.startswith("피해자") else "목격자" if alias.startswith("목격자") else "기타"
        items += [_it(f"/parties/+{n}/alias", alias), _it(f"/parties/+{n}/relation", rel), _it(f"/parties/+{n}/linked_act_ids", act_keys)]
        rank = _RANK.search(next((c for c in clauses if alias in c), ""))
        if rank:
            items.append(_it(f"/parties/+{n}/known_context", _ranks.canonical(rank.group(1))))
    return Answer(items, cands, follow, flags)


def read_specific(c: AnswerCtx) -> Answer:
    q, case, text = c.q, c.case, c.text
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    cat = concrete.category(text)
    if cat:
        follow = concrete.prompt(cat)
    else:
        # 구체화 답은 처음 말의 평가 낱말 마디만 대신한다(2026-12-13 사용자 지적: 기존 내용이 통째로 지워져 다시 설명해야 함).
        # '…휴대폰을 빼앗고 욕을 했어' + '너 같은 놈은 필요 없다고 했어요' → '…휴대폰을 빼앗고 너 같은 놈은 필요 없다고 했어요'
        src = _keep_other_clauses(_act(case, aid), text)
        items += _facts_from_sentence(aid, src, include_specific=True)
        if not any(i["path"].endswith("/specific") for i in items):
            items.append(_it(_ap(aid, "specific"), formal(src)))
    return Answer(items, cands, follow, flags)


def read_target(c: AnswerCtx) -> Answer:
    q, case, text = c.q, c.case, c.text
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    if _reason_not_person(text):
        # 상대방을 물었는데 이유를 답한 경우('말을 안들어서 그랬대') — 상대방이 아니라 경위로 적는다(2026-12-04 사용자 지적)
        items.append(_it(_ap(aid, "circumstance"), clean(text)))
    else:
        al = _ALIAS.search(text)
        first = clean(re.split(r"(?<=[.])\s+", text.strip())[0])
        first = _ALIAS.sub("", first).replace("로 할게", "").strip(" ,.")
        # '피해자 A(후임 일병)'처럼 별칭 뒤 괄호로 말한 관계는 별칭을 뗀 뒤 괄호만 남는다 — 괄호를 벗겨 한 번만 적는다
        # (예전: '(후임 일병)(피해자 A)' → 문장 '피해자 A((후임 일병))', 2026-12-14 감사 재현)
        # 받는 말 조사('…에게·한테·께·을·를')는 상대방 이름이 아니다 — 괄호 벗기기 전에 뗀다
        # ('피해자 A(후임 일병)에게' → '(후임 일병)에게(피해자 A)'로 깨지던 것, 2026-12-15 도움말 점검)
        first = re.sub(r"(?<=\S)\s*(?:에게|한테)$|(?<=\))\s*(?:께|을|를)$", "", first)  # 이름 끝 글자('김가을')는 건드리지 않음
        first = re.sub(r"^\(\s*([^()]*?)\s*\)$", r"\1", first)
        target = (first or "상대방") + (f"({al.group(0)})" if al else "")
        items.append(_it(_ap(aid, "target"), target))
        if al and not any(CL.val(p["fields"], "alias") == al.group(0) for p in case["parties"]):
            rank = _RANK.search(text)
            items += [_it("/parties/+1/alias", al.group(0)), _it("/parties/+1/relation", "피해자" if al.group(1) == "피해자" else "목격자" if al.group(1) == "목격자" else "기타"),
                      _it("/parties/+1/linked_act_ids", [aid])]
            if rank:
                items.append(_it("/parties/+1/known_context", _ranks.canonical(rank.group(1))))
    return Answer(items, cands, follow, flags)


def read_when(c: AnswerCtx) -> Answer:
    q, case, text, st = c.q, c.case, c.text, c.st
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    pend = st.get("pending") or {}
    md = FR.yearless_md(act["fields"]) if act else None
    if md and pend.get("need") != "year":  # 처음 함께 말한 다른 일: 월·일은 기록돼 있고 연도만 묻는 중
        pend = st["pending"] = {"need": "year", "act_id": aid, "text": md, "time": CL.val(act["fields"], "time_text")}
    elif not pend.get("need") and act and FR.needs_time(act["fields"]):  # 날짜는 있고 시각만 묻는 중
        pend = st["pending"] = {"need": "time", "act_id": aid}
    if pend.get("need") == "year":
        y = _YEAR.search(text)  # '10월 아니고 11월, 2025년' → 2025
        year = (int(y.group(1)) if y.group(1) else 2000 + int(y.group(2))) if y else when.bare_year(text)  # '26' → 2026
        if year:
            said = when.parse(text, prev_year=year)  # 답에 날짜·시간까지 다시 말했으면 그 값을 쓴다('2026. 12. 1. 13:00경')
            tok = when.ROLES.set(pend.get("roles"))  # 처음 말한 문장은 AI가 정한 날짜 역할대로 다시 읽는다
            try:
                first = when.parse(pend["text"], prev_year=year)
            finally:
                when.ROLES.reset(tok)
            w = said if said.dates else first
            if not w.time_text:  # 시간은 답 → 처음 말한 문장 → 먼저 들은 시간 순서로
                w.time_text = said.time_text or first.time_text or pend.get("time")
            items += _when_items(aid, w)
            st.pop("pending", None)
            if not w.time_text:
                st["pending"] = {"need": "time", "act_id": aid}
                follow = C.ASK["time"]
    elif pend.get("need") == "time":
        w = when.parse("2000년 1월 1일 " + text)
        if w.time_text:
            items.append(_it(_ap(aid, "time_text"), w.time_text))
            st.pop("pending", None)
    else:
        prev = CL.val(act["fields"], "date_exact") or CL.val(act["fields"], "date_start") if act else None
        w = when.parse(text, prev_year=int(prev[:4]) if prev else None)
        if "year" in w.missing:
            st["pending"] = {"need": "year", "act_id": aid, "text": text}
            if w.time_text:
                st["pending"]["time"] = w.time_text
            follow = C.ASK["year"]
        elif w.dates:
            items += _when_items(aid, w)
            if not w.time_text:
                st["pending"] = {"need": "time", "act_id": aid}
                follow = C.ASK["time"]
            place = _act_place(text)
            if place and not CL.rec(act["fields"], "location"):
                items.append(_it(_ap(aid, "location"), place))
    return Answer(items, cands, follow, flags)


def read_location(c: AnswerCtx) -> Answer:
    q, case, text = c.q, c.case, c.text
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    if _short_no(text):  # '없어'를 장소 이름으로 적지 않는다(모르는 것으로, 2026-12-06 점검)
        items.append(_it(_ap(aid, "location"), None, "unknown"))
    else:
        items.append(_it(_ap(aid, "location"), clean(re.sub(r"^\s*장소\s*(?:은|는)\s*", "", text))))
    return Answer(items, cands, follow, flags)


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


def read_more_acts(c: AnswerCtx) -> Answer:
    case, text, st, extractor = c.case, c.text, c.st, c.extractor
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    # 혐의사실에 더 반영할 사실(2026-12-14 사용자 요청)
    bare = re.sub(r"[\s.!~,]+", "", text)
    if (_short_no(text) or re.fullmatch(r"(?:더\s*)?(?:없|없어|없어요|없습니다|없음|아니요|아뇨|아니|끝|그게\s*다|다\s*했)\S*", bare)
            or re.fullmatch(r"모름|모르겠\S*|몰라\S*", bare) or (len(bare) <= 12 and SH.undecided(text))):
        flags.append("more_acts_done")  # 더 없다 · 모르겠다(아는 것은 다 말함) → 징계번호로. 나중에 생기면 말로 더할 수 있다
    elif _SHORT_YES.fullmatch(text.strip()) or re.fullmatch(r"(?:네|예|응)?(?:더)?있(?:어|어요|습니다|음|다)", bare):
        follow = C.ASK["more_acts_which"]  # 있다고만 했으면 어떤 일인지 묻는다(같은 칸에서 다음 말을 새 일로 받음)
    elif not _tells_act(text):
        follow = C.ASK["more_acts_which"]  # '행정반'처럼 한 일이 없는 말은 새 일로 만들지 않고 어떤 일인지 묻는다(2026-12-14)
    else:  # 새 일을 말했으면 행위 질문과 같은 길로 새 항을 만든다(이후 그 일의 확인 질문을 거쳐 이 질문으로 돌아옴)
        more, _c, follow, fl = c.again("acts", CL.Question("acts", ""), case, text, st, extractor)
        items += more
        flags += fl
        if not any("/acts/+" in str(x.get("path", "")) for x in more) and not follow:
            follow = C.ASK["more_acts_which"]  # 새 일로 읽지 못했으면 같은 질문을 되풀이하지 않고 어떤 일인지 묻는다
    return Answer(items, cands, follow, flags)


def read_number(c: AnswerCtx) -> Answer:
    text = c.text
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    # 공식 징계번호(2026-12-05 사용자 요청: 묻고 '아직 없음'을 고를 수 있게)
    nm = _OFFICIAL_NO.search(text)
    if nm:
        items.append(_it("/case/official_number", re.sub(r"\s+", "", nm.group(0))))
    elif re.search(r"아직|없|모르|미정|안\s*받|나중|미부여", text):
        items.append(_it("/case/official_number", None, "unknown"))
    elif re.search(r"\d", text) and len(clean(text)) <= _NUMBER_FREE_MAX:
        # 번호 꼴이 아니어도 숫자가 든 짧은 말은 그대로 받는다. 긴 문장·숫자 없는 말은 번호가 아니다(다른 칸 내용이 번호로 저장되던 것 방지, 2026-12-06)
        items.append(_it("/case/official_number", clean(text)[:50]))
    return Answer(items, cands, follow, flags)


def read_notice(c: AnswerCtx) -> Answer:
    case, text, extractor = c.case, c.text, c.extractor
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    if _is_no(text):  # '통보는 받은 적 없어요' — 부정이면 후보를 쓰지 않는다
        items.append(_it("/case/investigation_notice", None, "explicitly_none"))
    else:
        cands = extractor(text, case, "s01_notice")
    return Answer(items, cands, follow, flags)


def read_proceed(c: AnswerCtx) -> Answer:
    text = c.text
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    # 전해 들은 말('진행한대요', '진행 안 한대요')도 읽는다: 부정·중지 꼴이면 진행하지 않음, 그 밖에 '진행·계속'을 말했으면 진행(2026-12-06)
    if re.search(r"진행\S*\s*(?:안|않|못)|진행하지\s*(?:않|말)|안\s*[하한할해]|하지\s*(?:않|말)|중지|중단|멈추|보류", text):
        items.append(_it("/case/proceed_decision", "not_proceed"))
    elif re.search(r"진행|계속", text) and not _is_unknown(text) and not I.likely_question(text):
        items.append(_it("/case/proceed_decision", "proceed"))
    w = when.parse(text)
    if w.dates:
        items.append(_it("/case/stop_decision_date", w.dates[0]))
    return Answer(items, cands, follow, flags)


def read_stop_reason(c: AnswerCtx) -> Answer:
    text = c.text
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    items.append(_it("/case/stop_reason", clean(text)))
    return Answer(items, cands, follow, flags)


def unknown_subject(q, case: dict, st: dict) -> tuple[list[dict], list[str]]:
    # 일부만 들은 뒤 '모름' — 남은 항목만 모름으로
    return [_it(f"/subject/{k}", None, "unknown") for k in ("unit", "rank", "name") if not CL.rec(case["subject"], k)], []


def unknown_body_part(q, case: dict, st: dict) -> tuple[list[dict], list[str]]:
    # 사용자 결정(2026-12-01): 신체 부위를 모르면 '신체 불상 부위'(문장 흐름을 고려한 표기)
    return ([_it(_ap(q.act_id, "body_part"), "신체 불상 부위")], []) if q.act_id else ([], [])


def unknown_when(q, case: dict, st: dict) -> tuple[list[dict], list[str]]:
    return ([_it(_ap(q.act_id, "date_mode"), "unknown")], []) if q.act_id else ([], [])


def said_unknown_when(c: AnswerCtx, pend: dict) -> tuple[list[dict], list[str]] | None:
    """일시를 모른다고 답했을 때의 특례: 시간만 모름·연도만 모름. 해당 없으면 None(일시 전체가 '모름')."""
    q, case = c.q, c.case
    ua = _act(case, q.act_id) if q.act_id else None
    if q.act_id and (pend.get("need") == "time" or (ua and FR.needs_time(ua["fields"]))):
        # '시간 모름' — 날짜는 그대로. 행위 문장에 때(오후·새벽 등)를 말했으면 '오후 시간불상'(2026-12-05 사용자 점검)
        dp = re.search(A_.DAYPART, " ".join(x for x in (CL.val(ua["fields"], "content"), CL.val(ua["fields"], "specific")) if x)) if ua else None
        return [_it(_ap(q.act_id, "time_text"), f"{dp.group(0)} 시간불상" if dp else "시간불상")], []
    if pend.get("need") == "year" and q.act_id and CL.val((_act(case, q.act_id) or {"fields": {}})["fields"], "date_mode") == "free_text":
        return [], []  # 연도를 모르면 들은 월·일·시간('12. 2.')을 원문대로 둔다(연도를 짐작하지 않음)
    return None


def only_count(c: AnswerCtx) -> Answer | None:
    """횟수만 말한 답('한 번이요')은 부위·장소·수단이 아니다 — 횟수로 적고 지금 질문을 다시 묻는다(2026-12-14: 횟수 질문을 없앤 뒤
    앞서 말하던 횟수가 부위 칸에 '한 번'으로 들어가 '피해자 A의 한 번을'이 됨). 성질 not_a_count인 질문의 답 읽기보다 먼저 본다. 아니면 None."""
    act = _act(c.case, c.q.act_id)
    aid = act["id"] if act else None
    if aid and _ONLY_COUNT.fullmatch(c.text.strip()):
        return Answer([_it(_ap(aid, "count_text"), _count(c.text))], [], C.ASK.get(c.slot, ""), [])
    return None


def _act_question(case: dict, act: dict, asked_acts: set) -> Question | None:
    f = act["fields"]
    pre = _act_prefix(case, act) if act["id"] not in asked_acts else ""
    kind = act_kind(act)
    if not rec(f, "specific"):
        if kind:
            word = concrete.lead_word(val(f, "content") or "", kind)
            lead = C.CONCRETE_LEAD.format(word=word, ra=_ra(word)) if word else ""
            return _q("specific", lead + concrete.prompt(kind), act, pre)
        return _q("specific", None, act, pre)
    if needs_target(act) and not rec(f, "target"):
        return _q("target", None, act, pre)
    if not rec(f, "date_mode"):
        return _q("when", None, act, pre)
    md = yearless_md(f)
    if md:  # 월·일만 들은 날짜는 그 일의 다른 것보다 연도를 먼저 묻는다(2026-12-05: 두 번째 일의 연도를 묻지 않던 문제)
        return _q("when", C.YEAR_OF.format(md=md, eun="은" if md.endswith("일") else "는"), act, pre)
    if needs_time(f):  # 날짜는 있는데 시각이 없으면('오후'만 말한 경우 포함) 시각을 묻는다(2026-12-05 사용자 점검)
        return _q("when", C.ASK["time"], act, pre)
    if not rec(f, "location"):
        k0, t0 = _rule_kind(act)
        if k0 == "absence" or (needs_ai_kind(t0) and "absence" in ai_kinds(act)):
            return _q("location", C.ASK["duty_place"], act, pre)  # 근무지 이탈: 근무해야 하는 장소
        return _q("location", None, act, pre)
    if needs_target(act) and not rec(f, "circumstance"):
        return _q("circumstance", None, act, pre)
    # '이런 일이 한 번이었나요, 여러 번이었나요?'는 묻지 않는다(2026-12-14 사용자 결정). 횟수를 말했으면 그대로 적고,
    # 도박처럼 횟수가 기재례 요소인 유형은 _frame_question이 묻는다.
    return _frame_question(act, pre)


def _frame_question(act: dict, pre: str) -> Question | None:
    """비위 유형별 기재례 빈칸(사용자 결정 2026-12-01).
    폭행: 신체 부위·유형력의 행사·동기 / 근무지 이탈: 근무 장소·이탈 시작·종료 시간·동기 / 음주운전: 혈중알코올농도·이동 거리 /
    보안위규: 군사자료·군사비밀·기기 / 성희롱(신체 접촉): 부위 / 도박: 종류·금액·횟수 / 공문서 위·변조: 문서명·사용(행사)."""
    f = act["fields"]
    k, text = _rule_kind(act)
    if needs_ai_kind(text) and ai_kinds(act):
        for x in ai_kinds(act):  # 규칙이 유형을 못 찾은 일: AI가 고른 유형의 빈칸을 묻되 AI 판단임을 밝힌다('해당 없음'으로 물림)
            q = _kind_question(act, f, text, x, pre + C.AI_KIND_NOTE.format(label=C.AI_KIND_LABEL[x]), contact=x == "contact")
            if q:
                return q
        return None
    return _kind_question(act, f, text, k, pre, contact=bool(_CONTACT.search(text)))


def _forgery_question(act: dict, f: dict, text: str, pre: str) -> Question | None:
    """위조: 작성권자·허락 부재·문서명·제출/사용처 / 변조: 문서·변조 전·후 내용·제출/사용처."""
    if not rec(f, "document") and not _HAS_DOCUMENT.search(text):
        return _q("document", None, act, pre)
    if concrete.forgery_type(text) == "forgery":
        if not rec(f, "doc_author"):
            return _q("doc_author", None, act, pre)
        if not rec(f, "doc_permission"):
            return _q("doc_permission", None, act, pre)
    else:
        if not rec(f, "before_text"):
            return _q("before_text", None, act, pre)
        if not rec(f, "after_text"):
            return _q("after_text", None, act, pre)
    if not rec(f, "used_for"):
        return _q("used_for", None, act, pre)
    return None


def _kind_question(act: dict, f: dict, text: str, k: str | None, pre: str, contact: bool) -> Question | None:
    if k == "violence":
        if not rec(f, "body_part") and not _HAS_BODY.search(text):
            return _q("body_part", None, act, pre)
        if not rec(f, "means") and not _HAS_FORCE.search(text):
            return _q("force", None, act, pre)
    if k == "absence":
        if not rec(f, "leave_from"):
            return _q("leave_time", None, act, pre)
        if not rec(f, "circumstance"):
            return _q("circumstance", C.ASK["absence_why"], act, pre)
    if k == "drunk_driving":
        if not rec(f, "bac") and not _HAS_BAC.search(text):
            return _q("bac", None, act, pre)
        if not rec(f, "distance"):
            return _q("distance", None, act, pre)
    if k == "security":
        if not rec(f, "classified") and not _HAS_CLASSIFIED.search(text):
            return _q("classified", None, act, pre)
        if not rec(f, "means") and not _HAS_DEVICE.search(text):
            return _q("device", None, act, pre)
    if contact and not rec(f, "body_part") and not _HAS_BODY.search(text.replace("몸을", "")):
        return _q("body_part", C.ASK["contact_part"], act, pre)
    if k == "gambling":
        if not rec(f, "means") and not _HAS_GAME.search(text):
            return _q("gamble_kind", None, act, pre)
        if not rec(f, "amount") and not _HAS_AMOUNT.search(text):
            return _q("amount", None, act, pre)
        if not rec(f, "count_text"):
            return _q("count", None, act, pre)
    if k == "forgery":
        return _forgery_question(act, f, text, pre)
    return None


def order(case: dict, state: dict) -> Question | None:
    """1단계: 대상자 → 직책 → 군번 → 비위 당시 소속 → 행위(일마다 빈 요소) → 더 반영할 사실 → 징계번호 → 수사기관 통보. 빈 칸만, 한 번에 하나."""
    s = case["subject"]
    cf = case["case_fields"]
    acts = case["acts"]
    flags = set(state.get("flags", []))
    asked = set(state.get("asked_acts", []))
    miss = [lab for k, lab in (("unit", "소속"), ("rank", "계급"), ("name", "성명")) if not rec(s, k)]
    if len(miss) == 3:
        return _q("subject")
    if miss:  # 일부만 들었으면 남은 것만 묻는다(같은 질문 반복 방지)
        return _q("subject", C.SUBJECT_MORE.format(items="·".join(miss)))
    if not rec(s, "position"):
        return _q("position")
    if not rec(s, "service_number"):
        return _q("service_number")
    if not rec(s, "unit_at_act"):
        return _q("at_act")
    if not acts:
        return _q("acts")
    for a in acts:
        q = _act_question(case, a, asked)
        if q:
            return q
    if "more_acts_done" not in flags:
        # 사실관계 확인이 끝나면 징계번호 전에 더 반영할 사실이 있는지 묻는다(2026-12-14 사용자 요청). 있다고 하면 새 일로 받아
        # 앞과 같은 확인 질문을 거치고 다시 이 질문으로 돌아온다. 없다고 하면 징계번호로 넘어간다.
        return _q("more_acts")
    if not rec(cf, "official_number"):  # 2026-12-05 사용자 요청: 징계번호를 묻고 '아직 없음'을 고를 수 있게
        return _q("number")
    if not (rec(cf, "notice_kind") or rec(cf, "investigation_notice")):
        return _q("notice")
    if val(cf, "notice_kind") == "수사기관" and not rec(cf, "proceed_decision"):
        return _q("proceed")
    if val(cf, "proceed_decision") == "not_proceed" and not rec(cf, "stop_reason"):
        return _q("stop_reason")
    return None


SPECS = (
    Q("subject", steps=(1,), guide="s01_subject", read=read_person, unknown=unknown_subject),
    Q("service_number", steps=(1,), reread=0, read=read_service_number, unknown=("/subject/service_number",)),
    Q("position", steps=(1,), reread=1, read=read_person, unknown=("/subject/position",)),
    Q("at_act", steps=(1,), verbatim=True, reread=2, read=read_at_act, unknown=("/subject/unit_at_act",)),
    Q("acts", free=True, steps=(1,), why_from="s01_acts", advice="s01_privacy", spoken_digits=True, read=read_acts),
    Q("specific", per_act=True, steps=(1,), verbatim=True, spoken_digits=True, read=read_specific, unknown_act="specific"),
    Q("target", per_act=True, steps=(1,), verbatim=True, read=read_target, unknown_act="target"),
    Q("when", per_act=True, steps=(1,), guide="s01_acts", spoken_digits=True, read=read_when, unknown=unknown_when, unknown_said=said_unknown_when),
    Q("location", per_act=True, steps=(1,), verbatim=True, not_a_count=True, read=read_location, unknown_act="location"),
    Q("circumstance", per_act=True, steps=(1,), verbatim=True, spoken_digits=True, read=read_circumstance, unknown_act="circumstance"),
    Q("body_part", per_act=True, steps=(1,), not_a_count=True, read=read_body_part, unknown=unknown_body_part),
    Q("force", per_act=True, steps=(1,), verbatim=True, not_a_count=True, read=read_force, unknown_act="means"),
    Q("leave_time", per_act=True, steps=(1,), spoken_digits=True, read=read_leave_time, unknown_act="leave_from"),
    Q("bac", per_act=True, steps=(1,), read=read_bac, unknown_act="bac"),
    Q("distance", per_act=True, steps=(1,), read=read_distance, unknown_act="distance"),
    Q("classified", per_act=True, steps=(1,), verbatim=True, read=read_classified, unknown_act="classified"),
    Q("device", per_act=True, steps=(1,), verbatim=True, not_a_count=True, read=read_means, unknown_act="means"),
    Q("gamble_kind", per_act=True, steps=(1,), verbatim=True, not_a_count=True, read=read_means, unknown_act="means"),
    Q("amount", per_act=True, steps=(1,), verbatim=True, read=read_amount, unknown_act="amount"),
    Q("count", per_act=True, steps=(1,), read=read_count, unknown_act="count_text"),
    Q("document", per_act=True, steps=(1,), verbatim=True, read=read_document, unknown_act="document"),
    Q("doc_author", per_act=True, steps=(1,), verbatim=True, read=read_doc_author, unknown_act="doc_author"),
    Q("doc_permission", per_act=True, steps=(1,), verbatim=True, read=read_doc_permission, unknown_act="doc_permission"),
    Q("used_for", per_act=True, steps=(1,), verbatim=True, read=read_used_for, unknown_act="used_for"),
    Q("before_text", per_act=True, steps=(1,), verbatim=True, read=read_doc_text, unknown_act="before_text"),
    Q("after_text", per_act=True, steps=(1,), verbatim=True, read=read_doc_text, unknown_act="after_text"),
    Q("more_acts", steps=(1,), read=read_more_acts, unknown_flags=("more_acts_done",)),
    Q("number", steps=(1,), reread=8, read=read_number, unknown=("official_number",)),
    Q("notice", steps=(1,), guide="s01_notice", reread=3, read=read_notice, unknown=("investigation_notice",)),
    Q("proceed", steps=(1,), read=read_proceed, unknown=("proceed_decision",)),
    Q("stop_reason", steps=(1,), verbatim=True, read=read_stop_reason, unknown=("stop_reason",)),
    Q("vehicle", per_act=True, asked=False, verbatim=True, not_a_count=True, read=read_means, unknown_act="means"),  # 묻는 곳이 없다(문구와 읽기 가지만 남음)
)
