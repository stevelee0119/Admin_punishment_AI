"""읽은 값을 사건 정보에 넣고, 반영 뒤 안내와 다음 질문(또는 단계 마무리)을 보낸다."""
from __future__ import annotations

from ..retrieval import knowledge
from ..rules import deadlines as DL
from ..services import allegation as A_, cases as case_svc
from ..services.evidence import _valid_candidate
from . import apply as A, copy as C, late, questions as QS
from .engine_base import _fresh, _save
from .engine_interp import _slot_label, _unread_ask
from .engine_msgs import _HIDE, _ack, _example
from .questions.step2 import _cite_duty_items
from .engine_text import _it
from .turn_finish import _auto_surcharge, _finish, _tally_diff, _tally_proposal
from .turn_send import _advice_msgs, _answer_msg, _applied_msg, _current, _msg, _question_msg
from .turn_state import _Turn, _law, _notice
from . import cells
from . import late_members
from . import late_recusal
from . import late_when


def _after_tally(tn: _Turn) -> None:
    """6단계 표결 반영 뒤: 군인 징계령 제14조제3항 방식으로 계산해 의결 결과를 '제안'하고 확인받는다."""
    tn.out += _tally_proposal(tn.db, tn.case, tn.step, tn.st, tn.rid)


def _after_tally_cmp(tn: _Turn) -> None:
    """의결 결과는 사용자가 말한 값 그대로. 참고 집계와 다르면 다르다고만 알린다(대본 5~10 §3)."""
    tn.out += _tally_diff(tn.db, tn.case, tn.step, tn.rid)


def _after_review_guide(tn: _Turn) -> None:
    """7단계 심사청구: 근거 조문 원문과 할 일 안내(청구서는 앱이 만들지 않음)."""
    _notice(tn, C.REVIEW_GUIDE, sources=_law(tn, "LAW_MPA:제59조", "ADM_3084:제53조"))


def _after_warning_withdrawn(tn: _Turn) -> None:
    """7단계 서면경고 철회(2026-12-13 사용자 요청): 경고장 없이 종결(보관)."""
    _notice(tn, C.WARNING_WITHDRAWN, sources=_law(tn, "LAW_APA:제27조의2", "ADM_3084:제21조"))


def _after_deferral_limit(tn: _Turn) -> None:
    """7단계 유예: 대상(장교·준사관·부사관의 근신·견책)이 아니면 조문과 함께 안내(2026-12-06)."""
    note = late.deferral_limit_note(tn.case)
    if note:
        _notice(tn, note, level="warning", procedural=True, sources=_law(tn, "DEC_MDD:제21조"))


def _after_gender_check(tn: _Turn) -> None:
    """성범죄·성희롱 사건: 피해자와 같은 성별 위원 3분의 1 이상(징계령 제5조③, 2026-12-06)."""
    got = late_members.gender_composition_note(tn.case)
    if got:
        note, bad = got
        extra = {"procedural": True, "highlight": ["위원회 구성에 위법 소지"]} if bad else {}
        _notice(tn, note, level="warning" if bad else "info", sources=_law(tn, "DEC_MDD:제5조"), **extra)


def _after_recusal_advice(tn: _Turn) -> None:
    """6단계 제척 사유(훈령 제30조①)에 해당하는 위원 → 조문 원문과 함께 제외 안내(2026-12-05)."""
    note = tn.st.pop("recusal_note", "")
    _notice(tn, note, level="warning", procedural=True, highlight=late_recusal.recusal_highlights(note), sources=_law(tn, "ADM_3084:제30조", "LAW_MPA:제58조의3"))


def _after_recusal_check(tn: _Turn) -> None:
    """제척 사유를 정하지 못한 답 → 조문 원문(훈령 제30조·군인사법 제58조의3)을 보여 주고 되묻는다."""
    _notice(tn, C.RECUSAL_CHECK_NOTE, sources=_law(tn, "ADM_3084:제30조", "LAW_MPA:제58조의3"))


