"""메시지 내용 만들기(질문 글·예시·추천 문구 등).

대화 엔진(engine.py)을 나눈 조각(2026-12-15 구조 정리, 동작 변경 없음). engine이 이 이름들을 그대로 다시 내보낸다.
"""
from __future__ import annotations

import re
from ..services import cases as case_svc
from . import charges as CH
from . import concrete, late, plan, when  # noqa: F401
from . import questions as QS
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
from .questions.step2 import (  # noqa: F401
    _DUTY_NORM,
    _DUTY_REF,
    _ITEM_PICK,
    _PARTICLE_END,
    _PICK,
    _ai_option_pick,
    _cite_duty_items,
    _cites,
    _duty_choices,
    _duty_cite_any,
    _duty_cited,
    _duty_options,
    _duty_pick,
    _duty_pick_any,
    _duty_statement,
    _picks,
)
from .engine_slots import (  # noqa: F401
    _KOR_NUM,
    _PICK_ANY,
    _first_pick,
    _rejected_at,
)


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
    # 뒤 단계에서 다시 묻는 값의 예시는 앞 단계에서 이미 들은 값으로 보인다(2026-12-11 사용자 점검: 6단계 '실제로 언제 열렸나요'의
    # 예시는 5단계 출석통지서의 개최 일시). 정의의 prior_example = (앞서 들은 칸, 예시 꼴). 값이 없으면 고정 예시(C.EXAMPLE).
    prior = QS.of(slot).prior_example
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


