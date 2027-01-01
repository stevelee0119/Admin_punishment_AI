"""칸별 답 해석(질문 칸마다 말을 값으로 읽기).

대화 엔진(engine.py)을 나눈 조각(2026-12-15 구조 정리, 동작 변경 없음). engine이 이 이름들을 그대로 다시 내보낸다.
"""
from __future__ import annotations

import re
from ..domain import ranks as _ranks
from ..inference import extract as X
from ..inference.base import Candidate
from . import charges as CH
from . import concrete, late, plan, when  # noqa: F401
from . import early as EY
from . import intent as I
from . import shape as SH
from . import copy as C
from ..services import allegation as A_
from .engine_base import (  # noqa: F401
    Extractor,
    _ALIAS,
    _NEG,
    _NO,
    _NUMBER_FREE_MAX,
    _OFFICIAL_NO,
    _ORD,
    _RANK,
    _SNAP_NO,
    _YES,
)
from .engine_text import (  # noqa: F401
    _PAST_SYL,
    clean,
    formal,
)
from .engine_ctx import (  # noqa: F401
    _DB,
    _RECOMMENDER,
    _act,
    _act_clauses,
    _rec_keep,
    _rec_shown,
    _rec_sig,
)
from .engine_read import (  # noqa: F401
    _SHORT_YES,
    _V_KEYS,
    _act_items,
    _act_part,
    _ai_kind_items,
    _ap,
    _at_act_items,
    _bare,
    _change_items,
    _count,
    _facts_from_sentence,
    _is_no,
    _is_unknown,
    _it,
    _keep_other_clauses,
    _act_place,
    _reason_not_person,
    _short_no,
    _victim_pref_items,
    _victim_request_items,
    _when_items,
)


# ---------- 슬롯별 답 해석 ----------
# 군말뿐인 말: 감탄·망설임 소리, '글쎄', 문장부호만
_FILLER = re.compile(r"^(?:음+|으음+|어+|아+|흠+|에+|엄+|글쎄\S*|그게|저기\S*|[.…?!~,\s])+[.…?!~\s]*$")


_LEAD_FILLER = re.compile(r"^(?:(?:음+|으음+|어+|아+|흠+|에+|엄+|저기\S*|그러니까|그니까|뭐랄까)[\s,.…~]+)+")


def strip_filler(text: str) -> str:
    t = (text or "").strip()
    rest = _LEAD_FILLER.sub("", t)
    return rest if rest.strip() else t


def _read_subject(slot, q, case, text, st, extractor, said):
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    cands = extractor(text, case, "s01_subject")
    if slot != "correction":  # 이미 들은 인적사항은 덮어쓰지 않는다(고칠 때는 '소속은 …'처럼 말함)
        cands = [c for c in cands if not (c.path.startswith("/subject/") and plan.rec(case["subject"], c.path.rsplit("/", 1)[1]))]
    got = {c.path.rsplit("/", 1)[1] for c in cands}
    miss = [k for k in ("unit", "rank", "name") if not plan.rec(case["subject"], k)]
    short = len(_bare(text).strip()) <= 30
    if slot == "subject" and miss == ["unit"] and "unit" not in got and short and not _is_unknown(text):
        items.append(_it("/subject/unit", clean(text)))  # 소속만 남았을 때의 짧은 답은 그대로 소속(예: '본부근무대요')
    if slot == "position" and not got and short:  # 다른 항목(군번 등)으로 읽은 말은 직책으로 한 번 더 넣지 않는다(한 값은 한 칸, 2026-12-14 감사)
        items.append(_it("/subject/position", clean(text)))
    act_part = _act_part(text) if slot == "subject" and not case["acts"] else None
    if act_part:  # 인적사항과 함께 행위까지 말한 경우: 행위도 바로 반영하고 나중에 다시 묻지 않는다
        more, _c, follow, _f = _answer("acts", plan.Question("acts", ""), case, act_part, st, extractor)
        items += more
    return items, cands, follow, []


def _read_service_number(slot, q, case, text, st, extractor, said):
    items: list[dict] = []
    m = _SERVICE_NO.search(text)
    if m:
        items.append(_it("/subject/service_number", m.group(0)))
    return items, [], None, []


def _read_at_act(slot, q, case, text, st, extractor, said):
    items: list[dict] = []
    items += _at_act_items(case, text)
    return items, [], None, []


def _read_acts(slot, q, case, text, st, extractor, said):
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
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
        if any(plan.val(p["fields"], "alias") == alias for p in case["parties"]):
            continue
        rel = "피해자" if alias.startswith("피해자") else "목격자" if alias.startswith("목격자") else "기타"
        items += [_it(f"/parties/+{n}/alias", alias), _it(f"/parties/+{n}/relation", rel), _it(f"/parties/+{n}/linked_act_ids", act_keys)]
        rank = _RANK.search(next((c for c in clauses if alias in c), ""))
        if rank:
            items.append(_it(f"/parties/+{n}/known_context", _ranks.canonical(rank.group(1))))
    return items, cands, follow, []


def _read_specific(slot, q, case, text, st, extractor, said):
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    follow = None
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
    return items, [], follow, []


def _read_target(slot, q, case, text, st, extractor, said):
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    if slot == "target" and _reason_not_person(text):
        # 상대방을 물었는데 이유를 답한 경우('말을 안들어서 그랬대') — 상대방이 아니라 경위로 적는다(2026-12-04 사용자 지적)
        items.append(_it(_ap(aid, "circumstance"), clean(text)))
    elif slot == "target":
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
        if al and not any(plan.val(p["fields"], "alias") == al.group(0) for p in case["parties"]):
            rank = _RANK.search(text)
            items += [_it("/parties/+1/alias", al.group(0)), _it("/parties/+1/relation", "피해자" if al.group(1) == "피해자" else "목격자" if al.group(1) == "목격자" else "기타"),
                      _it("/parties/+1/linked_act_ids", [aid])]
            if rank:
                items.append(_it("/parties/+1/known_context", _ranks.canonical(rank.group(1))))
    return items, [], None, []


def _read_when(slot, q, case, text, st, extractor, said):
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    follow = None
    pend = st.get("pending") or {}
    md = plan.yearless_md(act["fields"]) if act else None
    if md and pend.get("need") != "year":  # 처음 함께 말한 다른 일: 월·일은 기록돼 있고 연도만 묻는 중
        pend = st["pending"] = {"need": "year", "act_id": aid, "text": md, "time": plan.val(act["fields"], "time_text")}
    elif not pend.get("need") and act and plan.needs_time(act["fields"]):  # 날짜는 있고 시각만 묻는 중
        pend = st["pending"] = {"need": "time", "act_id": aid}
    if pend.get("need") == "year":
        y = re.search(r"(?<!\d)(\d{4})(?!\d)|(?<!\d)(\d{2})\s*년", text)  # '10월 아니고 11월, 2025년' → 2025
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
        prev = plan.val(act["fields"], "date_exact") or plan.val(act["fields"], "date_start") if act else None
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
            if place and not plan.rec(act["fields"], "location"):
                items.append(_it(_ap(aid, "location"), place))
    return items, [], follow, []


def _read_count_only(slot, q, case, text, st, extractor, said):
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    follow = None
    items.append(_it(_ap(aid, "count_text"), _count(text)))  # 횟수만 말한 답은 장소가 아니다(아래 body_part 앞의 같은 처리 참고)
    follow = C.ASK.get(slot, "")
    return items, [], follow, []


def _read_location(slot, q, case, text, st, extractor, said):
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    if _short_no(text):  # '없어'를 장소 이름으로 적지 않는다(모르는 것으로, 2026-12-06 점검)
        items.append(_it(_ap(aid, "location"), None, "unknown"))
    else:
        items.append(_it(_ap(aid, "location"), clean(re.sub(r"^\s*장소\s*(?:은|는)\s*", "", text))))
    return items, [], None, []


def _read_circumstance(slot, q, case, text, st, extractor, said):
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    items.append(_it(_ap(aid, "circumstance"), clean(text)))
    cnt = re.search(r"(한|두|세|네|다섯|\d+)\s*(?:번|회)", text)
    if cnt:
        items.append(_it(_ap(aid, "count_text"), _count(cnt.group(0))))
        if items[0]["value"]:
            items[0]["value"] = clean(re.split(r"[.]\s*", text)[0])
    return items, [], None, []


def _read_count(slot, q, case, text, st, extractor, said):
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    follow = None
    if _COUNTISH.search(text):
        items.append(_it(_ap(aid, "count_text"), _count(text)))
    elif re.search(r"없|모르|몰라|모름|글쎄|확인\s*(?:안|못)", text):  # '없어'·'모르겠어요'는 모름(값으로 적지 않음)
        items.append(_it(_ap(aid, "count_text"), None, "unknown"))
    else:  # 횟수의 꼴이 없는 말('음', '네')은 횟수로 적지 않는다(2026-12-13 실측에서 찾음)
        follow = C.NOTHING + " " + C.ASK["count"]
    return items, [], follow, []


