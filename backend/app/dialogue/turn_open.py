"""턴의 앞부분: 말 검사와 저장, 명령(취소·고치기·정리 보기), 되물음의 대답, 기다려 달라는 말."""
from __future__ import annotations

import re

from ..domain import route
from ..domain.errors import ApiError
from ..services import allegation as A_
from . import apply as A, copy as C, edit as ED, intent as I, place as P, questions as QS, shape as SH, when
from .engine_base import MAX_TEXT, _CANCEL, _CLOSE_ASK, _CLOSE_REQ, _FACTS_MAX, _FACTS_REQ, _fresh, _save, _state
from .engine_ctx import _CHANGER, _DB, _KINDER, _LOCATOR, _POLISHER, _POLISH_LATER, _RECOMMENDER, _RECOMMEND_LATER, _STRUCTURER, _act
from .engine_text import _QUOTED
from .engine_interp import _defers_current, _last_question, _member_resize, facts_sections
from .engine_public import _SAY_A, _SAY_Q
from .read_act import _AGREE_MAX, _AI_KIND_NO
from .read_base import _ap, _defers_all, _split_question, normalize_input
from .engine_text import _AGREE, _bare, _it, _short_no
from .engine_slots import authority_choice
from .read_common import _TOPIC, _cued
from .turn_edit import _cancel, _edit
from .turn_finish import _finish
from .turn_send import _current, _msg, _question_msg
from .turn_state import _Turn, _ask_current, _notice, _answer_question
from . import cells
from . import frames
from . import trace as TR


def _turn_begin(tn: _Turn):
    """말 검사·이번 턴의 AI 도구 연결·사용자 메시지 저장. 끝까지 처리했으면 보낼 메시지 목록을 돌려주고, 아니면 None(다음 단계로)."""
    if not isinstance(tn.text, str) or not tn.text.strip():
        raise ApiError(422, "EMPTY_MESSAGE", "내용을 입력해 주세요.")
    if len(tn.text) > MAX_TEXT:
        raise ApiError(422, "MESSAGE_TOO_LONG", f"한 번에 {MAX_TEXT:,}자까지 입력할 수 있어요. 나누어 입력해 주세요.")
    TR.turn_began()
    _POLISHER.set(tn.polisher)
    _KINDER.set(tn.kinder)
    _LOCATOR.set(tn.locator)
    _CHANGER.set(tn.changer)
    _POLISH_LATER.set(tn.polish_later)
    _RECOMMENDER.set(tn.recommender)
    _RECOMMEND_LATER.set(tn.polish_later)  # 화면이 두 단계 요청을 지원하면(polish_later와 같은 경로) 추천 기다림도 두 단계
    _DB.set(tn.db)
    tn.rev0 = tn.case["revision"]
    if tn.structurer is not None:  # 한 턴에 같은 말을 여러 번 읽어도(미리 보기 등) AI는 한 번만 부른다
        seen: dict[str, dict | None] = {}

        def _once(t: str, _ask=tn.structurer, _seen=seen):
            if t not in _seen:
                _seen[t] = _ask(t)
            return _seen[t]
        _STRUCTURER.set(_once)
    else:
        _STRUCTURER.set(None)
    tn.st = _state(tn.db, tn.case["id"], tn.step)
    tn.u = _msg(tn.db, tn.case, tn.step, "user", "user_text", {"text": tn.text}, tn.rid)
    tn.text = normalize_input(tn.text)  # 화면에는 원문, 해석에는 정규화한 글자
    tn.out = [tn.u]


