"""말이 가리킨 항목 찾기(2027-01-01): 부르는 이름(domain.fields.called)과 낱말로 칸을 찾고, 지금 질문이 묻는 칸을 가린다.
항목은 '범위/칸'으로 적는다('case/hearing_place', 비위 일시 'act/when', 자료 작성일 'materials/<id>/made_date')."""
from __future__ import annotations

import re

from ..domain import fields as F
from ..domain import ranks
from ..domain.util import known
from . import cells, copy as C, late_when, morph as MO, place as P, questions as QS, targets
from .amend_words import _dotted, _sq
from .engine_base import _ORD
from .engine_msgs import _show
from .questions.spec import ACT_FACTS


AI_FROM = 5  # 이 단계부터: 앞 단계의 고치는 말은 행위 질문·달라진 점이 따로 읽는다


def _acts(case: dict) -> list[dict]:
    return case.get("acts") or []


def _dated(case: dict, step: int) -> list[str]:
    """이 단계에 적힌 날짜·일시 칸."""
    return [f"case/{s.key}" for s in F.FIELDS.values() if s.scope == "case" and s.step == step and s.type in ("date", "datetime")
            and known(case["case_fields"].get(s.key))]


def _fits_when(t: str, name: str) -> bool:
    """'시간·시각'이라고 부르면 시각이 있는 칸만, '날짜·일시'면 날짜 칸도."""
    return F.FIELDS[t].type == "datetime" or (name not in ("시간", "시각") and F.FIELDS[t].type == "date")


def _generic(name: str, case: dict, step: int, near: str | None, mine: set[str]) -> list[str]:
    """'장소'·'일시'처럼 이름만으로는 가릴 수 없는 말이 가리키는 칸들: 지금 질문이 묻는 것이 먼저다."""
    place = name in F.GENERIC_PLACE
    own = [t for t in sorted(mine) if (t in ("act/location", "case/hearing_place") if place else t == "act/when" or (t in F.FIELDS and _fits_when(t, name)))]
    if own:
        return own
    if place:
        if near in ("case/hearing_datetime", "case/hearing_place"):
            return ["case/hearing_place"]
        return ["act/location"] if step < 5 or not known(case["case_fields"].get("hearing_place")) else ["act/location", "case/hearing_place"]
    if step < 5:
        return ["act/when"]
    here = [t for t in _dated(case, step) if _fits_when(t, name)]
    return here if len(here) == 1 else [t for k in range(5, step + 1) for t in _dated(case, k) if _fits_when(t, name)] + ["act/when"]


def _targets(name: str, case: dict, step: int, near: str | None, mine: set[str]) -> list[str]:
    """이름이 가리키는 칸들('case/hearing_place'). 없으면 [], 둘 이상이면 가릴 수 없는 이름이다."""
    hit = F.called().get(name)
    if hit:
        if hit == ("case/hearing_datetime",) and known(case["case_fields"].get("hearing_held_at")):
            return ["case/hearing_datetime", "case/hearing_held_at"]  # 연 뒤에는 예정 일시와 실제 일시가 따로 있다
        return list(hit)
    if name in F.GENERIC_PLACE | F.GENERIC_WHEN:
        return _generic(name, case, step, near, mine)
    for m in case.get("materials") or []:  # 자료마다의 작성일: '피해자 A 진술서 작성일'
        nm = _sq(str(known(m["fields"].get("name")) or "")).replace("의", "")
        if nm and name.replace("의", "") in {nm + d for d in ("작성일", "작성일자", "작성날짜")}:
            return [f"materials/{m['id']}/made_date"]
    return []


def label(t: str, case: dict) -> str:
    if t == "act/when":
        return "비위 일시"
    if t == "act/location":
        return "비위 장소"
    if t.startswith("materials/"):
        m = next(x for x in case["materials"] if x["id"] == t.split("/")[1])
        return f"{known(m['fields'].get('name'))} 작성일"
    s = F.FIELDS[t]
    return s.talk or s.label


