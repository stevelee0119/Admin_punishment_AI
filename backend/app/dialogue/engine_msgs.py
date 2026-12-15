"""메시지 내용 만들기(질문 글·예시·추천 문구 등).

대화 엔진(engine.py)을 나눈 조각(2026-12-15 구조 정리, 동작 변경 없음). engine이 이 이름들을 그대로 다시 내보낸다.
"""
from __future__ import annotations

import re
from ..services import cases as case_svc
from . import charges as CH
from . import concrete, late, plan, when  # noqa: F401
from . import shape as SH
from . import copy as C
from ..services import allegation as A_
from .engine_base import (  # noqa: F401
    _ACCEPT,
    _ORD,
)
from .engine_ctx import (  # noqa: F401
    _RECOMMENDER,
    _act,
    _rec_keep,
    _rec_shown,
    _rec_sig,
)
from .engine_read import (  # noqa: F401
    _bare,
)
from .engine_slots import (  # noqa: F401
    _KOR_NUM,
    _PICK_ANY,
    _first_pick,
    _rejected_at,
)


# ---------- 메시지 ----------
def _duty_options(db, case, act_id, ask: bool = False) -> list[dict]:
    """의무 조항 후보(번호 순): 규칙 추천 + AI 추천 + 마지막 후보 제27조 제1항 제4호(dialogue/recommend, 2026-12-11).
    ask: 질문을 보일 때만 AI를 부르고 그 목록을 저장한다. 답을 읽을 때는 보인 목록을 그대로 쓴다(번호가 화면과 같게)."""
    from . import recommend as RC  # noqa: PLC0415
    a = _act(case, act_id)
    if not a:
        return []
    f = a["fields"]
    cat, day, hint = plan.val(f, "charge_category"), plan.val(f, "date_exact") or plan.val(f, "date_start"), plan.val(f, "specific") or plan.val(f, "content")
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
    from . import duty as DU  # noqa: PLC0415
    a = _act(case, act_id)
    day = (plan.val(a["fields"], "date_exact") or plan.val(a["fields"], "date_start")) if a else None
    return DU.from_citation(db, text, day)


def _duty_choices(db, case, act_id, text: str) -> list[dict] | None:
    from . import duty as DU  # noqa: PLC0415
    a = _act(case, act_id)
    day = (plan.val(a["fields"], "date_exact") or plan.val(a["fields"], "date_start")) if a else None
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
    from . import choose as CH  # noqa: PLC0415
    adapter = _RECOMMENDER.get()
    recs = _duty_options(db, case, cur.act_id) if cur.act_id else []
    if adapter is None or not hasattr(adapter, "complete_json") or not recs:
        return None
    labels = [r.get("label") or r.get("cite") or r["text"][:60] for r in recs]
    n = CH.check(CH.ask_with(adapter.complete_json, cur.text, labels, text), labels, text, _rejected_at)
    return recs[n - 1]["text"] if n else None


def _cites(text: str) -> list[str]:
    """말 속의 조문 번호들('26조', '제27조 제1항 제4호'). 'A 말고 B'의 A, 건명 괄호 속 조문은 뺀다."""
    from . import duty as DU  # noqa: PLC0415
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


# 뒤 단계에서 다시 묻는 값의 예시는 앞 단계에서 이미 들은 값으로 보인다(2026-12-11 사용자 점검: 6단계 '실제로 언제 열렸나요'의
# 예시는 5단계 출석통지서의 개최 일시). 질문 칸 → (앞서 들은 칸, 예시 꼴). 값이 없으면 고정 예시(C.EXAMPLE).
_PRIOR_EXAMPLE = {
    "held_at": ("hearing_datetime", "{}에 열렸어요"),              # 5단계 개최 예정 일시
    "attend_delivery": ("notice_received_at", "{}에 직접 줬어요"),  # 같은 날 함께 준 요구 고지서 받은 일시
    "final_confirmed": ("decision_disposition", "{}이에요"),        # 6단계 의결 결과
}


def _spoken(value: str) -> str:
    """저장 꼴 일시('2026-12-10 14:00')를 말하는 꼴('2026년 12월 10일 14시')로. 날짜 꼴이 아니면 그대로."""
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}))?", value.strip())
    if not m:
        return value
    out = f"{int(m.group(1))}년 {int(m.group(2))}월 {int(m.group(3))}일"
    if m.group(4):
        out += f" {int(m.group(4))}시" + (f" {int(m.group(5))}분" if int(m.group(5)) else "")
    return out


def _example(case: dict, slot: str) -> str:
    prior = _PRIOR_EXAMPLE.get(slot)
    if prior:
        val = plan.val(case.get("case_fields", {}), prior[0])
        if val:
            if prior[0] == "decision_disposition":
                per = plan.val(case.get("case_fields", {}), "decision_period")
                val = f"{val} {per}" if per else val
                return f"{val}{A_.josa(val, '이에요/예요')[len(val):]}"
            return prior[1].format(_spoken(str(val)))
    return C.EXAMPLE.get(slot, "")