def _read_body_part(slot, q, case, text, st, extractor, said):
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    items.append(_it(_ap(aid, "body_part"), clean(re.sub(r"(?:을|를)\s*(?:때렸|맞았|쳤)\S*", "", text))))
    return items, [], None, []


def _read_bac(slot, q, case, text, st, extractor, said):
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    m = re.search(r"(\d+(?:\.\d+)?)\s*%?", text)
    if m:
        items.append(_it(_ap(aid, "bac"), m.group(1)))
    return items, [], None, []


def _read_vehicle(slot, q, case, text, st, extractor, said):
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    items.append(_it(_ap(aid, "means"), clean(text)))
    return items, [], None, []


def _read_force(slot, q, case, text, st, extractor, said):
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    items.append(_it(_ap(aid, "means"), re.sub(r"\s*(?:으로|로)(?:요)?$", "", clean(text)).strip() or clean(text)))
    return items, [], None, []


def _read_leave_time(slot, q, case, text, st, extractor, said):
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    follow = None
    ts = [t for t in (when.parse(x).time_text for x in re.split(r"부터|에서|~|-", text, maxsplit=1)) if t]
    if len(ts) == 2:
        items += [_it(_ap(aid, "leave_from"), ts[0]), _it(_ap(aid, "leave_to"), ts[1])]
    else:
        follow = C.ASK["leave_time"]
    return items, [], follow, []


def _read_distance(slot, q, case, text, st, extractor, said):
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    d = clean(re.sub(r"(?:쯤|정도|가량)", "", text)).strip()
    items.append(_it(_ap(aid, "distance"), d if "까지" in d or d.startswith("약") else f"약 {d}"))
    return items, [], None, []


def _read_classified(slot, q, case, text, st, extractor, said):
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    parts = [clean(p).strip() for p in re.split(r"\s*,\s*", text) if clean(p).strip()]
    grade = next((p for p in parts if "비밀" in p and re.search(r"\d\s*급|대외비", p)), None)
    rest = [p for p in parts if p != grade]
    items.append(_it(_ap(aid, "classified"), f"{rest[0]}({grade})" if grade and rest else (grade or clean(text))))
    return items, [], None, []


def _read_amount(slot, q, case, text, st, extractor, said):
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    m = re.search(r"\d[\d,]*\s*(?:만|천|백)?\s*원", text)
    items.append(_it(_ap(aid, "amount"), re.sub(r"(\d)\s*(만|천|백)?\s*원", lambda x: x.group(1) + (x.group(2) or "") + " 원", m.group(0)) if m else clean(text)))
    return items, [], None, []


def _read_document(slot, q, case, text, st, extractor, said):
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    items.append(_it(_ap(aid, "document"), clean(text)))
    return items, [], None, []


def _read_doc_author(slot, q, case, text, st, extractor, said):
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    items.append(_it(_ap(aid, "doc_author"), clean(text)))
    return items, [], None, []


def _read_doc_permission(slot, q, case, text, st, extractor, said):
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    items.append(_it(_ap(aid, "doc_permission"), "허락 없음" if _NEG.search(text) else clean(text)))
    return items, [], None, []


def _read_before_text(slot, q, case, text, st, extractor, said):
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    v = re.sub(r"\s*(?:으로|로)\s*(?:고쳤|바꿨|바꾸었|수정했|고쳐)\S*$", "", text.strip().rstrip(".!~ "))
    v = re.sub(r"\s*(?:이었|였|이에|예)?(?:어요|어|습니다|요)$", "", v).strip(" ‘’'\"")
    items.append(_it(_ap(aid, slot), v))
    return items, [], None, []


def _read_used_for(slot, q, case, text, st, extractor, said):
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    if _is_no(text):
        items.append(_it(_ap(aid, "used_for"), None, "explicitly_none"))
    else:
        items.append(_it(_ap(aid, "used_for"), clean(text)))
    return items, [], None, []


def _read_more_acts(slot, q, case, text, st, extractor, said):
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    bare = re.sub(r"[\s.!~,]+", "", text)
    if (_short_no(text) or re.fullmatch(r"(?:더\s*)?(?:없|없어|없어요|없습니다|없음|아니요|아뇨|아니|끝|그게\s*다|다\s*했)\S*", bare)
            or re.fullmatch(r"모름|모르겠\S*|몰라\S*", bare) or (len(bare) <= 12 and SH.undecided(text))):
        flags.append("more_acts_done")  # 더 없다 · 모르겠다(아는 것은 다 말함) → 징계번호로. 나중에 생기면 말로 더할 수 있다
    elif _SHORT_YES.fullmatch(text.strip()) or re.fullmatch(r"(?:네|예|응)?(?:더)?있(?:어|어요|습니다|음|다)", bare):
        follow = C.ASK["more_acts_which"]  # 있다고만 했으면 어떤 일인지 묻는다(같은 칸에서 다음 말을 새 일로 받음)
    elif not _tells_act(text):
        follow = C.ASK["more_acts_which"]  # '행정반'처럼 한 일이 없는 말은 새 일로 만들지 않고 어떤 일인지 묻는다(2026-12-14)
    else:  # 새 일을 말했으면 행위 질문과 같은 길로 새 항을 만든다(이후 그 일의 확인 질문을 거쳐 이 질문으로 돌아옴)
        more, _c, follow, fl = _answer("acts", plan.Question("acts", ""), case, text, st, extractor)
        items += more
        flags += fl
        if not any("/acts/+" in str(x.get("path", "")) for x in more) and not follow:
            follow = C.ASK["more_acts_which"]  # 새 일로 읽지 못했으면 같은 질문을 되풀이하지 않고 어떤 일인지 묻는다
    return items, [], follow, flags


def _read_number(slot, q, case, text, st, extractor, said):
    items: list[dict] = []
    nm = _OFFICIAL_NO.search(text)
    if nm:
        items.append(_it("/case/official_number", re.sub(r"\s+", "", nm.group(0))))
    elif re.search(r"아직|없|모르|미정|안\s*받|나중|미부여", text):
        items.append(_it("/case/official_number", None, "unknown"))
    elif re.search(r"\d", text) and len(clean(text)) <= _NUMBER_FREE_MAX:
        # 번호 꼴이 아니어도 숫자가 든 짧은 말은 그대로 받는다. 긴 문장·숫자 없는 말은 번호가 아니다(다른 칸 내용이 번호로 저장되던 것 방지, 2026-12-06)
        items.append(_it("/case/official_number", clean(text)[:50]))
    return items, [], None, []


def _read_notice(slot, q, case, text, st, extractor, said):
    items: list[dict] = []
    cands: list[Candidate] = []
    if _is_no(text):  # '통보는 받은 적 없어요' — 부정이면 후보를 쓰지 않는다
        items.append(_it("/case/investigation_notice", None, "explicitly_none"))
    else:
        cands = extractor(text, case, "s01_notice")
    return items, cands, None, []


def _read_proceed(slot, q, case, text, st, extractor, said):
    items: list[dict] = []
    # 전해 들은 말('진행한대요', '진행 안 한대요')도 읽는다: 부정·중지 꼴이면 진행하지 않음, 그 밖에 '진행·계속'을 말했으면 진행(2026-12-06)
    if re.search(r"진행\S*\s*(?:안|않|못)|진행하지\s*(?:않|말)|안\s*[하한할해]|하지\s*(?:않|말)|중지|중단|멈추|보류", text):
        items.append(_it("/case/proceed_decision", "not_proceed"))
    elif re.search(r"진행|계속", text) and not _is_unknown(text) and not I.likely_question(text):
        items.append(_it("/case/proceed_decision", "proceed"))
    w = when.parse(text)
    if w.dates:
        items.append(_it("/case/stop_decision_date", w.dates[0]))
    return items, [], None, []


def _read_stop_reason(slot, q, case, text, st, extractor, said):
    items: list[dict] = []
    items.append(_it("/case/stop_reason", clean(text)))
    return items, [], None, []


def _read_charge(slot, q, case, text, st, extractor, said):
    act = _act(case, q.act_id)
    items: list[dict] = []
    follow = None
    got, follow_c = _charge_items(case, act, text, st)
    items += got
    if follow_c:
        follow = follow_c  # 안내한 후보(가까운 공식 건명·낱말로 찾은 건명)는 _charge_items가 st["charge_near"]에 적는다
    elif got:
        st.pop("charge_near", None)
    return items, [], follow, []


