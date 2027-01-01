"""말 읽기: 고쳐 말하기 떼기, 주제어로 다른 질문을 가리킨 문장, AI 말 해석기, 질문인지 답인지 판정."""
from __future__ import annotations

import copy as _copy

from ..services.conversation import list_messages
from . import copy as C, intent as I, interpret as R, morph as MO, place as P, questions as QS, revise as RV, shape as SH
from .engine_base import _FIX, _save
from .engine_ctx import _CHANGER, _says_act
from .engine_interp import (
    _READ_SKIP, _decided_rest, _decides_later, _fully_read, _plain_answer, _read_wanted, _rule_settles, _says_unknown, _shown_question, _vet,
)
from .targets import _FIX_CUE
from .read_common import _reads_nothing, _rule_reads
from .read_fix import _dt_part_fix, _fix_split, _inline_fixes, _value_fixes
from .read_topic import _TOPIC_AHEAD, _act_parts, _cond_holds, _extra_items, _topic_parts
from .engine_public import ROUTE_FIELDS, _FREE_MAX, _SUSPECT, _label, _route_fits
from .read_base import _is_unknown, _nth
from .read_change import _NOT_BUT
from .engine_text import _bare, _it
from .turn_send import _msg
from .turn_state import _Turn, _answer_question, _to_question
from . import cells
from . import targets


def _turn_read(tn, _t: str = ""):
    if "rd" not in tn.read:
        ts = targets.targets_for(tn.case, tn.step, tn.st, tn.cur, tn.said)
        turns = R.turns_of([m for m in list_messages(tn.db, tn.case["id"], tn.step, 6) if m["id"] != tn.u["id"]])
        tn.read["raw"] = tn.reader(tn.said, ts, turns)
        tn.read["rd"] = _vet(tn.read["raw"], ts)
    return tn.read["rd"]


def _take_part(tn, part, got: list[dict], placed: list[tuple[str, str]], flags: set) -> bool:
    """조각 하나를 가리킨 질문의 규칙으로 읽어 본다. 남김없이 읽혔고 이미 얻은 칸과 겹치지 않으면 got·placed·flags에 더한다."""
    st_try = _copy.deepcopy(tn.st)  # 읽지 못한 문장이 단계 상태를 바꾸지 않게 사본으로 읽는다
    its, pl, held, loose = _extra_items(tn.db, tn.case, tn.step, st_try, tn.cur, [part], tn.said, tn.extractor, cued=True)
    have = {i["path"] for i in got}
    if not its or held is not None or loose or any(i["path"] in have for i in its):
        return False
    got += its
    placed += pl
    flags |= set(st_try.get("flags", []))
    return True


def _branch_open(tn, cond, mine_text: str) -> bool:
    """갈림길 너머 질문이면 지금 말·정한 값이 그 갈림길과 맞는가(갈림길이 없는 질문은 늘 참)."""
    return cond is None or _cond_holds(tn.case, tn.st, tn.cur, mine_text, cond)


def _take_other_acts(tn, acts: list, got: list[dict], placed0: list, flags: set) -> tuple[str, bool]:
    """다른 일을 가리킨 마디를 그 일의 같은 질문으로 읽는다(남김없이 읽혀야). 읽지 못하면 넣지 않는다(지금 일에 넣지 않음).
    돌려줌: (지금 일의 말, 넣지 않은 마디가 있는가)."""
    mine: list[str] = []
    dropped = False
    for seg, part, other in acts:
        if not other:
            mine.append(seg)
            continue
        # '두 번째 일은 그 질문 나올 때 답할게요'는 그 일의 답이 아니다
        later = all(SH.defers(x) or SH.undecided(x) for x in SH.sentences(_bare(seg)) or [""])
        if part is None or later or not _take_part(tn, part, got, placed0, flags):
            dropped = True
    return " ".join(mine), dropped


