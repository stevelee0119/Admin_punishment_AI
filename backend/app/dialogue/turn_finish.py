"""단계 마무리와 화면이 뒤이어 부르는 두 번째 요청(문장 정리·사실 묶기·추천 기다림), 앱이 스스로 정하는 값(징계부가금·부대 정보·표결 계산)."""
from __future__ import annotations

from ..documents.versions import settings_values
from ..domain import fields as F
from ..domain.errors import ApiError
from ..domain.util import loads
from ..retrieval import knowledge
from ..services import allegation as AL, allegation as AL_, allegation as A_, committee, procedure
from . import apply as A, copy as C, late, polish as PL
from .engine_base import _fresh
from .engine_ctx import _POLISHER, _POLISH_LATER, _RECOMMENDER, _RECOMMEND_LATER
from .engine_msgs import _ack, _act_day, _dot_date, _group_needed, _polish_targets, _show_disp, sort_acts_by_date
from .engine_text import _it
from .turn_send import _msg, _question_msg, plan_ahead
from . import cells
from .questions import step2


def _step_done(db, case, step, rid) -> dict:
    b = procedure.briefing(case, step)
    todo = [t["text"] for t in b["tasks"] if t["status"] in ("info", "todo")]
    missing = []
    for k, spec in F.FIELDS.items():
        scope, key = k.split("/")
        if spec.step != step:
            continue
        if scope == "subject" and (case["subject"].get(key) or {}).get("knowledge_state") == "unknown":
            missing.append(spec.label)
        elif scope == "case" and (case["case_fields"].get(key) or {}).get("knowledge_state") == "unknown":
            missing.append(spec.label)
        elif scope == "act":
            for a in case["acts"]:
                if (a["fields"].get(key) or {}).get("knowledge_state") == "unknown":
                    missing.append(f"{a['position']}번째 일의 {spec.label}")
    text = C.STEP_DONE.format(step=step)
    payload = {"text": text, "summary": b["purpose"], "todo": todo, "missing": missing}
    refs = procedure.done_refs(case, step)
    if refs:  # 정한 결과에 따른 조치의 근거 조문(누르면 원문, 2026-12-14 사용자 요청)
        payload["sources"] = knowledge.get_articles(db, list(refs))
    return _msg(db, case, step, "assistant", "step_done", payload, rid)


def _group_acts(db, case, step, rid, group_for: str | None = None) -> tuple[list[dict], dict]:
    """같은 징계건명의 사실을 한 항으로 묶는다(사건 정보 allegation_grouped = yes, '취소해 주세요'로 되돌림).
    사실 문장은 바꾸지 않고 문서의 항 배치만 바꾼다(services/allegation.group_rows)."""
    sh = AL_.shared_charges(case)
    if not sh:
        return [], case
    lines = "\n".join(f"‘{cat}’: " + ", ".join(f"{n}항" for n in nums) + " → 한 항(" + ", ".join(
        "가나다라마바사아자차카타파하"[i] for i in range(len(nums))) + ")" for cat, nums in sh.items())
    note = _msg(db, case, step, "assistant", "applied", {"text": C.GROUPED.format(lines=lines), "changes": [],
                                                          **({"group_for": group_for, "group_result": "grouped"} if group_for else {})}, rid)
    A.apply_values(db, case, [_it("/case/allegation_grouped", "yes")], note["id"])
    return [note], _fresh(db, case["id"])


def group_now(db, case, step: int, notice_id: str, rid) -> list[dict]:
    """'정리하고 있어요' 알림(notice_id) 뒤의 별도 요청: 같은 징계건명의 사실을 묶고 단계 정리 메시지를 붙인다.
    같은 알림에 두 번 부르면 앞 결과를 그대로 쓴다."""
    rows = db.q("SELECT * FROM chat_messages WHERE case_id = ? AND step = ? ORDER BY rowid", (case["id"], step))
    note = next((r for r in rows if r["id"] == notice_id), None)
    if note is None or (loads(note["payload_json"]) or {}).get("group") != "pending":
        raise ApiError(422, "NOT_GROUP_NOTICE", "정리를 기다리는 알림이 아니에요.")
    if any((loads(r["payload_json"]) or {}).get("group_for") == notice_id for r in rows):
        return []
    more, case = _group_acts(db, case, step, rid, group_for=notice_id)
    if not more:  # 그사이 건명이 바뀌어 묶을 것이 없어졌으면 그 사실만 알린다
        more = [_msg(db, case, step, "assistant", "notice", {"text": C.GROUP_NONE, "group_for": notice_id, "group_result": "none"}, rid)]
    return more + [_step_done(db, case, step, rid)]