def _read_victim_prefs(slot, q, case, text, st, extractor, said):
    items: list[dict] = []
    flags: list[str] = []
    v = next(p for p in case["parties"] if plan.val(p["fields"], "relation") == "피해자")
    got = _victim_pref_items(v, text)
    if got:
        flags.append("victim_prefs")
        items += got
    return items, [], None, flags


def _read_victim_request(slot, q, case, text, st, extractor, said):
    items: list[dict] = []
    flags: list[str] = []
    v = next(p for p in case["parties"] if plan.val(p["fields"], "relation") == "피해자")
    got = _victim_request_items(v, text, whole=True)
    if got:
        flags.append("victim_request")
        items += got
    elif EY.neg_end(text) or _short_no(text):
        flags.append("victim_request")  # '신청 안 했대요': 신청하지 않았다는 답이면 다시 묻지 않는다(이전 동작, 2026-12-07 감사)
    return items, [], None, flags


def _read_materials(slot, q, case, text, st, extractor, said):
    items: list[dict] = []
    flags: list[str] = []
    # 짧은 부정이라도 자료를 말했으면 자료다('진술서밖에 없습니다' — 'X 말고는 없다'의 X)
    if _short_no(text) and not EY.material_tidy(text):
        flags.append("materials")
    else:
        # 말머리('증거요지에는')·끝 서술어('넣으려고요', '하나만 올릴 예정입니다')는 자료 이름이 아니다(2026-12-07)
        # 서류 낱말이 없고 서술어로 끝나는 문장('그리고 사건번호 2026-52로 부여받았어요')·고쳐 달라는 문장은 자료 목록이 아니다.
        # 자료를 말한 문장이 하나도 없으면 저장하지 않고 다시 묻는다(못 읽은 말은 저장하지 않는다, 2026-12-07 감사)
        sents = SH.sentences(text)
        kept = sents if st.get("as_answer") else [x for x in sents if not _not_material_sentence(x)]
        if sents and not kept and all(_material_asks(x) for x in sents):
            st["asked_shape"] = True  # 묻는 꼴뿐인 말: 저장하지 않고 답으로 적을지 되묻는다(2026-12-10 D4)
        src = EY.material_tidy(" ".join(kept)) if kept else None
        if src == "":
            flags.append("materials")  # 모든 마디가 '아직 못 받았다·없다': 받은 자료가 아직 없다는 답
        elif src:
            flags.append("materials")
            for i, (n, d) in enumerate(_share_head(material_entries(src)), start=1):
                items.append(_it(f"/materials/+{i}/name", n))
                if d:
                    items.append(_it(f"/materials/+{i}/made_date", d))
    return items, [], None, flags


def _read_material_dates(slot, q, case, text, st, extractor, said):
    items: list[dict] = []
    flags: list[str] = []
    if _is_unknown(text) or _short_no(text):
        flags.append("material_dates")
    else:
        und = plan.undated_statements(case)
        others = [m for m in case["materials"] if m not in und and not plan.rec(m["fields"], "made_date")]
        prev = st.get("material_yearless")
        year = when.bare_year(text) if prev and not X.find_dates(text, known_only=False) else None
        if year:  # 연도를 되물은 뒤 연도만 답함('26'·'2026년이요') → 앞서 말한 월·일에 붙여 읽는다(2026-12-11 사용자 요청)
            text = f"{year}년 {prev}"
        got, yearless = _material_date_items(und, text, others)
        items += got
        if yearless and not got:
            flags.append("material_year")
            st["material_yearless"] = text  # 다음 답이 연도만이면 이 말의 월·일과 합친다
        elif got:
            st.pop("material_yearless", None)
    return items, [], None, flags


def _read_change(slot, q, case, text, st, extractor, said):
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    items, follow = _change_items(case, text, st, flags)
    return items, [], follow, flags


def _read_more_times(slot, q, case, text, st, extractor, said):
    items: list[dict] = []
    flags: list[str] = []
    flags.append("more_times_done")
    aid2 = st.get("more_times_act")
    a2 = _act(case, aid2)
    w = when.parse("2000년 1월 1일 " + text)
    if a2 and w.time_text and w.time_text != "시간불상":
        first = (plan.val(a2["fields"], "time_text") or "").split(" ·")[0]
        items.append(_it(_ap(aid2, "time_text"), f"{first} · 그 외 {w.time_text}"))
    return items, [], None, flags


def _read_duty(slot, q, case, text, st, extractor, said):
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    quotes = re.findall(r"[‘'“\"]([^’'”\"]{6,})[’'”\"]", text)
    todo = [a for a in case["acts"] if not plan.rec(a["fields"], "duty_basis")]
    if len(quotes) >= 2 and len(todo) >= 2:
        flags.append("duty_all")
        for a, qt in zip(todo, quotes):
            items.append(_it(_ap(a["id"], "duty_basis"), qt.strip()))
    elif _BARE_NUMBER.fullmatch(text):
        follow = C.DUTY_NO_OPTIONS  # 고를 추천 조항이 없는데 번호만 말하면 '1'을 의무 근거로 적지 않는다(2026-12-06 점검)
    else:
        items.append(_it(_ap(aid, "duty_basis"), (quotes[0] if quotes else clean(text)).strip()))
    return items, [], follow, flags


def _read_decision(slot, q, case, text, st, extractor, said):
    items: list[dict] = []
    # 담당자 건의(사용자 결정 2026-12-02): 징계의결요구 / 징계의결불요구 / 징계의결불요구(서면경고).
    # 징계권자의 결정은 묻지 않는다(출력한 보고서의 '징계권자의 조치'란에 징계권자가 직접 적음).
    warn = re.search(r"서면\s*경고|경고장|경고(?:로|만|를|도|\))", text)
    # '요구는 하지 않을게요'·'요구까지는 안 하려고요'처럼 '요구' 뒤에 조사가 끼어도 부정이면 불요구(2026-12-06)
    if re.search(r"필요\s*없|불\s*요구|요구\s*(?:까지)?(?:는|를|도)?\s*(?:하지\s*(?:않|말|못)|안\s*하|않)|안\s*하(?:기로|고|겠)|하지\s*않기로", text) or warn:
        items.append(_it("/case/referral_decision", "not_required"))
        neg_warn = re.search(r"경고\S*\s*(?:없이|는\s*(?:안|없|하지)|안|하지\s*않|말고)", text)
        items.append(_it("/case/warning_planned", "yes" if warn and not neg_warn else "no"))  # 세 가지 중 '불요구'만 고르면 경고 없음
    elif re.search(r"요구|넘기기로|올리기로", text):
        items.append(_it("/case/referral_decision", "request"))
    return items, [], None, []


def _read_violation(slot, q, case, text, st, extractor, said):
    cf = case["case_fields"]
    items: list[dict] = []
    # 한 번 받은 답은 '고쳐 달라'는 말이 없으면 지우지 않는다(2026-12-06 사용자 점검: '성폭력' 뒤 남은 질문에 '없어요' →
    # 비위 유형이 빈 값으로 돌아가던 오류). 뒤 답의 '없다'는 '앞 답 말고는 없다'로 읽고, 새 유형은 앞 답에 더한다.
    fix = bool(_VIOLATION_FIX.search(text))
    had_types = plan.rec(cf, "violation_types") and not fix
    old_types = list(plan.val(cf, "violation_types") or []) if had_types else []
    types = _violation_types(text)
    # 형사처벌·변상은 그 낱말이 나온 마디의 끝맺음으로 읽는다(2026-12-07): '유형 없고 … 합의금 물어준 건 있어요'를 '없음'으로,
    # '형사처벌·변상 둘 다 아직 확인 전이라 모릅니다'를 답 전체로 저장하던 결함
    status, type_part, type_unknown = EY.crime_status(text, _VT_WORD)
    # 유형을 '…로 볼지', '해당 여부'처럼 열린 물음으로 말하고 모른다고 하면 유형도 모름
    types_unknown = not had_types and ((type_unknown and not types) or (status == "<unknown>" and bool(_OPEN_TYPE.search(type_part))))
    if types_unknown:
        items.append(_it("/case/violation_types", None, "unknown"))
    elif not had_types:
        items.append(_it("/case/violation_types", types))
    elif [t for t in types if t not in old_types]:
        items.append(_it("/case/violation_types", old_types + [t for t in types if t not in old_types]))
    had_crim = plan.rec(cf, "criminal_status") and not fix
    old_crim = plan.val(cf, "criminal_status") if had_crim else None
    crim = None
    if status == "<unknown>":
        if not had_crim:
            items.append(_it("/case/criminal_status", None, "unknown"))
    elif status:
        crim = "없음" if status == "없음" else formal(status)
    elif _NO.search(text) and not had_crim:
        crim = "없음"
    if crim and not (had_crim and (crim == "없음" or crim == old_crim)):
        items.append(_it("/case/criminal_status", crim if not had_crim or old_crim == "없음" else f"{old_crim} {crim}"))
    return items, [], None, []


