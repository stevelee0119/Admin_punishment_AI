"""징계혐의사실 문안 초안 (사용자 제공 기재례 기반).

기재례 구조: ① 혐의사실 당시 및 현 직책 → ② 징계혐의자의 의무 → ③ 의무위반행위 → ④ 결론.
- ①·④는 사건 자료로 틀을 채운다(템플릿).
- ②는 사용자가 입력한 의무 근거를 그대로 쓴다. AI가 법령·조문을 만들지 않는다. 없으면 '[확인 필요: 의무 근거]'.
- ③은 1단계 행위(일시·장소·내용)를 기재례 문체 규칙으로 엮는다(compose_act). AI 문장 다듬기는 dialogue/polish.py가
  하고, 원문 대조(guard)를 통과한 글만 쓴다.
"""
from __future__ import annotations

import re
from collections import Counter

from ..dialogue import style as ST
from ..dialogue import when as _when
from ..dialogue.concrete import kind as ST_kind

_LEAD = re.compile(r"^(?:징계\s*혐의자는|혐의자는|대상자는|본인은)\s*")
_HAS_DATE = re.compile(r"\d{4}\s*[.\-년]|\d{1,2}\s*월|\d{1,2}\.\s*\d{1,2}\.")
_ENDINGS = (("하였음", "하였다"), ("했음", "하였다"), ("였음", "였다"), ("었음", "었다"), ("았음", "았다"),
            ("했다", "하였다"), ("함", "하였다"), ("됨", "되었다"), ("임", "이다"))
# 기재례 문체에 쓰는 연결·종결 표현. fact guard에서 원문에 없어도 허용하는 글자 조각의 출처다(사실 내용 아님).
STYLE_TEXT = ("그럼에도 불구하고 징계혐의자는 경 에서 에게 으로 로 하여 하였고 하였으며 하였다 하고 하며 함으로써 이로써 "
              "위와 같이 같은 날 그 무렵 이후 당시 사이에 까지 부터 걸쳐 총 회 등 및 또는 이라고 라고 말하며 말하여 하도록 "
              "하게 하였다 있었다 되었다 이었다 였다 았다 었다 지시하여 대하여 관하여 하던 중 위 의 을 를 이 가 은 는 도 와 과 하는 한 된")


def _batchim(ch: str) -> int | None:
    if not ch or not ("가" <= ch <= "힣"):
        return None
    return (ord(ch) - 0xAC00) % 28


def josa(word: str, pair: str) -> str:
    """을/를, 은/는, 이/가, (으)로 선택. 한글이 아니면 앞 형태를 쓴다."""
    b = _batchim(word.strip()[-1:] if word.strip() else "")
    a, c = pair.split("/")
    if pair == "으로/로":
        return word + ("로" if b in (0, 8) else "으로")  # ㄹ 받침은 '로'
    return word + (c if b == 0 else a)


def _v(cell: dict | None):
    return cell.get("value") if cell and cell.get("knowledge_state") == "known" else None


def fmt_date(iso: str | None) -> str | None:
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", iso or "")
    return f"{m.group(1)}. {int(m.group(2))}. {int(m.group(3))}." if m else None


def date_phrase(f: dict) -> str | None:
    mode = _v(f.get("date_mode"))
    if mode == "exact":
        return fmt_date(_v(f.get("date_exact")))
    if mode == "range":
        a, b = fmt_date(_v(f.get("date_start"))), fmt_date(_v(f.get("date_end")))
        return f"{a}부터 {b}까지 사이에" if a and b else None
    if mode == "free_text":
        return _v(f.get("date_text"))
    return None


def formal_ending(s: str) -> tuple[str, bool]:
    """'~함', '~했음' 같은 메모체 끝을 '~하였다.'로 바꾼다. 바꿀 수 없으면 원문 + 경고."""
    t = s.strip().rstrip(".。 ").strip()
    if t.endswith("다"):
        return t + ".", True
    for a, b in _ENDINGS:
        if t.endswith(a):
            return t[: -len(a)] + b + ".", True
    if t.endswith("음") and _batchim(t[-2:-1]) == 20:  # 과거형(ㅆ 받침)+음: 다녀왔음 → 다녀왔다
        return t[:-1] + "다.", True
    return t + ".", False