_WORD = {"unknown": "모름", "exact": "하루", "range": "기간", "free_text": "원문 그대로", "yes": "예", "no": "아니요", "none": "없음",
         "changed": "바뀜", "request": "징계의결요구", "not_required": "징계의결불요구", "warning": "징계의결불요구(서면경고)",
         "withdraw": "철회", "keep": "유지", "not_proceed": "진행하지 않음", "proceed": "진행",
         "exists": "있음", "ok": "이상 없음", "issue": "확인할 사정 있음", "applicable": "해당", "not_applicable": "해당 없음", "reduced": "감경", "delivered": "교부함", "not_yet": "아직 교부 안 함", "undeliverable": "교부하지 못함"}


_HIDE = ("/title", "/linked_act_ids", "/date_mode", "/late_arrival")


def _with_ro(word: str) -> str:
    return A_.josa(word, "으로/로")


_ORD_WORD = ("첫 번째", "두 번째", "세 번째", "네 번째", "다섯 번째", "여섯 번째", "일곱 번째", "여덟 번째", "아홉 번째", "열 번째")


def _ack(changes: list[dict], fixed: list[dict], st: dict) -> str:
    """값을 담은 자연스러운 맞장구. 고친 경우는 무엇이 무엇으로 바뀌었는지 말한다."""
    if fixed:
        return C.ACK_FIX.format(items=", ".join(f"{c['label']} {_show(c['old'])} → {_show(c['new'])}" for c in fixed))
    vis = [c for c in changes if not c["path"].endswith(_HIDE)]
    grouped, vis = _group_ack(vis)
    acts_said = [c for c in vis if c["path"].endswith(("/content", "/specific")) and c["new"] != "모름"]
    lead = C.ACK_ACT if acts_said else ""
    vis = [c for c in vis if c not in acts_said]
    unknown = [c for c in vis if c["new"] == "모름"]
    known = [c for c in vis if c["new"] != "모름"]
    parts = []
    if known:
        # 여러 일을 한 번에 말했으면 어느 일의 값인지 붙인다('첫 번째 일 날짜 원문은 12. 1., 두 번째 일 날짜 원문은 12. 3.', 2026-12-05)
        keys = list(dict.fromkeys(m.group(1) for c in known for m in [re.match(r"/acts/([^/]+)/", c["path"])] if m))
        nth = {k: f"{_ORD_WORD[i]} 일 " for i, k in enumerate(keys)} if len(keys) > 1 else {}
        bits = [f"{nth.get((re.match(r'/acts/([^/]+)/', c['path']) or [None, None])[1], '')}{A_.josa(c['label'], '은/는')} {_show(_ack_value(c))}"
                for c in known]
        bits[-1] = _with_ro(bits[-1])
        n = st.get("ack_n", 0)
        st["ack_n"] = n + 1
        parts.append(C.ACKS[n % len(C.ACKS)].format(items=", ".join(bits)))
    if unknown:
        lab = "·".join(c["label"] for c in unknown)
        parts.append(C.ACK_UNKNOWN.format(label=lab, eun=A_.josa(lab, "은/는")[len(lab):]))
    if grouped:  # 표결·위원은 사람(의견)별로 묶어 한 문장으로
        parts.insert(0, " ".join(grouped))
    return " ".join(([lead] if lead else []) + parts) or C.APPLIED.format(items="")


def _group_ack(vis: list[dict]) -> tuple[list[str], list[dict]]:
    """6단계 표결·위원 명단: 칸 이름을 나열하지 않고 '근신 10일 3표, 견책 1표'처럼 묶는다. (문장들, 나머지 변경)"""
    ents: dict[str, dict[str, dict]] = {}
    rest = []
    gone = [c for c in vis if c.get("archived")]
    vis = [c for c in vis if not c.get("archived")]
    for c in vis:
        m = re.match(r"^/(votes|members)/([^/]+)/(\w+)$", c["path"])
        if m and c["new"] not in (None, "모름"):
            ents.setdefault(f"{m.group(1)}/{m.group(2)}", {})[m.group(3)] = c
        else:
            rest.append(c)
    votes, members = [], []
    attrs: dict[str, dict[str, int]] = {}  # 위원 한 칸만 바뀐 경우(성별·제척 등): '위원 성별은 남 4명, 여 1명으로'
    for key, f in ents.items():
        v = {k: str(c["new"]) for k, c in f.items()}
        if key.startswith("members/") and not ({"role", "position", "rank"} & set(v)):
            for k, c in f.items():
                cnt = attrs.setdefault(c["label"], {})
                cnt[str(c["new"])] = cnt.get(str(c["new"]), 0) + 1
            continue
        if key.startswith("votes/"):
            votes.append(" ".join(x for x in (v.get("disposition"), v.get("period")) if x) + (f" {v['count']}표" if v.get("count") else ""))
        else:
            who = " ".join(x for x in (v.get("role"), v.get("position"), v.get("rank")) if x)
            if v.get("attendance") == "불참":
                who += "(불참)"
            if who:
                members.append(who)
    out = []
    if gone:
        out.append(C.ACK_MEMBERS_FEWER.format(k=len(gone), n=gone[0].get("total")))
    if votes:
        out.append(C.ACK_VOTES.format(items=", ".join(votes)))
    if members:
        out.append(C.ACK_MEMBERS.format(n=len(members), items=", ".join(members)))
    for lab, cnt in attrs.items():
        items = f"모두 {next(iter(cnt))}" if len(cnt) == 1 else ", ".join(f"{v} {n}명" for v, n in cnt.items())
        out.append(C.ACK_MEMBER_ATTR.format(label=A_.josa(lab, "은/는"), items=_with_ro(items)))
    return out, rest


