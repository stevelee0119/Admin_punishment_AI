"""1단계 행위 답 읽기: 일시·장소·행위 글·이유·근무지 이탈 시각·비위 당시 소속."""
from __future__ import annotations

import re

from ..domain.hangul import jong
from ..domain import ranks as _ranks
from . import cells as CL, concrete, frames as FR, style as ST, when
from ..inference.extract import ALIAS as _ALIAS
from .engine_base import _RANK, _TIMEWORD
from .engine_ctx import _CONJ_END, _KINDER
from .engine_text import _AGREE, _bare, _close_verb_go, _content_of, _it, clean, formal
from .read_base import _ap
from .read_place import _act_place
from ..inference import extract_dates
from ..inference import extract_names


def _ai_kind_items(got: list[dict], prefix: str) -> list[dict]:
    """규칙이 요소 질문 틀이 있는 유형을 하나도 못 찾은 행위만(말·협박 등 틀 없는 유형만 찾은 경우 포함) AI가 유형을 고른다(dialogue/kinds, 감사 6.2-2, 2026-12-12 사용자 결정).
    고른 유형은 plan이 질문을 고르는 데만 쓴다(값을 자동으로 읽지 않음). 판정한 글(kind_ai_from)이 바뀌면 쓰지 않는다."""
    ask = _KINDER.get()
    content = next((it["value"] for it in got if it["path"].endswith("/content") and isinstance(it.get("value"), str)), None)
    if ask is None or not content:
        return []
    spec = next((it["value"] for it in got if it["path"].endswith("/specific") and isinstance(it.get("value"), str)), "")
    text = " ".join(x for x in (content, spec) if x)
    if not FR.needs_ai_kind(text):  # 규칙이 요소 질문 틀이 있는 유형을 찾았으면 그대로
        return []
    got_kinds = ask(content)
    if not got_kinds:
        return []
    return [_it(prefix + "kind_ai", ",".join(got_kinds)), _it(prefix + "kind_ai_from", content)]


_AI_KIND_NO = re.compile(r"^(?:해당\s*(?:사항\s*)?(?:없|아니|안\s*(?:돼|됨|되|해))|그런\s*(?:거|건|것|일)\s*(?:아니|없))")


def _when_items(act_id: str, w: when.When) -> list[dict]:
    out = []
    if len(w.dates) >= 2:
        out += [_it(_ap(act_id, "date_mode"), "range"), _it(_ap(act_id, "date_start"), w.dates[0]), _it(_ap(act_id, "date_end"), w.dates[-1])]
    elif w.dates:
        out += [_it(_ap(act_id, "date_mode"), "exact"), _it(_ap(act_id, "date_exact"), w.dates[0])]
    if w.time_text:
        out.append(_it(_ap(act_id, "time_text"), w.time_text))
    return out


_DUTY = re.compile(r"(\S+)\s*(근무|당직|경계|초병|불침번)\s*(?:중|때)에?")


