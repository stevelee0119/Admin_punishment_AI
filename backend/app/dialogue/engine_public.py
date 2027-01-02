"""엔진 공개 도우미 중 턴 흐름과 엮이지 않은 것.

대화 엔진(engine.py)을 나눈 조각(2026-12-15 구조 정리, 동작 변경 없음). engine이 이 이름들을 그대로 다시 내보낸다.
"""
from __future__ import annotations

import re
from ..domain import ranks as _ranks
from . import when
from . import questions as QS
from . import place as P
from . import copy as C
from .engine_base import (  # noqa: F401
    _LABEL, _SHEET,
    _LABEL_PATH,
    _OFFICIAL_NO,
)
from .engine_text import (  # noqa: F401
    clean,
)
from .engine_ctx import (  # noqa: F401
    _act,
)
from .read_base import _ap, _is_unknown, _nth  # noqa: F401
from .engine_text import _it  # noqa: F401
from .engine_slots import (  # noqa: F401
    _SERVICE_NO,
)
from . import late_when
from . import revise_text
from . import revise_words
from ..inference import extract_fields
from ..inference import extract_names


_X_SPECS = extract_fields.SPECS


_X_WHOLE = extract_fields.WHOLE_TEXT


_FREE_MAX = 40


_SUSPECT = re.compile(r"어떻게|언제|며칠|무엇|무슨|뭐|뭘|왜|어디|누가|누구|어느|얼마|절차|규정|조문|법령|방법|얘기|잠깐|그거|아까|"
                      r"(?:소속|계급|성명|이름|직책|군번)(?:은|는|이|가|을|를|도)\s|해야|되나|하나요|궁금|알려|가능|필요")


ROUTE_FIELDS = ["소속", "계급", "성명", "직책", "군번", "장소", "상대방"]  # AI가 '다른 항목 고치기'로 고를 수 있는 항목


_SAY_Q = re.compile(r"^(?:질문|물어|궁금|물은|묻는)")


_SAY_A = re.compile(r"^(?:답|대답|사실|그건\s*답|입력)")


# 항목 값 뒤에 붙는 요청 말끝: '…로 반영', '…으로 적어 줘', '…로 해 주세요', '…로 기재'
_REQ_TAIL = re.compile(r"\s*(?:으로|로)\s*(?:반영|기재|입력|등록|저장|정정|변경|수정|적어|넣어|바꿔|바꾸어|고쳐|해)"
                       r"(?:\s*(?:해|하여|하기|합니다|할게요|해요|됩니다|돼요))?"
                       r"(?:\s*(?:줘요?|주세요|주십시오|주실래요?|줄래요?|둬|두세요|놔|놓아\s*주세요))?\s*[.!~]?\s*$")


_SHAPE_OF = {"unit": "소속", "unit_at_act": "소속", "rank": "계급", "rank_at_act": "계급", "service_number": "군번"}


def _route_fits(field: str, quote: str) -> bool:
    """AI가 고른 값이 그 항목의 꼴인가(2026-12-07): 소속은 부대·부서 이름, 계급은 계급, 군번은 번호 꼴. 그 밖의 항목은 꼴을 보지 않는다."""
    q = (quote or "").strip()
    if field == "소속":
        u = extract_names.find_unit(q)
        return bool(u) and u in q
    if field == "계급":
        return bool(_ranks.find(q, r"이|였|[\s,.]|$"))
    if field == "군번":
        return bool(_SERVICE_NO.search(q))
    return True


def _label(text: str):
    """'항목은 값' 꼴인가. 값 자리가 묻는 어미로 끝나면('장소는 실내여야 되나') 항목을 밝힌 값이 아니라 묻는 말이다(2026-12-08)."""
    m = _LABEL.match(text or "")
    if m and (P._Q_END.search(m.group(2).strip()) or _SHEET.search(m.group(2))):  # noqa: SLF001 — 여러 항목을 이어 적은 목록은 한 항목의 값이 아니다
        return None
    return m