def _preview(case: dict, changes: list[dict]) -> str | None:
    """행위 사실이 바뀌었으면 그 행위의 혐의사실 문장을 미리 보여 준다(기재례 문체)."""
    ids = {c["path"].split("/")[2] for c in changes if c["path"].startswith("/acts/")}
    act = next((a for a in case["acts"] if a["id"] in ids), None)
    if not act:
        return None
    lines = A_.compose_act(case, act).split("\n")
    return next((x for x in lines if x.startswith(("징계혐의자는", "그럼에도"))), None)


def _ack_value(c: dict):
    """반영 알림에 보일 값. 경위·이유는 혐의사실에 쓰는 기재례 문체로 보인다(2026-12-06: '…하려고 했어로' 대신 '…위해서로')."""
    if c["path"].endswith("/circumstance") and isinstance(c["new"], str):
        from . import style as _st  # noqa: PLC0415
        return _st.motive(c["new"]) or c["new"]
    return c["new"]


def _show(v) -> str:
    if isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        return A_.fmt_date(v)  # 반영 확인에는 '2026. 11. 3.'처럼
    if isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", v):
        return f"{A_.fmt_date(v[:10])} {v[11:]}"
    if isinstance(v, list):
        return ", ".join(map(str, v)) or "해당 없음"
    return _WORD.get(str(v), str(v))


_ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


_CLOCK = re.compile(r"(\d{1,2}):(\d{2})")


def _dot_date(d: str) -> str:
    y, m, dd = d.split("-")
    return f"{y}. {int(m)}. {int(dd)}."


def _act_day(a: dict) -> str | None:
    """행위의 확인된 일자(YYYY-MM-DD). 기간은 시작일. 일자 모드가 정확한 날·기간이 아니거나 값이 확인되지 않았으면 None."""
    f = a["fields"]
    mode = plan.val(f, "date_mode")
    d = plan.val(f, "date_exact") if mode == "exact" else plan.val(f, "date_start") if mode == "range" else None
    return d[:10] if isinstance(d, str) and _ISO_DAY.match(d) else None


def _act_hm(a: dict) -> str | None:
    m = _CLOCK.search(plan.val(a["fields"], "time_text") or "")
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else None


def sort_acts_by_date(db, case: dict) -> list[dict] | None:
    """1단계 마무리 전: 행위 일자가 모두 확인되면 먼저 일어난 일부터 1, 2, 3항이 되도록 순서(position)를 바꾼다(2026-12-05 사용자 요청).
    하나라도 일자를 모르면 말한 순서를 그대로 둔다(짐작하지 않음). 같은 날은 모두 시각이 있을 때만 시각으로, 아니면 말한 순서.
    순서가 바뀌면 바뀐 순서의 행위 목록을, 아니면 None."""
    acts = case["acts"]
    days = [_act_day(a) for a in acts]
    if len(acts) < 2 or any(d is None for d in days):
        return None
    hms = [_act_hm(a) for a in acts]
    timed = {d for d in set(days) if all(h for x, h in zip(days, hms) if x == d)}
    order = sorted(range(len(acts)), key=lambda i: (days[i], hms[i] if days[i] in timed else ""))
    if order == list(range(len(acts))):
        return None
    slots = [a["position"] for a in acts]  # 지금 쓰는 번호 자리를 그대로 나눠 가진다(보관된 일의 번호는 건드리지 않음)
    with db.tx():
        case_svc.assert_revision(db, case["id"], case["revision"])
        for slot, i in zip(slots, order):
            db.x("UPDATE case_entities SET position = ? WHERE id = ? AND case_id = ?", (slot, acts[i]["id"], case["id"]))
        case_svc.bump_revision(db, case["id"])
        case_svc._mark_documents_review(db, case["id"])  # noqa: SLF001
    return [acts[i] for i in order]


def _polish_targets(case) -> list[tuple[int, dict, str]]:
    """다듬을 행위: 규칙 문장이 있고(사용자가 직접 고친 문장 제외) 아직 그 문장으로 다듬지 않은 것."""
    from ..services import allegation as AL  # noqa: PLC0415
    out = []
    for n, a in enumerate(case["acts"], 1):
        rule = AL.rule_sentence(case, a)
        if rule and plan.val(a["fields"], "polished_from") != rule:
            out.append((n, a, rule))
    return out


def _group_needed(case) -> bool:
    from ..services import allegation as AL_  # noqa: PLC0415
    return bool(AL_.shared_charges(case)) and not AL_.grouped(case)


def _show_disp(d: str, p: str | None) -> str:
    return d + (f" {p}" if p else "")
