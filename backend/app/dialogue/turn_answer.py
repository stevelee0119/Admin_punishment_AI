"""지금 질문의 답 읽기: 고치기·되물음 답·모름·질문 정의의 읽기, 그 뒤 다른 자리 조각 합치기와 마지막 AI 확인."""
from __future__ import annotations

from dataclasses import dataclass, field as _dc_field

from ..inference.base import Candidate
from . import apply as A, copy as C, intent as I, place as P, plan, questions as QS, revise as RV, shape as SH
from .engine_base import _CLOSE_REQ, _FIX, _LABEL_PATH, _NO, _SURCHARGE_SAY, _save
from .engine_ctx import _CHANGER
from .engine_interp import _ai_dissents, _member_resize, _shown_question
from .read_common import _reads_nothing, _verbatim_items
from .engine_public import ROUTE_FIELDS, _X_SPECS, _X_WHOLE, _drop_shadowed_date, _label, _label_items, _place_dt, _place_step, _route_fits
from .read_base import _ap, _is_unknown, _nth, _undecided_all
from .read_change import _ADD_NB, _find_value, _unconfirmed_change
from .engine_text import _bare, _is_no, _it, clean
from .turn_interpret import _turn_read
from .turn_send import _msg
from .turn_state import _Turn, _notice
from . import cells
from . import frames as FR
from . import revise_words
from . import targets


def _label_elsewhere(tn: _Turn):
    """'항목은 값' 꼴(_label). 다만 5~10단계에서 지금 묻는 칸과 이름이 같은 행위 항목이면 아니다 — 위원회 장소를 묻는 질문의
    '장소는 …'은 비위 장소가 아니라 지금 묻는 장소다(2027-01-01, 혐의사실이 바뀌던 결함)."""
    lab = _label(tn.ftext)
    if lab and QS.of(tn.cur.slot).late and not _LABEL_PATH[lab.group(1)].startswith("/") \
            and any(lab.group(1) in x for x in QS.labels(tn.cur, tn.case, tn.st)):
        return None
    return lab


def _split_surcharge(tn: _Turn, sm, bare, sur_aside):
    """지금 질문의 답에 덧붙인 징계부가금 말을 떼어 고칠 값으로 둔다."""
    if sm and "?" not in bare and tn.confirm is None:
        # 지금 질문의 답에 덧붙인 징계부가금 말('2번으로 할게요. 징계부가금은 해당 없는 건입니다'): 그 문장만 떼어 고치고
        # 나머지는 지금 질문의 답으로 읽는다(전에는 말 전체가 고치기로 처리되어 답이 버려지고 같은 질문을 다시 물었다, 2026-12-08)
        sents0 = SH.sentences(tn.ftext)
        rest0 = " ".join(x for x in sents0 if not _SURCHARGE_SAY.search(_bare(x)))
        if rest0 and len(sents0) > 1 and not _reads_nothing(tn.case, tn.st, tn.cur, rest0):
            sur_aside = _it("/case/surcharge_applicable", "no" if sm.group(1) else "yes")
            tn.ftext, bare, sm = rest0, _bare(rest0), None
    return sur_aside, bare, sm


def _answer_to_reask(tn: _Turn, pend: dict, fixing: bool) -> bool:
    """앞서 되물은 것(값 넣기 확인·빠진 연도와 시각·어느 일인지)에 대한 답을 처리한다. 돌려줌: 처리했는지."""
    if tn.confirm is not None:
        if tn.confirm:  # 되물은 값을 넣는다(알림·되돌리기는 바로 넣을 때와 같다)
            tn.items += [_it(f"/case/{k}", v) for k, v in tn.pend0.get("items") or []]
            tn.pre_note = P.note(P.Placement(placed=[tuple(x) for x in tn.pend0.get("placed") or []]))
        else:
            _notice(tn, C.PLACE_DROPPED)
        return True
    if pend.get("need") == "place_dt" and not fixing:
        got = _place_dt(tn.st, pend, tn.ftext)
        if got is not None:
            more, follow0, tn.pre_note = got
            tn.items += more
            tn.follow = follow0 or tn.follow
            return True
    if tn.cur.slot == "which_act":
        act = next((a for a in tn.case["acts"] if a["position"] == _nth(tn.ftext)), None)
        tn.st.pop("pending", None)
        if act:
            tn.items.append(_it(_ap(act["id"], pend["field"]), pend["value"], pend.get("state", "known")))
            return True
        elif not fixing:  # 모르거나 다른 말을 하면 되묻기를 끝낸다
            _notice(tn, C.WHICH_DROPPED)
            return True
    return False