def position_text(case: dict) -> tuple[str, list[str]]:
    s = case["subject"]
    unit, pos = _v(s.get("unit")), _v(s.get("position"))
    unit_at, pos_at = _v(s.get("unit_at_act")), _v(s.get("position_at_act"))
    warn = []
    now = " ".join(x for x in (unit, pos) if x)
    if not pos:
        warn.append("직책(1단계 대상자 정보)이 없어 '[확인 필요: 직책]'으로 두었어요.")
        now = (unit + " " if unit else "") + "[확인 필요: 직책]"
    # 비위 당시 소속·직책이 지금과 다르면 함께 적는다(2026-12-05 사용자 지정 문장:
    # '징계혐의자는 사건발생당시 인사과 행정병으로 근무하다 현재는 군수과 보급병으로 근무하는 자이다.')
    if (unit_at and unit_at != unit) or (pos_at and pos_at != pos):
        then = " ".join(x for x in ((unit_at or unit), (pos_at or pos)) if x)
        return f"징계혐의자는 사건발생당시 {josa(then, '으로/로')} 근무하다 현재는 {josa(now, '으로/로')} 근무하는 자이다.", warn
    return f"징계혐의자는 {josa(now, '으로/로')} 근무하는 자이다.", warn


_CAT_IN = re.compile(r"([가-힣]{1,12}(?:의무|금지))\s*위반\s*(?:\(\s*((?:[^()]|\([^()]*\)){1,80}?)\s*\))?")


def conclusion_text(cat: str | None) -> tuple[str, list[str]]:
    # 건명 칸에 말 전체가 들어간 옛 자료('…으로 해줘')도 '○○의무위반(세부)' 부분만 읽는다(2026-12-04).
    # 공식 건명(별표 7·8)은 세부에 괄호가 겹칠 수 있다('공정의무위반(공문서(공전자기록) 위·변조, …)'), 세부 없는 '정치운동금지위반'도 있다.
    m = _CAT_IN.search(cat or "")
    if not m:
        return "이로써 징계혐의자는 [확인 필요: 위반한 의무]를 위반하였다.", ["비위 유형을 '○○의무위반(세부)' 형식으로 적으면 결론 문장을 채워 드려요."]
    main, sub = re.sub(r"\s+", "", m.group(1)), m.group(2)
    if main.endswith("겸직금지의무"):  # '영리업무 및 겸직금지의무위반'은 별표 원문대로 띄어 쓴다
        main = "영리업무 및 겸직금지의무"
    from ..dialogue import charges as CH  # noqa: PLC0415
    said = f"{main}위반" + (f"({sub})" if sub else "")
    notes = [] if CH.match_official(said) else [f"‘{said}’은(는) 훈령 별표 7·8에 없는 건명이에요. 1단계에서 공식 건명으로 고쳐 주세요."]
    return f"이로써 징계혐의자는 {josa(main, '을/를')} 위반{f'({sub})' if sub else ''}하였다.", notes


def _has_act_date(body: str) -> bool:
    """본문에 행위 일시가 이미 적혀 있는가. 본문 첫머리의 날짜만 행위 일시로 본다 — 내용 뒤에 나온 날짜
    ('…김검사에게 12. 2. 아침 출근길에 …')는 문장 속 일시(행위 내용)라 앞머리에 행위 일자를 따로 쓴다(2026-12-07).
    (행위 일자는 입력 때 본문에서 빼 따로 적으므로, 본문 가운데의 날짜는 행위 일자가 아니다.)"""
    m = _HAS_DATE.search(body)
    if not m:
        return False
    return not _when.has_content(body[: m.start()])