def _after_change_note(tn: _Turn) -> None:
    """4단계 달라진 점: 이미 적힌 값이거나 문장을 바꾸지 못했음을 알린다."""
    _notice(tn, tn.st.pop("change_note", ""))


# 답 읽기가 단계 상태 'after'에 적어 둔 이름 → 반영 뒤 덧붙일 안내. 뒤의 묶음은 제척 인원 부족 안내보다 나중에 보인다
_AFTER = {"tally": _after_tally, "review_guide": _after_review_guide, "warning_withdrawn": _after_warning_withdrawn,
          "deferral_limit": _after_deferral_limit, "gender_check": _after_gender_check, "recusal_advice": _after_recusal_advice,
          "recusal_check": _after_recusal_check}
_AFTER_LAST = {"change_note": _after_change_note, "tally_cmp": _after_tally_cmp}


def _after_values(tn: _Turn, after: "str | None", changes: list[dict], was_current: bool) -> None:
    """값을 반영한 뒤의 안내: 바뀐 칸에 따른 것(도달 기한·특별 사정·확정본·제척 인원)과 답 읽기가 정한 것(after)."""
    paths = {c["path"] for c in changes}
    if tn.place_note:  # AI가 고른 다른 빈 칸에 넣었음을 알린다(되돌리기: '취소해 주세요')
        _notice(tn, tn.place_note)
    npn = late_when.notice_period_note(tn.case, paths) if tn.step >= 5 else None
    if npn:  # 출석통지서 도달 기한 안내·경고(군인 징계령 제9조①, 사용자 결정 2026-12-05)
        tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice", {**npn, "sources": knowledge.get_articles(tn.db, late_when.NOTICE_SOURCES)}, tn.rid))
    if tn.step >= 5 and "/case/notice_special" in paths and cells.val(tn.case["case_fields"], "notice_special"):
        if DL.attend_late(tn.case):  # 늦은 도달 + 특별한 사정 기록 → 경고 단계를 낮춘다(2026-12-13 사용자 요청)
            _notice(tn, C.NOTICE_EXCUSED)
    if was_current and tn.case.get("allegation_snapshot") and not tn.case["allegation_snapshot"]["is_current"]:
        _notice(tn, C.SNAPSHOT_STALE, level="warning")
    if "authority_pending" in tn.st.get("flags", []):  # 징계권자 결정 '아직': 단계를 바꾸지 않는다고 알린다(2026-12-13)
        tn.st["flags"] = [f for f in tn.st["flags"] if f != "authority_pending"]
        _notice(tn, C.AUTHORITY_PENDING)
    if after in _AFTER:
        _AFTER[after](tn)
    if tn.step in (5, 6) and any(p.endswith("/recusal") for p in paths):
        short = late_recusal.recusal_shortfall(tn.case)  # 제척 등을 빼면 제5조 구성 인원에 못 미치는지(2026-12-05 사용자 요청)
        if short:
            _notice(tn, short, level="warning", procedural=True, highlight=[short.split(". ")[0]] if "못 미쳐요" in short else [],
                    sources=knowledge.get_articles(tn.db, late_members.MEMBER_SOURCES))
    if after in _AFTER_LAST:
        _AFTER_LAST[after](tn)
    if tn.slot and tn.slot != "done":
        tn.out += _advice_msgs(tn.db, tn.case, tn.step, tn.slot, tn.st, tn.rid)