def _read_execution(slot, q, case, text, st, extractor, said):
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    # 이미 끝난 일('교육은 이미 했어요')은 앞으로의 집행에 지장이 될 '예정된' 사정이 아니다: 그 마디는 빼고 읽는다(2026-12-07 감사)
    # 다가올 일을 가리키는 말('전역 신청을 이미 했어요', '…부터', '예정')이 있는 마디는 끝난 일로 보지 않는다
    left = [c for c in SH.clauses(text) if not SH.completed(c) or re.search(r"예정|신청|부터|까지|곧|앞으로|다음\s*(?:주|달)", c)]
    if not left:
        return items, cands, follow, flags
    text = " ".join(left) if len(left) < len(SH.clauses(text)) else text
    # 사정을 말한 마디가 없고 모든 마디가 '없다'로 끝나면 지장 없음('예정된 휴가나 파견 없이 문제없습니다', 2026-12-07)
    if not EY.excepts(text) and (  # '○○ 말고는 없다'는 ○○이 사정이다
            _short_no(text) or (_is_no(text) and not re.search(r"\d|휴가|전역|파견|교육|입원|출장|훈련", text)) or EY.execution_clear(text)):
        items.append(_it("/case/execution_check", "ok"))
    else:
        items.append(_it("/case/execution_check", "issue"))
        items.append(_it("/case/leave_note" if "휴가" in text and not re.search(r"전역|파견|교육|입원|출장|훈련", text) else "/case/schedule_note", formal(text)))
    return items, cands, follow, flags


def _read_confirm_snapshot(slot, q, case, text, st, extractor, said):
    flags: list[str] = []
    flags.append("confirm_snapshot")
    # '확정하지 말아 주세요'는 확정 아님. '확정'이라고 말했으면 다른 부정어('다른 내용은 없어요')가 섞여도 확정한다(2026-12-03 사용자 점검)
    if _SNAP_NO.search(text) or (_is_no(text) and "확정" not in text and not _YES.search(text)):
        pass
    elif "확정" in text or _YES.search(text):
        st["do_snapshot"] = True
    return [], [], None, flags


def _read_not_required_reason(slot, q, case, text, st, extractor, said):
    items: list[dict] = []
    if not SH.trails_off(text):  # 말끝을 흐린 혼잣말('이유라..')은 사유가 아니다(2026-12-10 D4)
        items.append(_it("/case/not_required_reason", formal(text)))
    return items, [], None, []


def _read_warning(slot, q, case, text, st, extractor, said):
    items: list[dict] = []
    items.append(_it("/case/warning_planned", "no" if _is_no(text) else "yes"))
    return items, [], None, []


def _read_authority_referral(slot, q, case, text, st, extractor, said):
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    got = authority_choice(text)
    if got == "unknown":
        items.append(_it("/case/authority_referral", None, "unknown"))
        flags.append("authority_pending")
    elif got:
        items.append(_it("/case/authority_referral", got))
        # '서면경고 후 철회하기로 했어요'처럼 철회까지 말했으면 서면경고 철회도 함께 적는다(2026-12-14 사용자 지적).
        # 결정일은 7단계에서 묻는다(짐작하지 않음).
        if got == "warning" and re.search(r"철회|취소", text):
            items.append(_it("/case/warning_decision", "withdraw"))
    else:
        follow = C.ASK["authority_referral"]
    return items, [], follow, flags


def _read_subject_duty(slot, q, case, text, st, extractor, said):
    items: list[dict] = []
    items.append(_it("/case/subject_duty", clean(text)))
    return items, [], None, []


def _read_future_attitude(slot, q, case, text, st, extractor, said):
    items: list[dict] = []
    items.append(_it("/case/future_attitude", None, "explicitly_none") if _short_no(text) else _it("/case/future_attitude", formal(text)))
    return items, [], None, []


# 칸 → 그 칸의 답을 읽는 함수(1~4단계). 질문을 더하면 읽기 함수를 만들고 여기에 한 줄을 넣는다.
_READERS = {
    "subject": _read_subject,
    "position": _read_subject,
    "correction": _read_subject,
    "service_number": _read_service_number,
    "at_act": _read_at_act,
    "acts": _read_acts,
    "specific": _read_specific,
    "target": _read_target,
    "when": _read_when,
    "location": _read_location,
    "circumstance": _read_circumstance,
    "count": _read_count,
    "body_part": _read_body_part,
    "bac": _read_bac,
    "vehicle": _read_vehicle,
    "device": _read_vehicle,
    "gamble_kind": _read_vehicle,
    "force": _read_force,
    "leave_time": _read_leave_time,
    "distance": _read_distance,
    "classified": _read_classified,
    "amount": _read_amount,
    "document": _read_document,
    "doc_author": _read_doc_author,
    "doc_permission": _read_doc_permission,
    "before_text": _read_before_text,
    "after_text": _read_before_text,
    "used_for": _read_used_for,
    "more_acts": _read_more_acts,
    "number": _read_number,
    "notice": _read_notice,
    "proceed": _read_proceed,
    "stop_reason": _read_stop_reason,
    "charge": _read_charge,
    "victim_prefs": _read_victim_prefs,
    "victim_request": _read_victim_request,
    "materials": _read_materials,
    "material_dates": _read_material_dates,
    "change": _read_change,
    "more_times": _read_more_times,
    "duty": _read_duty,
    "decision": _read_decision,
    "violation": _read_violation,
    "execution": _read_execution,
    "confirm_snapshot": _read_confirm_snapshot,
    "not_required_reason": _read_not_required_reason,
    "warning": _read_warning,
    "authority_referral": _read_authority_referral,
    "subject_duty": _read_subject_duty,
    "future_attitude": _read_future_attitude,
}


def _answer(slot: str, q: plan.Question, case: dict, text: str, st: dict, extractor: Extractor):
    """반환: (규칙 값 items, AI 후보 cands, 되물을 질문 text|None, 단계 상태 flags 추가)"""
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    if _FILLER.match((text or "").strip()) and slot not in ("which_act", "confirm_answer", "confirm_place"):
        # 군말만 한 답('음', '어…', '글쎄요')은 어느 칸에도 값으로 적지 않는다(2026-12-13 실측: '음'이 경위·횟수로 저장됨)
        return items, cands, C.NOTHING + " " + (q.text or C.ASK.get(slot, "")), flags
    # 말머리 군말('음 …', '어 그러니까 …')은 값이 아니다: 뒤에 내용이 있으면 떼고 읽는다(2026-12-14 감사: '음 항고 기간이 …'을
    # 딴말로 보아 버림, '어 그러니까 후임한테 …'가 혐의사실 문장에 남음). 군말 낱말은 위 _FILLER와 같은 감탄·망설임 소리만.
    said, text = text, strip_filler(text)
    if text != said:  # AI·규칙 추출 후보의 위치(source_start)는 원래 말 기준으로 검증되므로 추출기에는 원래 말을 준다
        _base_ex = extractor

        def extractor(t, c, spec, _b=_base_ex, _s=said, _t=text):  # noqa: E306
            return _b(_s if t == _t else t, c, spec)
    if slot in late.SLOTS and SH.muses(_bare(text)):
        # 5~10단계: 기억을 더듬는 혼잣말('어디로 보내더라… 지난번엔 어디였지')은 칸 규칙으로 읽지 않는다 — 읽은 것 없음으로 넘겨
        # AI 자리 고르기(딴말이면 저장 없이 기다림)·그 말을 짚는 되묻기가 받는다(2026-12-14 세트 8 개발)
        return items, cands, None, flags
    if slot in late.SLOTS:  # 5~10단계(계획 6)
        return late.answer(slot, q, case, text, st)
    if slot in ("acts", "when", "specific", "leave_time", "circumstance"):
        text = when.spoken_to_digits(text)  # '오후 두시에' → '오후 2시에'(시각으로 읽고 행위 문장에서는 뺀다, 2026-12-05)
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    if slot in _NOT_A_COUNT and aid and _ONLY_COUNT.fullmatch(text.strip()):
        return _read_count_only(slot, q, case, text, st, extractor, said)
    read = _READERS.get(slot)
    return read(slot, q, case, text, st, extractor, said) if read else (items, cands, follow, flags)


_DOC = r"(?:진술서|자술서|확인서|경위서|진술조서)"


_SUR = "[" + "".join(sorted(plan._SURNAMES)) + "]"


_BARE_NAME = _SUR + r"[가-힣]{2}"  # 직함 없이 이름만('이서현'). 흔한 3글자 이름만 사람으로 본다.