def template_act(facts: dict, has_duty: bool) -> tuple[str, list[str]]:
    warn = []
    body = _LEAD.sub("", (facts["content"] or "").strip())
    if not body:
        return "[확인 필요: 1단계 행위 내용]", ["행위 내용이 없습니다. 1단계에서 행위 내용을 입력해 주세요."]
    parts = []
    if facts["date"] and not _has_act_date(body):
        parts.append(facts["date"])
    elif not facts["date"] and not _has_act_date(body):
        parts.append("[확인 필요: 일시]")
        warn.append("행위 일시가 없어 '[확인 필요: 일시]'로 두었어요.")
    loc = facts["location"]
    if loc and loc not in body:
        parts.append(loc if loc.endswith("에서") else loc + "에서")
    sentence, ok = formal_ending(body)
    if not ok:
        warn.append("행위 문장의 끝맺음을 확인해 주세요(예: '~하였다.').")
    lead = ("그럼에도 불구하고 " if has_duty else "") + "징계혐의자는 "
    return lead + " ".join(parts + [sentence]).strip(), warn


# ---- fact guard ----
_HANGUL = re.compile(r"[가-힣]+")


_PARTICLE_HEADS = "에을를이가은는으로의와과도까부만"


def _bigrams(text: str, joins: bool = False) -> set[str]:
    out = set()
    for w in _HANGUL.findall(text):
        out.update(w[i:i + 2] for i in range(len(w) - 1))
        if len(w) == 1:
            out.add(w)
        if joins:  # 원문 낱말 뒤에 조사가 붙은 경우(행정반+에서 → '반에')
            out.update(w[-1] + p for p in _PARTICLE_HEADS)
    return out


def _content_grams(text: str) -> Counter:
    """원문 내용의 글자 조각 개수. 끝맺음(~함·~음·~됨·~임)은 문체 변환으로 바뀌므로 세지 않는다."""
    cnt: Counter = Counter()
    for w in _HANGUL.findall(text):
        for i in range(len(w) - 1):
            g = w[i:i + 2]
            if i == len(w) - 2 and g[1] in "음함됨임다":
                continue
            cnt[g] += 1
    return cnt


def guard(candidate: str, sources: list[str], required: list[str] | None = None, keep: str | None = None) -> str | None:
    """AI 문장이 원문 사실만 담았는지 검사한다. 문제가 있으면 사유, 통과하면 None.
    - 숫자는 원문에 있던 것만, '○○'·따옴표 인용은 원문에 있을 때만 허용
    - required(일시·장소 등)가 빠지면 거절
    - 원문·문체 표현에 없는 글자 조각(2글자)이 3개 이상이면 새 사실이 섞인 것으로 본다(실측: 기재례의 다른 사실을 끌어온 사례)."""
    src = "\n".join(s for s in sources if s)
    c = candidate.strip()
    if not c or len(c) > 2 * len(src) + 120:
        return "길이"
    if "징계혐의자" not in c:
        return "주어"
    for r in required or []:
        if r and r.replace(" ", "") not in c.replace(" ", ""):
            return f"원문 사실 누락({r})"
    src_digits = set(re.findall(r"\d+", src)) | {str(int(x)) for x in re.findall(r"\d+", src)}
    for d in re.findall(r"\d+", c):
        if d not in src_digits and str(int(d)) not in src_digits:
            return f"원문에 없는 숫자({d})"
    if "○" in c and "○" not in src:
        return "원문에 없는 가림 표기"
    allowed = _bigrams(src, joins=True) | _bigrams(STYLE_TEXT)
    grams = _bigrams(c)
    novel = [g for g in grams if g not in allowed]
    if keep:  # 원문 내용이 빠지지 않았는지(같은 조각이 원문보다 적게 나오면 누락)
        have = Counter(g for w in _HANGUL.findall(c) for g in (w[i:i + 2] for i in range(len(w) - 1)))
        lost = [g for g, n in _content_grams(keep).items() if have[g] < n]
        if lost:
            return "원문 내용 누락(" + ",".join(sorted(lost)[:6]) + ")"
    if len(novel) > 2:
        return "원문에 없는 표현이 많음(" + ",".join(sorted(novel)[:6]) + ")"
    return None


