"""고쳐 말한 새 값을 그 칸의 꼴로 읽는다(2027-01-01). 행위 칸·글 칸은 그 칸을 처음 묻는 질문의 규칙(questions/)으로 다시 읽는다."""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from datetime import date

from ..domain import fields as F
from ..domain import ranks
from ..domain.util import known
from . import cells, charges as CH, copy as C, late, late_when, place as P, questions as QS, revise_words
from .amend_targets import _kind, _now, label
from .amend_words import _dotted, _predicate, _sentence_like, _sq, _swap
from .engine_msgs import _spoken
from .engine_slots import _SERVICE_NO
from .engine_text import _it
from .questions.common_late import recount_members
from .read_fix import _dt_merge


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


_FAR_DAYS = 180  # 해를 말하지 않아 적힌 해를 썼는데 반년 넘게 달라지면 해가 바뀐 것일 수 있다 — 짐작하지 않고 묻는다


def _merge(old: str | None, said: str, timed: bool, ask: list) -> str | None:
    said = _dotted(said)
    if old:
        new = _dt_merge(old if not timed or len(old) >= 16 else old + "     ", said, with_time=timed)
        if new and not late_when.dt_parts(said)["y"] and abs((date.fromisoformat(new[:10]) - date.fromisoformat(old[:10])).days) > _FAR_DAYS:
            ask.append("year")
            return None
        return new
    d = late_when.dt_parts(said)
    if not d["y"] or not d["md"] or (timed and not d["hm"]):
        return None
    return f"{d['y']:04d}-{d['md']}" + (f" {d['hm']}" if timed else "")


def _act_items(key: str, act: dict, said: str, case: dict, st: dict, extractor, why: list) -> list[dict] | None:
    """행위 칸은 그 칸을 처음 묻는 질문의 규칙으로 다시 읽는다."""
    if key == "charge_category":
        return _charge(act, said, case, why)
    if key == "when":
        f = act["fields"]
        day, tm = known(f.get("date_exact")), known(f.get("time_text")) or ""
        if day:
            tm = tm if re.fullmatch(r"\d{2}:\d{2}", tm) else ""
            timed = bool(tm or late_when.dt_parts(said)["hm"])
            new = _merge(f"{day} {tm}".strip(), said, timed, why)
            if not new:
                return None
            said = _spoken(new.strip())
    elif key == "circumstance":
        said += "로" if said.endswith("이유") else ""  # '…않았다는 이유로 수정': 고치는 말의 '로'가 이유의 조사이기도 하다
    elif _predicate(said) or _sentence_like(said):
        return None
    items, _c, follow, _f = QS.answer(key, cells.Question(key, "", None, act["id"]), case, said, copy.deepcopy(st), extractor)
    if follow and not items:
        return None
    if key in ("location", "circumstance"):
        items = items + _in_text(key, items, act)
    return _same_person(items, act, case) if key == "target" else items


def _charge(act: dict, said: str, case: dict, why: list) -> list[dict] | None:
    """이미 정한 징계건명 고치기: 지금 계급의 표(별표 7·8)에 있는 공식 건명만 넣고, 아니면 가까운 건명을 알려 묻는다(2027-01-01)."""
    if not known(act["fields"].get("charge_category")):
        return None
    cls = CH.subject_class(case)
    hit, near = CH.check_said(said, cls)
    if hit:
        return [_it(f"/acts/{act['id']}/charge_category", hit)]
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
    return [_it(f"/acts/{act['id']}/{k}", revise_words.swap(v, old, new)) for k, v in texts.items()
            if isinstance(v, str) and old in v]


def _same_person(items: list[dict], act: dict, case: dict) -> list[dict]:
    """상대방을 고쳐 말하면 관련자를 새로 더하지 않고 그 행위에만 연결된 사람의 기록을 고친다(피해자가 둘로 늘어나지 않게)."""
    old = str(known(act["fields"].get("target")) or "")
    was = next((p for p in case.get("parties") or [] if known(p["fields"].get("alias")) and known(p["fields"]["alias"]) in old
                and list(known(p["fields"].get("linked_act_ids")) or [act["id"]]) == [act["id"]]), None)
    if not was:
        return items
    return [{**i, "path": i["path"].replace("/parties/+1/", f"/parties/{was['id']}/")} for i in items]


_MD = re.compile(r"\d{1,2}\s*월\s*\d{1,2}\s*일|\d{1,2}\.\s*\d{1,2}\.")
_HM = re.compile(r"\d{1,2}:\d{2}|\d{1,2}\s*시(?!\s*간)")


def _two_values(t: str, said: str) -> bool:
    """같은 종류의 값이 둘 이상 적혔는가(옛 값과 새 값): 어느 쪽인지 규칙이 고르지 않는다."""
    if _kind(t) == "dated":
        return len(_MD.findall(_dotted(said))) > 1 or len(_HM.findall(said)) > 1
    return t.endswith("_disposition") and len({m.group(0) for m in late._DISP.finditer(said)}) > 1


def _resized(said: str, case: dict, why: list) -> list[dict] | None:
    """위원 수를 다시 말함: 위원을 더하거나 뺀다. 범위를 벗어나면 그 까닭을 why에 적는다."""
    n = re.search(r"(\d+)\s*(?:명|인)", said)
    got = recount_members(case, f"위원 수는 {n.group(1)}명") if n else None
    if got and got.follow and not got.items:
        why.append(got.follow)
    return (got.items or None) if got else None