def _facts_from_sentence(act_id: str, text: str, include_specific: bool) -> list[dict]:
    """한 문장에서 일시·근무·장소·실제 행동을 함께 읽는다(대본 4.7: 한 번에 말하면 더 묻지 않음)."""
    items = []
    w = when.parse(text)
    if w.dates:
        items += _when_items(act_id, w)
    ts = when._times(text[: when.head_end(text)])  # noqa: SLF001
    if len(ts) >= 2 and concrete.kind(text) == "absence" and not _LATE.search(text):
        # 근무지 이탈: '새벽 2시에 … 갔다가 2시 30분쯤 돌아왔어요' → 이탈 시작·종료(다시 묻지 않음)
        items += [_it(_ap(act_id, "leave_from"), ts[0]), _it(_ap(act_id, "leave_to"), ts[-1])]
    d = _DUTY.search(text)
    rest = text
    if d:
        items.append(_it(_ap(act_id, "on_duty"), f"{d.group(1)} {d.group(2)} 중"))
        if re.search(r"(?:소|실|초소|탄약고|정문|후문|막사|관|반|장)$", d.group(1)):  # '위병소'는 장소, '위병'은 아님
            items.append(_it(_ap(act_id, "location"), d.group(1)))
        rest = rest.replace(d.group(0), " ")
    else:
        place = _act_place(text)
        if place:
            items.append(_it(_ap(act_id, "location"), place))
            if place + "에서" in rest:  # 장소로 읽은 낱말만 뺀다('트럭을 영내에서' → '트럭을'은 남김, 2026-12-12)
                rest = rest.replace(place + "에서", " ", 1)
    if include_specific:
        al = _ALIAS_CTX.search(rest)
        if al:  # '후임 일병 피해자 A의 …' — 상대방도 함께 말했으면 다시 묻지 않는다
            who = re.sub(r"\s+", " ", al.group(1)).strip()
            items.append(_it(_ap(act_id, "target"), f"{who}({al.group(2)})" if who else al.group(2)))
            rest = rest.replace(al.group(0), "피해자" if al.group(2).startswith("피해자") else al.group(2))
        elif ST.person_in(rest):  # '후임병 이서현을 …' — 가명이 아니어도 관계·계급이 있는 사람이면 상대방으로(2026-12-04)
            items.append(_it(_ap(act_id, "target"), ST.person_in(rest)))
        rest = _strip_when(rest)  # 날짜·시각은 혐의사실 앞머리에 따로 쓴다('0.08%' 같은 수치는 지우지 않음)
        if rest and not concrete.category(rest):
            items.append(_it(_ap(act_id, "specific"), formal(rest)))
    return items


# 늦은 출근·복귀(사용자 실사용 의견 2026-12-02): '08시 30분까지 출근해야 하는데, 09시에 출근해서'
_HM = r"(?:(?:오전|아침|새벽|오후|저녁|밤)\s*)?\d{1,2}\s*시(?!간)(?:\s*\d{1,2}\s*분|\s*반)?|\d{1,2}:\d{2}"
_LATE = re.compile(rf"(?P<t1>{_HM})\s*까지\s*(?:부대에\s*|근무지에\s*|사무실에\s*)?(?P<w>출근|복귀)\S*\s*(?:해야|하여야|했어야|하기로|할\s*예정)"
                   rf".*?(?P<t2>{_HM})\s*(?:경|쯤|께)?\s*(?:에야|에|이\s*되어서야|가\s*되어서야)?\s*(?:늦게\s*|뒤늦게\s*)?(?:출근|복귀|도착)")
_MOTIVE = re.compile(r"(?:[가-힣]+(?:을|를)\s+)?[가-힣]+(?:아서|어서|해서|여서|자서|서|느라고?)(?=[\s,]|$)")
_REASON_END = re.compile(r"(?:다는|라는|란)\s*이유로")
_REASON_CLAUSE_MAX = 8  # 동기 마디로 볼 낱말 수(더 길면 예전 규칙)


def _past_connective(pre: str) -> bool:
    """앞 마디가 지난 일을 서술하고 이어지는 끝맺음인가('때렸는데', '밀쳤고', '했으며'): 받침 ㅆ 글자 + 이음 끝."""
    m = re.search(r"([가-힣])(?:는데|고|으며|지만|다가)$", pre.strip())
    return bool(m) and jong(m.group(1)) == 20


def _reason_clause(clause: str) -> str | None:
    """행위 서술 마디가 끝난 뒤(쉼표) 따로 말한 동기 마디('…때렸는데, 청소를 안 했다는 이유로 그랬대요') → 그 마디 전체."""
    m = _REASON_END.search(clause)
    if not m:
        return None
    head = clause[: m.end()]
    cut = head.rfind(",")
    if cut < 0 or not _past_connective(head[:cut]):
        return None
    seg = head[cut + 1:].strip()
    return seg if seg and len(seg.split()) <= _REASON_CLAUSE_MAX else None