def _turn_by_topic(tn) -> bool:
    """주제어로 다른 질문을 가리킨 문장을 그 질문의 규칙으로 읽는다. 남김없이 읽힌 문장만 옮기고 나머지는 지금 질문의 답으로 둔다."""
    if tn.structural or tn.fix_extra or _label(tn.ftext) or _FIX.match(_bare(tn.ftext)):
        return False
    got: list[dict] = []
    placed0: list[tuple[str, str]] = []
    keep: list[str] = []
    flags = set(tn.st.get("flags", []))
    dropped = False
    rest = tn.ftext
    acts = _act_parts(tn.case, tn.step, tn.st, tn.cur, tn.ftext)
    if acts:
        rest, dropped = _take_other_acts(tn, acts, got, placed0, flags)
    conds = {(q.slot, q.act_id): getattr(q, "cond", None) for q in targets.upcoming(tn.case, tn.step, tn.st, tn.cur, _TOPIC_AHEAD)}
    parts = _topic_parts(tn.case, tn.step, tn.st, tn.cur, rest) or [(rest, None)]
    mine_text = " ".join(x for x, p in parts if p is None)
    for sent, part in parts:
        if part is not None and part.target and not _branch_open(tn, conds.get((part.target.key, part.target.act_id)), mine_text):
            part = None  # 갈림길 뒤 질문(불요구 사유 등)인데 그 쪽으로 정해지지 않았다: 넣지 않고 지금 질문의 답으로 둔다
        if part is not None and any(SH.undecided(x) or SH.defers(x) for x in SH.clauses(_bare(sent)) or [""]):
            # 다른 질문의 주제어 뒤가 '아직 모른다·나중에'('집행 여건은 아직 확인 못 했어요'): 그 질문의 값('지장 없음')으로
            # 넣지 않고 지금 질문의 답으로도 읽지 않는다(그 질문은 차례가 오면 묻는다, 2026-12-07 감사)
            dropped = True
            continue
        if part is not None and _take_part(tn, part, got, placed0, flags):
            continue
        keep.append(sent)  # 가리킨 질문이 없거나 그 질문의 규칙이 읽지 못한 문장: 예전처럼 지금 질문의 규칙에 맡긴다
    if not got and not dropped:
        return False
    if flags != set(tn.st.get("flags", [])):
        tn.st["flags"] = sorted(flags)
    tn.extra, tn.ftext = (got, placed0, None, 0), " ".join(k for k in keep if k)
    return True


def _open_to_fix(tn: _Turn) -> bool:
    """고쳐 말하기를 찾을 수 있는 말인가: 되물음의 답이 아니고 읽을 말이 남아 있다."""
    return bool(tn.ftext) and tn.confirm is None and not tn.force_answer and not tn.st.get("pending")


def _fix_same_breath(tn: _Turn) -> None:
    """같은 말 안의 즉시 정정과 앞서 답한 일시의 일부만 고쳐 말하기."""
    fixed = SH.retract(tn.ftext)  # '2번이요. 아 아니에요 1번으로 할게요': 뒤 값을 쓴다(2026-12-25)
    if fixed:
        tn.ftext = fixed
    part_fix = _dt_part_fix(tn.case, tn.step, tn.cur, tn.ftext)
    if part_fix:
        tn.ftext, tn.fix_extra = "", part_fix


def _fix_not_but(tn: _Turn) -> None:
    """'A가 아니라 B'."""
    if not _NOT_BUT.search(tn.ftext) or _FIX.match(_bare(tn.ftext)):
        return
    # '항목은 값' 한 문장은 항목 고치기 규칙이 읽는다. 문장이 더 있으면 뒤 문장의 고쳐 말하기를 떼어 읽는다
    if not _label(tn.ftext) or len([x for x in I._SENT.split(tn.ftext.strip()) if x.strip()]) > 1:  # noqa: SLF001
        tn.ftext, tn.fix_extra = _inline_fixes(tn.case, tn.step, tn.st, tn.cur, tn.ftext)