def _turn_commands(tn: _Turn):
    """명령: 취소·말로 고치기·정리 보기·종결 요청. 끝까지 처리했으면 보낼 메시지 목록을 돌려주고, 아니면 None(다음 단계로)."""
    if _CANCEL.match(_bare(tn.text)):
        return tn.out + _cancel(tn.db, tn.case, tn.step, tn.rid)
    cmd = ED.parse(_bare(tn.text), tn.step)
    if cmd is None or cmd.kind == "swap":
        cmd = ED.parse(tn.text, tn.step) if (cmd is None and _QUOTED.search(tn.text)) else cmd  # 따옴표로 묶은 구절 바꾸기
    if cmd and cmd.kind == "set" and (cmd.key == "act_sentence" or not cmd.value.strip()):
        cmd = ED.parse(tn.text, tn.step) or cmd  # 따옴표 속 문장이 곧 새 값인 경우(따옴표를 지우고 읽으면 값이 빈다)
    if cmd and cmd.kind == "set" and not cmd.value.strip():
        cmd = None
    if cmd and _member_resize(tn.case, tn.step, tn.text):
        cmd = None  # '위원을 3명으로 바꿔 줘'는 칸 고치기가 아니라 위원 수를 다시 말한 것(답 읽기 앞의 recount_members가 더하거나 뺀다, 2026-12-07)
    if cmd:
        res = _edit(tn.db, tn.case, tn.step, tn.st, cmd, tn.text, tn.extractor, tn.u, tn.rid)
        if res is not None:
            return tn.out + res
    if len(_bare(tn.text).strip()) <= _FACTS_MAX and _FACTS_REQ.search(_bare(tn.text)):
        tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "facts", {"text": C.FACTS_HEAD, "sections": facts_sections(tn.case)}, tn.rid))
        _ask_current(tn)
        return tn.out
    if tn.step == 10 and len(_bare(tn.text).strip()) <= 30 and _CLOSE_REQ.search(tn.text) and _CLOSE_ASK.search(tn.text):
        _notice(tn, C.CLOSE_BY_BUTTON)  # 말로 종결하지 않음
        _ask_current(tn)
        return tn.out


def _heard_place_confirm(tn: _Turn):
    """'…인가요?'(다른 칸에 넣을지) 되물음에 대한 대답."""
    if tn.pend0.get("need") == "confirm_place":
        tn.st.pop("pending", None)
        b0 = _bare(tn.text).strip(" .,!~")
        if len(b0) <= _AGREE_MAX:
            tn.confirm = False if _short_no(b0) else True if _AGREE.match(b0) else None


def _drop_ai_kind(tn: _Turn):
    """AI가 고른 유형으로 물은 질문에 '해당 없음'이라 답하면 그 유형을 물리고 다음 질문으로 간다."""
    if tn.cur.act_id and C.AI_KIND_NOTE.split("‘")[0] in tn.cur.text and tn.ftext and (
            _short_no(tn.ftext) or _AI_KIND_NO.match(_bare(tn.ftext).strip())):
        # AI가 고른 유형으로 물은 질문에 '해당 없음'·'아니요': 그 유형을 물리고 그 유형의 빈칸은 묻지 않는다(감사 6.2-2)
        a0 = _act(tn.case, tn.cur.act_id)
        label = "·".join(C.AI_KIND_LABEL[k] for k in frames.ai_kinds(a0)) if a0 else ""
        note = _msg(tn.db, tn.case, tn.step, "assistant", "applied", {"text": C.AI_KIND_DROPPED.format(label=label), "changes": []}, tn.rid)
        A.apply_values(tn.db, tn.case, [_it(_ap(tn.cur.act_id, "kind_ai"), "-")], note["id"], source="confirm")
        tn.case = _fresh(tn.db, tn.case["id"])
        tn.out.append(note)
        nq = _current(tn.case, tn.step, tn.st)
        if nq:
            tn.out.append(_question_msg(tn.db, tn.case, tn.step, nq, tn.rid))
        elif not tn.st.get("done"):
            tn.st["done"] = True
            tn.out += _finish(tn.db, tn.case, tn.step, tn.rid, polish=True)
        _save(tn.db, tn.case["id"], tn.step, tn.st)
        return tn.out