_REASON_IN = re.compile(r"(?:[^\s,.]+\s+){0,3}[^\s,.]*(?:다는|라는|란)\s*이유로")
_ALIAS_CTX = re.compile(r"((?:(?:후임|선임|동기|상관|부하|같은\s*\S+)\s*)?(?:(?:이병|일병|상병|병장|하사|중사|상사|원사|소위|중위|대위|소령|중령|대령)\s*)?)"
                        r"((?:피해자|목격자|참고인|관련자)\s?(?:[A-Z]|갑|을|병|정)(?![A-Za-z]))")
_PERSON_WORD = re.compile(r"후임|선임|동기|상관|부하|간부|병사|민간인|피해자|목격자|중대장|소대장|분대장|대대장|행정보급관|당직")
_REASON_MARK = re.compile(r"아서|어서|해서|여서|워서|라서|느라|때문|이유|그랬|그래서|다고")


def _keep_other_clauses(act: dict | None, answer: str) -> str:
    """구체화 질문의 답(실제 한 말·행동)을 처음 말에 넣는다: 평가 낱말('욕을'·'폭언'·'비하')이 든 마디만 답으로 바꾸고 앞 마디는 남긴다.
    처음 말이 한 마디뿐이거나 평가 낱말을 찾지 못하면 답 그대로(예전과 같음). 처음 말의 일시는 앞머리에 따로 쓰므로 뺀다."""
    if not act:
        return answer
    f = act.get("fields") or {}
    content = CL.val(f, "content") or ""
    kind = FR.act_kind(act)
    word = concrete.lead_word(content, kind) if kind and content else ""
    if not word:
        return answer
    body = _strip_when(content)
    # 마디 끝: 이음 '-고'(했고·하고 등) 또는 목적어·받는 사람 뒤 동사의 '-고'('휴대폰을 빼앗고')
    cuts = [m.end() for m in re.finditer(_CONJ_END + r"\s*,?\s+", body)]
    cuts += [m.end() for m in re.finditer(r"(?:을|를|에게|한테|으로|로)\s+[가-힣]+고\s*,?\s+", body)]
    pos = body.find(word)
    if pos < 0:
        return answer
    start = max([c for c in cuts if c <= pos], default=0)
    if start == 0:
        return answer  # 평가 낱말이 첫 마디에 있으면 답이 그 일 전체다(예전과 같음)
    return body[:start].rstrip(" ,") + " " + answer.strip()


def _reason_not_person(text: str) -> bool:
    """상대방 질문에 사람 대신 이유를 답했는지('말을 안들어서 그랬대'). 사람 낱말·계급·가명이 있으면 상대방 답으로 본다."""
    return bool(_REASON_MARK.search(text)) and not (_ALIAS.search(text) or _RANK.search(text) or _PERSON_WORD.search(text))


def _act_part(text: str) -> str | None:
    """대상자 답 속 행위 부분('…운전병인데, 12월 2일에 늦잠을 자서 …'). 날짜나 비위 낱말이 있는 뒤 마디만."""
    parts = re.split(r"(?<=[^\d\s][.!?])\s+|(?<=인데)\s*,?\s+|(?<=이고)\s*,\s*|(?<=예요)\s*,?\s+|(?<=이에요)\s*,?\s+|(?<=입니다)\s*,?\s+", text.strip())
    for i, seg in enumerate(parts[1:], start=1):
        if concrete.kind(seg) or extract_dates.find_dates(seg, known_only=False) or _LATE.search(seg):
            return " ".join(parts[i:]).strip()
    return None


_DONE_ADN = re.compile(r"(?:끝난|마친|끝마친|지난|종료된|마치고 난|끝나고 난)\s*$")


