"""이미 답한 항목을 항목 이름으로 다시 말한 마디를 떼어 그 항목만 고친다(2027-01-01 사용자 지시: 기존에 입력한 것과 다른 정보의 수정을 정교하게).

'위원회 장소는 여단 소회의실로 변경되었습니다', '처분일 2026. 12. 19.', '본관 2층입니다. 계급은 병장으로 수정해 주세요.'
① 말을 문장·마디로 나눈다 ② 마디 첫머리의 항목 이름을 칸 약속 표(domain.fields.called)에서 **글자 그대로** 찾는다 — 이름의 일부만 맞는
것은 찾은 것이 아니다('위원회 장소'는 '장소'가 아니다) ③ 그 항목의 값 꼴로 읽고 검사한다. 날짜·일시는 말한 부분만 바꾼다
④ 둘 이상의 항목을 가리키는 이름('장소')이면 짐작하지 않고 묻는다 ⑤ 떼고 남은 말은 지금 질문의 답으로 돌려준다.
지금 질문이 묻는 항목과 아직 묻지 않은 항목은 대상이 아니다(예전 흐름이 읽는다). 모든 단계에 같은 규칙을 쓴다.
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from datetime import date

from ..domain import fields as F
from ..domain import ranks
from ..domain.util import known
from . import copy as C
from . import late
from . import morph as MO
from . import place as P
from . import plan
from . import revise as RV
from . import shape as SH

_JOSA = re.compile(r"(?:은|는|이|가|을|를|도|:|：)$")
# 고쳐 달라는·바뀌었다는 말: 값 뒤에 오는 꼴과 값 없이 온 꼴
_CHANGED = r"(?:변경|수정|정정|교체|조정|바꿔|바꾸|바뀌|바뀐|바뀜|바꼈|연기|앞당|늦추|늦춰|옮기|옮겨|옮겼|고쳐|고치|확인(?:되|됐|됨)|확정(?:되|됐|됨)|밝혀)"
_DONE = rf"(?:다시\s*)?{_CHANGED}\S*+(?:\s+(?:주|줘|줄|드리|드립|부탁|바랍|바라|바람|요청|요망|했|합|됐|되|됨|할|하|예정|필요)\S*+){{0,2}}+"  # '변경해 주시기 바랍니다'
_TO = re.compile(rf"^(?P<v>.+?)\s*(?:으로|로)\s*{_DONE}$")
_AFTER = re.compile(rf"(?:으로|로)\s*{_DONE}(?:,\s*|\s+)(?=\S)")  # 고치는 말이 끝난 자리: 뒤는 다른 말이다('…로 정정하고 | 의결요구로 건의합니다')
_TO_BARE = re.compile(r"^(?P<v>.+?)\s*(?:으로|로)$")  # '통보처를 인사처로, (입소 예정일을 …로 변경)': 서술어를 함께 쓰는 나열
_ONLY = re.compile(rf"^{_DONE}$")
_SO = re.compile(rf"^(?P<v>.+?)(?:이니|이므로|이라서?|이어서|여서)\s*{_DONE}$")  # '행정반이니 고쳐 주시고'
_RIGHT = re.compile(r"\s*(?:이|가)\s*맞(?:고|으며|습니다|아요|음|는데요?|네요)[,\s]*$")  # '행정반이 맞고'
_CLOSED = re.compile(r"(?:이고요?|(?:이었|였|했|됐|되었)(?:고요?|으며)|이며|맞고요?|맞으며)[,\s]*$")  # 값을 다 말한 마디의 끝: 뒤는 다른 말이다
_PAIR = re.compile(r"^(?P<a>.+?)\s*(?P<k>→|->|⇒|=>|에서(?=\s)|(?:이|가)?\s*(?:아니라|아니고|아닌|말고)(?=\s)|(?:이)?라고\s*(?:했|적었|썼|말했|말씀드렸)\S*(?=\s))\s*(?P<b>\S.*)$")
_TAIL = re.compile(r"(?:이고요?|이며|이구요|인데요?)[,\s]*$|(?<=[\d일월시분년])(?:고요?|며)[,\s]*$")
_FAR_DAYS = 180  # 해를 말하지 않아 적힌 해를 썼는데 반년 넘게 달라지면 해가 바뀐 것일 수 있다 — 짐작하지 않고 묻는다


@dataclass
class Amend:
    rest: str                                       # 지금 질문의 답으로 남은 말
    items: list[dict] = field(default_factory=list)
    same: list[str] = field(default_factory=list)   # 이미 그 값인 항목 이름
    ask: dict | None = None                         # 되물을 것({"text", "cands"|"target", "value"})
    notes: list[str] = field(default_factory=list)
    unread: list[tuple[str, dict]] = field(default_factory=list)  # 항목은 찾았으나 새 값을 읽지 못한 마디와, AI도 못 읽으면 물을 것
    placed: list[tuple[str, str]] = field(default_factory=list)  # 처음 채운 칸(이름, 말한 값) — 어디에 넣었는지 알린다

    def __bool__(self) -> bool:
        return bool(self.items or self.same or self.ask or self.notes)


def _e():
    from . import engine  # noqa: PLC0415
    return engine


def _readers() -> dict:
    from . import engine_slots  # noqa: PLC0415
    return engine_slots._READERS  # noqa: SLF001


# ---- 항목 이름 ----
def _sq(s: str) -> str:
    return re.sub(r"\s+", "", s)


def _heads(clause: str) -> list[tuple[str, str, str]]:
    """마디 첫머리에서 항목 이름이 될 수 있는 말(긴 것부터): (붙여 쓴 이름, 나머지 말, 조사 — 없으면 '')."""
    ws = clause.split()
    out = []
    for n in range(min(6, len(ws) - 1), 0, -1):
        head, rest = " ".join(ws[:n]), " ".join(ws[n:])
        bare = _JOSA.sub("", head)
        if bare != head and bare.strip():
            out.append((_sq(bare), rest, head[len(bare):]))
        out.append((_sq(head), rest, ""))
    return out


def _acts(case: dict) -> list[dict]:
    return case.get("acts") or []


def _dated(case: dict, step: int) -> list[str]:
    """이 단계에 적힌 날짜·일시 칸."""
    return [f"case/{s.key}" for s in F.FIELDS.values() if s.scope == "case" and s.step == step and s.type in ("date", "datetime")
            and known(case["case_fields"].get(s.key))]


def _targets(name: str, case: dict, step: int, near: str | None, mine: set[str]) -> list[str]:
    """이름이 가리키는 칸들('case/hearing_place'). 없으면 [], 둘 이상이면 가릴 수 없는 이름이다."""
    hit = F.called().get(name)
    if hit:
        if hit == ("case/hearing_datetime",) and known(case["case_fields"].get("hearing_held_at")):
            return ["case/hearing_datetime", "case/hearing_held_at"]  # 연 뒤에는 예정 일시와 실제 일시가 따로 있다
        return list(hit)
    if name in F.GENERIC_PLACE | F.GENERIC_WHEN:  # 이름만으로는 가릴 수 없는 말: 지금 질문이 묻는 것이 먼저
        own = [t for t in sorted(mine) if (t in ("act/location", "case/hearing_place") if name in F.GENERIC_PLACE else
                                           t == "act/when" or (t in F.FIELDS and F.FIELDS[t].type in (("datetime",) if name in ("시간", "시각") else ("date", "datetime"))))]
        if own:
            return own
    if name in F.GENERIC_PLACE:
        if near in ("case/hearing_datetime", "case/hearing_place"):
            return ["case/hearing_place"]
        return ["act/location"] if step < 5 or not known(case["case_fields"].get("hearing_place")) else ["act/location", "case/hearing_place"]
    if name in F.GENERIC_WHEN:
        if step < 5:
            return ["act/when"]
        own = [t for t in _dated(case, step) if name not in ("시간", "시각") or F.FIELDS[t].type == "datetime"]
        if len(own) == 1:
            return own
        return [t for k in range(5, step + 1) for t in _dated(case, k) if name not in ("시간", "시각") or F.FIELDS[t].type == "datetime"] + ["act/when"]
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
    v = str(_e()._show(_now(t, case, act)[0]))  # noqa: SLF001
    tm = known(act["fields"].get("time_text")) if t == "act/when" and act else None
    return f"{v} {tm}" if tm else v


def _typed(t: str) -> bool:
    """값의 꼴을 검사할 수 있는 칸인가(날짜·이름·장소 등). 꼴을 보지 않는 글 칸('free')은 아니다."""
    scope = t.split("/")[0]
    return scope == "case" and (F.FIELDS[t].type in ("date", "datetime") or F.FIELDS[t].kind not in ("", "free"))


# ---- 값 ----
def _noun(v: str) -> str:
    """'…소회의실이었습니다', '병장이었네요' → 이름만: 마지막 '이다'부터 끝까지가 어미뿐이면 뗀다."""
    tk = MO.toks(v)
    at = max((i for i, t in enumerate(tk) if t.tag == "VCP"), default=None)
    if at and all(t.tag.startswith(("E", "SF", "SP")) or t.tag == "JX" for t in tk[at + 1:]):
        return v[: tk[at].start].rstrip()
    return v


def _value(rest: str, josa: str = "", now: str = "") -> tuple[str, bool, str]:
    """(새 값을 말한 부분, 고치는 말이 있었나, 말한 옛 값). 값 없이 바뀌었다고만 했으면 ('', True, '')."""
    t = rest.strip().rstrip(".!~ ").strip()
    if _ONLY.match(t):
        return "", True, ""
    m = _TO.match(t) or (_TO_BARE.match(t) if josa in ("을", "를") else None)
    v, cue = (m.group("v"), True) if m else (t, False)
    so = None if m else _SO.match(t)
    v, cue = (so.group("v"), True) if so else (v, cue)
    p, old = _PAIR.match(v), ""
    if p and (p.group("k") != "에서" or _sq(ranks.canonical(p.group("a"))) in _sq(now) or _sq(p.group("a")) in _sq(now) or all(any(late.dt_parts(_dotted(x)).values()) for x in (p.group("a"), p.group("b")))):  # '본부에서 떨어진 창고'의 '에서'는 옛 값을 가리키지 않는다
        v, cue, old = p.group("b"), True, p.group("a").strip("‘’'\"“” ,")
    v = RV._LEAD.sub("", v.strip())  # noqa: SLF001 — '확인해 보니 3생활관'
    v = _TAIL.sub("", _noun(_RIGHT.sub("", v)).strip().strip("‘’'\"“” ")).strip()
    return _e().clean(v).strip(" ,"), cue, old


def _contradicts(old: str, t: str, case: dict, act: dict | None) -> bool:
    """말한 옛 값이 지금 적힌 값과 다른가('의결요구일은 3일이 아니라 2일' — 적힌 것은 1일): 다른 항목을 말했을 수 있어 확인하고 고친다."""
    now = _now(t, case, act)[0]
    if not old or now is None or t.startswith("member/") or t.endswith("/circumstance"):  # 동기는 말이 길어 글자로 견줄 수 없다
        return False
    d = late.dt_parts(_dotted(old))
    if re.match(r"\d{4}-\d{2}-\d{2}", str(now)):
        day = re.search(r"(\d{1,2})\s*일", old)
        said = [(d["y"], int(str(now)[:4])), (d["md"], str(now)[5:10]), (d["hm"], str(now)[11:16] or None),
                (int(day.group(1)) if day and not d["md"] else None, int(str(now)[8:10]))]
        return any(a is not None and b is not None and a != b for a, b in said)
    o = ranks.canonical(old) if t.endswith("/rank") else old
    return _sq(o) not in _sq(str(now)) and _sq(str(now)) not in _sq(o)


def _sentence_like(v: str) -> bool:
    """값 속에 문장 조각이 있는가(이음·끝맺음 어미, 주어·목적어·주제 조사). 이름·장소·부대 칸에 넣지 않는다 — 혐의사실 문장이 깨진다."""
    return any(t.tag in ("EC", "EF", "JKS", "JKO", "VCP") or (t.tag == "JX" and t.form in ("은", "는", "도")) for t in MO.toks(v))


def _predicate(v: str) -> bool:
    """서술어로 끝나는 말인가(이름·부대·장소 같은 값은 명사로 끝난다)."""
    tk = [t for t in MO.toks(v) if not t.tag.startswith("S") or t.tag in ("SN", "SL", "SH")]
    if tk:
        return tk[-1].tag in ("EF", "EC", "ETN", "EP", "ETM")
    return bool(re.search(r"(?:다|요|죠|음|함|됨)$", v))


def _dotted(v: str) -> str:
    """값 끝의 마침표를 떼면서 날짜의 점까지 떨어진 것을 되돌린다('12. 4' → '12. 4.')."""
    return v + "." if re.search(r"(?<!\d)\d{1,2}\.\s*\d{1,2}$", v) else v


def _merge(old: str | None, said: str, timed: bool, ask: list) -> str | None:
    E = _e()
    said = _dotted(said)
    if old:
        new = E._dt_merge(old if not timed or len(old) >= 16 else old + "     ", said, with_time=timed)  # noqa: SLF001
        if new and not late.dt_parts(said)["y"] and abs((date.fromisoformat(new[:10]) - date.fromisoformat(old[:10])).days) > _FAR_DAYS:
            ask.append("year")
            return None
        return new
    d = late.dt_parts(said)
    if not d["y"] or not d["md"] or (timed and not d["hm"]):
        return None
    return f"{d['y']:04d}-{d['md']}" + (f" {d['hm']}" if timed else "")


def _spoken(v: str) -> str:
    y, mo, d = v[:10].split("-")
    hm = v[11:].strip()
    t = f" {int(hm[:2])}시" + (f" {int(hm[3:])}분" if hm[3:] != "00" else "") if hm else ""
    return f"{y}년 {int(mo)}월 {int(d)}일{t}"


def _act_items(key: str, act: dict, said: str, case: dict, st: dict, extractor, why: list) -> list[dict] | None:
    """행위 칸은 그 칸을 처음 묻는 질문의 규칙으로 다시 읽는다."""
    E = _e()
    if key == "charge_category":
        return _charge(act, said, case, why)
    slot = {"when": "when", "location": "location", "target": "target", "circumstance": "circumstance"}[key]
    if key == "when":
        f = act["fields"]
        day, tm = known(f.get("date_exact")), known(f.get("time_text")) or ""
        if day:
            tm = tm if re.fullmatch(r"\d{2}:\d{2}", tm) else ""
            timed = bool(tm or late.dt_parts(said)["hm"])
            new = _merge(f"{day} {tm}".strip(), said, timed, why)
            if not new:
                return None
            said = _spoken(new)
    elif key == "circumstance":
        said += "로" if said.endswith("이유") else ""  # '…않았다는 이유로 수정': 고치는 말의 '로'가 이유의 조사이기도 하다
    elif _predicate(said) or _sentence_like(said):
        return None
    items, _c, follow, _f = E._answer(slot, plan.Question(slot, "", None, act["id"]), case, said, copy.deepcopy(st), extractor)  # noqa: SLF001
    if follow and not items:
        return None
    if key in ("location", "circumstance"):
        items = items + _in_text(key, items, act)
    return _same_person(items, act, case) if key == "target" else items


def _charge(act: dict, said: str, case: dict, why: list) -> list[dict] | None:
    """이미 정한 징계건명 고치기: 지금 계급의 표(별표 7·8)에 있는 공식 건명만 넣고, 아니면 가까운 건명을 알려 묻는다(2027-01-01)."""
    from . import charges as CH  # noqa: PLC0415
    if not known(act["fields"].get("charge_category")):
        return None
    cls = CH.subject_class(case)
    hit, near = CH.check_said(said, cls)
    if hit:
        return [_e()._it(f"/acts/{act['id']}/charge_category", hit)]  # noqa: SLF001
    near = near or CH.search(said, cls)
    if near:
        why.append(C.CHARGE_AMEND.format(said=said, table={"officer": "별표 7", "enlisted": "별표 8"}.get(cls or "", "별표 7·8"),
                                         near=", ".join(f"‘{x}’" for x in near), one=near[0]))
    return None


def _in_text(key: str, items: list[dict], act: dict) -> list[dict]:
    """장소·동기를 고치면 행위 글 속에 적힌 옛 장소·동기도 같이 바꾼다(문장과 칸이 어긋나지 않게)."""
    new = next((i["value"] for i in items if i["path"].endswith(f"/{key}")), None)
    old = known(act["fields"].get(key))
    if not new or not old or old == new:
        return []
    texts = {k: known(act["fields"].get(k)) for k in ("title", "content", "specific", "act_sentence")}
    return [_e()._it(f"/acts/{act['id']}/{k}", RV.swap(v, old, new)) for k, v in texts.items()  # noqa: SLF001
            if isinstance(v, str) and old in v]


def _same_person(items: list[dict], act: dict, case: dict) -> list[dict]:
    """상대방을 고쳐 말하면 관련자를 새로 더하지 않고 그 행위에만 연결된 사람의 기록을 고친다(피해자가 둘로 늘어나지 않게)."""
    old = str(known(act["fields"].get("target")) or "")
    was = next((p for p in case.get("parties") or [] if known(p["fields"].get("alias")) and known(p["fields"]["alias"]) in old
                and list(known(p["fields"].get("linked_act_ids")) or [act["id"]]) == [act["id"]]), None)
    if not was:
        return items
    return [{**i, "path": i["path"].replace("/parties/+1/", f"/parties/{was['id']}/")} for i in items]


def _memo_ok(said: str) -> bool:
    """조사도 고치는 말도 없이 '항목 값'으로만 적은 메모의 값인가: 짧은 명사구(조사가 붙은 낱말이 있으면 다른 문장이다)."""
    return len(said) <= 40 and not any(t.tag in ("JKS", "JKO", "JKB", "JKC", "JX", "JKQ") for t in MO.toks(said))


_MD = re.compile(r"\d{1,2}\s*월\s*\d{1,2}\s*일|\d{1,2}\.\s*\d{1,2}\.")
_HM = re.compile(r"\d{1,2}:\d{2}|\d{1,2}\s*시(?!\s*간)")


def _two_values(t: str, said: str) -> bool:
    """같은 종류의 값이 둘 이상 적혔는가(옛 값과 새 값): 어느 쪽인지 규칙이 고르지 않는다."""
    if _kind(t) == "when":
        return len(_MD.findall(_dotted(said))) > 1 or len(_HM.findall(said)) > 1
    return t.endswith("_disposition") and len({m.group(0) for m in late._DISP.finditer(said)}) > 1  # noqa: SLF001


def _read(t: str, act: dict | None, said: str, case: dict, st: dict, extractor, why: list, cue: bool = True) -> list[dict] | None:
    """그 칸의 값으로 읽은 항목. 그 칸의 꼴이 아니면 None. cue: 고치는 말이 있었나(없으면 칸의 모양을 더 엄하게 본다)."""
    E = _e()
    scope, key = t.split("/", 1)
    it = E._it  # noqa: SLF001
    if _two_values(t, said):
        return None
    if scope == "act":
        return _act_items(key, act, said, case, st, extractor, why)
    if scope == "materials":
        v = _merge(_now(t, case, None)[0], said, False, why)
        return [it(f"/{t}", v)] if v else None
    if scope == "member":
        n = re.search(r"(\d+)\s*(?:명|인)", said)
        got, _c, follow, _f = late._resized(int(n.group(1)), case) if n else ([], [], None, [])  # noqa: SLF001
        if follow and got == []:
            why.append(follow)
        return got or None
    spec = F.FIELDS[t]
    if spec.type in ("date", "datetime"):
        v = _merge(_now(t, case, None)[0], said, spec.type == "datetime", why)
        return [it(f"/{t}", v)] + ([it(f"/case/{P._STATUS[key]}", "delivered")] if key in P._STATUS else []) if v else None  # noqa: SLF001
    if key in ("decision_disposition", "final_disposition"):
        m = late._DISP.search(said)  # noqa: SLF001
        if not m:
            return None
        per = re.sub(r"\s+", "", m.group(2)) if m.group(2) else None
        pk = f"/case/{key.split('_')[0]}_period"
        out = [it(f"/{t}", late._disp(m))]  # noqa: SLF001
        if per or known(case["case_fields"].get(pk[6:])):
            out.append(it(pk, per) if per else it(pk, None, "not_applicable"))
        cf = case["case_fields"]
        if key == "decision_disposition" and known(cf.get("authority_action")) == "확인" and known(cf.get("final_disposition")):
            out += [{**i, "path": i["path"].replace("/decision_", "/final_")} for i in out]  # '확인'이면 최종 처분은 의결한 처분과 같다
        return out
    if spec.type != "text" or len(said) > spec.max_length:
        return None
    if key in ("rank", "rank_at_act"):
        r = ranks.find(said, r"$")
        return [it(f"/{t}", r)] if r and _sq(r) == _sq(said) else None
    if key == "name":
        return [it(f"/{t}", said)] if re.fullmatch(r"[가-힣]{2,5}(?<!니다)(?<!어요)(?<!아요)(?<!없음)(?<!모름)", said) else None  # 이름은 형태소 분석이 자주 틀린다('김가람')
    if key == "service_number":
        m = E._SERVICE_NO.search(said)  # noqa: SLF001
        return [it(f"/{t}", m.group(0))] if m else None
    slots = P.SLOT_OF.get(key) or ((key,) if key in _readers() else ())  # 2~4단계의 글 칸은 질문 이름이 칸 이름이다
    if spec.kind in ("text", "short") and len(slots) == 1:  # 그 항목을 처음 묻는 질문의 규칙으로 읽는다('없습니다' → '없음', 기록 끝맺음 등)
        got = E._answer(slots[0], plan.Question(slots[0], ""), case, said, copy.deepcopy(st), extractor)[0]  # noqa: SLF001
        return got if any(i["path"] == f"/{t}" for i in got) and all(i["path"].startswith("/case/") for i in got) else None
    if spec.kind in ("text", "free"):
        v = late.shape(key, said, case)
    else:
        if _predicate(said) or _sentence_like(said):
            return None
        v = late.shape(key, said, case) if key not in P.FIELDS or (P.hard_why_not if cue else P.why_not)(key, said) is None else None
    return [it(f"/{t}", v)] if v else None


# ---- 개조식으로 적은 비위사실 ----
_MEMO_ITEM = re.compile(r"(?:^|(?<=[\n,;/]))\s*(?:[-*•○◦·]|\d+[.)])?\s*(?P<k>(?:비위|행위|사건|발생)?\s*(?:일시|일자|날짜|장소)|상대방|피해자|대상|"
                        r"(?:비위|행위|혐의|사건)?\s*내용|행위|비위사실|동기|경위|이유|사유)\s*[:：]\s*")
_PERSON = re.compile(r"^(?:피해자|목격자|참고인|관련자)\s?[A-Z갑을병정](?:\s*\([^()]*\))?$")
_BODY_HEAD = re.compile(r"^(?:왼쪽|오른쪽|양쪽|양)?\s*(?:신체|얼굴|머리|이마|뺨|볼|턱|입|코|눈|귀|목|멱살|어깨|가슴|배|복부|등|허리|옆구리|팔|손|손목|엉덩이|허벅지|다리|종아리|무릎|정강이|발)\S{0,2}(?:을|를)(?=\s)")


def prose(text: str) -> str | None:
    """'일시: … / 장소: … / 상대방: … / 내용: …'나 '일시, 장소, 상대방, 행위'로 적은 비위사실을 한 문장으로 잇는다(적은 낱말만 쓴다).
    행위 내용이 없거나 어느 부분인지 가릴 수 없으면 None(예전처럼 말 그대로 읽는다)."""
    got: dict[str, str] = {}
    hits = list(_MEMO_ITEM.finditer(text or ""))
    if len(hits) >= 2 and not text[: hits[0].start()].strip():
        for m, nx in zip(hits, [*hits[1:], None]):
            k = _sq(m.group("k"))
            key = ("when" if k.endswith(("일시", "일자", "날짜")) else "place" if k.endswith("장소") else "who" if k in ("상대방", "피해자", "대상") else
                   "why" if k in ("동기", "경위", "이유", "사유") else "what")
            v = text[m.end(): nx.start() if nx else len(text)].strip().strip(",;/").strip()
            if key in got:  # 일이 여럿이면 한 문장으로 잇지 않는다
                return None
            got[key] = v
    else:
        seg = [x.strip() for x in re.split(r",\s*|\n+", (text or "").strip().rstrip(".")) if x.strip()]
        if not 3 <= len(seg) <= 5 or not late.dt_parts(seg[0])["md"] or late._without_dt(seg[0]):  # noqa: SLF001
            return None
        got = {"when": seg[0], "what": seg[-1]}
        for x in seg[1:-1]:
            key = "when" if any(late.dt_parts(x).values()) and not late._without_dt(x) else "who" if _PERSON.match(x) else "place"  # noqa: SLF001
            if key == "when":
                got["when"] += " " + x
            elif key in got or (key == "place" and (P.why_not("hearing_place", x) or not _memo_ok(x))):
                return None
            else:
                got[key] = x
        if "who" not in got and "place" not in got:
            return None
    if not got.get("what"):
        return None
    who = got.get("who", "")
    if who and _sq(who.split("(")[0]) not in _sq(got["what"]):
        who += "의" if _BODY_HEAD.match(got["what"]) else "에게"
    else:
        who = ""
    place = got.get("place", "")
    out = " ".join(x for x in (got.get("when", "").rstrip(","), place + ("" if not place or place.endswith("에서") else "에서"), who, got["what"]) if x)
    why = re.sub(r"(?:이유|때문)(?:입니다|임|이었\S*|였\S*)?$", "", got.get("why", "").rstrip(". ")).strip()
    return out + (f". 이유: {why}" if why else "")


# ---- 마디 ----
def _clauses(text: str, starts) -> list[str]:
    """문장으로, 문장 안에서는 쉼표·이음 어미 뒤가 항목 이름으로 시작할 때만 나눈다."""
    out: list[str] = []
    for sent in SH.sentences((text or "").strip()):  # 날짜의 마침표('2026. 12. 16.')는 문장 끝이 아니다
        cur = ""
        for piece in re.split(r"(?<=,)\s+|\s*[;/]\s+|\n+", sent):
            for c in (MO.split_clauses(piece) if MO.on("k") else [piece]):
                if cur and (starts(c) or (starts(cur) and (_e()._TOPIC.match(c) or (_CLOSED.search(cur) and not _ONLY.match(c.rstrip(".!~ ")))))):  # noqa: SLF001 — 항목을 말한 마디 뒤의 새 주제('건의는 …')
                    out.append(cur)
                    cur = c
                else:
                    cur = f"{cur} {c}".strip()
        if cur.strip():
            out.append(cur)
    cut: list[str] = []
    for c in out:
        m = _AFTER.search(c) if starts(c) else None
        cut += [c[: m.end()], c[m.end():]] if m else [c]
    out = cut
    return [x.strip(" ,") for x in out if x.strip(" ,")]


def _asks(clause: str) -> bool:
    return "?" in clause or MO.asks(clause) or bool(P._WHWORD.search(clause))  # noqa: SLF001


def _pick_act(case: dict, name: str, cur: plan.Question | None) -> tuple[dict | None, str]:
    """'두 번째 일 장소'의 일과 나머지 이름. 일이 하나면 그 일, 여럿이면 번호가 있어야 한다."""
    acts = _acts(case)
    m = re.match(r"^(첫|두|세|네|다섯|\d)번?째(?:일|행위|건|항)?(?:의)?", name)
    if m:
        n = _e()._ORD.get(m.group(1))  # noqa: SLF001
        return next((a for a in acts if a["position"] == n), None), name[m.end():]
    return (acts[0] if len(acts) == 1 else None), name


# 프로그램에 고쳐 달라는 말('…로 고쳐 주세요', '오타가 있네요', '잘못 적었습니다')과, 고치는 말일 수도 있는 말('… 아니라 …', '…가 맞습니다')
_ASK_FIX = re.compile(r"(?:변경|수정|정정|교체|바꿔|바꾸|고쳐|고치|맞춰)\S*\s*(?:주|줘|부탁|바랍|바라|바람|요청|요망|드리|드립|합니다|해야|할게|하겠)|(?:바꿔|고쳐)야|오타|오기"
                      r"|(?:잘못|틀리게)\s*(?:\S+\s+)?(?:적|쓴|썼|입력|기재|기록|들어|넣|됐|되)|틀렸|틀린")
_MAY_FIX = re.compile(_CHANGED + r"|아니라|아니고|아닌|말고|맞습|맞아|맞는|맞음|실제로는|→|->|라고\s*(?:했|적었|썼|말)|라\s*(?:했|적었|썼)|적었는데|잘못")
_NO = re.compile(r"(?:아니(?:요|오|에요|예요|야)?|아뇨|아닙니다)(?:[,.]?(?:그대로|고치지|바꾸지|수정하지)\S*)?")  # '고칠까요?'에 아니라고 한 말(띄어쓰기 뺌)
_AI_FROM = 5  # 이 단계부터: 앞 단계의 고치는 말은 행위 질문·달라진 점이 따로 읽는다


def from_said(t: str, new: str, now: str, text: str) -> list[str] | None:
    """AI가 낸 새 값에서 지금 값과 달라진 부분들. 말에 없는 것이 섞였거나 달라진 것이 없으면 None.
    AI는 말한 부분을 지금 값과 합쳐 내기도 한다('같은 날 16:20' → '2026. 12. 8. 16:20') — 합친 것은 받아들이고 지어낸 것은 버린다."""
    if _kind(t) == "when":
        d, n = late.dt_parts(_dotted(new)), late.dt_parts(_dotted(now))
        diff = [k for k in ("y", "md", "hm") if d[k] is not None and d[k] != n[k]]
        nums = {int(x) for x in re.findall(r"\d+", text)}
        nums |= {x + 12 for x in nums if x < 12} if re.search(r"오후|저녁|밤|낮", text) else set()
        nums |= {0} | ({30} if re.search(r"시\s*반", text) else set()) | {x + 2000 for x in nums if 20 <= x < 100}
        was = [int(x) for x in re.findall(r"\d+", str(n["md"] or ""))]
        got = [int(x) for k in diff for i, x in enumerate(re.findall(r"\d+", str(d[k]))) if not (k == "md" and was[i: i + 1] == [int(x)])]
        return [str(x) for x in got] if diff and all(x in nums for x in got) else None
    ws = [w for w in new.split() if w not in now.split()]
    return ws if ws and all(_sq(w) in _sq(text) for w in ws) else None


def _best(t: str, ts: list[str], text: str, case: dict, act: dict | None, step: int) -> list[str]:
    """AI가 고른 항목, 또는 말이 더 뚜렷이 가리킨 같은 종류의 항목. 똑같이 가리키는 항목이 더 있으면 모두(묻는다). 가리킨 낱말이 없으면 []."""
    why = {o: hits(o, case, text) for o in ts if _kind(o) == _kind(t)}
    if not why[t]:
        return []
    more = [o for o in why if why[o] > why[t]]
    if more:
        top = [o for o in more if all(why[o] >= why[x] for x in more)]
        return top if len(top) == 1 else more
    same = [o for o in why if why[o] == why[t]]
    return _narrow(same, "", case, act, step) if len(same) > 1 else same


def _ai_fix(res: Amend, t: str, ts: list[str], new: str, parts: list[str], said_all: str, blank: bool, act: dict | None, case: dict, step: int,
            st: dict, extractor) -> set[int]:
    """AI가 고른 항목·새 값을 확인해 반영하거나 묻는다. 돌려줌: 그 값이 든 문장의 순번(받아들이지 않았으면 빈 집합)."""
    cands = _best(t, ts, said_all, case, act, step)
    bits = from_said(cands[0], new, shown(cands[0], case, act), said_all) if cands else None
    where = {i for i, p in enumerate(parts) if bits and any(re.search(rf"(?<!\d){b}(?!\d)", p) if b.isdigit() else _sq(b) in _sq(p) for b in bits if b != "0")}
    if not bits or any(SH.conjecture(parts[i]) for i in where):
        return set()  # 그 항목을 가리킨 낱말이 말에 없거나, 말에 없는 값이거나, 짐작일 뿐이면 넣지 않는다
    if blank and res.ask and res.ask.get("target") in (*cands, None):
        res.ask = None  # 새 값을 찾았다
    if len(cands) > 1:
        res.ask = res.ask or _which(sorted(cands, key=ts.index), "·".join(sorted(hits(t, case, said_all))), act, new, case)
        return where
    t, now = cands[0], str(_now(cands[0], case, act)[0] or "")
    merged = any(_sq(w) not in _sq(said_all) for w in new.split())  # AI가 지금 값과 합쳐 낸 값
    sent = next((p for p in parts if bits[0] in p), "")
    old = "" if _kind(t) == "when" or merged else _old_part(now, sent[: sent.find(bits[0])])
    said = _swap(now, old, new) if old else _value(new)[0]
    if not _set(res, t, act, said, case, st, extractor):
        res.ask = res.ask or {"target": t, "act": act["id"] if act else None, "text": C.AMEND_UNREAD.format(said=said, label=label(t, case))}
    return where


def _own_ts(mine: set[str]) -> list[str]:
    return sorted(t for t in mine if t in F.FIELDS or t in ("act/when", "act/location"))


def _names_other(p: str, ts: list[str], mine: set[str], case: dict) -> bool:
    """이 문장이 지금 질문의 것이 아닌 이미 답한 항목을 가리키는가('조치는 12월 17일에 났습니다'). 지금 묻는 항목을 그만큼 가리키면 답이다."""
    top = _most([*ts, *_own_ts(mine)], p, case)
    return bool(top) and not mine & set(top) and any(hits(t, case, p) - {"징계", "위원회"} for t in top)


def _asks_fix(p: str) -> bool:
    """프로그램에 고쳐 달라는 말인가. '김가성으로 적어야 합니다'(값 + 조사 '(으)로' + 적다)도 — '따로 써야 하는'의 '로'는 조사가 아니다."""
    if _ASK_FIX.search(p):
        return True
    tk = MO.toks(p)
    return any(a.tag == "JKB" and a.form in ("로", "으로") and b.tag == "VV" and b.form in ("적", "쓰") and c.form in ("어야", "아야")
               for a, b, c in zip(tk, tk[1:], tk[2:]))


def _fixes(p: str, text: str, ts: list[str], mine: set[str], cur: plan.Question | None, case: dict, st: dict, extractor) -> bool:
    """AI에게 보일 문장인가: 고쳐 달라는 말이거나, 고치는 말일 수 있거나 다른 항목을 가리키는데 지금 질문의 답으로 읽히지 않는 말."""
    if _asks_fix(p):
        return True
    free = any(t in F.FIELDS and F.FIELDS[t].kind in ("text", "free") for t in mine)  # 글 칸은 무슨 말이든 답으로 읽혀 가르는 근거가 못 된다
    if _MAY_FIX.search(p) and (free or _asks_fix(text)):
        return True
    return bool(_MAY_FIX.search(p) or _names_other(p, ts, mine, case)) and not _answers(p, cur, case, st, extractor)


def _answers(p: str, cur: plan.Question | None, case: dict, st: dict, extractor) -> bool:
    """지금 질문의 규칙이 이 문장을 답으로 읽는가('교육대로 통보해요'): 읽으면 다른 항목을 고치는 말로 보지 않는다."""
    if cur is None or cur.slot not in late.SPECS:
        return False
    return bool(_e()._answer(cur.slot, cur, case, p, copy.deepcopy(st), extractor)[0])  # noqa: SLF001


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
    kind = "place" if m.group("k") in ("곳", "장소") else "when"
    ts = _most([t for t in answered(case) if _kind(t) == kind], m.group("d"), case)
    return (ts, m.group("rest"), m.group("j"), _sq(m.group("d") + m.group("k"))) if ts else None


def _on_old_value(res: Amend, p: str, case: dict) -> bool:
    """방금 고친 항목의 옛 값이 틀렸다는 말뿐인 문장('15일은 잘못 넣은 겁니다'): 더 고칠 것이 없다."""
    nums = re.findall(r"\d+", p)
    was = [known(case["case_fields"].get(i["path"].rsplit("/", 1)[-1])) for i in res.items if i["path"].startswith("/case/")]
    return bool(nums and _asks_fix(p) and any(isinstance(v, str) and {int(x) for x in nums} <= {int(x) for x in re.findall(r"\d+", v)} for v in was))


def _ask_unread(res: Amend) -> Amend:
    """새 값을 읽지 못한 마디를 떼고 그 항목의 새 값을 묻는다."""
    for clause, ask in res.unread:
        res.ask = res.ask or ask
        res.rest = res.rest.replace(clause, "", 1).strip(" .,")
    return res


def read_rest(res: Amend, said_all: str, case: dict, step: int, st: dict, cur: plan.Question | None, extractor, fixer) -> Amend:
    """규칙이 떼어 내지 못한 말 가운데 고치는 말을 AI가 읽는다. 읽지 못하면: 고쳐 달라는 말이 뚜렷할 때만 저장하지 않고 묻고, 아니면 그대로 둔다."""
    text, blank = res.rest, bool(res.ask and "value" not in res.ask and "cands" not in res.ask)  # blank: 무엇을 고칠지만 말하고 새 값은 다른 문장에 있다
    if step < _AI_FROM or not text.strip() or (res.ask and not blank) or _e()._member_resize(case, step, text):  # noqa: SLF001 — 위원 수를 다시 말한 것은 late가 읽는다
        return _ask_unread(res)
    parts = SH.sentences(text.strip())
    if any(_on_old_value(res, p, case) for p in parts):
        parts = [p for p in parts if not _on_old_value(res, p, case)]
        res.rest = text = " ".join(parts)
    mine, act = _mine(case, step, st, cur), (_acts(case)[0] if len(_acts(case)) == 1 else None)
    ts = [t for t in answered(case) if t not in mine]
    fixing = [p for p in parts if not _asks(p) and _fixes(p, text, ts, mine, cur, case, st, extractor)]
    if not fixing and not res.unread:
        return res
    got = fixer([(label(t, case), shown(t, case, act)) for t in ts], cur.text if cur else "", said_all if blank else text,
                lambda name: _by_name(name, ts, case)) if fixer else None
    used: set[int] = set()
    for n, quote in got or []:
        if any(quote in p and p not in fixing for p in parts) or any(quote in p and mine & set(_most([ts[n], *_own_ts(mine)], p, case)) for p in parts):
            continue  # 그 값은 지금 질문의 항목을 말한 문장에 있다
        used |= _ai_fix(res, ts[n], ts, quote, parts, said_all, blank, act, case, step, st, extractor)
    clear = {i for i, p in enumerate(parts) if p in fixing and (_asks_fix(p) or _MAY_FIX.search(p))}
    if used:
        picked = [ts[n] for n, _q in got]
        for i in clear - used:
            used.add(i)
            if any(hits(t, case, parts[i]) for t in ts) and not any(hits(t, case, parts[i]) for t in picked):
                res.notes.append(C.AMEND_LEFT.format(t=parts[i].rstrip(" .")))  # 다른 항목을 고치는 말인데 읽지 못했다
    elif res.unread:
        return _ask_unread(res)
    elif not blank and not any(_asks_fix(p) for p in fixing):
        return res  # 고치는 말인지 뚜렷하지 않다: 지금 질문의 답으로 둔다
    else:
        used = clear | {i for i, p in enumerate(parts) if any(late.dt_parts(p).values()) and p in fixing and _names_other(p, ts, mine, case)}  # 고칠 항목을 말한 이웃 문장
        res.ask = res.ask or {"text": C.AMEND_WHICH_ITEM}
    res.rest = " ".join(p for i, p in enumerate(parts) if i not in used)
    return res


def answered(case: dict) -> list[str]:
    """값이 적힌 항목(고칠 수 있는 것)."""
    acts = ["act/when", "act/location", "act/target", "act/circumstance"] if len(_acts(case)) == 1 else []
    keys = [t for t, s in F.FIELDS.items() if s.scope in ("subject", "case") and t in F.named()]
    mats = [f"materials/{m['id']}/made_date" for m in case.get("materials") or []]
    return [t for t in [*keys, *acts, *mats] if _now(t, case, _acts(case)[0] if acts else None)[0] not in (None, "", [])]


def _kind(t: str) -> str:
    if t in ("act/when",) or t.startswith("materials/"):
        return "when"
    s = F.FIELDS.get(t)
    return "place" if t in ("act/location", "case/hearing_place") else "when" if s and s.type in ("date", "datetime") else t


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


def _swap(now: str, old: str, new: str) -> str:
    """적힌 값의 일부를 바꾼다. 새 값 끝의 낱말이 바로 뒤에 이미 적혀 있으면 겹쳐 쓰지 않는다('본관 2층 회의실' + 2층 → '3층 회의실')."""
    tail, ws = now[now.find(old) + len(old):].split(), new.split()
    n = next((k for k in range(min(len(tail), len(ws) - 1), 0, -1) if ws[-k:] == tail[:k]), 0)
    return RV.swap(now, old, " ".join(ws[: len(ws) - n]))


def _old_part(now: str, before: str) -> str:
    """새 값 앞에서 말한 옛 값이 적힌 값의 일부이면 그 부분('2층이 아니라 3층 회의실' — 적힌 값 '본관 2층 회의실' → '2층')."""
    m = _PAIR.match(before + "x") or re.match(r"^(?P<a>.+?)(?:이|가)?\s*(?:아니라|아니고|아닌|말고)\s*$", before)
    a = (m.group("a") if m else "").split()
    for n in range(len(a), 0, -1):
        part = " ".join(a[-n:])
        if part == now:
            return ""  # 적힌 값 전체를 옛 값으로 말했다: 새 값이 통째로 들어간다
        if len(part) >= 2 and part in now:
            return part
    return ""


def names_act(text: str, case: dict) -> bool:
    """비위사실을 가리킨 말인가: 비위·사건 같은 이름, 몇 번째 일, 또는 행위 칸에 적힌 값이 말에 있다.
    5단계부터는 이것이 없으면 행위 칸을 바꾸지 않는다 — '시각'·'장소'만 말한 것은 위원회·처분 쪽일 수 있다(2027-01-01, 혐의사실이 바뀌던 결함)."""
    sq = _sq(text)
    if re.search(r"(?:첫|두|세|네|다섯|\d)\s*번?\s*째\s*(?:일|행위|건|항)", text) or re.search(r"혐의\s*사실|행위|비위", text):
        return True
    for a in _acts(case):
        for t in ("act/when", "act/location", "act/target", "act/circumstance"):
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
    if step < _AI_FROM or not items or not any(i["path"].startswith("/acts/") for i in items) or names_act(text, case):
        return items
    return [i for i in items if not i["path"].startswith("/acts/")]


def take(case: dict, step: int, st: dict, cur: plan.Question | None, text: str, extractor, fixer=None) -> Amend:
    """말에서 이미 답한 항목을 고친 마디를 떼어 낸다."""
    return read_rest(_take(case, step, st, cur, text, extractor), text, case, step, st, cur, extractor, fixer)


_ANNOUNCE = re.compile(r"^[가-힣\s]{0,16}?(?:고칠게요|고치겠습니다|고칩니다|(?:정정|수정)(?:하겠습니다|할게요|합니다|드립니다|드릴게요|함|사항(?:입니다|임)?))[.!\s:]*$")


def _join(keep: list[str], text: str) -> str:
    """남은 마디를 잇는다. 사이에서 떼어 낸 말이 없으면 친 그대로 잇고, 있으면 문장으로 끊는다
    ('사유는 합의했고 초범이라서요'에서 '사유는'만 떼었는데 '합의했고. 초범이라서요'가 되지 않게)."""
    if len(keep) < 2:
        return keep[0] if keep else ""
    out, at = "", 0
    for x in keep:
        i = text.find(x, at)
        between = text[at:i] if i >= 0 else None
        if out and between is not None and not re.search(r"[가-힣A-Za-z0-9]", between):
            out += re.sub(r"\s+", " ", between) or " "
        elif out:
            out += " " if out.endswith((".", "!", "?")) else ". "
        out += x
        at = i + len(x) if i >= 0 else at
    return out if out.endswith((".", "!", "?")) else out + "."


def _take(case: dict, step: int, st: dict, cur: plan.Question | None, text: str, extractor) -> Amend:
    mine = _mine(case, step, st, cur)
    near: str | None = None

    def find(clause: str):
        if "각각" in clause:
            return None  # '조치일과 처분일을 각각 …, …로': 값과 항목의 짝을 규칙으로 짓지 않는다
        d = _described(clause, case)
        if d:
            return d[0], _acts(case)[0] if len(_acts(case)) == 1 else None, d[1], d[2], d[3]
        for name, rest, josa in _heads(clause):
            act, nm = _pick_act(case, name, cur)
            if nm in F.GENERIC_WHY:
                v = _value(rest, josa)  # '이유는 …' 또는 고치는 말·옛 값이 함께 있는 말만('이유도 없이 …'·'사유가 생겨서 …'는 이름이 아니다)
                ts = _reasons(case, step, st, cur, mine, text, clause, v) if josa in ("은", "는", ":", "：") or (josa and josa != "도" and (v[1] or v[2])) else []
                return (ts, act, rest, josa, nm) if ts else None
            pair = re.split(r"(?:과|와|및|·)", nm) if _ONLY.match(rest.rstrip(".!~ ")) else []
            if len(pair) > 1 and all(_targets(x, case, step, near, mine) for x in pair):  # '소속과 직책이 변경되었습니다'
                return pair, None, rest, josa, nm
            if nm in F.GENERIC_PLACE | F.GENERIC_WHEN and not near and not _value(rest, josa)[1]:
                return None  # '날짜는 2026. 11. 28.입니다': 무엇의 날짜인지 알 수 없다 — 지금 질문의 답으로 둔다(고치는 말이 있을 때만 고침)
            ts = [t for t in _targets(nm, case, step, near, mine) if t.split("/")[0] != "act" or _acts(case)]
            if ts:
                return ts, act, rest, josa, nm
        return None

    keep: list[str] = []
    res, cut = Amend(""), False
    starts = lambda c: find(c) is not None or any(nm in F.GENERIC_PLACE | F.GENERIC_WHEN for nm, _r, _j in _heads(c))  # noqa: E731
    parts = _clauses(text, lambda c: starts(SH.lead_off(c))) if "각각" not in text else SH.sentences(text.strip())
    for clause in parts:
        hit = None if _asks(clause) else find(SH.lead_off(clause))
        if hit is None:
            keep.append(clause)
            near = None
            continue
        if hit[4] in F.GENERIC_PLACE | F.GENERIC_WHEN and not _value(hit[2], hit[3])[0] and len(parts) > 1:
            keep.append(clause)  # '…24일이었네요. 일자 정정 부탁드리고': 무엇의 일자인지는 다른 마디가 말했다
            continue
        near = hit[0][0] if len(hit[0]) == 1 else near
        other = hit[4] in F.GENERIC_WHY and cur is not None and cur.slot == "more_acts"  # '이유는 …'만으로는 새 일이 아니다: 적힌 일의 동기
        left = _clause(res, clause, hit, mine - set(hit[0]) if other else mine, case, step, st, extractor)
        cut = cut or left != clause
        if left:
            keep.append(left)
    if res.items:
        keep = [x for x in keep if not _ANNOUNCE.match(x.strip())]  # '하나만 고칠게요': 고칠 것을 이미 고쳤다
    res.rest = text if not cut else _join(keep, text)
    res.rest = _own(res.rest, mine, case, step)  # 떼어 낸 것이 없으면 말을 바꾸지 않는다(글 한 칸을 묻는 질문의 이름표·요청 말끝만 뗀다)
    return res


_PLEASE = re.compile(r"(?:으로|로|라고|고)\s*(?:적어|기재해?|기록해?|작성해?|표시해?|써|넣어|입력해?|해)\s*(?:주\S*|부탁\S*|바랍니다|바람|요망)\s*[.!]*$")


def _reasons(case: dict, step: int, st: dict, cur: plan.Question | None, mine: set[str], text: str, clause: str, value: tuple) -> list[str]:
    """'이유는·사유는'이라고만 부른 마디가 가리킬 수 있는 칸. 이름만으로는 비위 동기인지 건의·유예의 사유인지 가릴 수 없다(2027-01-01: 건의
    질문에서 비위 동기를 고쳐 말하면 의결불요구 사유로 저장되던 결함). 예전처럼 지금 질문의 답으로 둘 말이면 []."""
    if cur is None or cur.slot in ("acts", "change"):
        return []
    own = [t for t in F.REASONS if t in mine] if cur.slot != "more_acts" else []
    if own or any(t in F.FIELDS and F.FIELDS[t].kind in ("text", "free") for t in mine):
        return own  # 지금 질문이 그 사유를 묻거나, 글을 그대로 받는 질문이다
    said, cue, old = value
    rest = text.replace(clause, "", 1).strip(" .,!~")
    if not said or (rest and not P.asks_wait(rest)) or st.get("pending") or re.search("|".join(F.GENERIC_WHY), cur.text):
        return []  # '의결요구로 건의합니다. 사유는 …': 함께 말한 답의 사유다. '제척·기피·회피 사유'를 되묻는 중이면 그 사유다
    now = {t: str(v) for t in F.REASONS for a in (_acts(case) if t.startswith("act/") else [None]) if (v := _now(t, case, a)[0]) is not None}
    if old:  # 'A가 아니라 B': A가 적힌 사유와 같은 말일 때만 그 사유를 고치는 말이다('사유는 군기교육이 아니라 …'는 아니다)
        return [t for t, v in now.items() if _stems(old) & _stems(v)]
    written = list(now)
    if not written or cue:
        return written
    from . import interpret as R  # noqa: PLC0415
    asked = {i["path"] for q in R.upcoming(case, step, st, cur) if _e()._cond_holds(case, st, cur, "", getattr(q, "cond", None) or ())  # noqa: SLF001
             for i in R.slot_items(q, case, st)[0]}
    return written + [t for t in F.REASONS if t not in written and f"/{t}" in asked]


def _stems(v: str) -> set[str]:
    """말의 내용 낱말(명사·동사·형용사의 으뜸꼴)."""
    return {t.form for t in MO.toks(v) if t.tag.split("-")[0] in ("NNG", "NNP", "VV", "VA", "XR")} - F.GENERIC_WHY


def _own(text: str, mine: set[str], case: dict, step: int) -> str:
    """글 한 칸을 묻는 질문의 답에서 그 칸의 이름('찾아오는 방법은 …')과 적어 달라는 말끝('…로 적어 주세요')을 뗀다 — 문서에 그대로 들어간다."""
    ts = [t for t in mine if t in F.FIELDS]
    if step < _AI_FROM or len(ts) != 1 or len(mine) != 1 or F.FIELDS[ts[0]].type != "text" or len(SH.sentences(text.strip())) != 1:
        return text
    for name, rest, josa in _heads(text):
        if josa and name in F.names_of(ts[0]) and not _asks(text):
            text = rest
            break
    none = re.fullmatch(r"(.{2,20}?)(?:은|는|이|가)?\s*없(?:습니다|음|어요|었습니다|었음|었어요)[.!\s]*", text.strip())
    if none and _nouns(none.group(1)) and _nouns(none.group(1)) <= words(ts[0], case) | {"특이", "사항", "특이사항", "내용"}:
        return "없음"  # '통지 관련 특이사항은 없습니다'
    m = _PLEASE.search(text)
    return text[: m.start()].strip() if m and text[: m.start()].strip() and _memo_ok(text[: m.start()]) else text


def _clause(res: Amend, clause: str, hit, mine: set[str], case: dict, step: int, st: dict, extractor) -> str | None:
    """항목 이름으로 시작한 마디 하나를 처리한다. 지금 질문의 답으로 남길 말(없으면 None)."""
    ts, act, rest, josa, nm = hit
    if "/" not in ts[0]:  # 값 없이 여러 항목이 바뀌었다고만 함
        res.ask = res.ask or {"text": C.AMEND_VALUES.format(label="·".join(ts), first=ts[0], second=ts[1])}
        return None
    own = any(t in mine for t in ts)
    if SH.conjecture(clause) and not own:  # '…변경될 수도 있습니다': 넣지 않고 넣지 않았다고 알린다
        res.notes.append(C.GUESS_SKIPPED.format(t=clause.rstrip(" .")))
        return None
    said, cue, old = _value(rest, josa, str(_now(ts[0], case, act)[0] or ""))
    unsure = SH.undecided(rest) or SH.defers(rest) or SH.waits(rest)
    memo = not josa and not cue and _memo_ok(said)
    if own:  # 지금 질문의 답: 그 질문이 읽는다. 항목 하나만 묻는 질문에 '통보처 인사과'처럼 적었으면 값만 남긴다
        one = len({t for t in mine if t.startswith("case/") and _typed(t)}) == 1 and len(ts) == 1
        if nm in F.GENERIC_WHY:  # 사유를 묻는 질문의 답: '이유는'이라는 이름은 값이 아니다(문서에 그대로 들어간다)
            return clause if unsure or SH.deferred_topic(clause) else rest
        if cue and step >= 5 and said:  # '장소를 …로 바꿔 주세요'를 그 장소를 묻는 질문에 답했다: 새 값이 곧 답이다
            return said
        return said if one and memo and not unsure else clause
    if unsure or not (josa or memo or (cue and _memo_ok(said))):
        return clause
    ts = [t for t in ts if t not in F.FIELDS or F.FIELDS[t].step <= step]  # 아직 오지 않은 단계의 항목은 고칠 것이 없다
    # 이미 적힌 칸, 지난 단계의 칸, 이 단계에서 곧 물을 칸(한 번에 여러 항목을 적은 말)
    ts = ts if nm in F.GENERIC_WHY else [t for t in ts if cue or _now(t, case, act)[1] or _passed(t, step) or (_typed(t) and F.FIELDS[t].step == step)]
    if not ts:
        return clause
    ts = ts if nm in F.GENERIC_WHY else _narrow(ts, old, case, act, step)
    ask = _which(ts, _as_typed(clause, nm), act, said, case)
    if ask:
        res.ask = res.ask or ask
        return None
    if _contradicts(old, ts[0], case, act) or (nm in F.GENERIC_WHY and not (cue or old)):  # '이유는 …'만으로는 그 항목을 고치는 말인지 뚜렷하지 않다
        res.ask = res.ask or {"target": ts[0], "act": act["id"] if act else None, "value": said, "sure": False, "text": C.AMEND_OTHER_OLD.format(
            label=label(ts[0], case), now=_e()._show(_now(ts[0], case, act)[0]), said=said)}  # noqa: SLF001
        return None
    return _fix_one(res, clause, ts[0], act, said, cue, old, case, st, extractor)


def _fix_one(res: Amend, clause: str, t: str, act: dict | None, said: str, cue: bool, old: str, case: dict, st: dict, extractor) -> str | None:
    """고칠 항목과 새 값이 정해진 마디: 읽어서 더한다. 돌려줌은 _clause와 같다."""
    now = str(_now(t, case, act)[0] or "")
    if old and len(old) >= 2 and old in now and old != now and not re.match(r"\d{4}-", now) and not t.endswith("/target"):
        said = _swap(now, old, said)  # 적힌 값의 일부만 옛 값으로 말함: '(군수지원대대) 보급과라고 했는데 정비과예요'
    got = _set(res, t, act, said, case, st, extractor, cue)
    if got is None and (cue or _two_values(t, said)):
        res.unread.append((clause, {"target": t, "act": act["id"] if act else None, "text": C.AMEND_UNREAD.format(said=said, label=label(t, case))}))
    return clause if got is None else None


def _narrow(ts: list[str], old: str, case: dict, act: dict | None, step: int) -> list[str]:
    """여러 항목을 가리키는 이름: 말한 옛 값과 어긋나는 항목을 빼고, 이 단계에서 물은 항목이 하나면 그것으로 본다."""
    if len(ts) < 2:
        return ts
    left = [t for t in ts if not _contradicts(old, t, case, act)] or ts
    here = [t for t in left if t in F.FIELDS and F.FIELDS[t].step == step]
    return here if len(here) == 1 else left


def _as_typed(clause: str, nm: str) -> str:
    """띄어쓰기를 뺀 이름을 담당자가 친 그대로('위원회개최일시' → '위원회 개최 일시')."""
    m = re.search(r"\s*".join(map(re.escape, nm)), clause)
    return m.group() if m else nm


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


def answer(case: dict, step: int, st: dict, text: str, extractor) -> Amend | None:
    """되물은 것에 대한 답: 번호·이름으로 고르거나 새 값만 말함. 답이 아니면 None(되묻기는 한 번만 유지)."""
    a = st.pop("amend", None)
    if not a:
        return None
    acts = {x["id"]: x for x in _acts(case)}
    act = acts.get(a.get("act")) or (_acts(case)[0] if len(_acts(case)) == 1 else None)
    t, said = a.get("target"), a.get("value") or ""
    bare = _sq(_e()._bare(text)).rstrip(".!")  # noqa: SLF001
    if a.get("which_act"):
        n = re.match(r"^(첫|두|세|네|다섯|\d)", bare)
        act = next((x for x in _acts(case) if n and x["position"] == _e()._ORD.get(n.group(1))), None)  # noqa: SLF001
        t = a["which_act"] if act and len(bare) <= 10 else None
    elif a.get("cands"):
        n = re.match(r"^(\d)(?:번|번이요|번입니다|번이에요|이요)?$", bare)
        hits = [x for x in a["cands"] if _sq(label(x, case)) in bare and len(bare) <= len(_sq(label(x, case))) + 6]
        t = a["cands"][int(n.group(1)) - 1] if n and 0 < int(n.group(1)) <= len(a["cands"]) else hits[0] if len(hits) == 1 else None
    elif a.get("sure") is False:  # '…로 고칠까요?'
        if not _e()._SHORT_YES.fullmatch(_e()._bare(text).strip()):  # noqa: SLF001
            return Amend("", notes=[C.AMEND_KEPT.format(label=label(t, case))]) if _NO.fullmatch(bare) else None
    else:
        said = _value(text)[0]
        if _asks(text) or not said:
            return None
    if not t:
        return None
    res = Amend("")
    if not said:
        res.ask = {"target": t, "act": act["id"] if act else None, "text": C.AMEND_VALUE.format(label=label(t, case))}
        return res
    return res if _set(res, t, act, said, case, st, extractor) else None


def _set(res: Amend, t: str, act: dict | None, said: str, case: dict, st: dict, extractor, cue: bool = True) -> bool | None:
    """읽은 값을 더한다. 읽지 못하면 None, 이미 그 값이면 same에 적는다."""
    why: list[str] = []
    its = _read(t, act, said, case, st, extractor, why, cue)
    if its is None and why and res.ask is None:
        res.ask = {"target": t, "act": act["id"] if act else None,
                   "text": C.AMEND_YEAR.format(said=said, label=label(t, case)) if why[0] == "year" else why[0]}
        return False
    if its is None:
        return None
    if _unchanged(its, case, t, act):
        res.same.append(label(t, case))
        return True
    have = {i["path"] for i in its}
    res.items = [i for i in res.items if i["path"] not in have] + its
    if not _now(t, case, act)[1]:
        res.placed.append((label(t, case), said))
    _note(res, t, case)
    return True


def _unchanged(its: list[dict], case: dict, t: str, act: dict | None) -> bool:
    scope, key = t.split("/", 1)
    if scope == "act":
        pre = f"/acts/{act['id']}/"
        return all(i["path"].startswith(pre) and known(act["fields"].get(i["path"][len(pre):])) == i.get("value") for i in its)
    return len(its) == 1 and _now(t, case, act)[0] == its[0].get("value") and its[0].get("value") is not None


def _note(res: Amend, t: str, case: dict) -> None:
    """함께 확인할 것: 지금 소속·계급·직책을 고쳐도 비위 당시 값은 그대로 둔다(전보·진급인지 잘못 적은 것인지 짐작하지 않음)."""
    at = {"subject/unit": "subject/unit_at_act", "subject/rank": "subject/rank_at_act", "subject/position": "subject/position_at_act"}.get(t)
    was = known(case["subject"].get(at.split("/")[1])) if at else None
    if was and not any(i["path"] == f"/{at}" for i in res.items):
        res.notes.append(C.AMEND_AT_ACT.format(label=F.FIELDS[at].label, was=was))


def _passed(t: str, step: int) -> bool:
    scope = t.split("/")[0]
    return scope in ("subject", "case") and F.FIELDS[t].step < step


def _mine(case: dict, step: int, st: dict, cur: plan.Question | None) -> set[str]:
    """지금 질문이 묻는 칸(그 질문의 규칙이 읽는다)."""
    if cur is None or cur.slot == "done":
        return set()
    out = {f"case/{k}" for k in P.asked(cur.slot)}
    try:
        from . import interpret as R  # noqa: PLC0415
        paths = [i["path"] for i in R.slot_items(cur, case, st)[0]]
    except Exception:  # noqa: BLE001
        paths = []
    for p in paths:
        seg = p.strip("/").split("/")
        out.add("act/" + seg[-1] if seg[0] == "acts" else f"materials/{seg[1]}/{seg[-1]}" if seg[0] == "materials" else "member/count" if seg[0] == "members" else "/".join(seg))
    if any(x.startswith("act/date") or x.startswith("act/time") for x in out):
        out.add("act/when")
    if cur.slot in ("acts", "more_acts", "changes", "change", "specific"):  # 행위를 말하는 질문: 행위 칸은 그 답의 일부다
        out |= {"act/when", "act/location", "act/target", "act/circumstance"}
    if cur.slot in ("material_dates", "materials"):
        out |= {f"materials/{m['id']}/made_date" for m in case.get("materials") or []}
    if cur.slot == "at_act":
        out |= {"subject/unit", "subject/rank", "subject/position"}
    if cur.slot == "members":
        out.add("member/count")
    return out