def _fix_prior(tn: _Turn) -> None:
    """답과 앞 답 고쳐 말하기가 섞인 말: 고쳐 말한 마디를 떼어 그 칸에(가릴 수 있을 때만, 2026-12-07).
    한 마디뿐인 말도 앞 칸을 고친 말이면('아까 비위 유형 없다고 했는데 갑질로 넣어 주세요') 지금 질문의 답으로 읽지 않는다(2026-12-07 감사)."""
    if not _FIX_CUE.search(_bare(tn.ftext)) or _FIX.match(_bare(tn.ftext)):
        return
    tn.ftext, more_fix = _value_fixes(tn.case, tn.step, tn.st, tn.cur, tn.ftext, prior=bool(tn.fix_extra), db=tn.db)
    tn.fix_extra += [x for x in more_fix if x["path"] not in {y["path"] for y in tn.fix_extra}]
    if more_fix and tn.ftext and (P.asks_wait(_bare(tn.ftext).strip(" ,")) or P.is_chatter(_bare(tn.ftext).strip(" ,"))):
        tn.ftext = ""  # 고쳐 말한 값을 떼고 남은 말이 '잠깐만요'뿐이면 지금 질문의 답이 아니다('확정하기 전에 …' — 확정으로 받지 않음)


def _fix_beside_change(tn: _Turn) -> None:
    """달라진 점 질문에 다른 칸 고쳐 말하기가 섞인 말('…달라진 건 없습니다. 다만 신청일을 12월 4일로 잘못 적었는데 12월 3일로'):
    옛 값이 그대로 있는 행위 밖 칸만 뗀다. 행위 칸은 달라진 점 해석기가 읽는다."""
    if (tn.ftext and tn.confirm is None and not tn.st.get("pending") and _FIX_CUE.search(_bare(tn.ftext))
            and len(_fix_split(tn.ftext)) > 1):
        tn.ftext, more_fix = _value_fixes(tn.case, tn.step, tn.st, tn.cur, tn.ftext, fields_only=True, db=tn.db)
        tn.fix_extra += more_fix


def _mark_changed(tn: _Turn) -> None:
    """4단계에서 혐의사실(행위 칸)을 고쳐 말했다: 조사 뒤 달라진 점이 있는 것이다(혐의사실 해석기 경로와 같은 규칙)."""
    paths = {x["path"] for x in tn.fix_extra}
    if (tn.step == 4 and any(p.startswith("/acts/") for p in paths) and "/case/allegation_change" not in paths
            and cells.rec(tn.case["case_fields"], "allegation_change")):
        tn.fix_extra.append(_it("/case/allegation_change", "changed"))


def _take_corrections(tn: _Turn):
    """답에 섞인 고쳐 말하기를 떼어 그 칸의 값으로 둔다(tn.fix_extra). 남은 말은 지금 질문의 답으로 읽는다."""
    spec = QS.of(tn.cur.slot)
    if spec.own_fix:
        if tn.cur.slot == "change":
            _fix_beside_change(tn)
        return
    if _open_to_fix(tn) and not spec.free and tn.cur.slot != "done":
        _fix_same_breath(tn)
    if _open_to_fix(tn) and not spec.read_skip:
        _fix_not_but(tn)
    if _open_to_fix(tn) and (not spec.read_skip or tn.cur.slot == "confirm_snapshot"):  # 확정 전에 앞 답을 고쳐 말한 말도(2026-12-07)
        _fix_prior(tn)
    _mark_changed(tn)


def _wait_or_ask_by_morph(tn: _Turn):
    """규칙 경로(AI 없이): 보류하는 말은 기다리고, 의문 부호 없는 질문은 질문으로 돌린다."""
    if (MO.on("q") and not tn.structural and not tn.fix_extra and not QS.of(tn.cur.slot).free
            and tn.cur.slot != "done" and not QS.of(tn.cur.slot).own_fix):
        # v8 4.1 라(규칙 경로): 보류·유보 발화는 저장하지 않고 기다리고, 의문 부호 없는 질문은 질문으로 답한다
        b8 = _bare(tn.ftext).strip()
        s8 = [x for x in SH.sentences(b8) if x.strip()] or [b8]
        if all(MO.defers(x) for x in s8) and not _is_unknown(b8):  # '나중에 …'·'모르겠어요 …'는 예전 결정대로 '모름'으로 두고 넘어간다
            tn.settled, tn.hold, tn.ftext, tn.structural = True, True, "", True
        elif len(s8) == 1 and MO.asks(b8) and not MO.lead_clause(b8):
            # 묻는 마디 하나뿐인 말만 규칙이 바로 질문으로 답한다. 앞에 다른 마디가 있으면('피해자가 일병인데 진술권이 있는지 궁금해요')
            # 그 마디의 새 사실을 넣을지 AI 판정·코드 검사가 본다(2026-12-03 '질문 속 입력되지 않은 정보는 그 항목에')
            tn.settled, tn.structural = True, True
            _to_question(tn)