def recommend_now(db, case, step: int, notice_id: str, rid, recommender) -> list[dict]:
    """'추천하고 있어요' 알림(notice_id) 뒤의 별도 요청: 추천 후보를 만들어 질문 메시지를 보낸다(2026-12-14).
    같은 알림에 두 번 부르면 앞 결과를 그대로 쓴다. AI가 없거나 실패하면 규칙 후보로 질문한다."""
    rows = db.q("SELECT * FROM chat_messages WHERE case_id = ? AND step = ? ORDER BY rowid", (case["id"], step))
    note = next((r for r in rows if r["id"] == notice_id), None)
    p = (loads(note["payload_json"]) or {}) if note else {}
    if p.get("recommend") != "pending":
        raise ApiError(422, "NOT_RECOMMEND_NOTICE", "추천을 기다리는 알림이 아니에요.")
    if any((loads(r["payload_json"]) or {}).get("recommend_for") == notice_id for r in rows):
        return []
    tok, tok2 = _RECOMMENDER.set(recommender), _RECOMMEND_LATER.set(False)  # 여기서는 기다리지 않고 바로 추천한다
    try:
        q = cells.Question(p["slot"], p.get("q_text") or "", p.get("q_why"), p.get("act_id"))
        msg = _question_msg(db, case, step, q, rid, p.get("lead") or "", extra={"recommend_for": notice_id})
    finally:
        _RECOMMENDER.reset(tok)
        _RECOMMEND_LATER.reset(tok2)
    plan_ahead(db, case, recommender)  # 사용자가 이 질문에 답하는 동안 다음 추천을 미리 돌린다
    return [msg]


def polish_now(db, case, step: int, notice_id: str, rid, polisher) -> list[dict]:
    """'정리하고 있어요' 알림(notice_id) 뒤의 별도 요청: AI가 문장을 정리하고(검사 통과한 글만) 단계 정리 메시지를 붙인다.
    같은 알림에 두 번 부르면 앞의 결과를 그대로 돌려준다. AI가 없거나 고칠 곳이 없어도 단계 정리는 마친다."""
    rows = db.q("SELECT * FROM chat_messages WHERE case_id = ? AND step = ? ORDER BY rowid", (case["id"], step))
    note = next((r for r in rows if r["id"] == notice_id), None)
    if note is None or (loads(note["payload_json"]) or {}).get("polish") != "pending":
        raise ApiError(422, "NOT_POLISH_NOTICE", "문장 정리를 기다리는 알림이 아니에요.")
    if any((loads(r["payload_json"]) or {}).get("polish_for") == notice_id for r in rows):
        return []  # 이미 정리함(화면은 메시지 목록을 다시 읽는다)
    tok = _POLISHER.set(polisher)
    reasons: list[str] = []
    try:
        more, case = _polish_acts(db, case, step, rid, polish_for=notice_id, reasons=reasons)
    finally:
        _POLISHER.reset(tok)
    if not more:
        # AI가 모든 문장을 '그대로'라고 답했으면 고칠 곳이 없는 것(화면이 캐릭터로 알림, 2026-12-14 사용자 요청).
        # 검사에 걸리거나 AI가 답하지 못해 처음 문장을 둔 경우와는 다르게 말한다.
        perfect = bool(reasons) and all(r == "그대로" for r in reasons)
        more = [_msg(db, case, step, "assistant", "notice", {"text": C.POLISH_PERFECT if perfect else C.POLISH_NONE, "polish_for": notice_id,
                                                              "polish_result": "perfect" if perfect else "kept"}, rid)]
    return more + [_step_done(db, case, step, rid)]


def _polish_acts(db, case, step, rid, polish_for: str | None = None, reasons: list | None = None,
                 stale_only: bool = False) -> tuple[list[dict], dict]:
    """1단계 마무리: 규칙이 만든 행위 문장을 AI가 다듬고 코드가 원문과 대조해(polish.check) 통과한 글만 넣는다(2026-12-09 사용자 요청).
    걸리면 규칙 문장 그대로. 다듬은 글은 알림으로 보이고 '취소해 주세요'로 되돌린다. 사용자가 직접 고친 문장은 건드리지 않는다."""
    ask = _POLISHER.get()
    if ask is None:
        return [], case
    items, lines = [], []
    for n, a in enumerate(case["acts"], 1):
        rule = AL.rule_sentence(case, a)
        if not rule or cells.val(a["fields"], "polished_from") == rule:
            continue
        if stale_only and not cells.val(a["fields"], "polished_from"):
            continue  # 4단계: 1단계에서 다듬었는데 사실이 바뀐 일만 다시 다듬는다(다듬지 못했던 일은 같은 입력이라 다시 부르지 않음)
        new, why = PL.polish(rule, ask, AL.STYLE_TEXT)
        if reasons is not None:
            reasons.append(why or "다듬음")
        if why is None:
            items += [_it(f"/acts/{a['id']}/polished", new), _it(f"/acts/{a['id']}/polished_from", rule)]
            gone = PL.dropped(rule, new)
            lines.append(f"{n}항: {new}" + (C.POLISH_DROPPED.format(words=" / ".join(gone)) if gone else ""))
    if not items:
        return [], case
    note = _msg(db, case, step, "assistant", "applied", {"text": C.POLISHED.format(lines="\n".join(lines)), "changes": [],
                                                          **({"polish_for": polish_for, "ai_marked": True, "polish_result": "changed"} if polish_for else {})}, rid)
    A.apply_values(db, case, items, note["id"])
    return [note], _fresh(db, case["id"])