def _now(t: str, case: dict, act: dict | None):
    """(지금 값, 한 번이라도 적힌 칸인가 — '모름'도 적힌 것이다)."""
    scope, key = t.split("/", 1)
    if scope == "act":
        cell = (act or {"fields": {}})["fields"].get("date_exact" if key == "when" else key)
    elif scope == "materials":
        cell = next(x for x in case["materials"] if x["id"] == key.split("/")[0])["fields"].get("made_date")
    elif scope == "member":
        return len(case.get("members") or []), bool(case.get("members"))
    else:
        cell = (case["subject"] if scope == "subject" else case["case_fields"]).get(key)
    return known(cell), bool(cell)


def shown(t: str, case: dict, act: dict | None) -> str:
    """화면·AI에 보이는 지금 값. 비위 일시는 시각까지."""
    v = str(_show(_now(t, case, act)[0]))
    tm = known(act["fields"].get("time_text")) if t == "act/when" and act else None
    return f"{v} {tm}" if tm else v


def _typed(t: str) -> bool:
    """값의 꼴을 검사할 수 있는 칸인가(날짜·이름·장소 등). 꼴을 보지 않는 글 칸('free')은 아니다."""
    scope = t.split("/")[0]
    return scope == "case" and (F.FIELDS[t].type in ("date", "datetime") or F.FIELDS[t].kind not in ("", "free"))


def _contradicts(old: str, t: str, case: dict, act: dict | None) -> bool:
    """말한 옛 값이 지금 적힌 값과 다른가('의결요구일은 3일이 아니라 2일' — 적힌 것은 1일): 다른 항목을 말했을 수 있어 확인하고 고친다."""
    now = _now(t, case, act)[0]
    if not old or now is None or t.startswith("member/") or t.endswith("/circumstance"):  # 동기는 말이 길어 글자로 견줄 수 없다
        return False
    d = late_when.dt_parts(_dotted(old))
    if re.match(r"\d{4}-\d{2}-\d{2}", str(now)):
        day = re.search(r"(\d{1,2})\s*일", old)
        said = [(d["y"], int(str(now)[:4])), (d["md"], str(now)[5:10]), (d["hm"], str(now)[11:16] or None),
                (int(day.group(1)) if day and not d["md"] else None, int(str(now)[8:10]))]
        return any(a is not None and b is not None and a != b for a, b in said)
    o = ranks.canonical(old) if t.endswith("/rank") else old
    return _sq(o) not in _sq(str(now)) and _sq(str(now)) not in _sq(o)


def answered(case: dict) -> list[str]:
    """값이 적힌 항목(고칠 수 있는 것)."""
    acts = list(ACT_FACTS) if len(_acts(case)) == 1 else []
    keys = [t for t, s in F.FIELDS.items() if s.scope in ("subject", "case") and t in F.named()]
    mats = [f"materials/{m['id']}/made_date" for m in case.get("materials") or []]
    return [t for t in [*keys, *acts, *mats] if _now(t, case, _acts(case)[0] if acts else None)[0] not in (None, "", [])]


def _kind(t: str) -> str:
    if t in ("act/when",) or t.startswith("materials/"):
        return "dated"
    s = F.FIELDS.get(t)
    return "place" if t in ("act/location", "case/hearing_place") else "dated" if s and s.type in ("date", "datetime") else t


def _nouns(text: str) -> set[str]:
    return {t.form for t in MO.toks(text) if t.tag in ("NNG", "NNP", "XR") and len(t.form) >= 2}


def words(t: str, case: dict) -> set[str]:
    """그 항목을 부르는 이름들에 든 낱말(장소·일시처럼 어느 항목에나 쓰는 말은 뺀다)."""
    names = [label(t, case), *F.names_of(t)]
    return {w for n in names for w in (*_nouns(n), *(re.sub(r"[를을]$", "", x) for x in n.split() if " " in n))} - F.GENERIC_PLACE - F.GENERIC_WHEN


