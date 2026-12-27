"""2단계(의무 조항·징계건명 정리): 일마다 의무 조항 → 징계건명."""
from __future__ import annotations

import re

from ...inference.base import Candidate
from .. import cells as CL
from .. import copy as C
from .. import shape as SH
from ..engine_base import _ACCEPT, _ORD
from ..engine_ctx import _RECOMMENDER, _act, _rec_keep, _rec_shown, _rec_sig
from ..engine_read import _ap
from ..engine_slots import _BARE_NUMBER, _KOR_NUM, _PICK_ANY, _charge_items, _first_pick, _rejected_at
from ..engine_text import _bare, _it, clean
from .. import charges as CH
from ..cells import Question, rec, val
from .ask import _act_prefix, _q
from .spec import Answer, AnswerCtx, Claim, QuestionSpec as Q


def read_charge(c: AnswerCtx) -> Answer:
    q, case, text, st = c.q, c.case, c.text, c.st
    act = _act(case, q.act_id)
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    got, follow_c = _charge_items(case, act, text, st)
    items += got
    if follow_c:
        follow = follow_c  # 안내한 후보(가까운 공식 건명·낱말로 찾은 건명)는 _charge_items가 st["charge_near"]에 적는다
    elif got:
        st.pop("charge_near", None)
    return Answer(items, cands, follow, flags)


def read_duty(c: AnswerCtx) -> Answer:
    q, case, text = c.q, c.case, c.text
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    quotes = re.findall(r"[‘'“\"]([^’'”\"]{6,})[’'”\"]", text)
    todo = [a for a in case["acts"] if not CL.rec(a["fields"], "duty_basis")]
    if len(quotes) >= 2 and len(todo) >= 2:
        flags.append("duty_all")
        for a, qt in zip(todo, quotes):
            items.append(_it(_ap(a["id"], "duty_basis"), qt.strip()))
    elif _BARE_NUMBER.fullmatch(text):
        follow = C.DUTY_NO_OPTIONS  # 고를 추천 조항이 없는데 번호만 말하면 '1'을 의무 근거로 적지 않는다(2026-12-06 점검)
    else:
        items.append(_it(_ap(aid, "duty_basis"), (quotes[0] if quotes else clean(text)).strip()))
    return Answer(items, cands, follow, flags)


# ---------- 메시지 ----------
def _duty_options(db, case, act_id, ask: bool = False) -> list[dict]:
    """의무 조항 후보(번호 순): 규칙 추천 + AI 추천 + 마지막 후보 제27조 제1항 제4호(dialogue/recommend, 2026-12-11).
    ask: 질문을 보일 때만 AI를 부르고 그 목록을 저장한다. 답을 읽을 때는 보인 목록을 그대로 쓴다(번호가 화면과 같게)."""
    from .. import recommend as RC  # noqa: PLC0415
    a = _act(case, act_id)
    if not a:
        return []
    f = a["fields"]
    cat, day, hint = val(f, "charge_category"), val(f, "date_exact") or val(f, "date_start"), val(f, "specific") or val(f, "content")
    sig = _rec_sig(cat, day, hint)
    shown = _rec_shown(db, case["id"], act_id, "duty", sig)
    if shown is not None:
        return shown
    recs = RC.duty_options(db, hint, day, cat, _RECOMMENDER.get() if ask else None)
    if ask:
        _rec_keep(db, case["id"], act_id, "duty", sig, recs)
    return recs


_PICK = re.compile(r"^\s*(?:추천\s*)?([①②③④]|\d)\s*(?:번|안)?(?:[\s,.]|으로|로|이요|요|$)")


def _cite_duty_items(db, case, items: list[dict]) -> list[dict]:
    """의무 근거로 조문 번호만 들어가면('법 제25조', '제27조 제1항 제1호') 어느 경로로 저장하든 조문 원문 문장으로 바꾼다(2026-12-06).
    법 이름이 없으면 군인복무기본법 조문으로 읽는다. 문장을 직접 적었거나 다른 법령이면 그대로 둔다."""
    out = []
    for it in items:
        m = re.fullmatch(r"/acts/([^/]+)/duty_basis", it.get("path") or "")
        v = it.get("value")
        if m and isinstance(v, str) and it.get("knowledge_state", "known") == "known":
            sent = _duty_cited(db, case, m.group(1), v) if not m.group(1).startswith("+") else None
            if sent:
                it = {**it, "value": sent}
        out.append(it)
    return out


