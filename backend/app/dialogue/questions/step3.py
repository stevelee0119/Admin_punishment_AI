"""3단계(조사): 피해자 의사·권리 고지, 핵심 자료와 작성일."""
from __future__ import annotations

import re

from ...inference.base import Candidate
from .. import cells as CL
from .. import shape as SH
from .. import when
from ..engine_read import _V_KEYS, _victim_pref_items, _victim_request_items
from ..read_base import _is_unknown
from ..engine_slots import _material_asks, _material_date_items, _not_material_sentence, _share_head, material_entries, undated_statements
from ..engine_text import _bare, _it, _short_no
from .. import copy as C
from ..cells import Question, rec, val
from ..engine_slots import _STATEMENT
from .ask import A_josa, _q
from .spec import Answer, AnswerCtx, QuestionSpec as Q
from .. import early_material
from .. import early_victim
from .. import polarity
from ...inference import extract_dates


def read_victim_prefs(c: AnswerCtx) -> Answer:
    case, text = c.case, c.text
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    v = next(p for p in case["parties"] if CL.val(p["fields"], "relation") == "피해자")
    got = _victim_pref_items(v, text)
    if got:
        flags.append("victim_prefs")
        items += got
    return Answer(items, cands, follow, flags)


def read_victim_request(c: AnswerCtx) -> Answer:
    case, text = c.case, c.text
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    v = next(p for p in case["parties"] if CL.val(p["fields"], "relation") == "피해자")
    got = _victim_request_items(v, text, whole=True)
    if got:
        flags.append("victim_request")
        items += got
    elif polarity.neg_end(text) or _short_no(text):
        flags.append("victim_request")  # '신청 안 했대요': 신청하지 않았다는 답이면 다시 묻지 않는다(이전 동작, 2026-12-07 감사)
    return Answer(items, cands, follow, flags)


def read_materials(c: AnswerCtx) -> Answer:
    text, st = c.text, c.st
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    # 짧은 부정이라도 자료를 말했으면 자료다('진술서밖에 없습니다' — 'X 말고는 없다'의 X)
    if _short_no(text) and not early_material.material_tidy(text):
        flags.append("materials")
    else:
        # 말머리('증거요지에는')·끝 서술어('넣으려고요', '하나만 올릴 예정입니다')는 자료 이름이 아니다(2026-12-07)
        # 서류 낱말이 없고 서술어로 끝나는 문장('그리고 사건번호 2026-52로 부여받았어요')·고쳐 달라는 문장은 자료 목록이 아니다.
        # 자료를 말한 문장이 하나도 없으면 저장하지 않고 다시 묻는다(못 읽은 말은 저장하지 않는다, 2026-12-07 감사)
        sents = SH.sentences(text)
        kept = sents if st.get("as_answer") else [x for x in sents if not _not_material_sentence(x)]
        if sents and not kept and all(_material_asks(x) for x in sents):
            st["asked_shape"] = True  # 묻는 꼴뿐인 말: 저장하지 않고 답으로 적을지 되묻는다(2026-12-10 D4)
        src = early_material.material_tidy(" ".join(kept)) if kept else None
        if src == "":
            flags.append("materials")  # 모든 마디가 '아직 못 받았다·없다': 받은 자료가 아직 없다는 답
        elif src:
            flags.append("materials")
            for i, (n, d) in enumerate(_share_head(material_entries(src)), start=1):
                items.append(_it(f"/materials/+{i}/name", n))
                if d:
                    items.append(_it(f"/materials/+{i}/made_date", d))
    return Answer(items, cands, follow, flags)


def read_material_dates(c: AnswerCtx) -> Answer:
    case, text, st = c.case, c.text, c.st
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    if _is_unknown(text) or _short_no(text):
        flags.append("material_dates")
    else:
        und = undated_statements(case)
        others = [m for m in case["materials"] if m not in und and not CL.rec(m["fields"], "made_date")]
        prev = st.get("material_yearless")
        year = when.bare_year(text) if prev and not extract_dates.find_dates(text, known_only=False) else None
        if year:  # 연도를 되물은 뒤 연도만 답함('26'·'2026년이요') → 앞서 말한 월·일에 붙여 읽는다(2026-12-11 사용자 요청)
            text = f"{year}년 {prev}"
        got, yearless = _material_date_items(und, text, others)
        items += got
        if yearless and not got:
            flags.append("material_year")
            st["material_yearless"] = text  # 다음 답이 연도만이면 이 말의 월·일과 합친다
        elif got:
            st.pop("material_yearless", None)
    return Answer(items, cands, follow, flags)