def hits(t: str, case: dict, text: str) -> set[str]:
    """그 항목을 가리키는 낱말 가운데 말에 있는 것(띄어쓰기 무시)."""
    sq = _sq(text)
    return {w for w in words(t, case) if _sq(w) in sq}


def names_act(text: str, case: dict) -> bool:
    """비위사실을 가리킨 말인가: 비위·사건 같은 이름, 몇 번째 일, 또는 행위 칸에 적힌 값이 말에 있다.
    5단계부터는 이것이 없으면 행위 칸을 바꾸지 않는다 — '시각'·'장소'만 말한 것은 위원회·처분 쪽일 수 있다(2027-01-01, 혐의사실이 바뀌던 결함)."""
    sq = _sq(text)
    if re.search(r"(?:첫|두|세|네|다섯|\d)\s*번?\s*째\s*(?:일|행위|건|항)", text) or re.search(r"혐의\s*사실|행위|비위", text):
        return True
    for a in _acts(case):
        for t in ACT_FACTS:
            now = _now(t, case, a)[0]
            if hits(t, case, text) - {"이유"} or (isinstance(now, str) and len(now) >= 3 and _sq(now) in sq):
                return True
        for k in ("content", "title", "specific", "act_sentence"):  # 행위 글의 구절을 그대로 짚음
            v = known(a["fields"].get(k))
            if isinstance(v, str) and any(len(w) >= 2 and w in v for w in re.findall(r"[‘'\"“]([^’'\"”]+)[’'\"”]", text)):
                return True
    return False


def named_only(items: list[dict], text: str, case: dict, step: int) -> list[dict]:
    """5단계부터 비위사실을 가리키지 않은 말에서 읽은 행위 칸은 뺀다(names_act, 모든 읽기 경로 공통)."""
    if step < AI_FROM or not items or not any(i["path"].startswith("/acts/") for i in items) or names_act(text, case):
        return items
    return [i for i in items if not i["path"].startswith("/acts/")]


def _own_ts(mine: set[str]) -> list[str]:
    return sorted(t for t in mine if t in F.FIELDS or t in ("act/when", "act/location"))


def _names_other(p: str, ts: list[str], mine: set[str], case: dict) -> bool:
    """이 문장이 지금 질문의 것이 아닌 이미 답한 항목을 가리키는가('조치는 12월 17일에 났습니다'). 지금 묻는 항목을 그만큼 가리키면 답이다."""
    top = _most([*ts, *_own_ts(mine)], p, case)
    return bool(top) and not mine & set(top) and any(hits(t, case, p) - {"징계", "위원회"} for t in top)


def _most(ts: list[str], said: str, case: dict) -> list[str]:
    """said가 가리킨 낱말이 가장 많은 항목들(다른 항목이 가리킨 낱말을 모두 품은 것만). 가릴 수 없으면 여럿, 없으면 []."""
    why = {t: w for t in ts if (w := hits(t, case, said))}
    return [t for t in why if all(why[t] >= w for w in why.values())] or list(why)


def _by_name(name: str, ts: list[str], case: dict) -> int | None:
    """목록의 이름과 다르게 부른 항목('의결된 처분' → 의결 결과). 하나로 가려질 때만."""
    hit = [t for t in F.called().get(_sq(name), ()) if t in ts] or _most(ts, name, case)
    return ts.index(hit[0]) if len(hit) == 1 else None


_DESCRIBED = re.compile(r"^(?P<d>\S.*?)\s*(?P<k>날짜|날|때|시각|시점|곳|장소)(?P<j>은|는|이|가)\s+(?P<rest>\S.*)$")


def _described(clause: str, case: dict) -> tuple[list[str], str, str, str] | None:
    """'징계권자가 조치한 날은 12월 17일입니다', '비위가 있었던 곳은 …': 꾸미는 말로 풀어 쓴 항목 → (칸들, 나머지, 조사, 부른 말)."""
    m = _DESCRIBED.match(clause)
    if not m or not any(t.tag == "ETM" for t in MO.toks(m.group("d") + " " + m.group("k"))[-3:]):
        return None
    kind = "place" if m.group("k") in ("곳", "장소") else "dated"
    ts = _most([t for t in answered(case) if _kind(t) == kind], m.group("d"), case)
    return (ts, m.group("rest"), m.group("j"), _sq(m.group("d") + m.group("k"))) if ts else None