# ---- 사실 요소로 기재례 문장 엮기(대화 엔진, 재설계 2026-11-30) ----
# 명사형 끝(…침·…함)을 과거형(…쳤다)으로. 표에 없으면 원문을 그대로 두고 끝에 마침표만 붙인다.
_PAST = {"함": "하였다", "침": "쳤다", "됨": "되었다", "줌": "주었다", "둠": "두었다", "봄": "보았다", "옴": "왔다", "감": "갔다",
         "냄": "냈다", "씀": "썼다", "춤": "추었다", "움": "웠다", "킴": "켰다", "림": "렸다", "김": "겼다", "짐": "졌다"}


def _plain(s: str) -> str:
    t = (s or "").strip().rstrip(". ")
    return re.sub(r"(다)고\s*함$", r"\1", t)  # '질렀다고 함'(전해 들음) → '질렀다'


def to_past(s: str) -> str:
    t = _plain(s)
    t = re.sub(r"(았|었|였|했|왔|웠|졌|렸|쳤|겼|켰|냈|섰|갔|봤|줬|됐)(?:어요|습니다)$", r"\1다", t)  # 구어 과거 → '~했다'
    t = re.sub(r"해요$", "한다", t)
    if t.endswith("다"):
        return t + "."
    if t[-1:] in _PAST:
        return t[:-1] + _PAST[t[-1]] + "."
    if t.endswith("음") and _batchim(t[-2:-1]) == 20:  # …었음 → …었다
        return t[:-1] + "다."
    return t + "."


DAYPART = r"(?:오전|오후|새벽|아침|낮|저녁|밤|심야|야간)"
DAYPART_HEAD = re.compile(rf"^{DAYPART}(?:에|중에|시간에)?\s+")


def _times(text: str | None) -> list[str]:
    return re.findall(r"\d{2}:\d{2}", text or "")


def _when_phrase(f: dict) -> tuple[str, str | None]:
    """(시작 일시 문구, 기간이면 끝 일시 문구)"""
    mode = _v(f.get("date_mode"))
    tt = _v(f.get("time_text"))
    ts = _times(tt)
    # 시각을 모르지만 때(오후·새벽 등)를 말했으면 '오후 시간불상경'(2026-12-05 사용자 점검)
    first = f" {ts[0]}경" if ts else (f" {tt}경" if tt and tt.endswith("시간불상") else "")
    if mode == "exact" and _v(f.get("date_exact")):
        return fmt_date(_v(f.get("date_exact"))) + first, None
    if mode == "range" and _v(f.get("date_start")):
        last = f" {ts[-1]}경" if len(ts) > 1 else ""
        return fmt_date(_v(f.get("date_start"))) + first, fmt_date(_v(f.get("date_end"))) + last
    if mode == "free_text" and _v(f.get("date_text")):
        dt = _v(f.get("date_text"))
        return dt + (first if first and not dt.endswith(("경", "무렵", "쯤")) else ""), None
    return "일시불상경", None


_NOT_NAME = {"후임", "선임", "동기", "상관", "부하", "간부", "피해자", "후임병", "선임병", "병사", "가해자", "목격자", "참고인"}


def _same_person_in(target: str, sentence: str) -> bool:
    """상대방 값의 이름(계급·관계 낱말·'…인/…이던' 꾸밈말을 뺀 2~4자 낱말)이 행위 문장에 이미 있는지.
    비식별 표기('피해자 A')는 이름이 아니므로 보지 않는다."""
    from ..domain import ranks as _ranks  # noqa: PLC0415
    for w in re.findall(r"[가-힣]+", target or ""):
        if not 2 <= len(w) <= 4 or w in _NOT_NAME or _ranks.is_rank(w) or re.search(r"(?:인|이던|였던|던)$", w):
            continue
        if re.search(rf"(?<![가-힣]){re.escape(w)}(?![가-힣])|(?<![가-힣]){re.escape(w)}(?=에게|을|를|의|한테|과|와)", sentence):
            return True
    return False