def _wait_for_user(tn: _Turn):
    """기다려 달라는 말이면 저장하지 않고 기다린다고 답한 뒤 턴을 끝낸다."""
    if tn.ftext and not tn.force_answer and tn.confirm is None and (
            P.asks_wait(_bare(tn.ftext)) or (not QS.of(tn.cur.slot).free and tn.cur.slot != "done"  # 기다려 달라는 꼴(SH.waits)은 모든 단계(2026-12-14 감사: 1·7단계에서 '잠깐만요 … 확인해 볼게요'가 저장됨). '나중에'는 1단계에선 '모름' 답이라 2~4단계만
                                          and (SH.waits(_bare(tn.ftext)) or _defers_all(tn.step, tn.ftext)
                                               or (2 <= tn.step <= 4 and _defers_current(tn.case, tn.st, tn.cur, tn.ftext))
                                               or (2 <= tn.step <= 4 and (SH.trails_off(_bare(tn.ftext)) or SH.muses(_bare(tn.ftext))))))):
        # 기다려 달라는 말('잠깐만요', '자료 찾아보고 올게요')은 어느 질문에서도 저장하지 않는다(AI가 없어도, 2026-12-06)
        _answer_question(tn)
        if tn.cur.slot == "done":
            _notice(tn, C.HOLD)
        else:
            tn.out.append(_msg(tn.db, tn.case, tn.step, "assistant", "question",
                            {"slot": tn.cur.slot, "text": C.HOLD + " " + tn.cur.text, "act_id": tn.cur.act_id}, tn.rid))
        _save(tn.db, tn.case["id"], tn.step, tn.st)
        return tn.out


def _heard_answer_confirm(tn: _Turn) -> bool:
    """'AI는 답이 아니라고 읽은 말을 그대로 적을까요?' 되물음에 대한 대답(2026-12-09). 돌려줌: 버리기로 해 이 턴을 마쳤는가."""
    if tn.pend0.get("need") != "confirm_answer":
        return False
    tn.st.pop("pending", None)
    b0 = _bare(tn.text).strip(" .,!~")
    if len(b0) <= _AGREE_MAX and _short_no(b0):
        _notice(tn, C.ANSWER_DROPPED)
        _ask_current(tn)
        _save(tn.db, tn.case["id"], tn.step, tn.st)
        return True
    if len(b0) <= _AGREE_MAX and _AGREE.match(b0):
        tn.text, tn.force_answer = tn.pend0["text"], True
        tn.st["as_answer"] = True  # 사용자가 답이라고 확인했다: 묻는 꼴 검사 없이 읽는다(한 턴만)
    return False


def _heard_q_or_a(tn: _Turn) -> bool:
    """'질문인가요, 답인가요?' 되물음에 대한 대답. 돌려줌: 질문이라고 했는가."""
    if tn.pend0.get("need") != "q_or_a":
        return False
    tn.st.pop("pending", None)
    b0 = _bare(tn.text).strip()
    if _SAY_Q.match(b0):
        tn.text = tn.pend0["text"]
        return True
    if _SAY_A.match(b0):
        tn.text, tn.force_answer = tn.pend0["text"], True
    return False


def _widen_number(tn: _Turn) -> None:
    """숫자만 한 답('14')은 물은 뜻(몇 시·몇 년도·몇 월 며칠·연도·날짜·시간)대로 읽고, 어떻게 읽었는지 알린다(2026-12-13 사용자 점검)."""
    wide = when.expand_bare(tn.text, when.asked_kind(_last_question(tn.db, tn.case["id"], tn.step)))
    if not wide:
        return
    if not re.fullmatch(r"\s*\d{4}\s*[.!]?\s*", tn.text):  # '2026'은 뜻이 하나라 알리지 않는다
        ro = A_.josa(wide, "으로/로")[len(wide):]
        _notice(tn, C.BARE_READ.format(said=tn.text.strip(), ro=f" → ‘{wide}’{ro}"))
    tn.text = wide