_PERSON_ONLY = re.compile(r"^(?:[가-힣]{2,4}\s?(?:" + plan._TITLE_ALT + r")|(?:" + plan._TITLE_ALT
                          + r")\s?[가-힣]{2,4}|(?:피해자|목격자|참고인|관련자)\s?[A-Z갑을병정]|" + _BARE_NAME + r")$")


_PERSON_TOKEN = (r"(?:(?:" + plan._TITLE_ALT + r")\s?)?" + _SUR + r"[가-힣]{1,3}?(?:\s?(?:" + plan._TITLE_ALT + r"))?")


_COUNT_WORD = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6}


_TRAIL_COUNT = re.compile(r"\s*(총\s*|모두\s*)?(\d+|" + "|".join(_COUNT_WORD) + r")\s*(?:개|건|가지|종)\s*(?:이에요|예요|입니다|이요|요|임)?\s*[.!]?\s*$")


def _josa_ok(syl: str, j: str) -> bool:
    """'과'는 받침 뒤, '와'는 받침 없는 말 뒤에 오는 이음말이다('인사과 이지현'의 '과'는 이음말이 아님)."""
    if j == "하고":
        return True
    has = (ord(syl) - 0xAC00) % 28 != 0
    return (j == "과") == has


_DOC_END = EY.DOC_END


# 'A와 …한 B'가 한 자료인 것은 꾸미는 서술어가 '와/과' 말을 받는 것일 때뿐이다(서로 견주거나 주고받는 뜻의 서술어 — 국어 문법의
# 대칭 서술어: '출입 기록과 일치하는 CCTV 영상', '군사경찰서와 주고받은 공문'). 그 밖의 서술어('촬영한·받은·출력한')는 뒤 낱말만
# 꾸미므로 A와 B는 두 자료다(2026-12-07 감사 → 3차 점검에서 좁힘: 모든 관형형을 한 자료로 묶어 '진술서와 촬영한 영상'이 한 자료가 됐다)
_COMIT = (r"(?:(?:일치|부합|합치|상응|대응|관련|연관|연계|대조|비교|대비|동일|유사|상반|배치|모순|중복)(?:하는|한|된|되는|하던|되던|해\s*본|시킨)"
          r"|똑?같은|비슷한|주고받[은는던]|맞[는춘]|맞춰\s*본|겹[친치]는?|어긋[난나]는?|엇갈[린리]는?)")


# 서술어 앞의 '서로'와 주어 한 낱말('내용이 겹치는', '시각이 일치하는')까지 본다
_NOT_ADNOMINAL = r"(?!(?:서로\s+)?(?:[가-힣]+(?:이|가)\s+)?(?:서로\s+)?" + _COMIT + r"\s+[가-힣A-Za-z])"


def _join_ok(syl: str, j: str) -> bool:
    """이음 조사가 앞 글자 받침에 맞는가('과'·'이랑'은 받침 뒤, '와'·'랑'은 받침 없는 말 뒤; '하고'는 어디든)."""
    if j == "하고":
        return True
    if not ("가" <= syl <= "힣"):
        return j in ("랑", "와", "이랑", "과")
    has = (ord(syl) - 0xAC00) % 28 != 0
    return has if j in ("과", "이랑") else not has


_PRED_END = re.compile(r"(?:[았었였했됐겠]|받았|드렸|왔|났)(?:어요?|어|습니다|다|네요?|죠|지요|대요|래요|고요?|답니다)\s*[.!~]?\s*$"
                       r"|(?:합니다|됩니다|입니다만|이었어요|였어요)\s*[.!~]?\s*$")


def _material_asks(sent: str) -> bool:
    """자료 목록 칸에서 묻는 말인가: 물음 끝맺음, 또는 확인을 구하는 끝맺음 + 조건 뒤 제 주어·가능·허용(2026-12-10 D4)."""
    n = SH.norm(sent).strip()
    return bool(_MATERIAL_ASK.search(n) or (_MATERIAL_SEEK.search(n) and _MATERIAL_SEEK_ABOUT.search(n)))


def _not_material_sentence(sent: str) -> bool:
    """자료 목록 답 속 문장 가운데 자료를 말하지 않은 문장인가: 서류·증거 낱말이 없고(끝이 '…서·…록·…영상' 등인 낱말 없음)
    정리한 뒤에도 서술어(지난 일·사정)로 끝난다('사건번호 2026-52로 부여받았어요'). 자료 이름은 명사구라 서술어로 끝나지 않는다."""
    if _CHANGE_REQ.search(SH.norm(sent)):
        return True  # '피해자 A의 진술서는 진술조서로 바꿔 주세요': 고쳐 달라는 말이다(자료 이름이 아님, 2026-12-07 감사)
    if _material_asks(sent):
        return True  # 확인을 구하거나 묻는 끝맺음('…넣으면 실명이 나가는 건 아니죠', '…넣어야 하나요?'): 자료 이름이 아니다(2026-12-10 D4)
    t = EY.material_strip(sent) or sent   # 받았다·넣겠다는 서술어만 뗀 글(그 밖의 서술어가 남으면 자료를 말한 문장이 아니다)
    if re.search(_DOC, t) or re.search(r"[가-힣A-Za-z]" + _DOC_END + r"(?:을|를|은|는|이|가|도|만|와|과|랑|이랑|하고|의)?(?![가-힣])", t):
        return False
    # 지난 일·사정의 서술어, 짐작하는 끝맺음('…잘못 고른 것 같아요'), 하겠다는 끝맺음('다시 볼게요': 받침 ㄹ 음절 + 게요·래요)
    return bool(_PRED_END.search(t)) or SH.hedged(t) or _will_end(t)


_MATERIAL_ASK = re.compile(r"(?:[?？]|나요|까요|는지요?|(?:는|은|인|던|된|한|건)가요|니까)[\s.!~…]*$")


# 확인을 구하는 끝맺음은 목록을 내밀며 맞는지 묻는 말('진술서, 계좌 내역 이 정도 넣으면 되겠죠')일 수 있다 — 조건 뒤 마디에 제 주어가 있거나
# ('…넣으면 피해자 실명이 그대로 나가는 건 아니죠') 가능·허용을 물을 때('…쓸 수 있는 거죠')만 자료 목록이 아니다
_MATERIAL_SEEK = re.compile(SH.SEEK + r"[\s.!~…]*$")


_MATERIAL_SEEK_ABOUT = re.compile(r"(?:면|으면)\s+(?:\S+\s+)*?\S+[이가]\s|수\s*있|(?:해|어|아|여)도\s")


_WILL_TAIL = re.compile(r"([가-힣])(?:게요?|께요?|래요?)[\s.!~…]*$")


def _will_end(text: str) -> bool:
    """'…ㄹ게요·…ㄹ래요'로 끝나는가(하겠다는 말). 낱말 목록이 아니라 받침으로 본다."""
    m = _WILL_TAIL.search(text.strip())
    return bool(m) and (ord(m.group(1)) - 0xAC00) % 28 == 8


def _adnominal(word: str) -> bool:
    """꾸미는 꼴로 끝난 낱말인가: 끝 글자 받침이 ㄴ('작성한·받은·쓴·보낸·제출된') 또는 '는·던'."""
    c = word[-1]
    return c in "는던" or ("가" <= c <= "힣" and (ord(c) - 0xAC00) % 28 == 4)