def _label_items(case, cur, ftext, lab_field, lab_value, st) -> tuple[list[dict], str | None, str | None]:
    """'소속은 …'처럼 항목을 밝힌 값(또는 AI가 고른 항목·원문 구절)을 반영할 항목으로 만든다."""
    field = _LABEL_PATH[lab_field]
    unknown = _is_unknown(lab_value)
    value = None if unknown else clean(lab_value)
    state = "unknown" if unknown else "known"
    if value:  # '군번을 06-10129로 반영' → 값은 '06-10129'(요청 말끝은 값이 아니다, 2026-12-06 사용자 점검)
        value = _REQ_TAIL.sub("", value).strip() or value
        sp = revise_text._split_contrast(value)  # noqa: SLF001 — '계급이 상병이 아니라 병장이었어요': 새 값은 '아니라' 뒤(2026-12-07 감사)
        if sp:
            value = revise_words.new_value(sp[1]) or value
    if field == "/subject/rank" and value and _ranks.find(value):
        value = _ranks.find(value)
    if field == "/case/official_number" and value:
        nm = _OFFICIAL_NO.search(value)
        value = re.sub(r"\s+", "", nm.group(0)) if nm else value
    if field == "/subject/service_number" and value:
        nm = _SERVICE_NO.search(value)
        value = nm.group(0) if nm else value
    if field.startswith("/"):
        return [_it(field, value, state)], None, None
    acts = case["acts"]
    target = None
    if len(acts) == 1:
        target = acts[0]
    elif cur.act_id and cur.slot == field:
        target = _act(case, cur.act_id)
    elif _nth(ftext):
        target = next((a for a in acts if a["position"] == _nth(ftext)), None)
    if target:
        return [_it(_ap(target["id"], field), value, state)], None, None
    if acts:
        st["pending"] = {"need": "which_act", "field": field, "value": value, "state": state}
        return [], C.ASK["which_act"], "which_act"
    return [], None, None


def _shown_changes(changes: list[dict], step: int) -> list[dict]:
    """반영 알림에 보일 바뀐 칸. 6단계 전에는 위원 '출석'을 보이지 않는다 — 위원 수를 정할 때는 출석 여부를 알 수 없고
    (위원회 당일 확정, 2026-12-11 사용자 점검), 저장된 '출석'은 6단계 표결 인원 계산의 기본값일 뿐이다."""
    if step >= 6:
        return changes
    return [c for c in changes if not (c["path"].startswith("/members/") and c["path"].endswith("/attendance") and c["new"] == "출석")]


def _place_dt(st: dict, pend: dict, ftext: str):
    """AI가 고른 다른 칸의 일시에 연도·시각이 빠져 되물은 뒤의 답: 들은 부분에 새 답을 합친다(겹치면 새 값).
    날짜·시각이 없는 말이면 되묻기를 끝내고 None(원래 질문의 답으로 읽는다)."""
    new = late_when.dt_parts(ftext)
    if not new["y"] and when.bare_year(ftext):  # 연도만 답한 '26'(2026-12-11 사용자 점검)
        new["y"] = when.bare_year(ftext)
    if not any(new.values()) or _is_unknown(ftext):
        st.pop("pending", None)
        return None
    old = late_when.dt_parts(pend.get("text") or "")
    p = {k: new[k] or old[k] for k in old}
    k = pend["field"]
    lab, kind = P.FIELDS[k][0], P.FIELDS[k][1]
    canon = late_when._canon(p)
    miss = "year" if not p["y"] else "date" if not p["md"] else "time" if kind != "date" and not p["hm"] else None
    if miss:
        pend["text"] = canon
        return [], f"{lab}: ‘{canon}’까지 들었어요. {C.ASK[miss]}", None
    st.pop("pending", None)
    val = f"{p['y']:04d}-{p['md']}" + (f" {p['hm']}" if kind != "date" else "")
    items = [_it(f"/case/{k}", val)]
    if k in P._STATUS:
        items.insert(0, _it(f"/case/{P._STATUS[k]}", "delivered"))
    return items, None, P.note(P.Placement(placed=[(lab, canon)]))


_HOUR = re.compile(r"\d{1,2}\s*시(?!간)|\d{1,2}:\d{2}")


def _drop_shadowed_date(cur, items: list[dict], placed: list) -> list[dict]:
    """날짜만 받는 칸의 규칙 값과 같은 날짜를 해석기가 시각까지 든 구절로 다른 일시 칸에 넣었으면 일시 칸만 남긴다
    (place._drop_shadowed와 같은 규칙을 해석기 길에도: '12월 15일 9시에 줬어요' → 처분일이 아니라 처분서 전달 일시.
    2026-12-08 회귀 평가 U-26). 지금 질문은 답을 받지 못한 것이라 다시 묻는다."""
    own = QS.of(cur.slot).date_only
    mine = next((i for i in items if own and i["path"] == f"/case/{own}" and i.get("value")), None)
    if not mine:
        return items
    kinds = {f[0]: f[1] for f in P.FIELDS.values()}
    for lab, q in placed or []:
        if kinds.get(lab) in ("datetime", "delivery") and _HOUR.search(q) and when.parse(q).dates[:1] == [mine["value"]]:
            return [i for i in items if i is not mine]
    return items


