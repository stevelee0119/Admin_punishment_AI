"""말 해석기(AI) 연결과 판정 도우미.

대화 엔진(engine.py)을 나눈 조각(2026-12-15 구조 정리, 동작 변경 없음). engine이 이 이름들을 그대로 다시 내보낸다.
"""
from __future__ import annotations

import copy as _copy
import re

from ..domain import fields as F
from ..domain.fields import FIELDS as SPEC
from ..domain.util import loads
from ..inference import extract as X
from ..services import allegation as AL
from . import copy as C, intent as I, interpret as R, late, morph as MO, place as P, plan, questions as QS, shape as SH
from .engine_base import _FIX, _QUESTION, _REQUEST
from .engine_msgs import _show
from .questions.step2 import _ITEM_PICK
from .engine_public import ROUTE_FIELDS, _label
from .engine_read import _AGREE_MAX, _CORRECTS, _HEAD_JOSA, _NOT_BUT, _WORD2, _is_unknown, _question_words
from .engine_text import _AGREE, _bare, _short_no
from .read_common import _cued, _verbatim_items

# 다른 모듈·시험이 이 모듈 이름으로 부르는 것(정의는 각 조각에 있다)
from .interpret import _FIX_CUE  # noqa: F401
from .read_common import _TOPIC, _reads_nothing, _rule_reads, _word_occurs  # noqa: F401
from .read_fix import _compound_head, _dt_part_fix, _fix_split, _inline_fixes, _value_fixes, _without_old_side  # noqa: F401
from .read_topic import (  # noqa: F401
    _REASON_SENT, _TOPIC_AHEAD, _act_mentions, _act_parts, _cond_holds, _extra_items, _np_mods, _topic_clauses, _topic_parts, _topic_reading,
)


# ---------- 말 해석기(P3, 2026-12-06) 연결 ----------
# 되묻기의 답은 그 되묻기 규칙으로 받는다(해석기를 부르지 않는다)
_READ_SKIP = {"q_or_a", "confirm_answer", "confirm_place", "place_dt", "which_act", "year", "time", "dt_year", "dt_time", "recusal_check"}
# 스스로 할 일을 말하는 끝맺음('…올게요', '…보낼게요', '…하겠습니다'): 기다려 달라는 말일 수도, 다른 칸의 답일 수도 있다
_INTEND = re.compile(r"(?:([가-힣])게(?:요|여)?|겠(?:습니다|어요|어|음))\s*[.!~…]*\s*$")
_DATE_KEY = re.compile(r"date|time|_at$|when")


def _intends(text: str) -> bool:
    m = _INTEND.search(I.last_sentence(text))
    if not m:
        return False
    ch = m.group(1)
    return ch is None or (ord(ch) - 0xAC00) % 28 == 8  # 'ㄹ게요': 앞 음절 받침이 ㄹ


def _unread_ask(cur: plan.Question, case: dict, st: dict, said: str) -> str:
    """읽은 것이 없는 말에 같은 문구로 되묻지 않고, 그 말과 찾지 못한 칸을 짚어 묻는다(2026-12-14 감사)."""
    labs = list(dict.fromkeys(QS.labels(cur, case, st)))[:3]
    s = re.sub(r"\s+", " ", said or "").strip()
    if not s or not labs:
        return C.NOTHING + " " + cur.text
    s = s if len(s) <= 30 else s[:29] + "…"
    return f"말씀하신 ‘{s}’에서 {AL.josa('·'.join(labs), '을/를')} 찾지 못해 넣지 않았어요. " + cur.text


def _takes_date(q: plan.Question, case: dict, st: dict) -> bool:
    try:
        paths = [i["path"] for i in R.slot_items(q, case, st)[0]]
    except Exception:  # noqa: BLE001
        return True
    return q.slot == "when" or any(_DATE_KEY.search(p.rsplit("/", 1)[-1]) for p in paths)