def _unknown_by_shape(tn: _Turn) -> bool:
    """AI의 '아직 모름·미정' 표시가 꼴로도 확인되는가. 확인되면 '모름'으로 두거나(모른다는 마디) 저장하지 않고 기다린다(앞으로 정하겠다는 마디만).
    규칙이 값을 읽는 말은, 모른다·정하겠다는 마디를 뺀 나머지에서 값이 읽히지 않을 때만
    ('어떤 자료를 넣을지는 … 정할게요' → '어떤 자료'). 나머지에서 값이 읽히면('진술서는 넣을 건데 나머지는 …') 규칙에 맡긴다."""
    unknown = _says_unknown(tn.ftext)
    if QS.of(tn.cur.slot).free or not (unknown or _decides_later(tn.ftext)):
        return False
    if _rule_reads(tn.case, tn.st, tn.cur, tn.ftext) and _rule_reads(tn.case, tn.st, tn.cur, _decided_rest(tn.ftext)):
        return False
    tn.settled = True
    if unknown:
        tn.ai_unknown = True
    else:
        tn.hold, tn.ftext = True, ""
    return True


def _answer_only(tn: _Turn, rd) -> str:
    """AI가 답으로 고른 부분만 읽으면 지금 질문의 규칙이 읽는 말('2번으로 할게요. (덧붙인 말)')의 그 부분."""
    if not rd.answers or rd.others or rd.fixes or rd.asks or rd.chats or rd.unknowns:
        return ""
    mine = R.in_order([p.quote for p in rd.answers], tn.said)
    ok = mine and mine != tn.said.strip() and _reads_nothing(tn.case, tn.st, tn.cur, tn.ftext) and not _reads_nothing(tn.case, tn.st, tn.cur, mine)
    return mine if ok else ""


def _share_out(tn: _Turn, rd, asks: list[str]) -> None:
    """한 말에 여러 내용: 지금 질문의 답이 되는 부분만 지금 칸의 규칙으로 읽고, 나머지는 각자 자리로 보낸다.
    다른 자리 조각은 근거(이름표 낱말·값 모양)가 있어야 넣는다. 근거 없는 조각이 있고 지금 질문의 답으로
    표시된 부분이 없으면 말을 통째로 지금 칸의 규칙에 맡긴다(규칙이 읽으면 그 값, 못 읽으면 되묻는다)."""
    tn.settled = True
    tn.extra = _extra_items(tn.db, tn.case, tn.step, tn.st, tn.cur, rd.others + rd.fixes, tn.said, tn.extractor)
    if asks:
        if not tn.qtext:
            tn.search_q = " ".join(rd.keywords)
        tn.qtext = " ".join(x for x in (tn.qtext, *asks) if x)
    mine = R.in_order([p.quote for p in rd.answers], tn.said)
    if mine and not (tn.extra[0] or asks or rd.chats or rd.unknowns) and not _reads_nothing(tn.case, tn.st, tn.cur, tn.ftext):
        # 답으로 표시한 부분 밖의 말을 어느 자리에도 넣지 못했다('피해자A 26.11.5 / 이가상 26.11.7'의 뒤쪽):
        # 남은 말을 버리지 않고 통째로 지금 질문의 규칙이 읽는다(AI가 없을 때보다 덜 읽지 않게)
        mine = tn.ftext
    if mine or not (tn.extra[2] is not None or tn.extra[3]):
        tn.ftext, tn.answered = mine, bool(mine)
    elif asks:
        tn.ftext = ""
    else:
        tn.answered = True  # 묻는 말로 표시된 조각이 없다: 값을 말한 것이므로 묻는 꼴만으로 빼지 않는다