def _left_out(said: str, quotes: list[str]) -> bool:
    """AI가 고른 구절들을 말에서 빼고도 내용(한글 6글자 이상)이 남는가. 이음말·문장부호만 남으면 거짓."""
    rest = said
    for q in sorted(quotes, key=len, reverse=True):
        rest = rest.replace(q, " ", 1)
    rest = re.sub(r"(?:^|\s)(?:그리고|그래서|또|및|그다음|다음)(?=\s|$)|[^가-힣]", "", rest)
    return len(rest) >= 6


def _split_record(case, step, cur, ftext, items, pickers) -> list[dict]:
    """의결서 진술란에 여러 문장을 말하면 AI가 주요 문답·최후 진술·위원회 논의로 나눈다(2026-12-14 감사: 한 칸에 몰림).
    코드는 구절이 원문인지 확인하고(verify), 두 칸 이상으로 나뉘었거나 한 칸이라도 주요 문답이 아닌 칸(최후 진술·위원회 논의)을
    골랐을 때만 규칙 값(말 전체를 주요 문답에)을 바꾼다('최후 진술로 … 했거든요' 한 문장, 2026-12-14 세트 8 개발).
    답인지는 규칙·검사가 정한다: 규칙이 진술란 값으로 받은 말만 나눈다(묻는 말·기다려 달라는 말을 AI가 세 칸에 넣던 회귀,
    봉인 세트 H027, 2026-12-14 릴리스 비교에서 찾음)."""
    rec = P.RECORD_KEYS
    for pick in pickers:
        if not pick:
            continue
        pl = P.placements(pick, ftext, cur.text, case, step)
        got = [(k, v) for k, v in pl.items if k in rec]
        keys = {k for k, _v in got}
        if _left_out(ftext, [q for _lab, q in pl.placed]):
            continue  # 나눈 구절 밖에 남은 마디가 있으면 받지 않는다 — 규칙 값(말 전체)을 두어 진술이 빠지지 않게(2026-12-15 감사 P8c: 위원회 논의 유실)
        if len(keys) >= 2 or (keys and "main_qa" not in keys):
            return [i for i in items if not (i["path"].startswith("/case/") and i["path"][6:] in rec)] + [_it(f"/case/{k}", v) for k, v in got]
    return items


def _add_placed(items: list[dict], pl) -> list[dict]:
    """AI가 고른 자리의 값을 더한다(이미 값이 있는 칸은 그대로)."""
    have = {i["path"] for i in items}
    return items + [_it(f"/case/{k}", v) for k, v in pl.items if f"/case/{k}" not in have]


def _other_slots(items, follow, qtext, pl, others, rule_keys, mine):
    """규칙이 지금 칸을 읽은 말에서 AI가 다른 칸도 가리켰다."""
    if not others.items:
        return None, follow, qtext, items  # AI가 다른 칸을 (근거 있게) 고르지 않으면 규칙 값을 그대로 쓴다
    if pl.named & mine:  # AI도 지금 칸의 답으로 보았다(검증에서 빠진 구절 포함): 규칙 값은 두고 다른 칸 값만 더한다
        return P.note(others), follow, qtext, _add_placed(items, others)
    more = _add_placed(items, others)[len(items):]
    kept = [i for i in items if not (i["path"].startswith("/case/") and i["path"][6:] in rule_keys)]
    return P.note(others), None, qtext, kept + more


def _slot_doubt(case, step, cur, ftext, items, misfit, can_ai: bool) -> tuple[set[str], set[str], bool]:
    """규칙이 넣은 값이 다른 칸의 정보일 수 있는가. 반환: (규칙이 값을 넣은 칸, 지금 질문의 칸까지 더한 것, 의심)."""
    own = QS.of(cur.slot).date_only
    suspect = bool(own and _HOUR.search(ftext) and any(i["path"] == f"/case/{own}" for i in items))
    rule_keys = {i["path"][6:] for i in items if i["path"].startswith("/case/")}
    mine = P.asked(cur.slot) | rule_keys
    cued = bool(can_ai and rule_keys and not suspect and not misfit and P.other_cue(ftext, cur.text, case, step, mine))
    return rule_keys, mine, suspect or cued