def _read_wanted(case: dict, step: int, st: dict, cur: plan.Question, ftext: str) -> bool:
    """'규칙 먼저' 방식에서 말 해석기(AI)에게 보일 말인가. 문장 목록이 아니라 꼴로 본다:
    딴말·스스로 할 일을 말하는 끝맺음 / 답 속의 고쳐 말하기 / 다른 자리 이름표 낱말 / 날짜를 받지 않는 질문에 날짜.
    (끝맺음이 모호한 말·행위 질문의 짧은 답·단계가 끝난 뒤의 말은 예전 조건 그대로 아래에서 부른다.)"""
    bare = _bare(ftext)
    if len(bare.strip()) > I._MAX_CHARS or _label(ftext) or _FIX.match(bare):  # noqa: SLF001
        return False
    if P.is_chatter(bare) or _intends(bare):
        return True
    if _CORRECTS.search(bare):
        return True
    if QS.of(cur.slot).free or cur.slot == "done":
        return False
    own = cur.text + " " + " ".join(QS.labels(cur, case, st))
    if step >= 5:
        if P.other_cue(ftext, cur.text, case, step, P.asked(cur.slot)):
            return True
    elif step <= R.LABEL_STEP_MAX and _cued([lab for lab in ROUTE_FIELDS], bare, own):
        return True
    for q in R.upcoming(case, step, st, cur, R.NEXT_MAX):
        if getattr(q, "cond", None) is None and _cued(QS.labels(q, case, st), bare, own):  # 갈림길 너머 질문은 예전처럼 보지 않는다
            return True
    return bool(P.has_dt(bare) and not _takes_date(cur, case, st))


# 스스로 묻는 끝맺음('…인가', '…할까', '…는지'): 해석기(AI)가 질문으로 표시한 조각을 확인할 때만 쓴다(규칙만으로는 질문으로 보지 않는다)
_ASK_END = re.compile(r"(?:(?:건|인|는|은|던|된|한|하는|되는)가|([가-힣])까|나요|(?:는|은|을|인|건|던|할|될)지)(?:요)?\s*[?.!~…]*$")


def _asks_form(quote: str) -> bool:
    b = _bare(quote)
    if MO.on("q") and MO.question_form(b):  # v8: 의문 종결·간접 의문이 있으면 AI의 '질문' 표시를 받는다(형태소 분석)
        return True
    if _QUESTION.search(b) or _REQUEST.search(b) or I.wonders(b):
        return True
    if _is_unknown(quote):
        return False
    if I.is_ambiguous(quote):
        return True
    m = _ASK_END.search(I.last_sentence(b))
    return bool(m and (m.group(1) is None or (ord(m.group(1)) - 0xAC00) % 28 == 8))  # '…ㄹ까': 앞 음절 받침이 ㄹ


def _vet(rd: "R.Reading | None", targets: list) -> "R.Reading | None":
    """해석기의 표시를 꼴로 확인한다(말의 종류는 AI가 아니라 코드가 정한다).
    묻는 꼴이 아닌데 '질문'으로, 기다려 달라는 꼴이 아닌데 '딴말'로 표시한 조각은 지금 질문의 답으로 되돌린다(지금 질문이 없으면 버린다)."""
    if rd is None:
        return None
    now = next((t for t in targets if t.kind == "now"), None)
    out = R.Reading(keywords=rd.keywords)
    seen: set[tuple[str, str]] = set()
    for p in rd.parts:
        b = _bare(p.quote)
        if p.to == R.ASK:
            ok = _asks_form(p.quote)
        elif p.to == R.CHAT:
            ok = bool((P.asks_wait(b) or _intends(b) or P.is_chatter(b)) and not _NOT_BUT.search(b) and not P.has_dt(b))
        else:
            ok = True
        q = p if ok else (R.Part(str(now.no), p.quote, now) if now else None)
        if q is not None and (q.to, q.quote) not in seen:
            seen.add((q.to, q.quote))
            out.parts.append(q)
    return out


_SEEK_END = re.compile(SH.SEEK + r"[\s.!~…?]*$")  # 확인을 구하는 끝맺음('…는 건 아니죠', '…하잖아요')


def _ai_dissents(raw: "R.Reading | None", text: str = "") -> bool:
    """AI 해석기가 이 말에 지금 질문의 답이 없다고 읽었는가: 조각이 있고 모두 질문·딴말·모름·다른 칸이다(꼴 확인 전의 표시 그대로).
    질문 표시뿐이면 확인을 구하는 끝맺음일 때만 따른다 — 이 모델은 평범한 답('…이렇게 넣어 주세요')도 질문으로 표시한다(개발 세트 실측)."""
    if raw is None or not raw.parts or any(p.target is not None and p.target.kind in ("now", "asked") for p in raw.parts):
        return False
    kinds = {p.target.kind if p.target is not None else p.to for p in raw.parts}
    return kinds != {"Q"} or bool(_SEEK_END.search(_bare(text)))