@dataclass(slots=True)
class _Fix:
    """말에서 읽은 고치기: 이름표로 말한 칸과 값(field·value) 또는 곧바로 고칠 값(items). 둘 다 비면 고치는 말이 아니다."""
    field: "str | None" = None
    value: "str | None" = None
    items: list = _dc_field(default_factory=list)


def _read_fix(tn: _Turn, bare: str, chg: bool) -> _Fix:
    """이 말이 앞서 적은 값을 고치는 말인지 읽는다('A 아니라 B', '항목은 값', 의도 판별이 고른 항목, 징계부가금 대상 여부)."""
    out = _Fix()
    sm = _SURCHARGE_SAY.search(bare)
    sur_aside = None
    if sm and "?" not in bare and tn.confirm is None:
        sur_aside, bare, sm = _split_surcharge(tn, sm, bare, sur_aside)
    fx = _FIX.match(bare)
    lab = _label_elsewhere(tn)
    if chg and fx and (fx.group(1) in ("장소", "상대방") or RV.read(tn.case, tn.ftext, _nth(tn.ftext)).said
                       or _ADD_NB.search(revise_words._LEAD.sub("", tn.ftext.strip()))):  # 'A 말고 B도 …'는 더한 말(2026-12-13 실측)
        fx = None
    if fx and fx.group(1):
        out.field, out.value = fx.group(1), fx.group(3)
    elif fx:
        path = _find_value(tn.case, fx.group(2))
        if path:
            out.items.append(_it(path, clean(fx.group(3))))
    elif lab and not A.is_correction_request(lab.group(2)) and not (chg and lab.group(1) in ("장소", "상대방")):  # 달라진 점의 '장소는 …'은 혐의사실 고치기로
        out.field, out.value = lab.group(1), lab.group(2)
    elif tn.routed:
        out.field, out.value = tn.routed
    if sm and not out.items and "?" not in bare:  # 자동으로 정한 징계부가금 대상 여부를 말로 고친다(2026-12-05)
        out.items.append(_it("/case/surcharge_applicable", "no" if sm.group(1) else "yes"))
    if sur_aside:
        tn.items.append(sur_aside)
    return out


def _take_fix(tn: _Turn, fix: _Fix) -> None:
    """읽은 고치기를 넣을 값으로 둔다."""
    tn.st.pop("correcting", None)
    if fix.items:
        tn.items += fix.items
        if tn.cur.slot == "change" and any(i["path"].startswith("/acts/") for i in fix.items):
            tn.items.append(_it("/case/allegation_change", "changed"))  # 달라진 점 질문에서 고친 행위 내용은 '변경 있음'
        return
    more, follow, slot = _label_items(tn.case, tn.cur, tn.ftext, fix.field, fix.value, tn.st)
    tn.items += more
    if follow:
        tn.follow, tn.slot = follow, slot


def _take_correction(tn: _Turn) -> None:
    """'어떤 내용을 고칠까요?'에 대한 답."""
    # 고칠 내용은 '소속은 …'처럼 항목을 밝혀 말한 답만 받는다. 아니면 고치기를 끝내고 원래 질문으로 돌아간다.
    tn.st.pop("correcting", None)
    tn.cands = tn.extractor(tn.ftext, tn.case, "s01_subject")
    if not tn.cands:
        nq = plan.next_question(tn.case, tn.step, tn.st)
        tn.follow = C.NOTHING + " " + (nq.text if nq else "")
        tn.cur = nq or tn.cur
        tn.slot = tn.cur.slot


def _heard_unknown(tn: _Turn) -> bool:
    """지금 질문에 '모른다·아직 정하지 않았다'고 답했는가(행위 서술·달라진 점·대상자를 하나도 못 들은 때는 제외)."""
    said = (tn.ai_unknown or _is_unknown(tn.ftext)
            or _undecided_all(tn.step, QS.of(tn.cur.slot).one_field, tn.ftext, lambda c: not _reads_nothing(tn.case, tn.st, tn.cur, c)))
    if not said or QS.of(tn.cur.slot).free:
        return False
    if tn.cur.slot == "change" and (_unconfirmed_change(tn.ftext) or _CHANGER.get() is not None):
        return False
    return tn.cur.slot != "subject" or any(cells.rec(tn.case["subject"], k) for k in ("unit", "rank", "name"))