def _sort_parts(tn: _Turn, rd, blank):
    """해석기가 나눈 조각을 이 턴의 처리로 바꾼다: 모름·딴말·질문·지금 칸의 답·다른 자리. 돌려줌: AI가 읽지 못한 것과 같게 다룰지(blank)."""
    asks = [p.quote for p in rd.asks]
    if R.only_unknown(rd):
        if not _unknown_by_shape(tn):
            blank = True  # 꼴로 확인되지 않은 '모름' 표시: AI가 읽지 못한 것과 같게 다룬다(AI 판정으로 되묻지 않는다)
    elif R.only_chat(rd) and (_is_unknown(tn.ftext) or _rule_reads(tn.case, tn.st, tn.cur, tn.ftext)):
        pass  # 딴말로 표시됐지만 답인 말: 지금 질문의 규칙이 값을 읽거나('요구로 갈게요') '모름'으로 두고 넘어가는 말('나중에 알려 드릴게요', 2027-01-01)
    elif R.only_chat(rd):
        tn.settled, tn.hold, tn.ftext = True, True, ""
    elif R.only_asks(rd):
        tn.settled, tn.search_q = True, ("" if tn.qtext else " ".join(rd.keywords))
        _to_question(tn)
    elif QS.of(tn.cur.slot).free and rd.answers and not asks:
        pass  # 행위 서술은 날짜·장소·상대방을 함께 말하는 답이다: 나누지 않고 그 질문의 규칙이 통째로 읽는다
    elif mine := _answer_only(tn, rd):
        tn.ftext, tn.answered = mine, True
    elif rd.others or rd.fixes or asks or rd.chats:
        _share_out(tn, rd, asks)
    return blank


def _follow_intent(tn: _Turn, r, uncertain):
    """의도 판정(질문/다른 항목 고치기/애매)대로 넘긴다. 애매하면 '질문인가요, 답인가요?'로 되묻고 턴을 끝낸다."""
    d = I.decide(r, I.known_values(tn.case), tn.ftext, ROUTE_FIELDS, "" if tn.cur.slot == "done" else _shown_question(tn.db, tn.case["id"], tn.cur), _route_fits)
    if d.kind == "question":
        if not tn.qtext:
            tn.search_q = d.query
        _to_question(tn)
    elif d.kind == "edit":
        tn.routed = (d.field, d.quote)
    elif uncertain and d.kind == "ask":
        tn.st["pending"] = {"need": "q_or_a", "text": tn.ftext}
        _answer_question(tn)
        tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "question", {"slot": "q_or_a", "text": C.Q_OR_A.format(text=tn.ftext)}, tn.rid))
        _save(tn.db, tn.case["id"], tn.step, tn.st)
        return tn.out


def _settled_statement(tn: _Turn) -> bool:
    """v8 사전 판단: 진술로 끝나고 규칙이 값을 읽었고 다른 칸·정정 단서가 없으면 AI를 부르지 않는다.
    이 말은 AI가 없을 때와 똑같이 처리한다(끝맺음이 모호하다는 이유로 뒤에서 AI 판정을 다시 부르지 않는다)."""
    said = _bare(tn.ftext)
    return (MO.on("g") and MO.utype(said) == "S" and not _FIX_CUE.search(said) and not _NOT_BUT.search(tn.ftext)
            and _rule_settles(tn.case, tn.st, tn.cur, tn.ftext))


def _read_by_ai(tn: _Turn, topical, blank):
    """말 해석기(AI)를 쓸지 정하고, 쓰면 읽은 조각을 자리로 보낸다. 돌려줌: AI가 읽지 못한 것과 같게 다룰지(blank)."""
    tn.router = lambda t, question, step_, fields: R.route_of(_turn_read(tn, t), fields)  # noqa: E731
    tn.placer_fb = tn.placer if tn.read_wide else None  # 넓게 읽기: 해석기가 다른 칸 값을 얻지 못하면 예전 자리 고르기를 쓴다
    tn.placer = lambda t, question, keys: R.raw_placement(_turn_read(tn, t))  # noqa: E731
    full = _fully_read(tn.cur, tn.ftext)
    wide = tn.read_wide and not QS.of(tn.cur.slot).free and tn.cur.slot != "done" and not _plain_answer(tn.ftext) and not full
    wanted = not tn.structural and not topical and (tn.read_all or _read_wanted(tn.case, tn.step, tn.st, tn.cur, tn.ftext))
    if tn.structural or topical or not (wanted or wide):
        return blank
    if not wanted and _settled_statement(tn):
        return True
    rd = _turn_read(tn)
    if rd is not None and rd.parts:
        return _sort_parts(tn, rd, False)
    if tn.read_all:
        _turn_by_topic(tn)
    return not wanted