def _duty_cited(db, case, act_id, text: str) -> str | None:
    from .. import duty as DU  # noqa: PLC0415
    a = _act(case, act_id)
    day = (val(a["fields"], "date_exact") or val(a["fields"], "date_start")) if a else None
    return DU.from_citation(db, text, day)


def _duty_choices(db, case, act_id, text: str) -> list[dict] | None:
    from .. import duty as DU  # noqa: PLC0415
    a = _act(case, act_id)
    day = (val(a["fields"], "date_exact") or val(a["fields"], "date_start")) if a else None
    return DU.citation_choices(db, text, day)


def _picks(text: str) -> set[int]:
    """말 속에서 고른 번호들. 뺀 번호('말고·아니라'가 붙었거나 그 마디가 부정인 번호)는 넣지 않는다."""
    out = set()
    t = SH.norm(text)
    for m in _PICK_ANY.finditer(t):
        if _rejected_at(t, m.end()):
            continue
        out.add(_ORD.get(m.group(1), 0) if m.group(1) else _KOR_NUM[m.group(2)])
    return out


def _duty_pick_any(db, case, act_id, text: str) -> str | None:
    """추천 조항을 문장 속 번호로 고른 답. 번호가 하나로 정해지고 추천 범위 안일 때만."""
    recs = _duty_options(db, case, act_id) if act_id else []
    got = _picks(text)
    if not recs or len(got) != 1:
        return None
    idx = next(iter(got))
    return recs[idx - 1]["text"] if 1 <= idx <= len(recs) else None


def _ai_option_pick(db, case, cur, text: str) -> str | None:
    """보인 의무 조항 목록에서 고른 번호를 AI가 읽는다(dialogue/choose). 코드가 번호 범위·원문 구절·빼는 말을 검증한다."""
    from .. import choose  # noqa: PLC0415
    adapter = _RECOMMENDER.get()
    recs = _duty_options(db, case, cur.act_id) if cur.act_id else []
    if adapter is None or not hasattr(adapter, "complete_json") or not recs:
        return None
    labels = [r.get("label") or r.get("cite") or r["text"][:60] for r in recs]
    n = choose.check(choose.ask_with(adapter.complete_json, cur.text, labels, text), labels, text, _rejected_at)
    return recs[n - 1]["text"] if n else None


def _cites(text: str) -> list[str]:
    """말 속의 조문 번호들('26조', '제27조 제1항 제4호'). 'A 말고 B'의 A, 건명 괄호 속 조문은 뺀다."""
    from .. import duty as DU  # noqa: PLC0415
    t = re.sub(r"\([^()]*\)", " ", text)  # 건명의 괄호('청렴의무위반(법 제56조의2…)')는 의무 조문이 아니다
    out = []
    for m in DU._CITE.finditer(t):  # noqa: SLF001
        if _rejected_at(t, m.end()):
            continue
        c = re.sub(r"\s+", " ", m.group(0).strip())
        c = c if c.startswith("제") else "제" + c
        if c not in out:
            out.append(c)
    return out


def _duty_cite_any(db, case, act_id, text: str) -> str | None:
    """문장 속에 말한 조문 번호로 만든 의무 문장('…26조로 가라고 하시네요. 그걸로 해주세요')."""
    cs = _cites(text)
    return _duty_cited(db, case, act_id, ", ".join(cs)) if cs else None


# 규범 문장의 꼴(의무·금지를 말하는 서술): 끝맺음이 '-다'든 '-함'이든 같다
_DUTY_NORM = re.compile(r"(?:서는|면)\s*(?:아니|안)\s*(?:된다|됨|되며|되고|됩니다)|(?:여야|어야|아야|해야)\s*(?:한다|함|하며|하고|합니다)|수\s*없(?:다|음|으며|습니다)|"
                        r"의무(?:가\s*있다|를\s*진다)|따르면|금지(?:된다|한다|됨|함)")


_DUTY_REF = re.compile(r"의무|법|[가-힣]령|규정|규칙|훈령|예규|지침|제?\s*\d+\s*조|위반")


_PARTICLE_END = re.compile(r"[가-힣0-9](?:으로|로)(?:요|여)[\s.!~…]*$")  # '그걸로요': 서술어 없이 조사로 끝난 고르는 말