def _write_items(tn: _Turn) -> list[dict]:
    """읽은 값을 사건 정보에 넣고 반영 알림을 붙인다. 돌려줌: 바뀐 칸."""
    before_ids = [a["id"] for a in tn.case["acts"]]
    tn.items = _cite_duty_items(tn.db, tn.case, tn.items)
    res = A.apply_values(tn.db, tn.case, tn.items, tn.u["id"])
    fixed = [c for c in res.changes if c["old"] not in (None, "") and c["old"] != c["new"] and not c["path"].endswith(_HIDE + ("/date_text",))]
    tn.case = _fresh(tn.db, tn.case["id"])
    pend = tn.st.get("pending") or {}
    if pend.get("act_pos") and not pend.get("act_id"):  # 새로 만든 행위(+N)의 실제 ID로 연도 되묻기를 잇는다
        new = [a for a in tn.case["acts"] if a["id"] not in before_ids]
        if len(new) >= pend["act_pos"]:
            pend["act_id"] = new[pend["act_pos"] - 1]["id"]
    tn.out.append(_applied_msg(tn.db, tn.case, tn.step, _ack(res.changes, fixed, tn.st), res.changes, tn.u, tn.rid))
    return res.changes


def _turn_apply(tn: _Turn):
    """반영과 반영 뒤 안내. 끝까지 처리했으면 보낼 메시지 목록을 돌려주고, 아니면 None(다음 단계로)."""
    if tn.cands:
        have = {i["path"] for i in tn.items}
        tn.items += [_it(c.path, c.value) for c in tn.cands if c.path not in have and _valid_candidate(tn.ftext, c)]
    was_current = bool(tn.case.get("allegation_snapshot") and tn.case["allegation_snapshot"]["is_current"])
    after = tn.st.pop("after", None)  # 5~10단계 반영 뒤 덧붙일 안내(late가 정함)
    if tn.items:
        changes = _write_items(tn)
        _after_values(tn, after, changes, was_current)
    elif after == "victim_kept":  # 8단계: 3단계에서 정한 결과 통보 희망을 확인만 함
        _notice(tn, C.VICTIM_KEPT)
    elif (tn.ftext or tn.lost) and not tn.follow and not tn.qtext and not tn.flagged and not any(m["type"] == "notice" for m in tn.out) and tn.cur.slot not in ("confirm_snapshot", "done"):
        tn.follow = _unread_ask(tn.cur, tn.case, tn.st, tn.ftext or tn.text)
    guessed = tn.st.pop("guessed_fix", None)
    if guessed:  # 짐작으로 말해 넣지 않은 고침: 무엇을 넣지 않았는지 알린다(2026-12-07 3차 점검)
        tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "notice",
                        {"text": C.GUESS_SKIPPED.format(t=" ".join(x.rstrip(" .") for x in guessed))}, tn.rid))
    if tn.st.pop("do_snapshot", False):
        snap = case_svc.create_allegation_snapshot(tn.db, tn.case["id"], tn.case["revision"])
        tn.case = _fresh(tn.db, tn.case["id"])
        tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "applied", {"text": C.SNAPSHOT_DONE.format(v=snap.get("version", 1)), "changes": []}, tn.rid))