def _says_unknown(text: str) -> bool:
    """모른다·아직 정하지 못했다는 마디가 있는가(AI의 '모름' 표시를 꼴로 확인)."""
    b = _bare(text)
    return any(SH.undecided(c) or _is_unknown(c) for x in SH.sentences(b) or [b] for c in SH.clauses(x) or [x])


def _decides_later(text: str) -> bool:
    """앞으로 정하겠다·확인하겠다는 마디가 있는가('…는 조사 끝나고 정할게요'): 지금은 값이 없다는 말(AI의 '모름' 표시를 꼴로 확인)."""
    b = _bare(text)
    return any(SH.inquires(c) and SH.intends(c) for x in SH.sentences(b) or [b] for c in SH.clauses(x) or [x])


def _decided_rest(text: str) -> str:
    """모른다·앞으로 정하겠다는 마디를 뺀 나머지 말(그 나머지에서 값이 읽히면 값을 말한 답이다)."""
    b = _bare(text)
    keep = [c for x in SH.sentences(b) or [b] for c in SH.clauses(x) or [x]
            if not (SH.undecided(c) or _is_unknown(c) or (SH.inquires(c) and SH.intends(c)))]
    return " ".join(keep)


def _rule_settles(case: dict, st: dict, cur: plan.Question, text: str) -> bool:
    """v8 사전 판단용: 지금 질문의 규칙(AI 없이)이 그 말에서 값을 읽고 되물을 것이 없는가(5~10단계 값은 모양 검사도 통과)."""
    try:
        its, _c, fol, _fl = QS.answer(cur.slot, cur, case, text, _copy.deepcopy(st), lambda *_a, **_k: [])
    except Exception:  # noqa: BLE001
        return False
    if QS.of(cur.slot).late:
        its, bad = P.drop_misfits(its, False, text)
        if bad:
            return False
    if _verbatim_items(its, text):
        return False  # 말을 그대로 값으로 받는 것은 '읽어 낸' 것이 아니다: AI가 답인지 보고, 아니라고 하면 넣기 전에 되묻는다(2026-12-09)
    return bool(its) and not fol


def _plain_answer(text: str) -> bool:
    """겉모양이 뚜렷이 단순한 답인가(짧은 긍정·부정, 번호 고르기, 낱말 하나): 이런 말만 AI 없이 규칙으로 바로 읽는다(2026-12-07 'AI 적극 활용')."""
    b = _bare(text).strip(" .,!~")
    if len(b) <= _AGREE_MAX and (_short_no(b) or _AGREE.match(b) or _ITEM_PICK.match(b)):
        return True
    return len(b.split()) <= 1 and len(b) <= _AGREE_MAX


def _fully_read(cur: plan.Question, text: str) -> bool:
    """대상자·직책 질문의 답을 규칙이 남김없이 읽었는가(X.covered): 계급·성명·소속·직책 구절과 맺음뿐인 말.
    이런 말은 해석기(AI)도 추출 AI도 더 읽을 것이 없어 부르지 않는다(2026-12-09 사용자 요청: 1단계 AI 이중 호출 줄이기).
    남는 낱말이 하나라도 있으면(읽지 못한 이름·딴말·묻는 말·행위) 예전처럼 AI가 본다."""
    if cur.slot not in ("subject", "position") or not text.strip():
        return False
    spec = X.SPECS["s01_subject"]
    return X.covered(text, spec, X.rule_extract(text, spec, {}))


def _member_resize(case: dict, step: int, text: str) -> bool:
    """위원이 적힌 사건의 5·6단계에서 위원 수를 다시 말한 말인가(칸 고치기·'고쳐 주세요' 되묻기보다 먼저 읽는다)."""
    return step in (5, 6) and bool(case.get("members")) and late.resize_count(text) is not None


def _slot_label(slot: str, items: list[dict]) -> str:
    parts = items[0]["path"].strip("/").split("/") if items else []
    key = f"{parts[0]}/{parts[-1]}" if len(parts) >= 2 else ""
    if parts and parts[0] == "acts":
        key = f"act/{parts[-1]}"
    spec = SPEC.get(key)
    return spec.label if spec else "이 항목"