SOFT_LEAD = "그럼에도 불구하고 "


def rule_sentence(case: dict, act: dict) -> str | None:
    """규칙이 만든 의무위반행위 문장 한 줄('징계혐의자는 …', 의무 문장·결론·앞 이음말 제외). 사용자가 직접 고친 문장이 있으면 None."""
    if _v(act["fields"].get("act_sentence")):
        return None
    lines = [x for x in compose_act(case, act, polished=False).split("\n") if x.startswith(("징계혐의자는 ", SOFT_LEAD + "징계혐의자는 "))]
    return lines[0].removeprefix(SOFT_LEAD) if lines else None


# '3. 5톤'·'10. 2km'처럼 소수점 뒤를 띄어 말한 수(날짜 꼴로 적은 입말)는 붙여 쓴다(2026-12-12).
# 뒤 수에 단위가 바로 붙고 그 단위가 날짜·시각 낱말(일·월·시·분)이 아닐 때만 — '12. 3.'(날짜)·'12. 3일'은 그대로.
_DECIMAL = re.compile(r"(?<![\d.])(\d+)\.\s(\d+)(?=[A-Za-z%가-힣])(?![일월시분])")


def join_decimal(text: str) -> str:
    return _DECIMAL.sub(r"\1.\2", text or "")


def compose_act(case: dict, act: dict, polished: bool = True) -> str:
    """기재례 순서(일시 → 장소 → 경위 → 상대방 → 실제 말·행동 → 횟수)로 의무위반행위 문장을 엮고, 의무 문장·결론을 붙인다.
    사용자가 말한 사실만 쓴다(새 사실을 만들지 않음)."""
    f = act["fields"]
    duty = _v(f.get("duty_basis"))
    lead = ("그럼에도 불구하고 " if duty else "") + "징계혐의자는 "
    raw = _v(f.get("specific")) or _v(f.get("content"))
    kind = ST_kind(" ".join(x for x in (_v(f.get("content")), _v(f.get("specific"))) if x))
    start, end = _when_phrase(f)
    loc = _v(f.get("location"))
    lf, lt = _v(f.get("leave_from")), _v(f.get("leave_to"))
    absence = kind == "absence" and loc
    late = _v(f.get("late_arrival"))
    if kind == "absence" and late and lf and lt and not _v(f.get("act_sentence")):
        # 늦은 출근·복귀(사용자 의견 2026-12-02): 일시 → 동기 → 출근 시각·장소 → 실제 출근 시각 → 이탈 시작·종료
        day = start.rsplit(" ", 1)[0] if re.search(r"\d{2}:\d{2}경$", start) else start
        where = f"근무지인 {loc}에" if loc else ""
        sentence = (lead + " ".join(p for p in (day, _v(f.get("circumstance")), f"{lf}경까지", where,
                                                 f"{late}하여야 함에도 {lt}경 {late}하여 {lf}경부터 {lt}경까지 근무지를 이탈하였다.") if p))
        concl, _ = conclusion_text(_v(f.get("charge_category")))
        return "\n".join(x for x in (duty, sentence, concl) if x)
    if absence and lf and lt and _v(f.get("date_mode")) == "exact" and _v(f.get("date_exact")):
        start = f"{fmt_date(_v(f.get('date_exact')))} {lf}경부터 {lt}경까지"  # 근무지 이탈: 이탈 시작·종료 시간
    parts = [start]
    duty_ctx = _v(f.get("on_duty"))
    m = re.match(rf"{re.escape(loc)}\s*(근무|당직|경계)\s*중", duty_ctx or "") if loc else None
    if absence:
        pass  # 근무 장소는 아래 '근무지인 …을 이탈하여'로 쓴다
    elif m:  # '위병소' + '위병소 근무 중' → '위병소에서 근무하던 중'(기재례 문체, 장소 중복 없음)
        parts.append(f"{loc}에서 {m.group(1)}하던 중")
    else:
        if loc and loc in (raw or ""):
            pass  # 행위 문장에 장소가 이미 있으면 다시 쓰지 않는다
        elif loc:
            dist = _v(f.get("distance"))
            parts.append(loc + ("부터" if kind == "drunk_driving" and dist and "까지" not in dist else "")
                         if loc.endswith("에서") else loc + ("에서부터" if kind == "drunk_driving" and dist and "까지" not in dist else "에서"))
        if duty_ctx and duty_ctx not in (_v(f.get("specific")) or ""):
            parts.append(duty_ctx)
    circ = ST.motive(_v(f.get("circumstance"))) if _v(f.get("circumstance")) else None
    if circ and re.sub(r"\s+", "", circ) not in re.sub(r"\s+", "", raw or ""):  # 행위 문장에 같은 동기가 있으면 다시 쓰지 않는다(2026-12-06)
        parts.append(circ)  # '말을 안들어서 그랬대' → '말을 안들었다는 이유로'(2026-12-04)
    if absence:
        parts.append(f"근무지인 {josa(loc, '을/를')} 이탈하여")
    specific = ST.written(to_past(raw), ST.label_of(_v(f.get("content")))) if raw else "[확인 필요: 실제 말·행동]"  # 구어 → 기재례 문체
    specific = join_decimal(specific)
    if re.search(r"\d{2}:\d{2}경|시간불상경", start):
        specific = DAYPART_HEAD.sub("", specific, count=1)  # 일시에 시각·때를 썼으면 행위 문장 앞의 '오후에'는 다시 쓰지 않는다
    specific = ST.frame(specific, raw or "", {k: _v(f.get(k)) for k in ("bac", "means", "body_part", "distance", "classified",
                                                                     "amount", "document", "doc_author", "doc_permission",
                                                                     "before_text", "after_text")}, kind)
    specific, placed = ST.place_target(specific, _v(f.get("target")), _v(f.get("body_part")))
    tgt = _v(f.get("target"))
    if tgt and not placed and re.sub(r"\s+", "", tgt) in re.sub(r"\s+", "", specific):
        placed = True  # 행위 문장에 상대방('후임병 이서현을')이 이미 있으면 '…에게'를 앞에 다시 쓰지 않는다(2026-12-04)
        bp = _v(f.get("body_part"))
        mt = re.search(re.escape(tgt) + r"(을|를)(?=\s)", specific)
        if bp and mt and bp not in specific:  # '후임병 이서현을' + 부위 '뺨' → '후임병 이서현의 뺨을'
            specific = specific[: mt.start()] + f"{tgt}의 {bp}{ST._eul(bp)}" + specific[mt.end():]  # noqa: SLF001
    if tgt and not placed and _same_person_in(tgt, specific):
        placed = True  # 상대방을 따로 답했어도('상관인 대령 이철호') 행위 문장에 같은 이름이 있으면 다시 쓰지 않는다(2026-12-06 사용자 점검)
    if tgt and not placed:
        parts.append(ST.target_phrase(_v(f.get("target"))) + "에게")
    if kind == "violence" and _v(f.get("means")):
        specific = ST.insert_means(specific, _v(f.get("means")))
    if kind == "forgery" and _v(f.get("used_for")):
        specific = ST.join_sentences([specific, ST.written(to_past(_v(f.get("used_for"))))])
    count = _v(f.get("count_text")) or ""
    dur = None if (absence and lf and lt) else ST.duration(count, specific)
    if dur:
        parts.append(dur)
    if _v(f.get("act_sentence")):  # 사용자가 말로 직접 고친 문장은 그대로 쓴다(의무 문장·결론은 붙임)
        concl, _ = conclusion_text(_v(f.get("charge_category")))
        return "\n".join(x for x in (duty, _v(f.get("act_sentence")).rstrip(".") + ".", concl) if x)
    n = re.search(r"(\d+)\s*회", count)
    if end:  # 첫 행위를 쓰고, 기간·횟수는 다음 문장으로(어색한 관형형 변환을 피함)
        body = f"{specific} 그 무렵부터 {end}까지 사이에 {count + '에 걸쳐 ' if n else ''}같은 행위를 하였다."
    else:
        body = (f"{count}에 걸쳐 " if n and int(n.group(1)) > 1 else "") + specific
    sentence = lead + " ".join(p for p in parts if p) + " " + body
    if _v(f.get("result")):
        sentence += f" 이로 인해 {to_past(_v(f.get('result')))}"
    pol, src = _v(f.get("polished")), _v(f.get("polished_from"))
    if polished and pol and src and src == sentence.removeprefix(SOFT_LEAD):
        # AI가 다듬고 코드가 검사한 글(dialogue/polish): 다듬은 뒤 사실이 바뀌어 규칙 문장이 달라졌으면 쓰지 않는다
        sentence = (SOFT_LEAD if duty else "") + pol
    concl, _ = conclusion_text(_v(f.get("charge_category")))
    return "\n".join(x for x in (duty, sentence, concl) if x)