def _pick_act(case: dict, name: str, cur: cells.Question | None) -> tuple[dict | None, str]:
    """'두 번째 일 장소'의 일과 나머지 이름. 일이 하나면 그 일, 여럿이면 번호가 있어야 한다."""
    acts = _acts(case)
    m = re.match(r"^(첫|두|세|네|다섯|\d)번?째(?:일|행위|건|항)?(?:의)?", name)
    if m:
        n = _ORD.get(m.group(1))
        return next((a for a in acts if a["position"] == n), None), name[m.end():]
    return (acts[0] if len(acts) == 1 else None), name


def _narrow(ts: list[str], old: str, case: dict, act: dict | None, step: int) -> list[str]:
    """여러 항목을 가리키는 이름: 말한 옛 값과 어긋나는 항목을 빼고, 이 단계에서 물은 항목이 하나면 그것으로 본다."""
    if len(ts) < 2:
        return ts
    left = [t for t in ts if not _contradicts(old, t, case, act)] or ts
    here = [t for t in left if t in F.FIELDS and F.FIELDS[t].step == step]
    return here if len(here) == 1 else left


def _which(ts: list[str], nm: str, act: dict | None, said: str, case: dict) -> dict | None:
    """무엇을 고칠지 더 물어야 하나: 항목이 둘 이상 / 어느 일인지 / 새 값."""
    aid = act["id"] if act else None
    if len(ts) > 1:
        opts = "\n".join(f"{n}. {label(t, case)}({shown(t, case, act) if _now(t, case, act)[1] else C.AMEND_EMPTY})" for n, t in enumerate(ts, 1))
        return {"cands": ts, "value": said, "act": aid, "text": C.AMEND_WHICH.format(name=nm, opts=opts)}
    if ts[0].startswith("act/") and act is None:
        return {"which_act": ts[0], "value": said, "text": C.EDIT_WHICH.format(label=label(ts[0], case))}
    if not said:
        return {"target": ts[0], "act": aid, "text": C.AMEND_VALUE.format(label=label(ts[0], case))}
    return None


def _passed(t: str, step: int) -> bool:
    scope = t.split("/")[0]
    return scope in ("subject", "case") and F.FIELDS[t].step < step

def _target_of(path: str) -> str:
    """사건 정보 경로 → 항목('/acts/<id>/location' → 'act/location'). 위원은 직위 칸만 '위원 수'이고 제척·성별·출석은 다른 항목이다."""
    seg = path.strip("/").split("/")
    return {"acts": f"act/{seg[-1]}", "materials": f"materials/{seg[1]}/{seg[-1]}", "members": "member/count" if seg[-1] == "role" else f"members/{seg[-1]}"}.get(seg[0], "/".join(seg))


def _mine(case: dict, step: int, st: dict, cur: cells.Question | None) -> set[str]:
    """지금 질문이 묻는 칸(그 질문의 규칙이 읽는다)."""
    if cur is None:
        return set()
    out = {f"case/{k}" for k in P.asked(cur.slot)}
    try:
        paths = [i["path"] for i in targets.slot_items(cur, case, st)[0]]
    except Exception:  # noqa: BLE001
        paths = []
    out |= {_target_of(p) for p in paths}
    if any(x.startswith(("act/date", "act/time")) for x in out):
        out.add("act/when")
    covers = QS.of(cur.slot).covers  # 질문 정의에 적은, 그 답에 함께 들어 있는 항목
    out |= set(covers) - {"materials/made_date"}
    if "materials/made_date" in covers:
        out |= {f"materials/{m['id']}/made_date" for m in case.get("materials") or []}
    return out