# 구절 바꾸기에서 고치지 않는 칸(날짜·시각·선택 값)
_SWAP_SKIP = {"date_mode", "date_exact", "date_start", "date_end", "date_text", "time_text", "leave_from", "leave_to"}
_FACTS_SKIP = {"act/title", "related_party/linked_act_ids", "case/writer_override", "case/doc_overrides"}


def facts_sections(case: dict) -> list[dict]:
    """사건 기록값으로 만든 정리(모름은 '모름', 없음은 '없음', 빈 칸은 뺌). AI를 쓰지 않는다."""
    def cell(scope: str, fields: dict) -> list[dict]:
        items = []
        for k, spec in F.FIELDS.items():
            sc, key = k.split("/")
            if sc != scope or k in _FACTS_SKIP or spec.type == "id_list":
                continue
            c = fields.get(key) or {}
            st = c.get("knowledge_state")
            if st == "known" and c.get("value") not in (None, "", []):
                items.append({"label": spec.label, "value": _show(c["value"])})
            elif st in ("unknown", "explicitly_none"):
                items.append({"label": spec.label, "value": "모름" if st == "unknown" else "없음"})
        return items
    out = [{"title": "대상자", "items": cell("subject", case["subject"])}]
    for a in case["acts"]:
        out.append({"title": f"{a['position']}번째 일", "items": cell("act", a["fields"])})
    for p in case["parties"]:
        out.append({"title": f"관련자 {plan.val(p['fields'], 'alias') or ''}".strip(), "items": cell("related_party", p["fields"])})
    out.append({"title": "사건 정보", "items": cell("case", case["case_fields"])})
    return [s for s in out if s["items"]]


def _shown_question(db, case_id: str, cur: plan.Question) -> str:
    """지금 질문으로 화면에 보낸 글(질문 글 + 붙인 보기·추천 목록). 보기는 질문 글(cur.text)에 없고 메시지에만 붙는다."""
    try:
        rows = db.q("SELECT payload_json FROM chat_messages WHERE case_id = ? ORDER BY rowid DESC LIMIT 12", (case_id,))
    except Exception:  # noqa: BLE001 — 미리 보기 실패는 대화를 막지 않는다
        rows = []
    for r in rows:
        p = loads(r["payload_json"]) or {}
        if p.get("slot") == cur.slot and p.get("text") and (not cur.act_id or p.get("act_id") in (None, cur.act_id)):
            return f"{cur.text} {p['text']}"
    return cur.text


def _last_question(db, case_id: str, step: int) -> str | None:
    """이 단계에서 프로그램이 마지막으로 물은 질문 문장(숫자만 한 답의 뜻을 정할 때 씀)."""
    r = db.q1("SELECT payload_json FROM chat_messages WHERE case_id = ? AND step = ? AND role = 'assistant' AND type = 'question' "
              "ORDER BY rowid DESC LIMIT 1", (case_id, step))
    return str((loads(r["payload_json"]) or {}).get("text") or "") if r else None


def _act_date(case) -> str | None:
    """규정 질문 근거 조문을 고를 기준일: 사건의 행위일(여러 건이면 가장 이른 날, dialogue/duty와 같음). 없으면 None(오늘)."""
    days = []
    for a in case.get("acts") or []:
        v = plan.val(a["fields"], "date_exact") or plan.val(a["fields"], "date_start")
        if isinstance(v, str) and re.match(r"^\d{4}-\d{2}-\d{2}", v):
            days.append(v[:10])
    return min(days) if days else None


def _defers_current(case: dict, st: dict, cur: plan.Question, text: str) -> bool:
    """주제어로 지금 질문을 미루는 마디가 있는가('사유는 좀 이따 쓰고 집행 여건 먼저요'): 미룬 주제어의 중심어가 지금 질문의
    칸 이름·질문 글의 낱말이면 지금 칸에 아무것도 넣지 않는다(뒤 말을 지금 칸의 값으로 받지 않음, 2026-12-07)."""
    if cur.slot == "done":
        return False
    words = {w for lab in QS.labels(cur, case, st) for w in _WORD2.findall(lab)} | _question_words(cur.text)
    for x in SH.sentences(_bare(text)):
        t = SH.deferred_topic(x)
        if t and _HEAD_JOSA.sub("", t.split()[-1]) in words:
            return True
    return False