def _take_unknown(tn: _Turn, pend: dict) -> None:
    """모른다는 답을 그 칸의 '모름'이나 건너뛰기 표시로 둔다."""
    # 모른다는 답: 그 칸을 '모름'으로 두거나 건너뛰기 표시를 한다. 질문마다의 특례(시간만 모름·연도만 모름·피해자에게 알린 사실)는
    # 그 질문의 정의에 있다(unknown_said — questions/step1·step3)
    unk, fl = QS.said_unknown(tn.cur, tn.case, tn.st, tn.ftext, pend)
    tn.items += unk
    tn.st["flags"] = sorted(set(tn.st.get("flags", [])) | set(fl))
    QS.note_skipped(tn.st, tn.cur.slot)
    tn.st.pop("pending", None)
    if not unk and not tn.items and all(x.startswith(FR.YEAR_UNKNOWN) for x in fl):  # 적은 것도 접은 질문도 없으면 들었다고 답한다
        _notice(tn, C.SKIPPED)


def _take_answer(tn: _Turn) -> None:
    """지금 질문의 답 읽기(질문 정의의 읽기 함수)와 말을 그대로 받는 칸의 모양 검사."""
    tn.items, tn.cands, tn.follow, fl = QS.answer(tn.cur.slot, tn.cur, tn.case, tn.ftext, tn.st, tn.extractor, tn.db)
    tn.st["flags"] = sorted(set(tn.st.get("flags", [])) | set(fl))
    tn.st.pop("correcting", None)
    if QS.of(tn.cur.slot).late:  # 말을 그대로 받는 칸에 날짜·질문·딴말·다른 칸 내용이 들어가지 않게(2026-12-05)
        items0 = tn.items
        tn.items, tn.misfit = P.drop_misfits(tn.items, tn.answered, tn.ftext)
        if (tn.misfit and tn.reader is not None and not tn.settled and not tn.answered and not tn.structural
                and all(r == "question" for _k, _v, r in tn.misfit)):
            # 묻는 꼴이라 뺀 답('…로 오시면 돼요'): 해석기가 지금 질문의 답으로만 표시하면(묻는 조각 없음) 답으로 받는다
            rd = _turn_read(tn)
            if rd is not None and rd.answers and not rd.asks and not rd.chats:
                tn.items, tn.misfit = P.drop_misfits(items0, True, tn.ftext)
        b = _bare(tn.ftext)
        if not (tn.items or tn.cands or tn.follow or tn.st.get("after") or _NO.search(b) or _is_unknown(b) or _is_no(b)):
            # 읽은 것이 없는데 '물었음' 표시만 남으면 지운다 — 답도 저장도 없이 다음 질문으로 지나가지 않게(2027-01-01)
            tn.st["flags"] = sorted(tn.flags_before)