def _finish(db, case, step, rid, polish: bool = False) -> list[dict]:
    """단계 마무리. 10단계는 종결(보관)을 버튼으로 하도록 안내한다(대본 5~10 §7 마무리, 종결은 말로 실행하지 않음).
    1단계는 마무리 안내 전에 행위를 일자 순으로 다시 번호 매긴다(sort_acts_by_date)."""
    out = []
    if step == 1:
        moved = sort_acts_by_date(db, case)
        if moved:
            case = _fresh(db, case["id"])
            order = ", ".join(f"{n}항 {_dot_date(_act_day(a))}" for n, a in enumerate(moved, 1))
            out.append(_msg(db, case, step, "assistant", "notice", {"text": C.ACTS_SORTED.format(order=order)}, rid))
        if polish and _POLISH_LATER.get() and _POLISHER.get() is not None and _polish_targets(case):
            # 화면이 '정리하고 있어요'를 먼저 보이고 /polish 요청으로 정리 → 결과(우측 노란 표시) → 단계 정리(2026-12-11 사용자 요청)
            out.append(_msg(db, case, step, "assistant", "notice", {"text": C.POLISHING, "polish": "pending", "count": len(_polish_targets(case))}, rid))
            return out
        if polish:
            more, case = _polish_acts(db, case, step, rid)
            out += more
    if step == 4 and polish and _POLISHER.get() is not None:
        # 4단계 '달라진 점'으로 사실이 바뀌면 1단계에서 다듬은 문장은 쓰지 않고 규칙 문장으로 돌아간다(allegation.compose_act).
        # 바뀐 일만 AI가 다시 다듬고 같은 검사(polish.check)를 거친다 — 다음 단계로 갈 때 확정되는 혐의사실이 1단계보다
        # 거칠어지지 않게(2026-12-15 외부 감사 P1). 걸리면 규칙 문장 그대로.
        more, case = _polish_acts(db, case, step, rid, stale_only=True)
        out += more
    if step == 2 and polish and _group_needed(case):
        # 같은 징계건명의 사실 묶기(2026-12-14 사용자 요청): 1단계 문장 정리와 같은 두 단계 — 화면이 '정리하고 있어요' 팝업을 보이고
        # /group 요청으로 묶은 뒤 결과 알림 → 단계 정리. API가 두 단계를 켜지 않으면(시험·예전 경로) 한 번에 처리한다.
        if _POLISH_LATER.get():
            sh = A_.shared_charges(case)
            out.append(_msg(db, case, step, "assistant", "notice", {"text": C.GROUPING, "group": "pending",
                                                                     "count": sum(len(v) for v in sh.values())}, rid))
            return out
        more, case = _group_acts(db, case, step, rid)
        out += more
    out.append(_step_done(db, case, step, rid))
    if step == 10 and case.get("lifecycle", "active") == "active":
        out.append(_msg(db, case, step, "assistant", "notice", {"text": C.CLOSE_BY_BUTTON}, rid))
    return out


def _tally_proposal(db, case, step, st, rid) -> list[dict]:
    """표결(의견별 표 수)에서 제14조제3항 방식으로 합의된 의견을 계산해 제안한다(사용자 결정 2026-12-02).
    법무 검토 전 규칙이므로 값을 쓰지 않고 '맞나요?'로 확인받는다(확인하거나 사용자가 말한 값만 의결 결과에 들어감).
    계산할 수 없으면(표 수 빠짐·과반수에 이르지 못함) 제안 없이 의결 결과를 묻는다."""
    st.pop("proposal", None)
    try:
        calc = committee.calculate(db, case["id"])
    except ApiError:
        return []
    r = calc.get("result")
    if not r:
        return [_msg(db, case, step, "assistant", "notice", {"text": C.TALLY_NONE, "warnings": calc.get("warnings", [])}, rid)]
    order = " → ".join(f"{_show_disp(x['disposition'], x['period'])} {x['count']}표(누적 {x['cumulative']}표)" for x in calc["table"])
    warnings = list(calc.get("warnings", []))
    ab = st.pop("abstain", 0)
    if ab:  # 기권은 어느 의견에도 더하지 않고 출석위원 수(과반수 기준)에만 들어간다(2026-12-06 사용자 점검)
        order += f", 기권 {ab}표"
        if sum(x["count"] for x in calc["table"]) + ab == calc["base"]:
            warnings = [w for w in warnings if not w.startswith("표 수 합계(")]
    base = C.TALLY_BASE_PRESENT.format(n=calc["base"]) if not any("출석위원을 입력하지 않아" in w for w in calc["warnings"]) \
        else C.TALLY_BASE_VOTES.format(n=calc["base"])
    st["proposal"] = {"disposition": r["disposition"], "period": r.get("period")}
    return [_msg(db, case, step, "assistant", "notice", {
        "text": C.TALLY_PROPOSE.format(order=order, base=base, majority=calc["majority"], result=_show_disp(r["disposition"], r.get("period"))),
        "warnings": warnings, "sources": knowledge.get_articles(db, committee.SOURCE_IDS)}, rid)]