def material_entries(text: str, _count: bool = True) -> list[tuple[str, str | None]]:
    """확보 자료 답 → [(자료 명칭, 작성일 ISO|None)].
    '강한솔 소령, 한정훈 주무관의 진술서' → 사람마다 '… 진술서'로 나눈다(2026-12-03 사용자 점검).
    작성일은 연도까지 있는 날짜만 받는다(연도를 추정하지 않음)."""
    # 끝에 붙인 합계('A랑 B 두 개요', '… 총 2건입니다')는 자료 이름이 아니다. 합계인지는 나눈 자료 수와 맞는지로 본다
    # ('진술서 3건'처럼 한 자료의 건수를 말한 것은 이름에 그대로 둔다, 2026-12-06).
    tc = _TRAIL_COUNT.search(text.strip()) if _count else None
    if tc:
        n = int(tc.group(2)) if tc.group(2).isdigit() else _COUNT_WORD[tc.group(2)]
        got = material_entries(text.strip()[:tc.start()], _count=False)
        if got and (tc.group(1) or (n >= 2 and len(got) == n)):
            return got
    body = re.sub(r"\s*(?:이|가)?\s*(?:있어요|있습니다|있음|있고요|있어|이요|요)\s*[.!]?\s*$", "", text.strip())
    # 번호 목록('1. 피해자 A 진술서 2. 목격자 진술서'): 1부터 차례로 붙인 번호 표시는 자료를 나누는 말이다(날짜 '2026. 12. 1.'의
    # 점과 가르려고 1, 2, 3 … 차례이고 앞이 글 머리·빈칸일 때만, 2026-12-14 세트 8 개발)
    marks = list(re.finditer(r"(?:^|(?<=\s))(\d{1,2})[.)]\s+(?=[가-힣A-Za-z])", body))
    if len(marks) >= 2 and [int(m.group(1)) for m in marks] == list(range(1, len(marks) + 1)) and marks[0].start() == 0:
        body = ", ".join(body[m.end(): (marks[i + 1].start() if i + 1 < len(marks) else len(body))].strip(" ,")
                         for i, m in enumerate(marks))
    # 서류 이름 뒤의 이음말('진술서랑 …', '진술서와 …', '진술서하고 …')은 자료를 나누는 말이다
    body = re.sub(r"(" + _DOC + r")(?:이랑|랑|과|와|하고)\s+" + _NOT_ADNOMINAL, r"\1, ", body)
    # 그 밖의 서류·증거 이름(끝이 '…서·…록·…본·…일지·…영상·…사진·…자료'인 낱말) 뒤의 이음말도 자료를 나눈다
    # ('수사개시통보서랑 …', '근무일지와 …', '캡처본이랑 …', 2026-12-07). 이음말은 받침에 맞을 때만(과/와, 이랑/랑).
    body = re.sub(r"(?<![가-힣A-Za-z])([가-힣A-Za-z]*" + _DOC_END + r")(이랑|랑|과|와|하고)\s+" + _NOT_ADNOMINAL,
                  lambda m: m.group(1) + (", " if _join_ok(m.group(1)[-1], m.group(2)) else m.group(2) + " "), body)
    body = re.sub(r"(?<=[" + "".join(sorted({t[-1] for t in plan._TITLES})) + r")>〉》])\s*(?:과|와|하고)\s+" + _NOT_ADNOMINAL, ", ", body)
    # '이서현과 이지현의 진술서' — 직함 없는 이름끼리 이은 말도 사람마다 나눈다(2026-12-04 사용자 점검).
    body = re.sub(r"(?<![가-힣])(" + _PERSON_TOKEN + r")(과|와|하고)\s+" + _NOT_ADNOMINAL + r"(?=" + _PERSON_TOKEN + r"(?:\s|의|,|$))",
                  lambda m: m.group(1) + (", " if _josa_ok(m.group(1)[-1], m.group(2)) else m.group(2) + " "), body)
    body = re.sub(r"([가-힣])(과|와|하고)\s+(?=" + _PERSON_TOKEN + r"\s?의?\s?" + _DOC + r")",
                  lambda m: m.group(1) + (", " if _josa_ok(m.group(1), m.group(2)) else m.group(2) + " "), body)
    segs = [x for x in re.split(r",|·|\s그리고\s|\s및\s", body) if x.strip()]
    out: list[tuple[str, str | None]] = []
    for seg in segs:
        date = None
        seg0 = seg
        last_end = None
        for h in X.find_dates(seg, known_only=False):
            if h.value:
                date = h.value
            seg = seg[:h.start] + " " * (h.end - h.start) + seg[h.end:]
            last_end = h.end
        if last_end is not None:
            # 날짜 바로 뒤에서 서류를 꾸미는 말('2026. 12. 1. 작성한 진술서', '…에 발급받은 …')은 이름이 아니다: 낱말째 뗀다.
            # 꾸미는 꼴(끝 글자 받침 ㄴ·'는·던')이고 뒤에 이름이 이어질 때만, 사람 이름 꼴('이서현')이면 남긴다(2026-12-14).
            mm = re.match(r"(\s*(?:에\s+|에(?=[가-힣]))?)([가-힣]+)(?=\s+\S)", seg[last_end:])
            if mm and _adnominal(mm.group(2)) and not re.fullmatch(_BARE_NAME, mm.group(2)):
                a0 = last_end + mm.start(1)
                seg = seg[:a0] + " " * (mm.end(2) - mm.start(1)) + seg[last_end + mm.end(2):]
        seg = re.sub(r"(?<![가-힣])작성(?:일)?(?![가-힣])|에\s*(?:쓴|작성한|받은)", " ", seg)
        seg = re.sub(r"\(\s*\)", " ", seg)  # 날짜·'작성'을 뗀 뒤 빈 괄호('진술서(2026. 12. 1. 작성)')
        if date is not None or seg != seg0:
            # 날짜를 떼고 남은 조사('진술서는 12월 2일에' → '진술서는  에')는 이름이 아니다
            seg = re.sub(r"(?<=\s)(?:에|자|자로|부로)(?=\s|$)", " ", seg).rstrip()
            if EY._josa_fits(seg.split()[-1] if seg.split() else ""):  # noqa: SLF001
                seg = seg[:-1]
        name = clean(re.sub(r"\s+", " ", seg))
        # 쉼표 앞에 남은 이음말('진술서하고요, 그리고 녹취 파일이요'의 '하고')은 이름이 아니다(받침에 맞는 이음 조사일 때만)
        jm = re.search(r"([가-힣A-Za-z]" + _DOC_END + r")(이랑|랑|과|와|하고)(?:요)?$", name)
        if jm and _join_ok(jm.group(1)[-1], jm.group(2)):
            name = name[: jm.end(1)]
        # '한정훈 주무관의 진술서' → '한정훈 주무관 진술서'. 직함 없는 이름은 '이서현의 진술서'로(2026-12-04 사용자 예시).
        name = re.sub(r"\s*의\s*(" + _DOC + r")$", r" \1", name)
        name = re.sub(r"^(" + _BARE_NAME + r") (" + _DOC + r")$", r"\1의 \2", name)
        if name:
            out.append((name, date))
    # 마지막 자료의 서류 이름을 앞의 '사람만 적은' 자료에 나눠 붙인다.
    if out:
        m = re.search(r"\s(" + _DOC + r")$", out[-1][0])
        if m:
            doc = m.group(1)
            # 서류 이름('경위서' — 성씨 글자로 시작해도)은 사람이 아니다: 뒤 서류 이름을 붙이지 않는다
            out = [((n + ("의 " if re.fullmatch(_BARE_NAME, n) else " ") + doc) if _PERSON_ONLY.match(n) and not re.fullmatch(_DOC, n) else n, d)
                   for n, d in out]
    # 같은 이름을 두 번 말한 것('진술서랑 확인서인데 확인서는 서명이 없어요')은 한 자료다(날짜는 말한 쪽 것)
    seen: dict[str, str | None] = {}
    for n, d in out:
        seen[n] = seen.get(n) or d
    return list(seen.items())


_ALL_SAME = re.compile(r"모두|둘\s*다|셋\s*다|전부|다\s*같|같은\s*날|동일|각각|(?<![가-힣])다(?=\s|$)")


def _material_date_items(undated: list[dict], text: str, others: list[dict] | None = None) -> tuple[list[dict], bool]:
    """'강한솔 소령은 2026년 11월 5일, 한정훈 주무관은 2026년 11월 6일' → 이름이 앞에 나온 자료에, 없으면 순서대로.
    others: 묻지 않은 자료(진술서가 아닌 자료, 작성일 없음) — 날짜 바로 앞에 그 자료 이름을 그대로 말했을 때만 넣는다
    ('계좌 거래 내역은 2026년 11월 10일에 발급받은 거예요', 2026-12-07)."""
    hits = X.find_dates(text, known_only=False)
    yearless = any(h.value is None for h in hits)
    items, used, prev = [], set(), 0
    for h in hits:
        if not h.value:
            prev = h.end
            continue
        before = text[prev:h.start]
        prev = h.end
        named = []
        for m in undated:
            who = re.sub(r"(?:의)?\s*" + _DOC + r"$", "", plan.val(m["fields"], "name") or "")
            if m["id"] not in used and who and (who in before or who.split()[0] in before):
                named.append(m)
        if not named and others:
            named = [m for m in others if m["id"] not in used and (plan.val(m["fields"], "name") or "\0") in before][:1]
        if len(hits) == 1 and _ALL_SAME.search(text):
            # '손희진, 정민영 모두 2026. 12. 2.'·'둘 다 같은 날' — 날짜 하나를 말한 모든 자료에(없으면 남은 진술서 모두에)(2026-12-05 사용자 점검)
            named = named if len(named) >= 2 else [m for m in undated if m["id"] not in used]
        elif not named:
            first = next((m for m in undated if m["id"] not in used), None)
            named = [first] if first else []
        elif len(hits) > 1:
            named = named[:1]  # 날짜가 여럿이면 날짜마다 앞에 나온 이름 하나씩
        if not named:
            break
        for target in named:
            used.add(target["id"])
            items.append(_it(f"/materials/{target['id']}/made_date", h.value))
    return items, yearless