def _disposed(t: str, said: str, case: dict) -> list[dict] | None:
    """의결·최종 처분과 그 기간. '확인'한 사건은 최종 처분도 의결한 처분과 같게 고친다."""
    key, cf = t.split("/")[1], case["case_fields"]
    m = late._DISP.search(said)
    if not m:
        return None
    per = re.sub(r"\s+", "", m.group(2)) if m.group(2) else None
    pk = f"/case/{key.split('_')[0]}_period"
    out = [_it(f"/{t}", late._disp(m))]
    if per or known(cf.get(pk[6:])):
        out.append(_it(pk, per) if per else _it(pk, None, "not_applicable"))
    if key == "decision_disposition" and known(cf.get("authority_action")) == "확인" and known(cf.get("final_disposition")):
        out += [{**i, "path": i["path"].replace("/decision_", "/final_")} for i in out]  # '확인'이면 최종 처분은 의결한 처분과 같다
    return out


def _person_value(t: str, said: str) -> list[dict] | None:
    """계급·성명·군번: 정해진 꼴일 때만."""
    key = t.split("/")[1]
    if key in ("rank", "rank_at_act"):
        r = ranks.find(said, r"$")
        return [_it(f"/{t}", r)] if r and _sq(r) == _sq(ranks.canonical(said.strip())) else None
    if key == "name":
        return [_it(f"/{t}", said)] if re.fullmatch(r"[가-힣]{2,5}(?<!니다)(?<!어요)(?<!아요)(?<!없음)(?<!모름)", said) else None  # 이름은 형태소 분석이 자주 틀린다('김가람')
    m = _SERVICE_NO.search(said)
    return [_it(f"/{t}", m.group(0))] if m else None


def _asked_slot(key: str) -> str | None:
    """그 글 칸 하나를 묻는 질문. 2~4단계의 글 칸은 질문 이름이 칸 이름이다."""
    slots = P.SLOT_OF.get(key) or ((key,) if QS.of(key).read and not QS.of(key).late else ())
    return slots[0] if len(slots) == 1 else None


def _text_value(t: str, said: str, case: dict, st: dict, extractor, cue: bool) -> list[dict] | None:
    """글 칸의 값: 그 항목을 처음 묻는 질문의 규칙으로 읽고('없습니다' → '없음', 기록 끝맺음 등), 그런 질문이 없으면 칸의 모양으로."""
    key, kind = t.split("/")[1], F.FIELDS[t].kind
    worded = kind in ("text", "short")
    slot = _asked_slot(key) if worded else None
    if slot:
        got = QS.answer(slot, cells.Question(slot, ""), case, said, copy.deepcopy(st), extractor)[0]
        return got if any(i["path"] == f"/{t}" for i in got) and all(i["path"].startswith("/case/") for i in got) else None
    if kind in ("text", "free"):
        v = late.shape(key, said, case)
    else:
        if _predicate(said) or _sentence_like(said):
            return None
        v = late.shape(key, said, case) if key not in P.FIELDS or (P.hard_why_not if cue else P.why_not)(key, said) is None else None
    return [_it(f"/{t}", v)] if v else None


def _read(t: str, act: dict | None, said: str, case: dict, st: dict, extractor, why: list, cue: bool = True) -> list[dict] | None:
    """그 칸의 값으로 읽은 항목. 그 칸의 꼴이 아니면 None. cue: 고치는 말이 있었나(없으면 칸의 모양을 더 엄하게 본다)."""
    scope, key = t.split("/", 1)
    if _two_values(t, said):
        return None
    if scope == "act":
        return _act_items(key, act, said, case, st, extractor, why)
    if scope == "materials":
        v = _merge(_now(t, case, None)[0], said, False, why)
        return [_it(f"/{t}", v)] if v else None
    if scope == "member":
        return _resized(said, case, why)
    spec = F.FIELDS[t]
    if spec.type in ("date", "datetime"):
        v = _merge(_now(t, case, None)[0], said, spec.type == "datetime", why)
        return [_it(f"/{t}", v)] + ([_it(f"/case/{P._STATUS[key]}", "delivered")] if key in P._STATUS else []) if v else None
    if key in ("decision_disposition", "final_disposition"):
        return _disposed(t, said, case)
    if spec.type != "text" or len(said) > spec.max_length:
        return None
    if key in ("rank", "rank_at_act", "name", "service_number"):
        return _person_value(t, said)
    return _text_value(t, said, case, st, extractor, cue)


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


def _fix_one(res: Amend, clause: str, t: str, act: dict | None, said: str, cue: bool, old: str, case: dict, st: dict, extractor) -> str | None:
    """고칠 항목과 새 값이 정해진 마디: 읽어서 더한다. 돌려줌은 _clause와 같다."""
    now = str(_now(t, case, act)[0] or "")
    if old and len(old) >= 2 and old in now and old != now and not re.match(r"\d{4}-", now) and not t.endswith("/target"):
        said = _swap(now, old, said)  # 적힌 값의 일부만 옛 값으로 말함: '(군수지원대대) 보급과라고 했는데 정비과예요'
    got = _set(res, t, act, said, case, st, extractor, cue)
    if got is None and (cue or _two_values(t, said)):
        res.unread.append((clause, {"target": t, "act": act["id"] if act else None, "text": C.AMEND_UNREAD.format(said=said, label=label(t, case))}))
    return clause if got is None else None