def _duty_statement(text: str) -> bool:
    """의무 근거로 그대로 적을 만한 글인가: 규범 문장이거나, 고르는 말·부탁·전해 들은 말·미루는 말의 끝맺음이 아닌 글."""
    t = SH.norm(_bare(text)).strip()
    if _DUTY_NORM.search(t) or _DUTY_NORM.search(SH.norm(text or "")):  # 따옴표로 묶어 말한 규범 문장('‘…아니 된다.’로 해 주세요')도
        return True
    # 규범 문장이 아니면 의무·법령을 말한 글만 받는다(적극 수용 조건, 2026-12-10 칸 계약 D4): 지난 일 서술('…이었습니다'),
    # 말하는 사람이 할 일('발생일부터 고쳐야 돼요'), 맨 명사('직권남용')는 의무 근거가 아니다
    if not _DUTY_REF.search(t):
        return False
    last = (SH.sentences(t) or [t])[-1]
    return not (SH.intends(last) or SH.requests(last) or SH.permits(last) or SH.hearsay(last) or SH.undecided(last)
                or SH.defers(last) or SH.hedged(last) or _PARTICLE_END.search(last))


_ITEM_PICK = re.compile(r"^\s*(?:제\s*)?(\d+)\s*(?:호|번|항)?(?:[\s,.]|으로|로|이요|요|$)")


def _duty_pick(db, case, act_id, text: str) -> str | None:
    """'네/그대로' → 추천 1번, '2번으로 할게요' → 2번. 문장을 직접 말하면 None(그 문장을 그대로 씀)."""
    recs = _duty_options(db, case, act_id) if act_id else []
    if not recs:
        return None
    m = _PICK.match(text)
    if m:
        after = m.end(1) + re.match(r"\s*(?:번|안)?", text[m.end(1):]).end()
        # 첫 번호가 뺀 번호면('2번 말고 1번으로', '1번 말고요, 2번') 빼지 않은 다음 번호를 고른 것이다(2026-12-07 감사)
        idx = (_first_pick(text) or 0) if _rejected_at(text, after) else _ORD.get(m.group(1), 0)
        return recs[idx - 1]["text"] if 1 <= idx <= len(recs) else None
    return recs[0]["text"] if _ACCEPT.match(text) else None


def _duty_read(db, case: dict, act_id: str, text: str) -> str | None:
    """의무 조항 답을 지금 질문일 때와 같은 차례로 읽는다(번호로 고름 → 조문 번호 → 문장 속 번호 → 문장 속 조문)."""
    if db is None or not act_id:
        return None
    return (_duty_pick(db, case, act_id, text) or _duty_cited(db, case, act_id, text)
            or (None if _DUTY_NORM.search(text) else _duty_pick_any(db, case, act_id, text) or _duty_cite_any(db, case, act_id, text)))


def claim_duty(c: AnswerCtx) -> Claim | None:
    """의무 조항 질문의 고르는 답(추천 번호·조문 번호·항·호 번호): 말을 그대로 적는 일반 읽기보다 먼저 본다. 해당 없으면 None."""
    q, case, text, st, db = c.q, c.case, c.text, c.st, c.db
    aid = q.act_id
    if aid and (st.get("duty_item") or {}).get("act_id") == aid and _ITEM_PICK.match(text):
        # 조 번호만 말해 항·호를 되물은 뒤의 번호 답(2026-12-05): 고른 항·호의 원문으로 의무 문장을 만든다
        chs = st.pop("duty_item")["choices"]
        idx = int(_ITEM_PICK.match(text).group(1))
        sent = _duty_cited(db, case, aid, chs[idx - 1]["cite"]) if 1 <= idx <= len(chs) else None
        return Claim([_it(_ap(aid, "duty_basis"), sent)] if sent else [])
    if aid and (chs := _duty_choices(db, case, aid, text)):
        # '제27조'처럼 호를 골라야 문장이 되는 조문은 짐작하지 않고 항·호를 번호로 묻는다(2026-12-05 사용자 요청)
        st["duty_item"] = {"act_id": aid, "choices": [{"cite": x["cite"]} for x in chs]}
        from .. import duty as DU  # noqa: PLC0415
        a0 = DU._article(db, chs[0]["loc"], val(_act(case, aid)["fields"], "date_exact") or val(_act(case, aid)["fields"], "date_start"))  # noqa: SLF001
        listing = " / ".join(f"{i}. {x['cite']}({x['label']})" for i, x in enumerate(chs, start=1))
        payload = {"slot": "duty", "act_id": aid,
                   "text": C.DUTY_ITEM.format(loc=chs[0]["loc"].split(":")[0], title=f"({a0['title']})" if a0 else "", options=listing)}
        if a0:
            from ...retrieval import knowledge  # noqa: PLC0415
            payload["sources"] = knowledge.get_articles(db, [a0["id"]])
        return Claim([], ("question", payload))
    if (sent := _duty_pick(db, case, aid, text)):
        return Claim([_it(_ap(aid, "duty_basis"), sent)])
    if aid and (sent := _duty_cited(db, case, aid, text)):
        # '군인복무기본법 제21조'처럼 조문 번호만 말하면 그 조문 원문으로 의무 문장을 만든다(2026-12-05 사용자 요청)
        return Claim([_it(_ap(aid, "duty_basis"), sent)])
    if aid and not _DUTY_NORM.search(text) and (sent := _duty_pick_any(db, case, aid, text)):
        # 문장 속 번호('…사적 제재 금지인 1번으로 가야 한대요')로 고른 추천 조항(2026-12-06)
        return Claim([_it(_ap(aid, "duty_basis"), sent)])
    if aid and not _DUTY_NORM.search(text) and (sent := _duty_cite_any(db, case, aid, text)):
        # 문장 속 조문 번호('…26조로 가라고 하시네요. 그걸로 해주세요')
        return Claim([_it(_ap(aid, "duty_basis"), sent)])
    if aid and not _DUTY_NORM.search(text) and (sent := _ai_option_pick(db, case, q, text)):
        # 규칙이 번호를 읽지 못한 고르는 말('첫 번째 추천 문장 그대로 써 주세요'): AI가 목록 번호를 읽고 코드가 검증(2026-12-14)
        return Claim([_it(_ap(aid, "duty_basis"), sent)])
    if aid and not re.search(r"[‘'“\"][^’'”\"]{6,}[’'”\"]", text) and not _duty_statement(text) and not _BARE_NUMBER.fullmatch(text):
        # 고르는 말·딴말인데 번호도 조문도 읽지 못했다: 그대로 적지 않고 다시 묻는다(번호만 말한 답은 일반 읽기가 '추천 조항 없음'을 안내한다)
        return Claim([])
    return None


