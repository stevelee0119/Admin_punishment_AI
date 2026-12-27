"""6단계(위원회 심의·의결)."""
from __future__ import annotations

import re

from .. import copy as C
from .. import place as P
from ..engine_text import _AGREE, _bare, _is_no, _it, _short_no, formal, record_sentence
from ..late import (
    MEMBER_MAX,
    _ABSTAIN,
    _COUNT,
    _DISP,
    _DISP_NAMED,
    _KNUM,
    _KOR_COUNT,
    _VOTE,
    _VOTE_REV,
    _abstain_n,
    _cf,
    _disp,
    _resolve_dt,
    counsel_name,
    participation_other,
    participation_parts,
    participation_text,
    shape,
)
from ...domain import route
from ..cells import Question, rec
from .ask import _q
from .common_late import sexual_charge
from .spec import Answer, AnswerCtx, QuestionSpec as Q


def read_held_at(c: AnswerCtx) -> Answer:
    slot, text, st = c.slot, c.text, c.st
    it = _it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    v, follow, _src = _resolve_dt(slot, text, st, need_time=True)
    if v:
        items.append(it("/case/hearing_held_at", v))
    return Answer(items, [], follow, flags)


def read_participation(c: AnswerCtx) -> Answer:
    slot, text, st = c.slot, c.text, c.st
    it = _it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    pend = st.get("pending") or {}
    if pend.get("need") == "counsel_name":  # 변호인이 있었다고 했고 이름을 되물은 뒤의 답
        st.pop("pending", None)
        name = counsel_name("변호인 " + text.strip())
        if name:
            items.append(it("/case/participation", participation_text(True, name)))
        else:
            items.append(it("/case/participation", formal(pend.get("text") or text)))
    else:
        attended, counsel, name = participation_parts(text)
        if attended and counsel and not name:
            st["pending"] = {"slot": slot, "need": "counsel_name", "text": text}
            follow = C.ASK["counsel_name"]
        else:
            items.append(it("/case/participation", participation_text(attended, name)
                            if attended is not None and not (counsel and not attended) and not participation_other(text)
                            else formal(text)))
    return Answer(items, [], follow, flags)


def read_admission(c: AnswerCtx) -> Answer:
    case, text = c.case, c.text
    it = _it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    items.append(it("/case/fact_admission", shape("fact_admission", text, case)))
    return Answer(items, [], follow, flags)


def read_record(c: AnswerCtx) -> Answer:
    text = c.text
    it = _it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    flags.append("record")
    if not _short_no(text):
        # 말에 진술란 칸 이름표('최후 진술'·'위원회 논의') 하나만 있으면 그 칸에(칸 이름표는 place.FIELDS에서 읽음, 낱말 목록 없음).
        # 여러 칸이 섞인 말은 AI가 나누고(engine._place_step) 코드가 원문 구절을 검증한다(2026-12-14 세트 8 개발).
        # 이름표가 나온 자리에서 말을 나눈다(앞부분은 주요 문답): '…답했고, 최후 진술에서는 …'(Antigravity 91b21f2의 나누기를
        # 낱말 목록 없이 칸 이름표로만 일반화).
        marks = []
        for k in ("main_qa", "final_statement", "deliberation"):
            lab = r"\s*".join(map(re.escape, re.sub(r"\s+", "", P.FIELDS[k][0])))
            m = re.search(lab, text)
            if m:
                marks.append((m.start(), k))
        marks.sort()
        parts = []
        if marks and text[: marks[0][0]].strip(" ,."):
            parts.append(("main_qa", text[: marks[0][0]]))
        for i, (pos, k) in enumerate(marks):
            parts.append((k, text[pos: marks[i + 1][0] if i + 1 < len(marks) else len(text)]))
        done = set()
        for k, seg in (parts or [("main_qa", text)]):
            seg = seg.strip(" ,.")
            if seg and k not in done:
                done.add(k)
                items.append(it(f"/case/{k}", record_sentence(seg)))
    return Answer(items, [], follow, flags)


def _vote_pairs(t: str) -> list[tuple]:
    """말한 표결 → (처분, 기간, 표 수)."""
    # 표결을 사람 수로 말한 꼴('두 명은 근신 10일, 한 명은 견책'): 고유어 수와 '명'을 표 수로 읽는다(2026-12-14 감사).
    # 합계가 출석 인원과 맞는지는 아래 검사가 그대로 본다.
    # 표결을 읽을 글(tv)에서만 사람 수를 표 수로 본다. 출석 인원('출석 4명')·기권 인원은 원래 글(t)에서 읽는다.
    tv = re.sub(r"(?<![가-힣])(한|두|세|네|다섯|여섯|일곱)\s*(명|표)", lambda m: f"{_KOR_COUNT[m.group(1)]}{m.group(2)}", t)
    # 'N명 중에·가운데'는 전체 인원, '출석·참석·재적·위원 N명'은 출석 인원이라 표 수가 아니다('5명 중에 3명이 …')
    tv = re.sub(r"(?<!출석)(?<!참석)(?<!재적)(?<!위원)(\s?)(\d+)\s*명(?!\s*(?:중|가운데))", r"\1\2표", tv)
    pairs = [(m.group("d"), m.group("p"), m.group("n")) for m in _VOTE.finditer(tv)] or \
            [(m.group("d"), m.group("p"), m.group("n")) for m in _VOTE_REV.finditer(tv)]
    each = re.search(r"각\s*(\d+)\s*표|(\d+)\s*표\s*씩", tv)
    if not pairs and each:  # '군기교육 1일, 감봉 1월, 근신 10일 각 1표'
        n_each = each.group(1) or each.group(2)
        pairs = [(m.group(1), m.group(2), n_each) for m in _DISP.finditer(tv[: each.start()])]
    return pairs