def _change_reads(tn: _Turn) -> bool:
    """'달라진 점' 질문이 그 말을 읽는가. 해석기가 고칠 곳을 읽은 말('…에서 11월 5일로 바꿔야 해요')은 답이고(2026-12-07 감사),
    끝맺음이 모호하거나 묻는 꼴('…빼야 돼요')도 그 질문의 AI가 있으면(판단 종류에 '질문'이 있음) 그 AI가 읽는다."""
    return _CHANGER.get() is not None or bool(RV.read(tn.case, tn.ftext, _nth(tn.ftext)).items)


def _judge_intent(tn: _Turn, blank):
    """끝맺음이 모호한 말이 질문인지 답인지 다른 항목 고치기인지 정한다. 되물으면 보낼 메시지 목록을 돌려준다."""
    # '확인할 점'(points) 답은 원래 '…는지' 꼴이다('교대자가 있었는지, 근무일지에 어떻게 적혀 있는지요').
    # AI가 있으면 끝맺음이 모호한 말을 모두 AI에게, 없으면 묻는 꼴이 뚜렷한 말만 되묻는다.
    if blank:
        tn.router = None
    uncertain = ((I.is_ambiguous if tn.router else I.likely_question)(_bare(tn.ftext))  # 인용한 말 속 물음·부탁은 보지 않는다
                 and not _is_unknown(tn.ftext) and not QS.of(tn.cur.slot).indirect and not _fully_read(tn.cur, tn.ftext)
                 and not (tn.cur.slot == "change" and _change_reads(tn)))
    # 행위(acts) 질문은 어떤 말이든 행위로 받으므로, 짧은 말은 AI에 한 번 확인한다(인적사항·질문이 행위로 저장되는 것 방지).
    free = tn.router is not None and ((QS.of(tn.cur.slot).free and len(_bare(tn.ftext).strip()) <= _FREE_MAX)
                                   or (QS.of(tn.cur.slot).verbatim and _SUSPECT.search(_bare(tn.ftext))))
    # 행위 질문: 비위사실을 말했는지는 그 질문의 해석기(구조 해석 AI)가 본다. 범용 의도 판별은 행위 문장 속
    # 장소·이름을 '다른 항목 정보'로 읽어 행위 답을 버렸다(실제 모델 실측 2026-12-07: 명사로 끝난 말·전해 들은 말).
    says_act = _says_act(tn.ftext) if tn.cur.slot == "acts" and not (tn.st.get("pending") or {}).get("need") else None
    if says_act is True:
        uncertain = free = False
    elif says_act is False:
        uncertain = True
    if uncertain or (tn.cur.slot == "done" and tn.router) or free:
        r = tn.router(tn.ftext, "" if tn.cur.slot == "done" else tn.cur.text, tn.step, ROUTE_FIELDS) if tn.router else None
        tn.used_router = tn.router is not None
        # 판정은 코드가 한다: 사건 정보 없음·이미 입력된 정보 → 질문(핵심어 검색), 새 정보 → 입력(I.decide)
        return _follow_intent(tn, r, uncertain)


def _turn_other(tn: _Turn):
    """모른다고 한 것이 지금 물은 것이 아닌 말('위원 최소 인원이 몇 명인지 모르겠네'): '모름'으로 적고 넘어가지 않는다(2027-01-01).
    AI가 질문으로 읽으면 답을 찾아 보이고, 아니면(또는 AI가 없으면) 질문인지 답인지 묻는다."""
    tn.search_q = ""
    spec = QS.of(tn.cur.slot)
    if (not tn.ftext or tn.qtext or tn.force_answer or tn.confirm is not None or tn.st.get("pending")
            or spec.free or spec.own_fix or spec.reask_free):
        return None
    asked = _shown_question(tn.db, tn.case["id"], tn.cur) + " " + " ".join(QS.labels(tn.cur, tn.case, tn.st)) + (spec.topic or "")
    if not I.unknown_of_other(_bare(tn.ftext), asked):
        return None
    r = tn.router(tn.ftext, tn.cur.text, tn.step, ROUTE_FIELDS) if tn.router else None
    d = I.decide(r, I.known_values(tn.case), tn.ftext, ROUTE_FIELDS, asked, _route_fits)
    if d.kind == "question":
        tn.qtext, tn.ftext, tn.search_q = tn.ftext, "", d.query
        return None
    tn.st["pending"] = {"need": "q_or_a", "text": tn.ftext}
    tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "question", {"slot": "q_or_a", "text": C.Q_OR_A.format(text=tn.ftext)}, tn.rid))
    _save(tn.db, tn.case["id"], tn.step, tn.st)
    return tn.out