def act_from_snapshot(row: dict) -> dict:
    """혐의사실 스냅샷 한 줄을 compose_act가 읽는 행위 모양으로 바꾼다."""
    return {"id": row.get("act_id"), "position": row.get("position"),
            "fields": {k: {"value": v, "knowledge_state": "known"} for k, v in row.items() if v not in (None, "") and k not in ("act_id", "position")}}


# ── 같은 징계건명의 사실 묶기(2026-12-14 사용자 요청) ─────────────────────────────────────────────
# 여러 사실의 징계건명이 같으면 건명 제목 항을 하나로 묶고, 사실마다 '가. 2024. 12. 3. 08시경 관련' 같은 하위 항을 둔다.
# 의무 조항 문장은 같은 것은 한 번, 다른 것은 이어서 적고, '이로써 …하였다.'는 그 건명의 맨 끝에 한 번만 적는다.
# 사실 문장(징계혐의자는 …)은 고치지 않는다 — 문장 앞의 '그럼에도 불구하고'만 묶음 머리로 올린다.

_SUB = "가나다라마바사아자차카타파하"
_LAW_HEAD = re.compile(r"^(.*?)\s*(제\d+조(?:의\d+)?.*)$")


def _parts(text: str) -> tuple[str | None, str, str | None]:
    """compose_act 결과(의무 문장\\n사실 문장\\n결론)를 나눈다. 사용자가 직접 저장한 문안도 같은 꼴로 읽는다."""
    lines = [x for x in str(text).split("\n") if x.strip()]
    concl = lines.pop() if lines and lines[-1].lstrip().startswith("이로써") else None
    duty = lines.pop(0) if len(lines) > 1 and "징계혐의자" not in lines[0] else None
    return duty, " ".join(lines), concl