def _strip_when(text: str, times: bool = True) -> str:
    """행위 문장에서 날짜(·시각) 구절을 뺀다(혐의사실 앞머리에 일시를 따로 쓰므로 두 번 쓰지 않음)."""
    k = when.head_end(text)  # 문장 속 일시('…에게 12. 2. 아침 출근길에 …')는 행위 내용이라 남긴다(2026-12-07)
    if k < len(text):
        return (_strip_when(text[:k], times) + " " + text[k:].strip()).strip(" ,")
    spans = [(h.start, h.end) for h in extract_dates.find_dates(text, known_only=False)]
    if times:  # 인용한 말 속 시각('…밤 12시까지 근무해야 한다고 …')은 행위 시각이 아니므로 남긴다(2026-12-07)
        quoted = when.quoted_spans(text)
        spans += [m.span() for m in re.finditer(rf"(?:{_HM})\s*(?:쯤|경|께)?\s*(?:부터|까지)?\s*(?:에는|에|)(?![가-힣\d])", text)
                  if not any(a <= m.start() < b for a, b in quoted)]
    out = text
    for a, b in sorted(spans, reverse=True):
        # 앞머리 날짜에 붙은 이음 조사('…과', '…부터 …까지', '…에서 …까지')도 함께 뺀다 — 기간·나열은 혐의사실 앞머리에
        # 따로 쓰므로, 남기면 '부터 까지 무단결근'처럼 뜻 없는 조각이 된다(2026-12-12 블라인드 판정, 12-07 기록의 남은 결함)
        tail = re.match(r"\s*(?:경|쯤|께)?\s*(?:부터|까지|에서|과|와|및)?\s*(?:에는|에도|에|엔|은|는)?(?![가-힣])\s*,?", out[b:])
        after = out[b + (tail.end() if tail else 0):]
        # '점호가 끝난 밤 10시쯤 사이버도박을' — 시각을 빼면 '끝난 사이버도박'이 되므로 '후'를 넣는다(2026-12-05 사용자 점검)
        glue = " 후 " if _DONE_ADN.search(out[:a]) and not re.match(r"\s*(?:후|뒤|다음|이후)(?![가-힣])", after) else " "
        out = out[:a] + glue + after
    return re.sub(r"\s+", " ", out).strip(" ,")


def _yearless_items(clause: str) -> tuple[list[dict], str | None]:
    """연도 없이 말한 첫 날짜: (월·일과 시각 값, 연도를 물을 날짜 '12월 2일' 또는 None)."""
    w = when.parse(clause)
    yearless = [h for h in extract_dates.find_dates(clause, known_only=False) if h.value is None]
    mm = re.match(r"\s*(\d{1,2})\D+(\d{1,2})", yearless[0].quote) if "year" in w.missing and yearless else None
    if not mm:
        return [], None
    mo, day = int(mm.group(1)), int(mm.group(2))
    items = [_it(_ap("@", "date_mode"), "free_text"), _it(_ap("@", "date_text"), f"{mo}. {day}.")]
    return items + ([_it(_ap("@", "time_text"), w.time_text)] if w.time_text else []), f"{mo}월 {day}일"


def _late_arrival_items(clause: str, late: re.Match) -> list[dict]:
    """늦은 출근·복귀('8시까지인데 9시에 출근')의 시작·종료 시각과 동기."""
    t1, t2 = when._times(late.group("t1")), when._times(late.group("t2"))  # noqa: SLF001
    if not (t1 and t2):
        return []
    word = late.group("w")
    items = [_it(_ap("@", "leave_from"), t1[0]), _it(_ap("@", "leave_to"), t2[0]), _it(_ap("@", "late_arrival"), word)]
    motive = [m for m in _MOTIVE.finditer(_strip_when(clause[: late.start()])) if not _TIMEWORD.match(m.group(0))]
    if motive:
        items.append(_it(_ap("@", "circumstance"), motive[-1].group(0).strip()))
    return [*items, _it(_ap("@", "specific"), f"{t1[0]}까지 {word}하여야 함에도 {t2[0]}경 {word}함")]