def _sifted_places(case, step, cur, ftext, placer, fallback, mine: set[str]):
    """AI 자리 고르기를 부르고 근거 있는 것과 되물을 것으로 가른다. 다른 칸 값이 없으면 예전 자리 고르기로 한 번 더."""
    pl = P.placements(placer, ftext, cur.text, case, step)
    keep, held = P.sift(pl, ftext, step, mine)
    if fallback and not P.without(keep, mine).items and not held.items:
        pl = P.placements(fallback, ftext, cur.text, case, step)
        keep, held = P.sift(pl, ftext, step, mine)
    return pl, keep, held


def _ask_year(pl, st: dict | None) -> str:
    """연도를 말하지 않은 일시: 들은 부분을 남기고 빠진 것만 다음 답으로 채운다(사용자 요청 2026-12-05)."""
    lab, q = pl.need_year[0]
    k = next((kk for kk, f in P.FIELDS.items() if f[0] == lab), None)
    if k and st is not None:
        st["pending"] = {"need": "place_dt", "field": k, "text": late_when._canon(late_when.dt_parts(q))}
    return P.need_year_note(pl)


def _has_record(items: list[dict]) -> bool:
    """의결서 진술란(인정 여부·주요 문답 등)에 넣을 값이 있는가."""
    return any(i["path"].startswith("/case/") and i["path"][6:] in P.RECORD_KEYS for i in items)


def _place_step(case, step, cur, ftext, items, misfit, follow, qtext, placer, nothing: bool, st: dict | None = None,
                fallback=None):
    """5~10단계 자리 고르기(place). 반환: (알림 문장, follow, qtext, items).
    - 모양 검사에 걸린 말: 질문 꼴이면 질문으로 답하고, 딴말이면 기다린다고 하고, 아니면 AI가 이 단계 빈 칸 중 자리를 고른다.
    - 규칙이 아무것도 읽지 못한 말, 날짜만 받는 칸에 시각까지 말한 답(다른 칸의 일시일 수 있음)도 AI가 자리를 고른다.
    - 규칙이 지금 칸에 값을 넣었는데 말에 다른 빈 칸의 이름표 낱말이 있으면(다른 칸 정보일 수 있음) AI에게 자리를 확인한다(P2).
    AI가 고른 값은 코드가 원문·날짜 재해석·모양으로 검증한 것만 넣는다. AI가 없거나 못 고르면 저장하지 않는다.
    지금 묻지 않은 칸은 근거(place.grounds)가 있어야 바로 넣고, 없으면 저장하지 않고 되묻는다(st['pending'] = confirm_place).
    fallback(넓게 읽기): 말 해석기의 읽기에서 다른 칸 값을 얻지 못했을 때 예전 자리 고르기를 한 번 더 부른다
    (해석기를 쓸 때가 예전 방식보다 덜 읽지 않게, 2026-12-08 회귀 평가 D141)."""
    if misfit and P.is_chatter(ftext):
        return None, C.HOLD + " " + cur.text, qtext, items
    if misfit and P.looks_like_question(ftext):
        return None, None, ftext, items
    can_place = bool(placer or fallback)
    if can_place and not misfit and cur.slot == "record" and _has_record(items):
        return None, follow, qtext, _split_record(case, step, cur, ftext, items, (placer, fallback))
    rule_keys, mine, doubted = _slot_doubt(case, step, cur, ftext, items, misfit, can_place)
    if not (misfit or nothing or doubted):
        return None, follow, qtext, items
    pl, keep, held = _sifted_places(case, step, cur, ftext, placer, fallback, mine)
    if doubted:
        return _other_slots(items, follow, qtext, pl, P.without(keep, mine), rule_keys, mine)
    asks_back = bool(held.items) and st is not None  # 값 종류가 겹치는 칸: 근거 없이 넣지 않고 되묻는다
    if asks_back:
        st["pending"] = P.pending_of(held)
    if keep.items or asks_back:
        return (P.note(keep), None, qtext, _add_placed(items, keep)) if keep.items else (None, None, qtext, items)
    if pl.need_year:
        return None, _ask_year(pl, st), qtext, items
    if misfit:
        return None, P.misfit_note(misfit) + " " + cur.text, qtext, items
    if nothing and not items and not follow and not qtext and P.asked(cur.slot):
        return None, P.unread_note(ftext, P.asked(cur.slot)) + " " + cur.text, qtext, items
    return None, follow, qtext, items