# 징계부가금(군인사법 제56조의2) 관련 낱말: 금전·물품·향응 등 재산상 이익의 취득·제공, 공금 횡령·유용
_SURCHARGE_WORDS = re.compile(r"금품|향응|공금|횡령|유용|뇌물|재산상\s*이익|제56조의2|" + CH.MONEY_RECEIPT)


def surcharge_guess(case: dict) -> tuple[str, str]:
    """징계부가금 대상 여부를 묻지 않고 혐의사실·징계건명에 금품·공금 관련 낱말이 있는지로 정한다(2026-12-05 사용자 결정).
    법적 적용 판단이 아니라 낱말 확인이므로 반영 메시지로 알리고 사용자가 고칠 수 있다. (값, 찾은 낱말)."""
    for a in case["acts"]:
        f = a["fields"]
        for k in ("charge_category", "content", "specific", "title"):
            m = _SURCHARGE_WORDS.search(val(f, k) or "")
            if m:
                return "yes", m.group(0)
    return "no", ""


def order(case: dict, state: dict) -> Question | None:
    """2단계: 일마다 의무 조항, 이어서 일마다 징계건명. 빈 칸만, 한 번에 하나."""
    acts = case["acts"]
    flags = set(state.get("flags", []))
    # 의무 조항 추천은 징계건명 선정 직전에 한다(2026-12-05 사용자 결정, 예전에는 4단계).
    for a in acts:
        if not rec(a["fields"], "duty_basis"):
            return _q("duty", None, a, _act_prefix(case, a) if len(acts) > 1 and "duty_all" not in flags else "")
    for a in acts:
        if not rec(a["fields"], "charge_category"):
            return _q("charge", None, a, _act_prefix(case, a))
    # '조사로 확인할 점'·'현장 목격자' 질문은 묻지 않는다(2026-12-05 사용자 결정: 관련자별 조사 질문 추천 기능이 없음).
    # 피해자·목격자는 행위 문장에 '피해자 A'처럼 나오면 그대로 등록된다(engine._act_items).
    # 징계부가금 대상 여부도 묻지 않고 혐의사실·징계건명의 낱말로 정한다(surcharge_guess, engine._auto_surcharge).
    return None


SPECS = (
    Q("duty", one_field=True, per_act=True, claim=claim_duty, steps=(2,), why_from="s04_allegation", reread=10, read=read_duty, unknown_act="duty_basis"),
    Q("charge", one_field=True, per_act=True, steps=(2,), guide="s02_narrative", reread=11, read=read_charge, unknown_act="charge_category"),
)