def _tally_diff(db, case, step, rid) -> list[dict]:
    dec, per = cells.val(case["case_fields"], "decision_disposition"), cells.val(case["case_fields"], "decision_period")
    if not dec:
        return []
    try:
        r = committee.calculate(db, case["id"]).get("result")
    except ApiError:
        return []
    if not r or (r["disposition"], r.get("period") or None) == (dec, per or None):
        return []
    show = lambda d, p: d + (f" {p}" if p else "")  # noqa: E731
    return [_msg(db, case, step, "assistant", "notice",
                 {"level": "warning", "text": C.TALLY_DIFF.format(said=show(dec, per), calc=show(r["disposition"], r.get("period")))}, rid)]


def _auto_surcharge(db, case: dict, step: int, rid, mid: str | None) -> tuple[list[dict], dict]:
    """징계부가금 대상 여부: 묻지 않고 혐의사실·징계건명의 금품·공금 낱말로 정해 반영을 알린다(2026-12-05 사용자 결정).
    2단계는 모든 행위의 징계건명이 정해진 뒤, 5단계는 아직 정하지 않았으면 바로."""
    if not mid or step not in (2, 5) or not case["acts"] or cells.rec(case["case_fields"], "surcharge_applicable"):
        return [], case
    if step == 2 and not all(cells.rec(a["fields"], "charge_category") for a in case["acts"]):
        return [], case
    value, word = step2.surcharge_guess(case)
    res = A.apply_values(db, case, [_it("/case/surcharge_applicable", value)], mid)
    case = _fresh(db, case["id"])
    text = C.SURCHARGE_YES.format(word=word) if value == "yes" else C.SURCHARGE_NO
    return [_msg(db, case, step, "assistant", "applied", {"text": text, "changes": res.changes}, rid)], case


def _prefill_from_settings(db, case: dict, step: int, mid: str, rid) -> dict | None:
    """5단계: 설정(부대 정보)에 징계권자 직위가 있으면 묻지 않고 바로 적는다(사용자 결정 2026-12-02).
    위원회 이름은 직위에서 만든다(3대대장 → 3대대 징계위원회). 저장된 정보가 없으면 None(대화에서 묻는다)."""
    if step != 5:
        return None
    cf = case["case_fields"]
    if cells.rec(cf, "committee_name") and cells.rec(cf, "authority_title"):
        cur, auth = cells.val(cf, "committee_name"), cells.val(cf, "authority_title")
        unit = (settings_values(db).get("unit.name") or "").strip() or None
        com = late.committee_of(auth, unit)
        # 예전 규칙으로 자동으로 만든 이름('참모총 징계위원회'·'참모차 징계위원회')은 부대 정보 기준 이름으로 바꾼다(2026-12-06 사용자 요청)
        if com and cur != com and late.auto_committee(cur, auth, unit):
            res = A.apply_values(db, case, [_it("/case/committee_name", com)], mid)
            if res.changes:
                return _msg(db, _fresh(db, case["id"]), step, "assistant", "applied",
                            {"text": f"징계위원회 이름을 부대 정보에 맞춰 '{com}'(으)로 고쳤어요.", "changes": res.changes}, rid)
        return None
    sv = settings_values(db)
    title = (sv.get("authority.title") or "").strip()
    if not title:
        return None
    items = []
    if not cells.rec(cf, "authority_title"):
        items.append(_it("/case/authority_title", title))
    com = late.committee_of(cells.val(cf, "authority_title") or title, (sv.get("unit.name") or "").strip() or None)
    if not cells.rec(cf, "committee_name") and com:
        items.append(_it("/case/committee_name", com))
    if not items:
        return None
    res = A.apply_values(db, case, items, mid)
    st = {}
    return _msg(db, _fresh(db, case["id"]), step, "assistant", "applied",
                {"text": C.FROM_SETTINGS + " " + _ack(res.changes, [], st), "changes": res.changes}, rid)