def unknown_victim_request(q, case: dict, st: dict) -> tuple[list[dict], list[str]]:
    # 신청은 했는데 언제·어떻게인지 모름(2026-12-06)
    v = next((p for p in case["parties"] if CL.val(p["fields"], "relation") == "피해자"), None)
    if v:
        return [_it(f"/parties/{v['id']}/{k}", None, "unknown") for k in ("schedule_request_date", "schedule_request_method")
                if not CL.val(v["fields"], k)], ["victim_request"]
    return [], []


def unknown_victim_prefs(q, case: dict, st: dict) -> tuple[list[dict], list[str]]:
    # 사용자 결정(2026-12-06): 피해자의 의사를 모르면 빈칸이 아니라 '모름'으로 남긴다
    v = next((p for p in case["parties"] if CL.val(p["fields"], "relation") == "피해자"), None)
    if v:
        return [_it(f"/parties/{v['id']}/{k}", None, "unknown") for k in _V_KEYS.values() if not CL.rec(v["fields"], k)], ["victim_prefs"]
    return [], ["victim_prefs"]


def said_unknown_victim_prefs(c: AnswerCtx, pend: dict) -> tuple[list[dict], list[str]]:
    """피해자 의사를 모른다고 답했을 때: 담당자가 권리를 알렸다는 사실은 피해자의 답을 모르는 것과 별개다('다 알렸는데 답이 아직 안 왔습니다') —
    마지막(모른다는) 마디 앞에서 말한 고지 여부는 그대로 적는다(2026-12-07 3차 점검)."""
    unk, fl = unknown_victim_prefs(c.q, c.case, c.st)
    if unk:
        head = [x for s in SH.sentences(_bare(c.text)) for x in SH.clauses(s)][:-1]
        told = early_victim.victim_prefs(" ".join(head)).get("rights") if head else None
        vpath = unk[0]["path"].rsplit("/", 1)[0] + "/rights_notified"
        if told in ("yes", "no") and not any(i["path"] == vpath for i in unk):
            unk = [_it(vpath, told)] + unk
    return unk, fl


def material_dates_text(undated: list[dict], need_year: bool) -> str:
    names = [val(m["fields"], "name") for m in undated]
    who = [re.sub(r"(?:의)?\s*" + _STATEMENT.pattern, "", n) or n for n in names]
    example = ", ".join(f"{w} 2026년 11월 {5 + i}일" for i, w in enumerate(who[:2]))
    joined = "와 ".join(names) if len(names) == 2 else ", ".join(names)
    if len(names) == 1:
        joined = names[0] + A_josa(names[0])
        example = "2026년 11월 5일"
    elif len(names) == 2:
        joined = joined + A_josa(names[-1])
    else:
        joined = joined + A_josa(names[-1])
    return (C.ASK_MATERIAL_YEAR if need_year else C.ASK_MATERIAL_DATES).format(names=joined, example=example)


def order(case: dict, state: dict) -> Question | None:
    """3단계: 피해자 의사 → 개최일시 안내 신청 → 핵심 자료 → 진술서 작성일. 빈 칸만, 한 번에 하나."""
    flags = set(state.get("flags", []))
    victims = [p for p in case["parties"] if val(p["fields"], "relation") == "피해자"]
    if victims and not rec(victims[0]["fields"], "result_notice") and "victim_prefs" not in flags:
        return _q("victim_prefs")
    vf = victims[0]["fields"] if victims else {}
    if victims and val(vf, "schedule_notice") == "yes" and not (rec(vf, "schedule_request_date") and rec(vf, "schedule_request_method")) \
            and "victim_request" not in flags:
        return _q("victim_request")
    # 포상·처벌 내역과 평소 근무 태도는 묻지 않는다(2026-12-05 사용자 결정: 의결요구 때 함께 작성하는 확인서와 중복).
    # 정상 참작 사유는 묻지 않는다(사용자 결정 2026-12-02): 조사결과 보고의 정상자료는 '상벌발췌확인서'로 고정.
    if "materials" not in flags and not case["materials"]:
        return _q("materials")
    undated = undated_statements(case)
    if undated and "material_dates" not in flags:
        return Question("material_dates", material_dates_text(undated, "material_year" in flags))
    return None


SPECS = (
    Q("victim_prefs", one_field=True, steps=(3,), guide="s03_prefs", read=read_victim_prefs, unknown=unknown_victim_prefs, unknown_said=said_unknown_victim_prefs),
    Q("victim_request", one_field=True, steps=(3,), why_from="s03_prefs", read=read_victim_request, unknown=unknown_victim_request),
    Q("materials", one_field=True, steps=(3,), why_from="s03_materials", advice="s03_materials", read=read_materials, unknown_flags=("materials",), creates="material"),
    Q("material_dates", one_field=True, steps=(3,), read=read_material_dates),
)