def _said_motive(clause: str) -> str | None:
    """행위 문장에 이미 말한 동기('똑바로 하라는 이유로')는 다시 묻지 않는다(2026-12-06)."""
    whole = _reason_clause(clause)
    if whole:  # '…때렸는데, 청소를 안 했다는 이유로': 행위 서술이 끝난 뒤의 마디는 통째로 동기(목적어를 떼지 않는다)
        return whole
    mr = _REASON_IN.search(clause)
    if not mr:
        return None
    words = mr.group(0).split()
    while len(words) > 2 and re.search(r"(?:에게|한테|을|를|에서|에|경|께|고|며)$", words[0]):
        words.pop(0)
    cut = max((k + 1 for k, w in enumerate(words[:-2]) if re.search(r"(?:에게|한테|을|를|에서|경|께)$", w)), default=0)
    return " ".join(words[cut:])


# 행위 문장 뒤에 따로 적은 동기 문장(2027-01-01): '말을 듣지 않는다는 이유였습니다.' · '이유는 청소를 하지 않아서입니다.' · '이유: 지시 불이행'
_REASON_TAIL = re.compile(r"(?<=[.!]|\n)\s*(?:(?P<a>[^.!\n]*(?:다는|라는|란)\s*이유)(?:로\s*\S+|였\S*|이었\S*|입니다|임|이에요|예요)?|"
                          r"(?:이유|동기|경위)(?:는|[:：])\s*(?P<b>[^.!\n]+?)(?:입니다|이었\S*|였\S*|이에요|예요)?)\s*[.!]?\s*$")


def _reason_tail(clause: str) -> tuple[str, str | None]:
    """(동기 문장을 뗀 행위 글, 동기). 따로 적은 동기 문장이 없으면 (그대로, None)."""
    m = _REASON_TAIL.search(clause)
    if not m or not clause[: m.start()].strip():
        return clause, None
    return clause[: m.start()].strip(), (m.group("a") + "로") if m.group("a") else clean(m.group("b"))


def _act_items(clause: str) -> tuple[list[dict], str | None]:
    """처음 말한 행위 한 건에서 읽을 수 있는 사실을 모두 읽는다(대본 4.7: 이미 말한 것은 다시 묻지 않음).
    일시·장소·근무·상대방(‘후임 일병 피해자 A’)·늦은 출근의 시작·종료 시각과 동기. (값들, 연도를 물을 날짜 '12월 2일' 또는 None)"""
    clause, why = _reason_tail(clause)
    items, need_year = _yearless_items(clause)
    if why:
        items.insert(0, _it(_ap("@", "circumstance"), why))
    items += _facts_from_sentence("@", clause, include_specific=False)
    late = _LATE.search(clause)
    body = clause
    if late:
        items += _late_arrival_items(clause, late)
    motive = None if any(i["path"].endswith("/circumstance") for i in items) else _said_motive(clause)
    if motive:
        items.append(_it(_ap("@", "circumstance"), motive))
    al = _ALIAS_CTX.search(clause)
    if al:
        who = re.sub(r"\s+", " ", al.group(1)).strip()
        items.append(_it(_ap("@", "target"), f"{who}({al.group(2)})" if who else al.group(2)))
        body = body.replace(al.group(0), "피해자" if al.group(2).startswith("피해자") else al.group(2))
    elif ST.person_in(clause):  # '후임병 이서현을 한대 때렸어' → 상대방 '후임병 이서현'(이미 말했으면 다시 묻지 않음, 2026-12-04)
        items.append(_it(_ap("@", "target"), ST.person_in(clause)))
    body = _strip_when(body)  # 일시를 먼저 뺀다('오후 2시에 생활관에서'의 '오후'가 남지 않게)
    loc = next((i["value"] for i in items if i["path"].endswith("/location")), None)
    if loc:
        if re.search(re.escape(loc) + r"에서\s", body):  # 장소로 읽은 낱말만 뺀다('트럭을 영내에서' → '트럭을'은 남김, 2026-12-12)
            body = re.sub(re.escape(loc) + r"에서\s", " ", body, count=1).strip()
    content = _content_of(_strip_when(clause, times=False)) or _content_of(clause)
    items += [_it(_ap("@", "content"), content), _it(_ap("@", "title"), content[:40])]
    if not late and body and not concrete.category(body):
        items.append(_it(_ap("@", "specific"), formal(_close_verb_go(body.strip().rstrip(",. ")))))
    return items, need_year