def _continuative(sentence: str) -> str | None:
    """'…아니 된다.'·'…하여야 한다.' → '…아니 되고,'·'…하여야 하고,' (앞 문장을 다음 문장과 잇는 꼴). 못 바꾸면 None."""
    s = sentence.rstrip()
    if not s.endswith("다."):
        return None
    stem = s[:-2]
    if stem.endswith("는"):            # '지킨다'꼴이 아닌 '…하는다'는 없음 — '-는다'(먹는다) → '먹고'
        return stem[:-1] + "고,"
    last = stem[-1:]
    code = ord(last) - 0xAC00 if last else -1
    if 0 <= code < 11172 and code % 28 == 4:  # 받침 ㄴ(된·한·간): ㄴ을 떼면 어간(되·하·가)
        return stem[:-1] + chr(ord(last) - 4) + "고,"
    if 0 <= code < 11172 and code % 28 == 0:  # '…이다'처럼 받침 없는 어간
        return stem + "고,"
    return None


def merge_duties(duties: list[str]) -> str:
    """의무 문장들을 하나로: 같은 문장은 한 번, 같은 법이면 뒤 문장의 법 이름을 뺀다.
    '…아니 되고, 제26조에 따르면 …아니 된다.' 끝맺음을 이을 수 없으면 문장을 그대로 나란히 둔다."""
    seen: list[str] = []
    for d in duties:
        if d and d.strip() not in seen:
            seen.append(d.strip())
    if len(seen) <= 1:
        return seen[0] if seen else ""
    out, law_prev = [], None
    for i, d in enumerate(seen):
        m = _LAW_HEAD.match(d)
        law, rest = (m.group(1).strip(), m.group(2)) if m else (None, d)
        piece = rest if (law and law == law_prev) else d
        law_prev = law or law_prev
        if i < len(seen) - 1:
            joined = _continuative(piece)
            if joined is None:
                return " ".join(seen)
            piece = joined
        out.append(piece)
    return " ".join(out)