def _turn_slot(tn: _Turn):
    """지금 질문 칸의 규칙으로 읽기. 끝까지 처리했으면 보낼 메시지 목록을 돌려주고, 아니면 None(다음 단계로)."""
    tn.items: list[dict] = []
    tn.cands: list[Candidate] = []
    tn.follow = None
    tn.slot = tn.cur.slot
    tn.flags_before = set(tn.st.get("flags", []))
    tn.misfit: list[tuple[str, str, str]] = []  # 모양 검사(place.fits)에 걸려 넣지 않은 값
    tn.pre_note = None  # 앞서 연도·시각이 빠졌던 다른 칸 일시를 이번 답으로 채웠다는 알림
    if tn.hold:
        tn.follow = C.HOLD + ("" if tn.cur.slot == "done" else " " + tn.cur.text)
    if not tn.ftext:
        return None
    pend = tn.st.get("pending") or {}
    # 달라진 점 질문: 행위 내용을 고쳐 말한 것은 혐의사실 해석기가 읽는다(값을 통째로 바꾸지 않고 문장 속 낱말을 고침)
    chg = tn.cur.slot == "change" and tn.confirm is None and not pend.get("need")
    fix = _read_fix(tn, _bare(tn.ftext), chg)
    fixing = bool(fix.field or fix.items)
    if _answer_to_reask(tn, pend, fixing):
        return None
    if A.is_correction_request(tn.ftext) and not fixing and not chg and not _member_resize(tn.case, tn.step, tn.ftext):
        tn.st["correcting"] = True
        _save(tn.db, tn.case["id"], tn.step, tn.st)
        tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "question", {"slot": "correction", "text": C.ASK["correction"]}, tn.rid))
        return tn.out
    if fixing:
        _take_fix(tn, fix)
    elif tn.cur.slot == "correction":
        _take_correction(tn)
    elif tn.cur.slot == "done":
        close_req = tn.step == 10 and _CLOSE_REQ.search(_bare(tn.ftext))  # 종결은 말로 하지 않고 버튼으로(되돌리기 어려운 동작)
        _notice(tn, C.CLOSE_BY_BUTTON if close_req else C.AFTER_DONE)
    elif _heard_unknown(tn):
        _take_unknown(tn, pend)
    elif (claimed := QS.claim(tn.cur, tn.case, tn.ftext, tn.st, tn.db)) is not None:
        # 그 질문이 직접 받는 답(의무 조항: 추천 번호·조문 번호·항·호 고르기 — questions/step2.claim_duty). 말을 그대로 적는 일반 읽기보다 먼저
        tn.items += claimed.items
        if claimed.send:  # 항·호를 번호로 되묻는다: 대화 상태를 저장하고 그 질문을 보낸 뒤 턴을 끝낸다
            _save(tn.db, tn.case["id"], tn.step, tn.st)
            tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", claimed.send[0], claimed.send[1], tn.rid))
            return tn.out
    else:
        _take_answer(tn)
    return None


def _merge_other_places(tn: _Turn):
    """해석기가 다른 자리로 고른 조각을 지금 값과 합친다."""
    if tn.extra is not None:  # 해석기가 다른 자리로 고른 조각: 검증(원문·날짜·모양·근거)을 통과한 것만 넣고 알린다
        more, placed, held, _loose = tn.extra
        rule_read = bool(tn.items or tn.cands or tn.follow or tn.flagged)
        # 지금 질문의 규칙이 곁들여 정한 칸(건의 → 서면경고 여부를 '말 없으면 없음'으로)보다, 그 칸을 주제로 따로 말한 문장
        # ('경고장은 줄 예정이에요')에서 읽은 값이 앞선다. 지금 질문 자체의 칸은 지금 질문의 규칙이 앞선다(2026-12-07 감사)
        try:
            own_paths = {i["path"] for i in targets.slot_items(tn.cur, tn.case, tn.st)[0]}
        except Exception:  # noqa: BLE001
            own_paths = set()
        over = {i["path"] for i in more} - own_paths
        tn.items = [i for i in tn.items if i["path"] not in over]
        have = {i["path"] for i in tn.items}
        more = [i for i in more if i["path"] not in have]
        tn.items += more
        tn.items = _drop_shadowed_date(tn.cur, tn.items, placed)
        if placed and more:
            tn.pre_note = P.note(P.Placement(placed=placed))
        if held is not None and not rule_read and not tn.st.get("pending"):  # 규칙이 지금 칸의 답으로 읽었으면 되묻지 않는다
            tn.st["pending"] = P.pending_of(held)
            tn.follow, tn.slot = P.confirm_text(tn.st["pending"]["placed"]), "confirm_place"
        tn.lost = not more and not rule_read and not tn.follow and not tn.qtext