# 횟수 답의 꼴: 숫자, 수 + 번·회·차례, 여러·수차례·매일·자주·계속·반복 등(낱말 목록이 아니라 '횟수를 말하는 꼴')
# 횟수만으로 된 답('한 번이요'·'세 차례'·'3회요'): 부위·장소·수단 칸에 넣지 않는다(2026-12-14)
_ONLY_COUNT = re.compile(r"(?:총\s*|모두\s*)?(?:\d+|한|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s*(?:번|회|차례|대)(?:\s*(?:이요|요|입니다|이에요|예요|정도요?|쯤이요?))?[.!~]*")


def _tells_act(text: str) -> bool:
    """새 일을 말한 꼴인가: 서술어(지난 일 받침 ㅆ·'…함/음/다/요'로 끝나는 낱말)가 있거나, 낱말이 셋 이상이고 맨 명사 하나가 아님.
    '행정반'·'생활관이요'처럼 이름 하나뿐인 말은 아니다(그런 말은 어떤 일인지 다시 묻는다)."""
    words = re.sub(r"[.!~,?]+", " ", text).split()
    if any(re.search(r"[" + _PAST_SYL + r"]|(?:함|음|했|하였|한다|했다|다)$", w) for w in words):
        return True
    words = [w for w in words if not re.fullmatch(r"(?:이요|요|입니다|이에요|예요)", w)]
    return len(words) >= 3


_NOT_A_COUNT = ("location", "body_part", "force", "vehicle", "device", "gamble_kind")


_COUNTISH = re.compile(r"\d|(?:한|두|세|네|다섯|여섯|일곱|여덟|아홉|열|몇|여러|수)\s*(?:번|회|차례)|여러|수\s*차례|수회|"
                       r"매\s*(?:일|번|주|달|회)|자주|계속|반복|번번|날마다|그때마다|처음|한\s*번|단\s*한")


_VT = {"sexual_violence": r"성폭력", "harassment": r"성희롱|성매매", "drunk_driving": r"음주\s*운전|음주\s*측정",
       "neglect": r"직무\s*태만|부작위", "abuse_of_power": r"갑질|부당한\s*행위", "coverup": r"은폐", "hiring": r"채용",
       "solicitation": r"부정\s*청탁", "secret_misuse": r"비밀|미공개", "property_registration": r"재산\s*등록"}


_VT_WORD = re.compile("|".join(_VT.values()) + r"|해당|유형")  # 확인서 답에서 유형을 말한 앞머리를 가리는 낱말


_OPEN_TYPE = re.compile(r"(?:볼|일|할|될|인|던)지(?![가-힣])|여부")    # 유형을 열린 물음으로 말한 꼴('성폭력으로 볼지', '해당 여부')


_VIOLATION_FIX = re.compile(r"바꿔|고쳐|고칠|수정|정정|아니라|아니고|잘못|빼\s*(?:줘|주세요)|지워|삭제|취소")


VT_LABEL = {"sexual_violence": "성폭력", "harassment": "성희롱", "drunk_driving": "음주운전", "neglect": "직무태만",
            "abuse_of_power": "갑질", "coverup": "은폐", "hiring": "채용비리", "solicitation": "부정청탁",
            "secret_misuse": "비밀 이용", "property_registration": "재산등록"}


def _violation_types(text: str) -> list[str]:
    if re.search(r"해당\S*\s*(?:거|게|것)?\s*없|모두\s*아니|없어요", text) and not re.search(r"성폭력|성희롱|음주|태만|갑질|은폐|채용|청탁|비밀|재산", text.split("없")[0]):
        return []
    return [k for k, p in _VT.items() if re.search(p, text) and not re.search(r"(?:" + p + r")\S*\s*(?:은|는)?\s*(?:아니|없)", text)]


_BARE_NUM = re.compile(r"\s*(?:추천\s*)?([①②③]|\d)\s*(?:번)?\s*(?:이요|요|으로|로)?\s*(?:해\s*줘|할게요|해\s*주세요)?[\s.!~]*")


def _charge_items(case: dict, act: dict, text: str, st: dict | None = None) -> tuple[list[dict], str | None]:
    """번호로 고르거나 공식 건명을 말하면 넣는다. 별표 7·8에 없는 건명은 넣지 않고 가까운 공식 건명을 묻는다(2026-12-04)."""
    out = []
    cls = CH.subject_class(case)
    near = (st or {}).get("charge_near") or {}
    m = re.search(r"^\s*([①②③]|\d)\s*번", text) or _BARE_NUM.fullmatch(text)
    # 숫자만 말해도('3') 방금 안내한 목록에서 고른다(2026-12-07 사용자 점검: '1번'은 되고 '1'은 다시 묻거나 추천 목록의 건명이 들어감)
    bare = _BARE_NUM.fullmatch(text)
    first = _first_pick(text) or (_ORD.get(bare.group(1)) if bare else None)
    if m and first and act and near.get("act") == act["id"] and 1 <= first <= len(near.get("names") or []):
        (st or {}).pop("charge_near", None)  # 방금 안내한 공식 건명 후보에서 고름
        return [_it(_ap(act["id"], "charge_category"), near["names"][first - 1])], None
    pairs = re.findall(r"(첫|두|세|네|다섯)\s*번째\S*\s*(?:는|도|은)?\s*([①②③]|\d)\s*번?", text)
    targets = [(next(a for a in case["acts"] if a["position"] == _ORD[o]), _ORD[c]) for o, c in pairs
               if any(a["position"] == _ORD[o] for a in case["acts"])]
    if not targets:
        m = re.search(r"([①②③]|\d)\s*번", text) or _BARE_NUM.fullmatch(text)  # 숫자만 말해도('1') 고른다(2026-12-05 사용자 점검)
        if m:
            # 'A 말고 B'·'A가 아니라 B'의 A는 뺀 번호다: 빼지 않은 첫 번호(2026-12-07)
            targets = [(act, _first_pick(text) or (_ORD[m.group(1)] if _BARE_NUM.fullmatch(text) else 0))]
    for a, idx in targets:
        recs = _charge_options(_DB.get(), case, a)  # 화면에 보인 순서와 같게(보인 목록을 그대로)
        if 1 <= idx <= len(recs):
            out.append(_it(_ap(a["id"], "charge_category"), recs[idx - 1]["category"]))
    if out:
        return out, None
    hit, near = CH.check_said(text, cls)
    if hit:
        return [_it(_ap(act["id"], "charge_category"), hit)], None
    said = CH.said_category(text)
    table = {"officer": "별표 7", "enlisted": "별표 8"}.get(cls or "", "별표 7·8")

    def offer(names: list[str]) -> str:
        if st is not None and act:
            st["charge_near"] = {"act": act["id"], "names": names}
        return " / ".join(f"{i}. {n}" for i, n in enumerate(names, start=1))
    if said:
        lead = C.CHARGE_NOT_OFFICIAL.format(said=said, table=table)
        return [], lead + (C.CHARGE_NEAREST.format(options=offer(near)) if near else C.CHARGE_PICK)
    found = CH.search(text, cls)  # 건명 꼴이 아닌 낱말('직권남용') → 괄호 속 세부까지 보고 맞는 공식 건명 후보(2026-12-07)
    if found:
        return [], C.CHARGE_SEARCH.format(table=table, options=offer(found))
    return [], None


_AUTH_WAIT = re.compile(r"아직|결정\s*(?:전|안|못|중)|미정|모르|보고\s*(?:전|중)")


_AUTH_WARN = re.compile(r"서면\s*경고|경고장|경고(?:로|만|를|\))")


_AUTH_NO = re.compile(r"불\s*요구|요구\s*(?:까지)?(?:는|를|도)?\s*(?:하지\s*(?:않|말|못)|안\s*하|않)|필요\s*없|안\s*하기로|하지\s*않기로")


_AUTH_REQ = re.compile(r"의결\s*요구|요구(?:하기로|했|한대|하라|하신)|위원회(?:에|로)\s*(?:넘기|회부|올리)|징계위원회\s*(?:개최|열)")


def authority_choice(text: str) -> str | None:
    """징계권자 최종 결정 답 → 'warning' | 'not_required' | 'request' | 'unknown' | None(읽지 못함).
    '서면경고'가 들면 서면경고(부정 '경고 없이'는 불요구), 불요구 꼴 → 불요구, 의결요구 꼴 → 의결요구, '아직'·'결정 전' → 모름."""
    t = re.sub(r"\s+", " ", text or "")
    if _AUTH_WAIT.search(t) and not (_AUTH_WARN.search(t) or _AUTH_NO.search(t) or _AUTH_REQ.search(t)):
        return "unknown"
    neg_warn = re.search(r"경고\S*\s*(?:없이|는\s*(?:안|없|하지)|안\s*하|하지\s*않|말고)", t)
    if _AUTH_WARN.search(t) and not neg_warn:
        return "warning"
    if _AUTH_NO.search(t) or neg_warn:
        return "not_required"
    if _AUTH_REQ.search(t):
        return "request"
    return None


