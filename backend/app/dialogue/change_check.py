"""AI가 고른 고칠 구절의 검사: 옛 구절이 기록에 있고 사실을 뒤집거나 문장을 깨지 않는가."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..domain.hangul import jong
from ..domain.util import squash as _squash
from . import shape as SH
from .change_words import (
    TIME_KEYS, _COPULA_END, _COUNT_KO, _DATE, _DATETIME, _JOSA, _LINK, _NUM_KO, _PERIOD_SAID, _REPORTED, _SPEECH, _canon_times, _from_said,
    _no_time, _numbers, _said_speech, _sino_said, _words,
)
from . import revise_values


# 고칠 수 있는 행위 칸(사실 서술 칸). 날짜·시각·건명·의무 근거·AI 표시 칸은 건드리지 않는다.
TEXT_KEYS = ("content", "specific", "act_sentence", "location", "target", "count_text", "means", "amount",
             "circumstance", "on_duty", "title")
ANCHOR_KEYS = ("content", "specific", "act_sentence", "location", "target", "circumstance", "means", "amount")
KINDS = ("고침", "없음", "새행위", "불명", "확인중", "보류", "모름", "질문", "경과")


@dataclass
class Reading:
    kind: str = "불명"
    edits: list[dict] = field(default_factory=list)   # 검증을 통과한 고칠 것: {"act": act dict, "old": str, "new": str}
    refused: list[str] = field(default_factory=list)  # 검증에 걸린 까닭(사람에게 보일 말)
    ask: str = ""                                     # AI가 만든 되물음(검사 통과한 것만)
    hint: str = ""                                    # 다시 물을 때 AI에게 알려 줄 까닭(문체)
    unsure: bool = False                              # 말 전체가 가능성·확인 전 꼴이라 고침을 받지 않았다


def _val(fields: dict, key: str) -> str:
    v = fields.get(key)
    if isinstance(v, dict):
        v = v.get("value")
    return v if isinstance(v, str) else ""


def record_lines(acts: list[dict]) -> str:
    """AI에게 보이는 기록: 일마다 내용·동기."""
    out = []
    for a in acts:
        f = a["fields"]
        line = f"{a['position']}. 내용: {_val(f, 'act_sentence') or _val(f, 'content')}"  # 직접 고친 문장이 있으면 그 글이 문서에 쓰인다
        for key, name in (("location", "장소"), ("target", "상대방"), ("means", "수단"), ("amount", "금액"), ("circumstance", "동기"),
                          ("leave_from", "이탈 시작(나간 때)"), ("leave_to", "이탈 종료(복귀한 때)")):
            if _val(f, key):
                line += f" / {name}: {_val(f, key)}"
        out.append(line)
    return "\n".join(out)


# 빼라는 말·사실이 아니라는 말('빼 주세요', '사실이 아니래요', '확인 안 됐어요', '근거가 없어요', '특정이 안 돼요')
_DROP = re.compile(r"빼|뺍|지우|지워|삭제|사실이\s*아니|사실\s*아님|확인(?:이)?\s*안\s*(?:됐|되|돼)|확인되지\s*않|근거(?:가)?\s*없|특정(?:이)?\s*안|특정되지|모르는\s*걸로|없던\s*걸로|아니었")
_VAGUE = re.compile(r"^(?:다른|다르|달라|달랐|바뀐|바뀌|바꼈|틀린|틀리|딴|그|그런|어떤|무슨|어디|뭔가|이상한)")
_WHOLE_KEYS = ("location", "target", "means", "amount", "circumstance")


def _whole_value(act: dict, old: str) -> str:
    """빼는 구절이 짧은 칸 값의 일부이면('부대 인근 식당'의 '식당') 그 칸 값 전체를 뺀다(남은 '부대 인근'이 문장에 붙지 않게)."""
    core = _squash(_JOSA.sub("", old))
    for k in _WHOLE_KEYS:
        v = _val(act["fields"], k)
        if v and core and core in _squash(v) and core != _squash(v):
            return v
    return old


_ACT_TAIL = re.compile(r"(?:했|였|렸|쳤|웠|었|았|졌)(?:음|다|어요|습니다|대요|대)|하였다|함$|음$|(?:하|리|치)(?:며|면서)")


def _motive_only(act: dict, old: str) -> bool:
    """고칠 구절이 동기(circumstance) 칸에만 있다."""
    keys = {k for k in ANCHOR_KEYS if _squash(old) in _squash(_val(act["fields"], k))}
    # 만든 문장 칸(specific·act_sentence)은 동기를 함께 담으므로 보지 않는다: 동기 칸에 있고 행위 내용에는 없으면 동기 구절
    return "circumstance" in keys and "content" not in keys


_NEG = re.compile(r"지\s*않|지\s*못|아니|아님|아닙|않았|없었|없음|안\s*(?:했|하|갔|받)")
_VALUE_KEYS = ("amount", "count_text", "time_text", "leave_from", "leave_to")


def _noun_field(act: dict, old: str) -> bool:
    """고칠 구절이 행위 내용·동기 같은 문장 칸이 아니라 이름 칸(장소·상대방·수단·금액 등)의 값 전체다."""
    return any(_squash(_val(act["fields"], k)) == _squash(old) for k in act["fields"]
               if k not in ("content", "specific", "act_sentence", "title", "circumstance", "duty_basis", "charge_category"))


def _negates(old: str, new: str) -> bool:
    """새 구절이 원래 구절의 낱말을 가져와 부정한 꼴(원래 구절에는 부정이 없음)."""
    last = new.split()[-1]  # 부정이 마지막 낱말에 있어야 한다('근무하지 않았음'); '…하지 않았다는 이유로'는 이유를 고친 말
    if _NEG.search(old) or not _NEG.search(last + " ") and not (len(new.split()) > 1 and re.fullmatch(r"(?:않|없|아니)\S*", last)):
        return False
    ow = {w[:2] for w in _words(old) if len(w) >= 2}
    return any(w[:2] in ow for w in _words(new) if len(w) >= 2)


def _appends_value(act: dict, old: str, new: str) -> bool:
    """값 칸의 값 그대로 뒤에 다른 값을 덧붙였다('30만 원' → '30만 원 + 10만 원')."""
    o, n = _squash(old), _squash(new)
    return any(_squash(_val(act["fields"], k)) == o for k in _VALUE_KEYS) and n.startswith(o) and len(n) > len(o) + 1


def _adds_act(old: str, new: str) -> bool:
    """새 구절이 옛 구절의 앞부분(동기)을 그대로 두고 그 뒤에 행위 서술을 붙인 꼴
    ('…이유로' → '…이유로 욕설을 했음', '…이유로 그랬대' → '…이유로 때리면서 욕설을 했대요')."""
    o, n = _squash(old), _squash(new)
    p = 0
    while p < min(len(o), len(n)) and o[p] == n[p]:
        p += 1
    if p < max(4, len(o) // 2):  # 동기의 앞부분을 그대로 두지 않았다 → 동기 자체를 고친 말
        return False
    extra, rest = n[p:], o[p:]
    return len(extra) > len(rest) + 2 and bool(_ACT_TAIL.search(extra))


def _retime_text(text: str, a_t: str, b_t: str) -> str:
    """글 속의 시각 a_t(어떤 꼴이든: '14시경'·'14:00')를 같은 꼴의 b_t로."""

    def sub(m: re.Match) -> str:
        if revise_values.time_of(m.group(0)) != a_t:
            return m.group(0)
        if ":" in m.group(0):
            return b_t
        h, mi = int(b_t[:2]), int(b_t[3:])
        return f"{h}시" + (f" {mi}분" if mi else "")
    return revise_values.TIME.sub(sub, text)


def _record_times(text: str, canons: list[str]) -> str:
    """글 속 시각 가운데 검증된 새 시각(canons, 24시간 'HH:MM')을 기록 꼴 'H시 M분경'으로 쓴다."""

    def sub(m: re.Match) -> str:
        c = revise_values.time_of(m.group(0))
        hit = next((b for b in canons if c in (b, revise_values._pm(b)) or revise_values._pm(c) == b), None)  # noqa: SLF001
        if hit is None or ":" in m.group(0):
            return m.group(0)
        h, mi = int(hit[:2]), int(hit[3:])
        return f"{h}시" + (f" {mi}분" if mi else "") + "경"
    out = revise_values.TIME.sub(sub, text)
    return re.sub(r"경\s*(?:쯤|경|께|가량)", "경", out)


def _time_edit(old: str, new: str, said: str) -> list[tuple[str, str]] | None:
    """시각을 고친 구절의 검증: 옛·새 구절의 시각 수가 같고, 새 시각마다 담당자 말에 그 시각이 있다
    (말한 12시간 꼴 '1시 반'을 '13시 30분'으로 읽은 것도 인정). 통과하면 (옛 시각, 새 시각) 짝들."""
    o, n = _canon_times(old), _canon_times(new)
    heard = set(_canon_times(said)) | set(_canon_times(_sino_said(said)))  # 한글 수로 말한 시각('일곱시 반'·'세시 십분')도
    heard |= {revise_values._pm(c) for c in heard}  # noqa: SLF001
    if not n or len(o) != len(n) or any(c not in heard for c in n) or o == n:
        return None
    return [(a, b) for a, b in zip(o, n) if a != b]


def _named(old: str, said: str) -> bool:
    """담당자 말이 그 구절을 가리켰는가: 구절의 두 글자 이상 내용 낱말이 모두 담당자 말의 낱말 첫머리에 있다
    ('매점에 다녀왔고' ↔ '매점 다녀왔다는', '납품업체 직원에게서' ↔ '납품업체 직원한테서')."""
    ws = [w for w in _words(old) if len(w) >= 2]
    said_ws = re.findall(r"[가-힣]+", said)
    return bool(ws) and all(any(x.startswith(w[:2]) for x in said_ws) for w in ws)


def _vague(new: str) -> bool:
    """새 구절의 내용 낱말이 '다른·바뀐' 같은 가리킴뿐이고 칸 이름만 남는가('다른 장소에서')."""
    if re.search(r"[A-Za-z0-9]", new):
        return False
    ws = [w for w in _words(new) if w not in _LINK]
    return any(_VAGUE.match(w) for w in ws) and all(_VAGUE.match(w) or w in _FIELD_NAMES for w in ws)


_FIELD_NAMES = {"장소", "곳", "데", "시간", "시각", "금액", "돈", "액수", "횟수", "상대", "상대방", "피해자", "이유", "동기", "수단", "방법", "물건", "내용"}


class _Refused(Exception):
    """이 고침은 받지 않는다: mark(거절 까닭과 원래 구절), hint(AI에게 알려 다시 판단하게 할 말), weak(앞서 적은 hint가 있으면 그것을 둔다)."""

    def __init__(self, mark: str, hint: str = "", weak: bool = False):
        super().__init__(mark)
        self.mark, self.hint, self.weak = mark, hint, weak


def _in_record(act: dict, old: str) -> bool:
    return any(_squash(old) in _squash(_val(act["fields"], k)) for k in ANCHOR_KEYS)


def _edit_of(acts: list[dict], e: dict) -> tuple[dict | None, str, str]:
    """AI가 낸 고칠 것 하나 → (어느 일, 원래 구절, 새 구절). 가리킨 일이 없거나 바뀐 것이 없으면 일은 None."""
    old, new = str(e.get("원래") or "").strip(" '\"‘’“”"), str(e.get("새") or "").strip(" '\"‘’“”")
    new = record_style(new)
    try:
        pos = int(e.get("일") or (1 if len(acts) == 1 else 0))
    except (TypeError, ValueError):
        pos = 0
    act = {a["position"]: a for a in acts}.get(pos) if len(acts) > 1 else acts[0] if acts else None
    if _COPULA_END.search(new) and (not _COPULA_END.search(old) or (act and _noun_field(act, old))):
        new = _COPULA_END.sub("", new)  # 명사 값을 말투째 옮겨 적은 것('…(바카라)였습니다') → 명사만
    if new in ("-", "없음", "(없음)", "빈칸"):
        new = ""
    return (None if not old or _squash(old) == _squash(new) else act), old, new


def _check_drop(act: dict, old: str, said: str) -> dict:
    """빼기: 담당자가 빼라고·사실이 아니라고 한 말에서만(코드 검사)."""
    if not _DROP.search(said):
        raise _Refused("근거없음:" + old)
    if not _in_record(act, old):
        raise _Refused("찾지못함:" + old)
    if _DATETIME.search(old):
        raise _Refused("일시")
    return {"act": act, "old": _whole_value(act, old), "new": ""}


def _check_wording(old: str, new: str, said: str) -> None:
    """새 구절이 혐의사실에 적을 수 있는 말인가: 값이 있고, 옮긴 말이나 담당자의 말투가 아니다."""
    if _vague(new):  # '다른 장소'처럼 무엇으로 바뀌었는지 없는 말은 값이 아니다
        raise _Refused("모호:" + old)
    if _REPORTED.search(new) and not _REPORTED.search(old) and not _said_speech(new, said):
        # 혐의사실은 사실을 적는다: '…라고 진술함'처럼 옮긴 말로 바꾸지 않는다. 다만 담당자가 그 사람이 한 말 자체를 행위로
        # 말했으면('보고하지 말라고 했대요', '‘이 새끼야’라고 했어요') 그 말을 한 것은 사실이다
        raise _Refused("근거없음:" + old, f"‘{new}’은 누가 그렇게 말했다는 꼴이에요. 혐의사실에는 조사로 확인된 사실만 기록 문체로 쓰세요.")
    if _SPEECH.search(new):
        raise _Refused("근거없음:" + old, f"‘{new}’은 담당자의 말투예요. 같은 내용을 기록 문체(…했음, …했어요)로 다시 쓰세요.")


def _check_time(act: dict, old: str, new: str, said: str) -> list | None:
    """날짜는 고치지 않는다. 시각은 새 시각이 담당자 말에서 왔을 때만(12시간 꼴은 오후로 읽은 것까지). 돌려줌: 바뀌는 시각 짝, 시각이 없으면 None."""
    if _DATE.search(old) or _DATE.search(new):
        raise _Refused("일시")
    if not (_DATETIME.search(old) or _DATETIME.search(new)):
        return None
    times = _time_edit(old, new, said)
    if times is None:
        heard = [c if revise_values._pm(c) == c else f"{c} 또는 {revise_values._pm(c)}" for c in dict.fromkeys(_canon_times(_sino_said(said)))]  # noqa: SLF001
        hint = ""
        if heard:
            rec = ", ".join(f"{k} {_val(act['fields'], k)}" for k in TIME_KEYS if _val(act["fields"], k))
            hint = (f"새 시각 ‘{new}’은 담당자가 말한 시각이 아니에요. 담당자가 말한 시각은 {', '.join(heard)}뿐이에요(오전·오후는 기록과 문맥으로)."
                    f" 기록의 시각({rec}) 가운데 어느 것이 바뀌었는지 문맥(시작·복귀 등)으로 정해 그 시각만 고치세요.")
        raise _Refused("일시", hint, weak=True)
    flip = [(a_t, b_t) for a_t, b_t in times if int(a_t[:2]) >= 12 > int(b_t[:2]) and not _PERIOD_SAID.search(said)]
    if flip:  # 기록은 오후인데 오전으로 썼다: 짐작하지 않고 까닭을 알려 AI가 문맥으로 다시 판단하게 한다
        raise _Refused("일시", f"기록의 시각은 {flip[0][0]}(오후)인데 새 시각을 {flip[0][1]}(오전)로 썼어요. 담당자가 오전·오후를 말하지 않았으니"
                             " 기록과 문맥에 맞춰 판단하고, 24시간 꼴(예: '13시 30분경')로 쓰세요.")
    return times


def _check_place(act: dict, old: str, new: str, times: list | None) -> None:
    """원래 구절이 기록에 있고, 새 구절이 그 자리에 들어가도 뜻이 뒤집히거나 값·행위가 덧붙지 않는가."""
    if not _in_record(act, old) and not (
            times and all(any(a_t in _val(act["fields"], k) for k in TIME_KEYS) for a_t, _b in times)):
        raise _Refused("찾지못함:" + old)  # 시각은 시각 칸(이탈 종료 등)에만 있어도 된다
    if _negates(old, new):
        # 원래 구절을 부정문으로 바꿔 넣은 꼴('위병소 근무 중' → '근무하지 않았음'): 사실이 아니면 빠질 내용이다(검증 → 다시 묻기)
        raise _Refused("근거없음:" + old, f"‘{new}’은 원래 구절을 부정한 꼴이라 문장에 넣으면 어색해요. 그 내용이 사실이 아니라면 ‘새’를 빈칸으로 해서 빼고,"
                                       " 다른 사실로 바뀐 것이면 바뀐 사실을 쓰세요.")
    if _appends_value(act, old, new):
        # 값 칸('30만 원')에 다른 값을 덧붙인 꼴('30만 원 + 10만 원'): 더해진 일은 값을 합치지 않고 행위 내용에 넣는다
        raise _Refused("근거없음:" + old, f"‘{new}’은 원래 값에 다른 값을 덧붙인 꼴이에요. 같은 값이 바뀐 것이 아니라 더해진 일이면, ‘원래’에 행위 내용의 끝 구절을"
                                       " 쓰고 ‘새’에 그 구절과 더해진 일을 함께 쓰세요.")
    if _motive_only(act, old) and _adds_act(old, new):
        # 동기('…다는 이유로') 칸 구절 뒤에 새 행위를 붙였다: 행위는 행위 내용에 넣어야 한다(검증 → 까닭을 알려 다시 묻기)
        raise _Refused("근거없음:" + old, f"‘{new}’은 동기(이유) 칸에 행위를 붙인 꼴이에요. 더해진 행위는 동기가 아니라 행위 내용에 넣으세요"
                                       " — ‘원래’에 행위 내용의 끝 구절을 쓰고 ‘새’에 그 구절과 더해진 행위를 함께 쓰세요.")


def _check_edit(acts: list[dict], act: dict, old: str, new: str, said: str) -> dict:
    """고칠 것 하나를 검증해 반영할 꼴로 돌려준다. 받을 수 없으면 _Refused."""
    if len(acts) > 1 and sum(_in_record(a, old) for a in acts) > 1:
        raise _Refused("여러일:" + old)  # 고칠 구절이 여러 일에 있으면 어느 일인지 짐작하지 않는다
    if not new:
        return _check_drop(act, old, said)
    _check_wording(old, new, said)
    times = _check_time(act, old, new, said)
    _check_place(act, old, new, times)
    bad = _from_said(_no_time(new) if times else new, _no_time(old) if times else old, said,
                     " ".join(_val(act["fields"], k) for k in ANCHOR_KEYS))
    if bad and _DROP.search(said) and _named(old, said) and not _DATETIME.search(old):
        # 빼라는·사실이 아니라는 말에서 담당자가 그 구절을 직접 가리켰다('매점 다녀왔다는 건 사실이 아니래요'):
        # 모델이 다른 말로 바꿔 쓴 것은 받지 않고, 담당자가 말한 대로 그 구절을 뺀다
        return {"act": act, "old": _whole_value(act, old), "new": ""}
    if bad:
        raise _Refused("근거없음:" + old, f"새 구절의 ‘{bad}’는 담당자가 말하지 않은 내용이에요. 담당자가 말한 내용만 쓰세요.", weak=True)
    if len(new) > len(old) + 40:
        raise _Refused("근거없음:" + old)
    if times:  # 검증된 새 시각은 기록의 시각 꼴로('오후 6시 40분쯤' → '18시 40분경'; 값은 그대로, 표기만)
        new = _record_times(new, [b for _, b in times])
    return {"act": act, "old": old, "new": new, "times": times or []}


def check(acts: list[dict], raw: dict | None, said: str) -> Reading:
    """AI 답을 검증해 받을 것만 남긴다."""
    r = Reading()
    if not isinstance(raw, dict):
        return r
    kind = str(raw.get("판단") or "").strip()
    r.kind = kind if kind in KINDS else "불명"
    ask = str(raw.get("물음") or "").strip()
    if ask and len(ask) <= 120 and _numbers(ask) <= (_numbers(said) | _numbers(record_lines(acts))) and "<" not in ask:
        r.ask = ask
    if r.kind != "고침":
        return r

    if unsure_said(said):
        # 말 전체가 가능성·확인 전 꼴(이미 쓰는 꼴 검사): 사실로 고치지 않는다 — 까닭을 알려 AI가 다시 판단하게 하고,
        # 그래도 고치려 하면 받지 않는다(확인되지 않은 내용을 혐의사실에 적지 않음)
        r.hint = "담당자는 가능성이나 확인 전인 내용만 말했어요. 확인된 사실이 아니니 고치지 말고 판단을 '확인중'으로 하세요."
        r.unsure = True
        return r
    for e in raw.get("고칠것") or []:
        act, old, new = _edit_of(acts, e) if isinstance(e, dict) else (None, "", "")
        if not act:
            continue
        try:
            r.edits.append(_check_edit(acts, act, old, new, said))
        except _Refused as x:
            r.refused.append(x.mark)
            if x.hint and not (x.weak and r.hint):
                r.hint = x.hint
    _check_result_shape(r)
    if not r.edits and not r.refused:
        r.kind = "불명"
    return r


_HEARSAY_PAST = re.compile(r"([가-힣])(?:답니다|대요|대|래요|" + SH.RECALL + r"요|다네요|다" + SH.RECALL + r"요|다고\s*해요|다고\s*합니다)$")


def record_style(new: str) -> str:
    """지난 일을 전해 들은 말끝을 기록 문체로: '찼답니다'·'찼대요'·'찼습니다' → '찼음'(받침 ㅆ인 지난 일 꼴만, 내용은 그대로).
    고유어 횟수('한 대'·'두 번')는 기록의 횟수 꼴 'N회'로."""
    new = _COUNT_KO.sub(lambda m: f"{_NUM_KO[m.group(1)]}회", new)
    new = re.sub(r"(\d{1,2})시\s*0{1,2}분", r"\1시", new)  # '22시 0분경' → '22시경'(기록의 시각 꼴)
    m = _HEARSAY_PAST.search(new)
    if m and jong(m.group(1)) == 20 and m.group(1) != "겠":
        return new[:m.start()] + m.group(1) + "음"
    return new


_DANGLE = re.compile(r"(?:을|를|의|에게서|에게|한테|에서|으로|로|와|과|이랑|하고)$")


def _ends_pred(text: str) -> bool:
    """문장이 끊기지 않았다: 마지막 낱말이 목적어·꾸밈·부사 조사로 끝나 뒤의 서술어를 기다리는 꼴('…뺨을')이 아니다."""
    last = (text or "").strip().rstrip(".").split()[-1:] or [""]
    return not _DANGLE.search(last[0])


def _check_result_shape(r: "Reading") -> None:
    """고친 결과 문장의 꼴을 검증한다: 서술어까지 지워 문장이 끊기거나, 이름 바로 뒤 괄호 설명('피해자 A(후임 일병)') 앞에
    다른 사람을 덧붙여 설명이 엉뚱한 사람에게 붙으면 받지 않고 까닭을 알려 AI가 다시 판단하게 한다."""
    for e in list(r.edits):
        cont = _val(e["act"]["fields"], "content")
        old, new = e["old"], e["new"]
        if not cont or _squash(old) not in _squash(cont):
            continue
        got = _drop(cont, old) if not new else _replace(cont, old, new)
        if got is None:
            continue
        if _ends_pred(cont) and not _ends_pred(got):
            r.edits.remove(e)
            r.hint = r.hint or (f"‘{old}’를 바꾸면 문장이 ‘…{got[-12:]}’에서 끊겨요. 서술어(행위)는 남기고, 빼거나 바꿀 구절만 ‘원래’에 쓰세요.")
            r.refused.append("근거없음:" + old)
            continue
        i = cont.find(old)
        if new and i >= 0 and cont[i + len(old):].startswith("(") and _squash(new).startswith(_squash(old)) and len(_squash(new)) > len(_squash(old)):
            paren = cont[i + len(old):].split(")")[0] + ")"
            r.edits.remove(e)
            r.hint = r.hint or (f"‘{old}{paren}’의 괄호 설명은 {old}의 것이라 그 앞에 다른 사람을 붙이면 설명이 엉뚱한 사람에게 붙어요."
                                f" ‘원래’에 ‘{old}{paren}’ 전체를 쓰고, ‘새’에 그 뒤로 더해진 사람과 담당자가 말한 그 사람의 설명을 함께 쓰세요.")
            r.refused.append("근거없음:" + old)


def _replace(text: str, old: str, new: str) -> str | None:
    """띄어쓰기 차이를 허용해 old를 new로(한 번). 새 구절 끝 조사가 바로 뒤 글과 겹치면 하나만 둔다('화장실에서'+'에서')."""
    i = text.find(old)
    if i >= 0:
        start, end = i, i + len(old)
    else:
        pat = r"\s*".join(re.escape(ch) for ch in old.replace(" ", ""))
        m = re.search(pat, text)
        if not m:
            return None
        start, end = m.start(), m.end()
    j = _JOSA.search(new)
    if j and text[end:].startswith(j.group(1)):
        new = new[:j.start()]
    return text[:start] + new + text[end:]


def _drop(text: str, old: str) -> str | None:
    """구절 빼기: 바로 뒤에 붙은 조사('부대 인근 식당'+'에서')도 함께 뺀다('19시경 에서'가 되지 않게)."""
    i = text.find(old)
    if i < 0:
        return _replace(text, old, "")
    end = i + len(old)
    j = re.match(rf"(?:{SH.CASE_JOSA})(?=\s|$)", text[end:])
    if j:
        end += j.end()
    return re.sub(r"\s{2,}", " ", text[:i] + text[end:]).strip(" ,")


def unsure_said(said: str) -> bool:
    """말 전체가 가능성·확인 전 꼴(이미 쓰는 꼴 검사 shape.conjecture·undecided)이다. 빼라는 말은 제외."""

    sents = [x for x in SH.sentences(said) if x.strip()] or [said]
    return all(SH.conjecture(x) or (SH.undecided(x) and not _DROP.search(x) and not SH.requests(x)) for x in sents)