def _turn_interpret(tn: _Turn):
    """고쳐 말하기 떼기·주제어·AI 말 해석기·의도 판별. 끝까지 처리했으면 보낼 메시지 목록을 돌려주고, 아니면 None(다음 단계로)."""
    tn.routed: tuple[str, str] | None = None
    tn.used_router = False
    # ---- 말 해석기(P3): 이 턴의 말을 한 번만 읽어 의도 판별·자리 고르기에 함께 쓴다 ----
    tn.read: dict = {}
    # 답에 섞인 고쳐 말하기('…이요. 아 장소는 A가 아니라 B예요'): 이름표 낱말과 지금 값이 모두 맞는 문장만 떼어 고친다(AI 없이 규칙으로).
    tn.fix_extra: list[dict] = []
    _take_corrections(tn)
    tn.said = tn.ftext  # 해석기가 읽는 말(질문 문장을 뗀 나머지). 아래에서 ftext를 좁혀도 원문 구절 검사는 이 말로 한다.


    tn.placer_fb = None
    tn.extra = None         # 지금 질문 밖의 자리(다른 빈 칸·곧 물을 질문·이미 입력된 값)로 간 조각: (항목, 알림, 되물을 것, 버린 수)
    tn.settled = False      # 해석기 결과로 이 말의 처리를 정했다(옛 의도 판별·자리 고르기를 다시 부르지 않는다)
    tn.answered = False     # 해석기가 지금 질문의 답으로 표시한 부분을 읽는 중(묻는 꼴만으로는 빼지 않는다)
    tn.hold = False         # 답도 질문도 아닌 말: 저장하지 않고 기다린다
    tn.lost = False         # 다른 자리 조각만 있었는데 넣을 수 있는 것이 없었다
    tn.structural = (tn.pend0.get("need") in _READ_SKIP or QS.of(tn.cur.slot).read_skip or tn.confirm is not None or tn.force_answer
                  or bool(tn.st.get("pending")) or not tn.ftext or len(_bare(tn.ftext).strip()) < R.QUOTE_MIN)
    tn.ai_unknown = False   # 해석기가 '아직 모른다'로 읽은 말(꼴로 확인됨)
    blank = False        # 넓게 읽기로 AI를 불렀는데 쓸 조각이 없었다: 이 말은 AI가 없을 때와 똑같이 처리한다(되묻기로 빠지지 않게)
    topical = False      # 주제어 규칙으로 다른 질문의 답을 떼어 냈다(이 말은 AI 해석기에 다시 보이지 않는다)


    _wait_or_ask_by_morph(tn)
    if not tn.read_all:  # 'AI 먼저' 방식에서는 AI가 읽지 못했을 때만 쓴다
        topical = _turn_by_topic(tn)
    if tn.reader is not None:
        blank = _read_by_ai(tn, topical, blank)
    if tn.fix_extra:  # 떼어 낸 고쳐 말하기는 다른 자리 조각과 같은 길로 반영한다(알림은 '고쳤어요' 반영 메시지가 한다)
        tn.extra = (tn.fix_extra + (tn.extra[0] if tn.extra else []), tn.extra[1] if tn.extra else [], tn.extra[2] if tn.extra else None, tn.extra[3] if tn.extra else 0)
    if tn.settled:
        tn.used_router = True
    elif tn.ftext and tn.confirm is None and not tn.force_answer and not _label(tn.ftext) and not _FIX.match(_bare(tn.ftext)):
        return _judge_intent(tn, blank)