def _last_ai_check(tn: _Turn):
    """'못 알아들었어요' 전에 AI로 한 번 더 본다."""
    if (tn.router and not tn.used_router and tn.ftext and not tn.items and not tn.cands and not tn.follow and not tn.qtext and not tn.flagged
            and not any(m["type"] == "notice" for m in tn.out) and tn.cur.slot not in ("confirm_snapshot", "done", "which_act")):
        # '못 알아들었어요' 전에 AI로 한 번 더: 질문이면 답하고(저장 안 함), 다른 항목이면 그 항목에, 답이면 AI 추출로 다시 읽는다.
        r = tn.router(tn.ftext, tn.cur.text, tn.step, ROUTE_FIELDS)
        d = I.decide(r, I.known_values(tn.case), tn.ftext, ROUTE_FIELDS, _shown_question(tn.db, tn.case["id"], tn.cur), _route_fits)
        if d.kind == "question":
            tn.qtext, tn.search_q = tn.ftext, d.query
        elif d.kind == "edit":
            more, follow2, slot2 = _label_items(tn.case, tn.cur, tn.ftext, d.field, d.quote, tn.st)
            tn.items += more
            if follow2:
                tn.follow, tn.slot = follow2, slot2
        elif d.kind == "answer":
            spec = QS.of(tn.cur.slot).guide
            if spec and spec in _X_SPECS and spec not in _X_WHOLE:
                tn.cands = tn.extractor(tn.ftext, tn.case, spec)


def _ask_as_answer(tn: _Turn) -> None:
    """이 말을 지금 질문의 답으로 그대로 적을지 되묻는다."""
    tn.st["pending"] = {"need": "confirm_answer", "text": tn.text}
    tn.follow, tn.slot = C.ANSWER_CONFIRM.format(text=tn.ftext.strip()), "confirm_answer"


def _confirm_doubtful(tn: _Turn) -> None:
    """답인지 의심스러운 말은 넣기 전에 되묻는다: 자료 목록 칸의 묻는 꼴, AI가 답이 아니라고 읽은 말."""
    asked_shape = tn.st.pop("asked_shape", False)
    if tn.cands or tn.follow or tn.confirm is not None or tn.force_answer or (tn.extra and tn.extra[0]) or tn.st.get("pending"):
        return
    if not tn.items:
        if asked_shape:  # '…넣으면 이름이 그대로 실리는 건 아니죠': 저장하지 않고 답으로 적을지 되묻는다(2026-12-10 D4)
            _ask_as_answer(tn)
    elif (not tn.fix_extra and not _label(tn.ftext) and not QS.of(tn.cur.slot).free and tn.cur.slot not in ("done", "confirm_snapshot")
          and _ai_dissents(tn.read.get("raw"), tn.ftext) and _verbatim_items(tn.items, tn.ftext)):
        # 규칙이 말을 그대로 값으로 넣으려는데 AI는 이 말에 지금 질문의 답이 없다고 읽었다: 넣기 전에 되묻는다(2026-12-09)
        tn.st["flags"] = sorted(tn.flags_before)
        tn.items = []
        _ask_as_answer(tn)


def _turn_settle(tn: _Turn):
    """되묻기 판단·다른 자리 조각 합치기·자리 고르기·마지막 AI 확인. 끝까지 처리했으면 보낼 메시지 목록을 돌려주고, 아니면 None(다음 단계로)."""
    tn.flagged = set(tn.st.get("flags", [])) - tn.flags_before  # 답으로 단계 상태가 바뀌었으면 못 알아들은 것이 아님
    tn.place_note = None
    tn.st.pop("as_answer", None)
    _confirm_doubtful(tn)
    _merge_other_places(tn)
    if tn.step >= 5 and tn.ftext and not tn.qtext and tn.confirm is None and QS.of(tn.cur.slot).late and not (tn.st.get("pending") or {}).get("need") == "confirm_place":
        tn.place_note, tn.follow, tn.qtext, tn.items = _place_step(tn.case, tn.step, tn.cur, tn.ftext, tn.items, tn.misfit, tn.follow, tn.qtext, None if tn.settled else tn.placer,
                                                        nothing=not tn.items and not tn.cands and not tn.follow and not tn.flagged
                                                        and not any(m["type"] == "notice" for m in tn.out), st=tn.st,
                                                        fallback=None if (tn.extra and tn.extra[0]) else tn.placer_fb)
        if (tn.st.get("pending") or {}).get("need") == "confirm_place":  # 근거 없이 고른 칸은 넣지 않고 되묻는다(P2)
            tn.follow, tn.slot = P.confirm_text(tn.st["pending"]["placed"]), "confirm_place"
    tn.place_note = tn.place_note or tn.pre_note
    if tn.misfit or tn.place_note or tn.confirm is not None:
        tn.used_router = True  # 자리 고르기로 처리했으면 '못 알아들었어요' 전 AI 재확인은 하지 않는다
    _last_ai_check(tn)