def _unknown_items(q: plan.Question, case: dict) -> tuple[list[dict], list[str]]:
    a = q.act_id
    simple = {"service_number": "/subject/service_number", "position": "/subject/position", "at_act": "/subject/unit_at_act",
              "notice": "/case/investigation_notice", "proceed": "/case/proceed_decision", "stop_reason": "/case/stop_reason",
              "change": "/case/allegation_change", "decision": "/case/referral_decision",
              "not_required_reason": "/case/not_required_reason", "warning": "/case/warning_planned",
              "authority_referral": "/case/authority_referral", "subject_duty": "/case/subject_duty", "execution": "/case/execution_check", "future_attitude": "/case/future_attitude",
              "referral_date": "/case/referral_date", "directions": "/case/hearing_directions", "notice_special": "/case/notice_special",
              "committee": "/case/committee_name", "number": "/case/official_number"}
    act_keys = {"specific": "specific", "target": "target", "location": "location", "circumstance": "circumstance",
                "count": "count_text", "charge": "charge_category", "duty": "duty_basis",
                "body_part": "body_part", "bac": "bac", "vehicle": "means", "device": "means", "force": "means",
                "gamble_kind": "means", "leave_time": "leave_from", "distance": "distance", "classified": "classified",
                "amount": "amount", "document": "document", "used_for": "used_for", "doc_author": "doc_author",
                "doc_permission": "doc_permission", "before_text": "before_text", "after_text": "after_text"}
    if q.slot in simple:
        return [_it(simple[q.slot], None, "unknown")], []
    if q.slot == "more_acts":  # 더 반영할 사실을 모른다 = 아는 것은 다 말함 → 징계번호로(같은 질문 반복 방지, 2026-12-15)
        return [], ["more_acts_done"]
    if q.slot == "subject":  # 일부만 들은 뒤 '모름' — 남은 항목만 모름으로
        return [_it(f"/subject/{k}", None, "unknown") for k in ("unit", "rank", "name") if not plan.rec(case["subject"], k)], []
    if q.slot == "body_part" and a:  # 사용자 결정(2026-12-01): 신체 부위를 모르면 '신체 불상 부위'(문장 흐름을 고려한 표기)
        return [_it(_ap(a, "body_part"), "신체 불상 부위")], []
    if q.slot in act_keys and a:
        return [_it(_ap(a, act_keys[q.slot]), None, "unknown")], []
    if q.slot == "when" and a:
        return [_it(_ap(a, "date_mode"), "unknown")], []
    if q.slot == "violation":
        return [_it("/case/violation_types", None, "unknown"), _it("/case/criminal_status", None, "unknown")], []
    if q.slot == "victim_request":  # 신청은 했는데 언제·어떻게인지 모름(2026-12-06)
        v = next((p for p in case["parties"] if plan.val(p["fields"], "relation") == "피해자"), None)
        if v:
            return [_it(f"/parties/{v['id']}/{k}", None, "unknown") for k in ("schedule_request_date", "schedule_request_method")
                    if not plan.val(v["fields"], k)], ["victim_request"]
    if q.slot == "victim_prefs":    # 사용자 결정(2026-12-06): 피해자의 의사를 모르면 빈칸이 아니라 '모름'으로 남긴다
        v = next((p for p in case["parties"] if plan.val(p["fields"], "relation") == "피해자"), None)
        if v:
            return [_it(f"/parties/{v['id']}/{k}", None, "unknown") for k in _V_KEYS.values() if not plan.rec(v["fields"], k)], ["victim_prefs"]
    return [], {"victim_prefs": ["victim_prefs"], "materials": ["materials"], "material_dates": ["material_dates"], "more_times": ["more_times_done"],
                "confirm_snapshot": ["confirm_snapshot"]}.get(q.slot, [])


def _charge_options(db, case, a: dict | None, ask: bool = False) -> list[dict]:
    """징계건명 후보(최대 3개): 규칙 추천 + AI 추천(dialogue/recommend, 2026-12-11). 저장·재사용은 _duty_options와 같다."""
    from . import recommend as RC  # noqa: PLC0415
    if not a:
        return []
    f, cls = a["fields"], CH.subject_class(case)
    duty = plan.val(f, "duty_basis")
    sig = _rec_sig(*(plan.val(f, k) for k in ("content", "specific", "title", "on_duty", "location")), cls, duty)
    if db is not None:
        shown = _rec_shown(db, case["id"], a["id"], "charge", sig)
        if shown is not None:
            return shown
    recs = RC.charge_options(a, cls, duty, _RECOMMENDER.get() if ask else None)
    if ask and db is not None:
        _rec_keep(db, case["id"], a["id"], "charge", sig, recs)
    return recs


# 문장 속 번호 고르기('…인 1번으로 가야 한대요', '일번으로 하겠습니다'): 'N번째 일'·'이번(this)'은 아니다(2026-12-06)
# 숫자 번호 앞에는 조사가 붙어 띄어 쓰지 않은 말('건명은1번이요')도 있다: 숫자 앞이 조사 글자면 번호로 읽는다(2026-12-07 감사)
_PICK_ANY = re.compile(r"(?:(?<![\d가-힣])|(?<=[은는이가을를도에]))(?:([①②③④]|\d)\s*번(?!\s*째)(?!\s*(?:일|행위)(?![가-힣])))"
                       r"|(?<![\d가-힣])(일|이|삼|사)번(?=\s*(?:으로|이요|요|안|조항|조문|[.!~]|$))")


_KOR_NUM = {"일": 1, "이": 2, "삼": 3, "사": 4}


_rejected_at = EY.rejected_after  # 번호·조문 뒤의 말이 그것을 빼는 말인가('2번 말고', '1번은 안 맞고')


def _first_pick(text: str) -> int | None:
    """말 속에서 처음 고른 번호. 뺀 번호는 건너뛴다."""
    t = SH.norm(text)
    for m in _PICK_ANY.finditer(t):
        if not _rejected_at(t, m.end()):
            return _ORD.get(m.group(1), 0) if m.group(1) else _KOR_NUM[m.group(2)]
    return None


_COORD = re.compile(r"^(?P<a>(?:\S+\s){0,2}\S+?)\s*(?:이랑|랑|하고|와|과|및)\s+(?P<b>\S+(?:\s\S+){0,2})\s+(?P<h>\S+)$")


def _share_head(entries: list[tuple[str, str | None]]) -> list[tuple[str, str | None]]:
    """이어 말한 두 사람이 서류 이름(끝 낱말) 하나를 함께 쓰는 꼴('이서현 일병이랑 박민수 상병 진술서')은 서류 둘로 나눈다
    (2026-12-14 감사). 앞 묶음에 같은 끝 낱말이 없을 때만 — 낱말 목록이 아니라 '이음 조사 + 공유 끝 낱말' 꼴."""
    out = []
    for n, d in entries:
        m = _COORD.match(n or "")
        # 뒤 묶음이 꾸미는 말(관형형 '…하는·…한·…된')이면 이어 말한 두 이름이 아니다('출입 기록과 일치하는 CCTV 영상')
        if (m and m.group("h") not in m.group("a") and m.group("h") not in m.group("b")
                and not any(re.search(r"(?:는|은|던|한|된|인|운|진|을|를|이|가|에서)$", w) for w in m.group("b").split())):
            b = re.sub(r"의$", "", m.group("b"))  # '목격자 B의 진술서' → '목격자 B 진술서'(앞 묶음과 같은 꼴)
            out += [(f"{m.group('a')} {m.group('h')}", d), (f"{b} {m.group('h')}", d)]
        else:
            out.append((n, d))
    return out


_BARE_NUMBER = re.compile(r"\s*\d{1,2}\s*(?:번|번째)?\s*(?:이요|요|으로|로)?\s*[.!]?\s*")  # 번호만 말한 답('1', '2번이요')


_SERVICE_NO = re.compile(r"\d{2,4}-\d{4,9}")


# 새 값을 짚어 바꿔 달라는 꼴('…(으)로 바꿔'). 같은 이름으로 앞에 있던 '고쳐 달라는 끝맺음' 정의는 이 정의에 덮여 한 번도 쓰이지 않아 지웠다
# (2026-12-31 — 덮인 정의를 살리면 동작이 바뀌므로 살리지 않았다. 후보 기록: docs/eval/2026-12-31-구조부채-병목)
_CHANGE_REQ = re.compile(r"(?:으로|로)\s*(?:바꿔|바꾸어|변경|수정|고쳐|정정)")