def _back_to_skipped(tn: _Turn) -> None:
    """'모름'으로 두고 넘어간 질문을 주제어로 가리킨 말('표결은 근신 10일 3표, 견책 2표예요')이면 지금 질문을 그 질문으로 바꾼다(2027-01-01).
    주제어의 낱말이 그 질문의 이름에 있고 지금 질문에는 없으며, 가리킨 질문이 하나일 때만."""
    m = _TOPIC.match(tn.ftext or "") if tn.st.get("skipped") else None
    if not m or tn.st.get("pending"):
        return
    own = "" if tn.cur.slot == "done" else tn.cur.text + " " + " ".join(QS.labels(tn.cur, tn.case, tn.st))
    hit = [s for s in tn.st["skipped"] if s != tn.cur.slot and _cued(QS.names(cells.Question(s, ""), tn.case, tn.st), m.group("topic"), own)]
    if len(hit) == 1:
        tn.cur, tn.ftext = cells.Question(hit[0], C.ASK[hit[0]]), m.group("rest")
        tn.st["skipped"] = [s for s in tn.st["skipped"] if s != hit[0]]


def _question_now(tn: _Turn) -> cells.Question:
    """지금 질문. 단계가 끝난 뒤에도 고쳐 말하기·나중에 알려 준 결정·확정 요청은 받는다."""
    cur = _current(tn.case, tn.step, tn.st) or cells.Question("done", C.AFTER_DONE)
    text = tn.text or ""
    if not tn.pend0 and not QS.of(cur.slot).free:
        cur = QS.late_question(tn.case, tn.st, tn.ftext) or cur  # '모름'으로 둔 칸의 값을 나중에 알려 준 말(2026-12-28)
    if cur.slot != "done" or tn.step != 4:
        return cur
    if route.proposed_nonref(tn.case) and not cells.val(tn.case["case_fields"], "authority_referral") \
            and re.search(r"징계권자|지휘관|대대장|연대장|사단장|결정", text) and authority_choice(tn.text) not in (None, "unknown"):
        return cells.Question("authority_referral", C.ASK["authority_referral"])  # '아직' 뒤에 나중에 알려 준 징계권자 결정(2026-12-13)
    if tn.case["acts"] and re.search(r"확정", text) and not re.search(r"확정\S*\s*(?:하지|말|않|안|전에|보류)|아직|나중", text):
        # '혐의사실을 확정할까요?'는 묻지 않지만(2026-12-13), 말로 '확정해 주세요'라고 하면 예전처럼 바로 확정한다
        return cells.Question("confirm_snapshot", "")
    return cur


def _turn_pending(tn: _Turn):
    """되물음의 대답·숫자만 한 답·질문 문장 떼기·기다려 달라는 말. 끝까지 처리했으면 보낼 메시지 목록을 돌려주고, 아니면 None(다음 단계로)."""
    tn.force_answer = False
    tn.st.pop("asked_shape", None)
    tn.pend0 = tn.st.get("pending") or {}
    tn.confirm: bool | None = None  # '…인가요?' 되묻기의 답: True 넣는다 / False 넣지 않는다 / None 다른 말(새 말로 받는다)
    _heard_place_confirm(tn)
    if _heard_answer_confirm(tn):
        return tn.out
    force_q = _heard_q_or_a(tn)
    if not force_q and not tn.force_answer:
        _widen_number(tn)
    tn.qtext, tn.ftext = (tn.text, "") if force_q else (None, tn.text) if tn.force_answer else _split_question(tn.text)
    tn.cur = _question_now(tn)
    _back_to_skipped(tn)
    done = _drop_ai_kind(tn)
    if done is not None:
        return done
    if (2 <= tn.step <= 4 and tn.qtext and tn.ftext and not force_q and I.wonders(_bare(tn.qtext)) and QS.of(tn.cur.slot).one_field
            and all(SH.defers(x) for x in SH.sentences(_bare(tn.ftext)))):
        # 스스로 묻고('…뭐가 맞는지 모르겠습니다') 나중에 답하겠다는 말: 프로그램에 묻는 말이 아니라 '아직 모름'(2026-12-06)
        tn.qtext, tn.ftext = None, tn.text
    return _wait_for_user(tn)