def _attends(m: dict) -> bool:
    return (m["fields"].get("attendance") or {}).get("value") == "출석"


def _after_mismatch(t: str, pend: dict, pairs: list, abstain: int | None) -> tuple[list, int | None, int | None]:
    """표 수가 맞지 않아 되물은 뒤의 답: (표결, 확인한 출석 인원, 기권)."""
    present_n = None
    cm = _COUNT.search(_ABSTAIN.sub(" ", t))  # 기권 인원('한 명은 기권')은 출석 인원이 아니다
    if cm:
        present_n = int(cm.group(1)) if cm.group(1).isdigit() else _KNUM[cm.group(1)]
    elif pend.get("present") is not None and abstain is not None:
        present_n = pend["present"]  # 앞서 확인한 출석 인원 그대로, 모자란 표는 기권
    if not pairs:  # '표결은 그대로' → 앞서 말한 표결을 쓴다
        pairs = [tuple(x) for x in pend.get("pairs") or []]
    if abstain is None and pend.get("abstain"):
        abstain = pend["abstain"]
    return pairs, present_n, abstain


def _set_attendance(members: list[dict], present_n: int) -> list[dict]:
    """최종 출석위원 수에 맞춘다: 앞에서부터 출석(위원장 먼저), 모자라면 위원을 더한다."""
    items = []
    for k, mb in enumerate(members):
        a = "출석" if k < present_n else "불참"
        if (mb["fields"].get("attendance") or {}).get("value") != a:
            items.append(_it(f"/members/{mb['id']}/attendance", a))
    for k in range(present_n - len(members)):
        items += [_it(f"/members/+{k + 1}/role", "위원"), _it(f"/members/+{k + 1}/attendance", "출석")]
    return items


def _check_total(st: dict, members: list[dict], pairs: list, present_n: int | None, abstain: int | None) -> tuple[list, list[dict], str | None]:
    """표 수 합계가 출석위원 수와 다르면 저장하지 않고 다시 확인한다(2026-12-05 사용자 요청). 답의 출석 인원과 표결로 최종 확정.
    돌려줌: (저장할 표결, 출석을 맞춘 항목, 되물을 말)."""
    attending = sum(map(_attends, members))
    total = sum(int(n) for _d, _p, n in pairs)
    want = present_n if present_n is not None else attending
    if abstain == -1:
        abstain = max(want - total, 0)
    abstain = abstain or 0
    if abstain:
        st["abstain"] = abstain  # 반영 알림에 '기권 N표'로 보여 준다(기권은 처분 의견이 아니라 표결 행으로 저장하지 않음)
    if total + abstain != want:
        st["pending"] = {"slot": "vote", "need": "vote_mismatch", "pairs": [list(x) for x in pairs], "present": want,
                         "abstain": abstain or None}
        return [], [], C.ASK["vote_mismatch"].format(total=total + abstain, present=want)
    if present_n is None or present_n == attending:
        return pairs, [], None
    if present_n > MEMBER_MAX:
        st["pending"] = {"slot": "vote", "need": "vote_mismatch", "pairs": [list(x) for x in pairs]}
        return [], [], C.ASK["members_range"].format(n=present_n)
    return pairs, _set_attendance(members, present_n), None


def read_vote(c: AnswerCtx) -> Answer:
    case, st = c.case, c.st
    items: list[dict] = []
    follow = None
    t = re.sub(r"[()（）\[\]]", " ", c.text)
    pairs = _vote_pairs(t)
    if not pairs and re.search(r"만장일치|전원\s*일치|모두\s*같", t) and (m := re.search(_DISP_NAMED, t)):
        present = sum(map(_attends, case["members"]))
        if present:  # 출석한 위원 모두 같은 의견
            pairs = [(m.group("d"), m.group("p"), str(present))]
        else:
            follow = C.ASK["vote_count"]
    present_n, abstain = None, _abstain_n(t)
    pend = st.get("pending") or {}
    if pend.get("need") == "vote_mismatch":
        st.pop("pending", None)
        pairs, present_n, abstain = _after_mismatch(t, pend, pairs, abstain)
    if pairs and case["members"]:
        pairs, items, ask = _check_total(st, case["members"], pairs, present_n, abstain)
        follow = ask or follow
    for i, (d, p_, n) in enumerate(pairs, start=1):
        disp = "징계하지 않음" if d.startswith("징계하지") else d
        items += [_it(f"/votes/+{i}/disposition", disp), _it(f"/votes/+{i}/count", str(int(n)))]
        if p_:
            items.append(_it(f"/votes/+{i}/period", re.sub(r"\s+", "", p_)))
    if pairs:
        st["after"] = "tally"  # 반영 뒤 참고 집계를 보여 준다(engine)
    return Answer(items, [], follow, [])