def _sub_title(f: dict, n: int) -> str:
    """하위 항 제목: '2024. 12. 3. 08시경 관련'(시각 'HH:MM경' → 'HH시경'·'HH시 MM분경'). 일시를 모르면 '○번째 사실 관련'."""
    start, _end = _when_phrase(f)
    if not start or start.startswith("일시불상"):
        return f"{n}번째 사실 관련"
    start = re.sub(r"(\d{1,2}):00경", r"\1시경", start)
    start = re.sub(r"(\d{1,2}):(\d{2})경", r"\1시 \2분경", start)
    return f"{start} 관련"


def grouped(case: dict) -> bool:
    """2단계 마지막 정리에서 같은 징계건명의 사실을 묶었는가(사건 정보 allegation_grouped, 2026-12-14 사용자 요청)."""
    return (case.get("case_fields", {}).get("allegation_grouped") or {}).get("value") == "yes"


def shared_charges(case: dict) -> dict[str, list[int]]:
    """둘 이상의 사실이 같은 징계건명을 가진 건명 → 그 사실들의 항 번호."""
    by: dict[str, list[int]] = {}
    for a in sorted(case.get("acts", []), key=lambda x: x.get("position") or 0):
        cat = _v(a["fields"].get("charge_category"))
        if cat:
            by.setdefault(cat, []).append(a.get("position"))
    return {k: v for k, v in by.items() if len(v) > 1}


def group_rows(entries: list[tuple[str | None, str, dict]], merge: bool = True) -> list[str]:
    """[(징계건명, compose_act 결과, 행위 칸)] → 붙임에 넣을 항 목록('N. 건명\\n…'). merge이고 같은 건명이 둘 이상이면 하나로 묶는다.
    건명이 없거나 하나뿐인 건명, 묶지 않을 때(merge=False)는 예전 그대로."""
    if not merge:
        return [(f"{i}. {cat}" if cat else f"{i}.") + "\n" + text for i, (cat, text, _f) in enumerate(entries, 1)]
    order: list[str | None] = []
    by: dict[str, list] = {}
    for cat, text, f in entries:
        key = cat or None
        if key and key in by:
            by[key].append((text, f))
            continue
        if key:
            by[key] = [(text, f)]
        order.append(key if key else ("", text, f))  # type: ignore[arg-type]
    rows, n = [], 0
    for item in order:
        n += 1
        if isinstance(item, tuple):  # 건명 없는 사실
            rows.append(f"{n}.\n{item[1]}")
            continue
        group = by[item]
        if len(group) == 1:
            rows.append(f"{n}. {item}\n{group[0][0]}")
            continue
        parts = [_parts(t) for t, _f in group]
        duty = merge_duties([d for d, _s, _c in parts if d])
        concl = next((c for _d, _s, c in reversed(parts) if c), None)
        lines = [f"{n}. {item}", ""]
        if duty:
            lines += ["  " + duty, "", "  그럼에도 불구하고", ""]
        for k, ((_d, sent, _c), (_t, f)) in enumerate(zip(parts, (g for g in group), strict=True)):
            body = sent.removeprefix(SOFT_LEAD).strip()
            lines += [f"  {_SUB[k % len(_SUB)]}. {_sub_title(f, k + 1)}", "", "    " + body, ""]
        if concl:
            lines.append("  " + concl.strip())
        rows.append("\n".join(lines).rstrip())
    return rows