def _at_act_items(case: dict, text: str) -> list[dict]:
    """비위 당시 소속·직책(2026-12-05 사용자 점검: '인사과 행정병이었어' → 소속 '인사과', 직책 '행정병').
    '같아요'면 지금 값을 그대로 쓴다. 직책만 말하면 소속은 지금과 같다고 본다(질문이 '바뀌었다면 그때 소속·직책'을 묻기 때문)."""
    s = case["subject"]
    now = {k: CL.val(s, k) for k in ("unit", "rank", "position")}
    # '같은 소속·직책이었나요?'에 그렇다고 답한 말: '같아요'·'동일'·'그대로'·'변동 없음', 또는 짧게 '네'·'맞아요'(2026-12-06, '네'가 소속으로 저장되던 오류)
    b = _bare(text).strip()
    unchanged = re.search(r"안\s*바뀌|바뀌지\s*않|바뀐\s*(?:게|건|것|거)?\s*없|다르지\s*않|달라진\s*(?:게|건|것|거)?\s*없|변동\s*없|변함\s*없", text)
    changed = not unchanged and re.search(r"바뀌|바뀐|바꼈|달랐|다르|달라", text)
    same = unchanged or re.search(r"같|동일|그대로", text) or (len(b) <= _AGREE_MAX and _AGREE.match(b))
    if same and not changed:
        # '그때는 일병이었고 소속이랑 직책은 같아요': 따로 말한 값은 그 값으로, 나머지만 지금 값(2026-12-06)
        said = dict(now)
        rk = _ranks.find(text, r"이|였|[\s,.]|$")
        if rk:
            said["rank"] = rk
        un = extract_names.find_unit(text)
        if un:
            said["unit"] = un
        ps = extract_names.find_position(text, 0, tuple((i, i + len(un)) for i in [text.find(un) if un else -1] if i >= 0))
        if ps:
            said["position"] = ps.group(1)
        return [_it(f"/subject/{k}_at_act", v) for k, v in said.items() if v]
    unit = extract_names.find_unit(text)
    skip = tuple((i, i + len(unit)) for i in [text.find(unit) if unit else -1] if i >= 0)
    pm = extract_names.find_position(text, 0, skip)
    rank = _ranks.find(text, r"이|였|[\s,.]|$")
    out = []
    if pm:
        out.append(_it("/subject/position_at_act", pm.group(1)))
    if rank:
        out.append(_it("/subject/rank_at_act", rank))
    if unit:
        out.append(_it("/subject/unit_at_act", unit))
    elif pm and now["unit"]:
        out.append(_it("/subject/unit_at_act", now["unit"]))
    if not out:  # 부대·직책 낱말을 찾지 못하면 말한 그대로(끝맺음만 정리)
        out.append(_it("/subject/unit_at_act", re.sub(r"\s*(?:이었|였)(?:어요|어|습니다|음)?$", "", clean(text)).strip() or clean(text)))
    return out


_TIMES = re.compile(r"(한|두|세|네|다섯|\d+)\s*(?:번|회)")


def _count(t: str) -> str:
    m = _TIMES.search(t)
    if not m:
        return clean(t)
    n = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5}.get(m.group(1)) or int(m.group(1))
    return "1회" if n == 1 else f"총 {n}회"


_AGREE_MAX = 15