def read_decision_result(c: AnswerCtx) -> Answer:
    case, text, st = c.case, c.text, c.st
    it = _it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    m = _DISP.search(text)
    prop = st.get("proposal")
    if prop and not m:
        # 제14조제3항 방식으로 계산한 제안을 확인받는다(사용자 결정 2026-12-02). '네/맞아요'면 그 값, 아니면 다시 묻는다.
        if (re.search(r"^\s*(?:네|예|응|맞아|맞습니다|맞아요|그래요|그렇습니다|맞게|그대로)", text)
                or _AGREE.match(_bare(text).strip())) and not _is_no(text):  # 'ㅇㅇ 맞음'·'넵'도 같은 동의 규칙(engine._AGREE)으로
            items.append(it("/case/decision_disposition", prop["disposition"]))
            if prop.get("period"):
                items.append(it("/case/decision_period", prop["period"]))
            elif _cf(case, "decision_period"):
                items.append(it("/case/decision_period", None, "not_applicable"))
            st.pop("proposal", None)
        else:
            st.pop("proposal", None)
            follow = C.ASK["decision_result"]
    elif m:
        st.pop("proposal", None)
        items.append(it("/case/decision_disposition", _disp(m)))
        if m.group(2):
            items.append(it("/case/decision_period", re.sub(r"\s+", "", m.group(2))))
        elif _cf(case, "decision_period"):  # 기간 없는 처분으로 고쳐 말하면 이전 기간을 지운다
            items.append(it("/case/decision_period", None, "not_applicable"))
        if case.get("votes"):
            st["after"] = "tally_cmp"  # 반영 뒤 참고 집계와 다르면 알려 준다(값은 바꾸지 않음, engine)
    return Answer(items, [], follow, flags)


def order(case: dict, state: dict) -> Question | None:
    """6단계: (5단계를 건너뛴 경우 위원) → 실제 개최 → 출석 → 인정 여부 → 진술 → 표결 → 의결 결과. 빈 칸만, 한 번에 하나."""
    cf = case["case_fields"]
    flags = set(state.get("flags", []))
    if route.warning_path(case):  # 징계의결불요구(서면경고) 경로: 위원회를 열지 않는다(2026-12-13, domain/route.py)
        return None  # 이 경로에는 이 단계의 질문이 없다
    # 5단계를 건너뛰어(예외 진행) 위원 정보가 없으면 표결 집계에 필요하므로 여기서 묻는다(5단계에서 받았으면 묻지 않음)
    if not case.get("members") and "members_skip" not in flags:
        return _q("members")
    if "gender" not in flags and sexual_charge(case) and any(not rec(m["fields"], "gender") for m in case["members"]):
        # 징계건명에 성폭력·성희롱이 있을 때만 묻는다(군인 징계령 제5조③ 같은 성별 위원 3분의 1, 사용자 결정 2026-12-05)
        return _q("gender")
    if "recusal" not in flags and any(not rec(m["fields"], "recusal") for m in case["members"]):
        return _q("recusal")
    if not rec(cf, "hearing_held_at"):
        return _q("held_at")
    if not rec(cf, "participation"):
        return _q("participation")
    if not rec(cf, "fact_admission"):
        return _q("admission")
    if "record" not in flags and not any(rec(cf, k) for k in ("main_qa", "final_statement", "deliberation")):
        return _q("record")
    if not case.get("votes") and "vote_skip" not in flags:
        return _q("vote")
    if not rec(cf, "decision_disposition"):
        prop = state.get("proposal")
        if prop and case.get("votes"):  # 제14조제3항 방식으로 계산한 제안을 확인받는다(쓰지 않고 묻기만)
            r = prop["disposition"] + (f" {prop['period']}" if prop.get("period") else "")
            ch = r[-1]
            jong = (ord(ch) - 0xAC00) % 28 if "가" <= ch <= "힣" else 0
            return _q("decision_result", C.ASK["decision_confirm"].format(result=r, ro="으로" if jong not in (0, 8) else "로"))
        return _q("decision_result")
    return None


SPECS = (
    Q("held_at", steps=(6,), prior_example=("hearing_datetime", "{}에 열렸어요"), late=True, recount=True, read=read_held_at, unknown=("hearing_held_at",)),
    Q("participation", steps=(6,), late=True, recount=True, read=read_participation, unknown=("participation",)),
    Q("admission", steps=(6,), late=True, recount=True, read=read_admission, unknown=("fact_admission",)),
    Q("record", steps=(6,), guide="s06_record", late=True, recount=True, read=read_record, unknown_flags=("record",)),
    Q("vote", steps=(6,), guide="s06_vote", late=True, period_words=True, recount=True, read=read_vote, unknown_flags=("vote_skip",)),
    Q("decision_result", steps=(6,), guide="s06_vote", late=True, period_words=True, recount=True, read=read_decision_result, unknown=("decision_disposition",)),
)