def _turn_next(tn: _Turn):
    """질문 답변·같은 질문 되풀이·다음 질문 또는 단계 마무리. 끝까지 처리했으면 보낼 메시지 목록을 돌려주고, 아니면 None(다음 단계로)."""
    # 질문 답변(법적 판단은 보류)
    if tn.qtext:
        tn.out.append(_answer_msg(tn.db, tn.case, tn.step, tn.qtext, tn.rid, tn.can_summarize, tn.search_q))
    # 같은 질문의 되풀이(2026-12-13 사용자 요청): 두 번째는 다른 방법을 함께 안내하고, 세 번째는 묻지 않고 '모름'으로 두고 넘어간다
    # 규정 질문을 하거나 무언가 반영됐으면 못 알아들은 것이 아니다
    changed = bool(tn.qtext) or _fresh(tn.db, tn.case["id"])["revision"] != tn.rev0
    if tn.follow:
        guard = _reask(tn.db, tn.case, tn.step, tn.st, cells.Question(tn.slot or tn.cur.slot, tn.follow, act_id=tn.cur.act_id), changed, tn.rid, tn.u["id"])
        tn.out += guard[0]
        if guard[0] and tn.follow.startswith(C.NOTHING):  # 안내에서 이미 못 알아들었다고 말했으니 질문 앞의 같은 말은 뺀다
            tn.follow = tn.follow[len(C.NOTHING):].strip()
        if guard[1]:
            tn.case, tn.follow = _fresh(tn.db, tn.case["id"]), None
    # 다음 질문 또는 단계 마무리
    if tn.follow:
        tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "question", {"slot": tn.slot or "", "text": tn.follow, "act_id": tn.cur.act_id}, tn.rid))
    else:
        if not tn.st.get("pending"):
            auto, tn.case = _auto_surcharge(tn.db, tn.case, tn.step, tn.rid, tn.u["id"])
            tn.out += auto
        nq = _current(tn.case, tn.step, tn.st)
        if nq and not tn.st.get("pending"):
            guard = _reask(tn.db, tn.case, tn.step, tn.st, nq, changed, tn.rid, tn.u["id"])
            tn.out += guard[0]
            if guard[1]:
                tn.case = _fresh(tn.db, tn.case["id"])
                nq = _current(tn.case, tn.step, tn.st)
        if nq:
            if nq.act_id:
                tn.st["asked_acts"] = sorted(set(tn.st.get("asked_acts", [])) | {nq.act_id})
            tn.out += _advice_msgs(tn.db, tn.case, tn.step, nq.slot, tn.st, tn.rid)
            tn.out.append(_question_msg(tn.db, tn.case, tn.step, nq, tn.rid))
        elif not tn.st.get("done"):
            tn.st["done"] = True
            tn.out += _advice_msgs(tn.db, tn.case, tn.step, "", tn.st, tn.rid, only_any=True)
            tn.out += _finish(tn.db, tn.case, tn.step, tn.rid, polish=True)
    _save(tn.db, tn.case["id"], tn.step, tn.st)
    return tn.out


def _reask(db, case, step, st, q, changed: bool, rid, uid=None) -> tuple[list[dict], bool]:
    """같은 질문(칸·일)이 저장된 것 없이 다시 나오면 센다. 두 번째: 다른 방법 안내. 세 번째: 묻지 않고 '모름'으로 두고 넘어감
    (그 칸을 모름으로 둘 수 없으면 안내만). 앞서 반영한 내용은 건드리지 않는다. 돌려줌: (덧붙일 메시지, 넘어갔는지)."""
    key = f"{step}:{q.slot}:{q.act_id or ''}"
    if QS.of(q.slot).reask_free:
        st.pop("reask", None)
        return [], False
    prev = st.get("reask") or {}
    n = prev.get("n", 0) + 1 if prev.get("key") == key and not changed else 0
    st["reask"] = {"key": key, "n": n}
    if n == 1:
        ex = _example(case, q.slot)
        return [_msg(db, case, step, "assistant", "notice", {"text": C.REASK_HELP.format(ex=f"(예: {ex})" if ex else "")}, rid)], False
    if n >= 2:
        items, fl = QS.unknown_early(q, case)
        if not items and fl:  # 적을 칸이 없는 질문(더 반영할 사실): 넘어간다는 표시만 두고 다음으로(끝없는 되풀이 방지, 2026-12-15)
            st["flags"] = sorted(set(st.get("flags", [])) | set(fl))
            st.pop("reask", None)
            return [_msg(db, case, step, "assistant", "notice", {"text": C.REASK_SKIP_MORE}, rid)], True
        if not items:
            return [], False
        A.apply_values(db, case, items, uid)
        st.pop("reask", None)
        label = _slot_label(q.slot, items)
        return [_msg(db, case, step, "assistant", "notice", {"text": C.REASK_SKIP.format(label=label, eun=A_.josa(label, "은/는")[len(label):])}, rid)], True
    return [], False
