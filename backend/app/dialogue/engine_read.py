"""말 읽기 규칙: 질문·가정·모름·고쳐 말하기·달라진 점·행위 나누기 등.

대화 엔진(engine.py)을 나눈 조각(2026-12-15 구조 정리, 동작 변경 없음). engine이 이 이름들을 그대로 다시 내보낸다.
"""
from __future__ import annotations

import re
from ..domain import fields as F
from ..domain import ranks as _ranks
from ..inference import extract as X
from . import concrete, late, plan, when  # noqa: F401
from . import early as EY
from . import intent as I
from . import revise as RV
from . import interpret as R
from . import morph as M
from . import shape as SH
from . import copy as C
from . import style as ST
from .engine_base import (  # noqa: F401
    _ALIAS,
    _HYPO,
    _HYPO_TAIL,
    _NEG,
    _ORD,
    _QUESTION,
    _RANK,
    _REQUEST,
    _TIMEWORD,
    _UNKNOWN,
    _UNKNOWN_MAX,
    _WHICH,
)
from .engine_text import (  # noqa: F401
    _close_verb_go,
    _content_of,
    _stem_past,
    clean,
    formal,
)
from .engine_ctx import (  # noqa: F401
    _CHANGER,
    _CONJ_END,
    _KINDER,
    _LOCATOR,
    _ORD_KO,
    _QUOTED,
)


# 따옴표 없이 옮긴 말 끝의 물음표('…안 해?라고 소리를 질렀대요', '…안 해? 라고 …'): 질문이 아니라 한 말의 인용이다(2026-12-13 사용자 점검)
_SAID_AFTER = r"(?:이?라고|하고|하며|하면서|라며|라면서|라는|란\s*말)"


_SAID_Q = re.compile(r"[?？](?=\s*[”\"’']?\s*" + _SAID_AFTER + ")")


def _bare(text: str) -> str:
    """따옴표 안(실제로 한 말 인용)을 지운 문장 — 모름·부정·질문 판정용."""
    return _SAID_Q.sub(" ", _QUOTED.sub(" ", text or ""))


def _is_unknown(text: str) -> bool:
    b = _bare(text).strip()
    return len(b) <= _UNKNOWN_MAX and bool(_UNKNOWN.search(b))


_ONE_FIELD = {"duty", "charge", "change", "decision", "execution", "not_required_reason", "materials", "material_dates",
              "victim_request", "victim_prefs", "warning", "subject_duty", "future_attitude"}


def _undecided_all(step: int, slot: str, text: str, reads=None) -> bool:
    """2~4단계의 한 칸 질문: 모든 문장이 '아직 모른다·정하지 못했다'거나 나중에 답하겠다는 꼴이고, 그중 하나는 모른다는 꼴(2026-12-06).
    이어 말한 마디 가운데 그 칸의 값을 말한 마디가 있으면 아니다('진술서는 받았는데 CCTV는 아직 못 받았어요', 2026-12-07 감사).
    값을 말했는지는 그 칸의 규칙(reads)으로 본다: 이미 아는 사실을 받는 마디('신청한 건 맞는데 언제 했는지는 모르겠어요')는
    값이 아니다. 알아보는 동작의 마디('확인해 봤는데 아직 모르겠어요')도 값이 아니다."""
    if not (2 <= step <= 4) or slot not in _ONE_FIELD:
        return False
    ss = SH.sentences(_bare(text))
    if not (ss and any(SH.undecided(x) for x in ss) and all(SH.undecided(x) or SH.defers(x) for x in ss)):
        return False
    cls = [c for x in ss for c in SH.clauses(x)]
    if cls and SH.undecided(cls[-1]) and not SH.own_topic(cls[-1]):
        return True     # 제 주제어 없이 맺은 '(까닭)이라 아직 모르겠다'는 앞 마디의 말까지 모른다는 뜻이다(3차 점검)
    # 알아보는 동작의 마디('확인해 봤는데')는 값이 아니다. 제 주제어가 있는 마디('고지는 마쳤는데')는 그 칸의 규칙으로 본다
    return all(SH.undecided(c) or SH.defers(c) or (SH.inquires(c) and not SH.own_topic(c)) or (reads is not None and not reads(c))
               for c in cls)


def _defers_all(step: int, slot: str, text: str) -> bool:
    """모든 문장이 나중에 답하겠다는 말('좀 더 볼게요', '담당자한테 물어보고 적을게요'): 저장하지 않고 기다린다.
    5~10단계도 같다(2027-01-01: 이 단계만 빠져 '…적을게요함'이 문서 값으로 저장됨). 다만 '나중에 알려 드릴게요'처럼
    '모름'으로 읽는 말은 1·5~10단계에서 예전 결정대로 '모름'으로 두고 넘어간다(2026-12-14)."""
    if step < 2 or slot in _FREE_SLOTS or (step > 4 and _is_unknown(text)):
        return False
    ss = SH.sentences(_bare(text))
    return bool(ss) and all(SH.defers(x) for x in ss)


def _defers_current(case: dict, st: dict, cur: plan.Question, text: str) -> bool:
    """주제어로 지금 질문을 미루는 마디가 있는가('사유는 좀 이따 쓰고 집행 여건 먼저요'): 미룬 주제어의 중심어가 지금 질문의
    칸 이름·질문 글의 낱말이면 지금 칸에 아무것도 넣지 않는다(뒤 말을 지금 칸의 값으로 받지 않음, 2026-12-07)."""
    if cur.slot == "done":
        return False
    words = {w for lab in _slot_labels(cur, case, st) for w in _WORD2.findall(lab)} | _question_words(cur.text)
    for x in SH.sentences(_bare(text)):
        t = SH.deferred_topic(x)
        if t and _HEAD_JOSA.sub("", t.split()[-1]) in words:
            return True
    return False


def _is_no(text: str) -> bool:
    return bool(_NEG.search(_bare(text)))


def _short_no(text: str) -> bool:
    """'없어요'·'아닙니다'처럼 짧게 부정만 한 답(사실을 함께 말한 문장은 아님)."""
    b = _bare(text).strip(" .,!~")
    return len(b) <= 12 and _is_no(b)


_PLACE_STOP = r"(?:을|를|이|가|은|는|에게|한테|께|로|와|과|고|며|서|게|도|만|에|하여|해서|없이)$"


_LOC_DATE = re.compile(r"(?<![\d.])\d{1,2}\s*\.\s*\d{1,2}\s*\.(?!\s*\d+\s*(?:[a-zA-Z가-힣%]))|\d{1,2}\s*월\s*\d{1,2}\s*일")


def _clause_start(before: str) -> bool:
    """앞말이 없거나, 쉼표·마침표로 끝났거나, 지난 일 서술의 이음꼴(받침 ㅆ + 고·으며·는데)로 끝났는가 — 새 마디의 첫머리."""
    b = before.rstrip()
    if not b or b[-1] in ",.!?":
        return True
    w = b.split()[-1]
    mm = re.search(r"([가-힣])(?:고|으며|는데)$", w)
    return bool(mm) and (ord(mm.group(1)) - 0xAC00) % 28 == 20  # 받침 ㅆ('때렸고·했으며' — '창고·하고'는 아님)


def _loc(text: str) -> str | None:
    """'어제 생활관에서' → '생활관'(때를 나타내는 말은 장소가 아님)."""
    dates = list(_LOC_DATE.finditer(text))
    if len(dates) > 1:  # 둘째 날짜 뒤 마디('… 11. 18. 부대 자체 조사에서 적발됨')는 행위 장소가 아니다(2026-12-12)
        text = text[: dates[1].start()]
    m = next((x for x in re.finditer(r"(\S+(?:\s\S+)?)에서\s", text) if not (M.on("c") and M.quoted(text, x.end(1)))), None)
    if not m:
        return None
    if M.on("c"):  # 형태소 분석: 조사·어미 없이 이어진 체언까지가 장소 이름('서울 용산구 ○○ 호텔 3층 세미나실', 2026-12-26)
        at = M.place_start(text, m.end(1))
        if at is not None:
            words = text[at:m.end(1)].split()
            while len(words) > 1 and _TIMEWORD.match(words[0]):
                words = words[1:]
            if not _TIMEWORD.match(words[0]) and not any(re.fullmatch(_ranks.BARE, w) for w in words):
                return " ".join(words)
    toks = [t for t in m.group(1).split() if not _TIMEWORD.match(t) and not re.fullmatch(r"[\d.\-/:~]+", t)]
    words = m.group(1).split()
    if len(words) == 2 and re.search(r"(?:은|는|던)$", words[0]):
        # 꾸미는 말('…않은 상태에서', '…근무하던 초소에서') 뒤의 '…에서'는 앞말과 한 마디라 장소만 떼면 문장이 깨진다 —
        # 꾸밈인지 주제어('피해자는')인지 꼴로 가를 수 없으므로 규칙은 정하지 않는다(위와 같음).
        return None
    while len(toks) > 1 and re.search(r"(?:을|를|이|가|은|는|에게|한테|께|로|으로)$", toks[0]):  # 와·과는 부서 이름 끝(인사기획과)과 겹쳐 보지 않는다
        toks = toks[1:]  # '트럭을 영내에서' → '영내'(조사가 붙은 앞 낱말은 장소를 꾸미는 말이 아님)
    if len(toks) == 2 and len(toks[0]) == 1 and toks == words and _clause_start(text[: m.start()]):
        # 끝난 마디(‘…때렸고’·쉼표·문장 첫머리) 바로 뒤의 한 글자 말은 장소 이름이 아니라 이음말이다
        # ('…때렸고 또 행정반에서' → '또 행정반'으로 적히던 것, 2026-12-15 사용자 요청). '부대 앞 카페'처럼 명사 뒤의 '앞'은 그대로
        toks = toks[1:]
    if len(toks) == 2 and toks == m.group(1).split():
        # '부대 자체 조사에서' — 조사 없이 이어진 앞 이름도 장소 이름의 일부다(두 낱말만 떼면 '부대'가 홀로 남음, 2026-12-12).
        # 앞 이름 바로 앞이 문장 첫머리·날짜·때 낱말·조사가 붙은 말일 때만(이름 묶음의 시작이 뚜렷할 때만) 넓힌다.
        before = text[: m.start()].split()
        edge = lambda w: bool(re.fullmatch(r"[\d.\-/:~]+", w) or _TIMEWORD.match(w) or re.search(_PLACE_STOP, w))  # noqa: E731
        for k in (1, 2):
            if len(before) >= k and all(re.fullmatch(r"[가-힣A-Za-z0-9]+", w) and not edge(w) and not re.match(r"\d+[A-Za-z%]", w) for w in before[-k:]) \
                    and (len(before) == k or edge(before[-k - 1])):
                toks = before[-k:] + toks
                break
    return " ".join(toks) or None


def _act_place(text: str) -> str | None:
    """행위가 일어난 장소. '…에서'가 행위한 곳인지 떠난 곳·상태인지는 AI가 문맥으로 고르고(dialogue/where),
    AI가 없거나 답이 검사에 걸리면 규칙(_loc)을 쓴다."""
    ask = _LOCATOR.get()
    if ask is None or "에서" not in text:
        return _loc(text)
    took, place = ask(text)
    return place if took else _loc(text)


def _find_value(case: dict, old: str) -> str | None:
    """이미 기록된 값 중 old와 같은 칸(하나일 때만)."""
    hits = []
    for scope, d in (("subject", case["subject"]), ("case", case["case_fields"])):
        hits += [f"/{scope}/{k}" for k, c in d.items() if isinstance(c, dict) and c.get("value") == old]
    for a in case["acts"]:
        hits += [_ap(a["id"], k) for k, c in a["fields"].items() if isinstance(c, dict) and c.get("value") == old]
    return hits[0] if len(hits) == 1 else None


# 'A가 아니라 B였어' — 조사로 달라진 값(2026-12-05 사용자 점검: 10만원이 아니라 20만원 → 혐의사실 문장도 고친다)
_NOT_BUT = re.compile(r"(\S+?)(?:이|가|은|는)?\s*(?:아니라|아니고|말고)\s*,?\s*(\S+)")


_CTX_STOP = {"시간", "시각", "사용", "시간이", "시간은", "아니라", "아니고", "말고", "였어", "이었어"}


# '…한 장소가 인사기획과 앞 복도였대'(2026-12-06 사용자 점검: 4단계 달라진 점에서 장소가 바뀌지 않던 오류)
_PLACE_SAY = re.compile(r"(?:장소|위치|곳)\s*(?:가|이|는|은)\s*(?:사실은\s*|실제로는\s*)?(?P<v>[^,.]+?)\s*"
                        r"(?:(?:이)?었(?:대|어|다|습니다|어요|답니다|더라)?|였(?:대|어|다|습니다|어요|답니다|더라)?|(?:이)?래|(?:이)?라고|(?:이)?야|"
                        r"(?:이)?에요|예요|입니다|(?:으)?로\s*(?:바뀌|확인|드러|밝혀))")


def _place_change(case: dict, text: str, n: int | None) -> list[dict]:
    """'피해자에게 합의서를 써 달라고 한 장소가 인사기획과 앞 복도였대' — 행위 장소를 고친다.
    번호를 말했으면 그 일, 아니면 말 속 낱말이 행위 문장에 가장 많이 든 일 하나(같으면 바꾸지 않음, 일이 하나면 그 일)."""
    m = _PLACE_SAY.search(text)
    if not m:
        return []
    new = re.sub(r"\s+", " ", m.group("v")).strip()
    new = re.sub(r"(?:에서|에)$", "", new).strip()
    if not new or len(new) > 40:
        return []
    acts = [a for a in case["acts"] if n is None or a["position"] == n]
    if len(acts) > 1:
        words = [re.sub(r"(?:이|가|은|는|을|를|에|의|도|로|으로|에서|에게|한테|고)$", "", w)
                 for w in re.findall(r"[가-힣A-Za-z]{2,}", text[: m.start()]) if w not in _CTX_STOP]

        def score(a):
            body = " ".join(x for x in (plan.val(a["fields"], "content"), plan.val(a["fields"], "specific")) if x)
            return sum(1 for w in words if len(w) >= 2 and w in body)
        best = max((score(a) for a in acts), default=0)
        acts = [a for a in acts if best and score(a) == best]
    if len(acts) != 1 or plan.val(acts[0]["fields"], "location") == new:
        return []
    return [_it(_ap(acts[0]["id"], "location"), new)]


_MONEY = re.compile(r"\d[\d,]*\s*(?:만|천|백)?\s*원")


_AMOUNT_TOPIC = re.compile(r"도박|베팅|토토|금품|현금|돈|빌(?=[려린리])|받(?=[은았])|횡령|유용|사기|절도|훔")


def _amount_change(case: dict, text: str, n: int | None) -> list[dict]:
    """'도박을 한 액수가 50만원이었어' — 옛 값을 말하지 않고 새 금액만 말한 경우(2026-12-05 사용자 점검).
    말 속의 낱말(도박·현금 등)이 들어 있는 행위 하나를 찾아, 그 문장에 금액이 하나 있으면 바꾸고 없으면 그 낱말 앞에
    '50만원 상당의 '를 넣는다. 맞는 행위가 하나가 아니면 바꾸지 않는다(짐작하지 않음)."""
    m = _MONEY.search(text)
    if not m or len(_MONEY.findall(text)) != 1 or RV._PART_OF.search(text[:m.start()]):  # '받은 돈 중에 20만원은' = 일부
        return []
    new = re.sub(r"\s+", "", m.group(0))
    topics = {t.group(0) for t in _AMOUNT_TOPIC.finditer(text[: m.start()] + " " + text[m.end():])}
    if not topics:
        return []
    acts = [a for a in case["acts"] if n is None or a["position"] == n]

    def texts(a):
        return [(k, c["value"]) for k, c in a["fields"].items() if k in ("specific", "content")
                and isinstance(c, dict) and c.get("knowledge_state") == "known" and isinstance(c.get("value"), str)]
    hit = [a for a in acts if any(any(t in v for t in topics) for _, v in texts(a))]
    if len(hit) != 1:
        return []
    a, out = hit[0], []
    for k, v in texts(a):
        olds = _MONEY.findall(v)
        if len(olds) == 1:
            if re.sub(r"\s+", "", olds[0]) != new:
                out.append(_it(_ap(a["id"], k), v.replace(olds[0], new)))
        elif not olds:
            w = re.search(r"\S*(?:" + "|".join(map(re.escape, topics)) + r")\S*", v)
            if w:
                out.append(_it(_ap(a["id"], k), v[: w.start()] + f"{new} 상당의 " + v[w.start():]))
    return out


# 달라진 것이 없다는 말: 바뀌다·달라지다·변하다(변경·수정)를 부정하거나('안 바뀌었어요', '바뀌지 않았어요'),
# 그 꾸밈꼴 뒤 '것·점·부분 …이 없다'('바뀐 건 없어요', '변한 게 없어요') — 동사 갈래로 읽는다(2026-12-07 감사)
_CHG_STEM = r"(?:바뀌|바뀐|바꾼|바뀔|달라지|달라진|달라질|다른|변하|변한|변경|변경된|변동|수정|수정된|정정)"


_NO_CHANGE = re.compile(r"변경\s*없|^\s*없|그대로|같아|같습니다|^\s*(?:아니요|아뇨)"
                        r"|" + _CHG_STEM + r"\s*(?:게|것|거|건|걸|점|부분|내용|사항|데)?\s*(?:은|는|이|가|도)?\s*(?:하나도|전혀|별로|특별히|딱히)?\s*없"
                        r"|(?<![가-힣])(?:안|못)\s*(?:바뀌|바뀌었|바뀜|달라지|달라졌|변하|변했|변경)"
                        r"|(?:바뀌|달라지|변하|변경되)지\s*(?:않|안)")


def _acts_lines(case: dict) -> str:
    acts = [a for a in case["acts"] if RV.sentence_of(case, a)]
    if len(acts) == 1:
        return RV.sentence_of(case, acts[0])
    return "\n".join(f"{_ORD_KO.get(a['position'], str(a['position']) + ' 번째')} 일: {RV.sentence_of(case, a)}" for a in acts)


def _listed_date_items(case: dict, own: str, text: str, n: int | None, st: dict, flags: list[str], strict: bool) -> list[dict]:
    """달라진 점에서 한 일의 날짜를 여럿 말한 꼴 → 그 일의 기간(첫 날~끝 날)·횟수. 시각이 적혀 있던 일은 나머지 때의 시각을 묻는다.
    strict: 새 값 쪽(‘…이 아니라’ 뒤)에 날짜를 늘어놓은 말만(‘부터·까지’ 기간 정정은 해석기가 읽는다)."""
    target = next((a for a in case["acts"] if a["position"] == (n or 1)), None)
    if not target:
        return []
    prev_d = plan.val(target["fields"], "date_exact") or plan.val(target["fields"], "date_start")
    src = own
    if strict:
        sp = RV._split_contrast(own)  # noqa: SLF001 — 'A가 아니라 B'·'A라고 했는데 B'·'A에서 B로 정정'의 B쪽만
        src = sp[1] if sp else own
        if re.search(r"부터|까지|~", src):
            return []
    w = when.parse(src, prev_year=int(prev_d[:4]) if prev_d else None)
    if len(w.dates) < 2:
        return []
    out = [i for i in _when_items(target["id"], w) if not i["path"].endswith("time_text")]
    cnts = list(re.finditer(r"(한|두|세|네|다섯|\d+)\s*(?:번|회)", text))  # '한 번이 아니라 세 번' → 마지막 것
    out.append(_it(_ap(target["id"], "count_text"), _count(cnts[-1].group(0)) if cnts else f"총 {len(w.dates)}회"))
    if plan.val(target["fields"], "time_text"):
        flags.append("more_times")
        st["more_times_act"] = target["id"]
    return out


def _change_items(case: dict, text: str, st: dict, flags: list[str]) -> tuple[list[dict], str | None]:
    """4단계 '달라진 점'(2026-12-06 사용자 요청): 달라진 내용을 혐의사실(행위 칸·문장)에서 찾아 고친다(`revise.read`).
    - 읽어서 고칠 것이 있으면 '변경 있음'과 함께 반영한다.
    - 어느 일인지 가릴 수 없으면 번호를 묻고(말은 기억해 두었다가 번호만 답해도 다시 읽는다), 어느 값인지 가릴 수 없거나
      달라졌다고만 하면 지금 혐의사실 문장을 보여 주고 어디가 어떻게 달라졌는지 묻는다(저장하지 않음).
      두 번째에도 읽지 못하면 '변경 있음'만 적고 문장은 그대로 둔다고 알린다(같은 질문을 되풀이하지 않음).
    - 말한 새 값이 이미 혐의사실에 적힌 값이면 고치지 않고 알린다."""
    n = _nth(text)
    from . import change as CG  # noqa: PLC0415
    text = RV.sino_digits(text)  # '칠십만 원' → '70만 원'(규칙이 금액으로 읽게)
    ai_on = _CHANGER.get() is not None
    if not ai_on:  # AI가 없을 때의 대체 경로: 보류·미확인을 꼴로 가른다(AI가 있으면 AI 판단 종류 '보류'·'확인중'으로)
        if SH.intends(text) and _LATER_DO.search(text) and not _CORRECTS.search(text) and not re.search(r"\d", text):
            st.pop("change_text", None)  # '오늘 당직이라 이따 마저 할게요': 나중에 하겠다는 말 — 저장하지 않고 기다린다
            return [], C.HOLD
        if _unconfirmed_change(text):  # 'A였는지 B였는지 확실치 않대요'·'…일지도 몰라요'·'확인 중': 확인되지 않은 것은 고치지 않는다
            st.pop("change_text", None)
            return [], C.CHANGE_UNCONFIRMED.format(said=_short(text))
    rv = RV.read(case, text, n)
    # 다른 칸의 날짜를 말한 문장('…신청일을 12월 3일로 고쳐 주세요')은 행위 날짜 규칙에 쓰지 않는다
    own = " ".join(x for x in SH.sentences(text) if not RV.OTHER_DT.search(x)) or ("" if RV.OTHER_DT.search(text) else text)
    prev = st.get("change_text")
    if not rv.said and n is not None and prev:   # '두 번째 일이에요': 앞서 어느 일인지 물은 말을 그 번호로 다시 읽는다
        rv = RV.read(case, prev, n)
    # 새 값 쪽(‘…이 아니라’ 뒤)에 날짜를 여럿 늘어놓은 말('한 번이 아니라 11월 3일, 7일, 10일 세 번')은 한 값의 정정이 아니라
    # 여러 차례로 바뀐 것: 기간·횟수로 적는다(해석기가 횟수만 바꾸고 끝내지 않게, 2026-12-07)
    listed = _listed_date_items(case, own, text, n, st, flags, strict=True)
    simple = len(text.strip()) <= 15 and not re.search(r"\d", text) and bool(_NO_CHANGE.search(text))  # '없어요'·'그대로예요'
    if ai_on and not simple:
        # AI가 먼저 읽는다(규칙 결과는 대조 후보). 규칙이 말 속 값을 모두 쓴 결과가 있으면 그것이 우선이고,
        # 규칙이 못 읽었거나 일부만 읽은 말은 AI의 검증된 결과·판단 종류로 응답한다.
        cand = listed or _added_phrase(case, text, n) or rv.items or _verb_change(case, text, n)
        covered = bool(cand) and _rule_covers(case, text, cand, n)
        if covered and _ai_disagrees(case, text, n, st, cand):
            covered = False  # 규칙이 읽은 칸과 AI가 가리킨 구절의 칸이 다르다: 규칙 결과를 그대로 쓰지 않고 AI 경로로 그 말에 맞게 응답
        res = _change_ai_first(case, text, n, st, covered, partial=bool(cand) and not covered)
        if res is not None:
            return _with_record(case, res[0], rv.items), res[1]
        st["_change_ai_done"] = 1
    if listed:
        st.pop("change_text", None)
        st.pop("change_retry", None)
        return [_it("/case/allegation_change", "changed")] + listed, None
    added = _added_phrase(case, text, n)  # 'A 말고 B도 …'는 바꾸는 말이 아니라 더한 말(칸 읽기보다 먼저, 2026-12-13 실측)
    if added:
        st.pop("change_text", None)
        st.pop("change_retry", None)
        return [_it("/case/allegation_change", "changed")] + added, None
    if rv.items:
        if ai_on and not _rule_covers(case, text, rv.items, n):
            # AI가 읽고도 고칠 곳을 정하지 못했고 규칙은 말 속 값을 다 쓰지 못했다: 일부만 저장하지 않고 읽은 것과 남은 값을 짚어 묻는다
            # (AI가 없으면 예전처럼 규칙 결과 — AI가 있을 때가 없을 때보다 나빠지지 않게)
            st.pop("_change_ai_done", None)
            st["change_text"] = text
            return [], _partial_reply(case, text, rv.items, n)
        st.pop("change_text", None)
        st.pop("change_retry", None)
        return [_it("/case/allegation_change", "changed")] + _with_sentence(case, rv.items), None
    extra = _verb_change(case, text, n)  # 바뀐 행위 동사('때린 게 아니라 밀친 거였대요', 2026-12-13 실측)
    if extra:
        st.pop("change_text", None)
        st.pop("change_retry", None)
        return [_it("/case/allegation_change", "changed")] + extra, None
    if rv.same:
        st.pop("change_text", None)
        st.pop("change_retry", None)
        st["after"], st["change_note"] = "change_note", C.CHANGE_SAME
        return [_it("/case/allegation_change", "none")], None
    if not rv.said and not when.parse(own).dates and _NO_CHANGE.search(text):
        st.pop("change_text", None)
        st.pop("change_retry", None)
        return [_it("/case/allegation_change", "none")], None
    ai_done = bool(st.pop("_change_ai_done", None))
    if rv.ask == "act":
        # 규칙이 어느 일인지 못 정한 말: AI가 고칠 구절을 고르고, 코드가 그 구절이 그 일에만 있는지 확인한 때만 반영
        ai = None if ai_done else _change_by_ai(case, text, n, st)
        if ai is not None and ai[0]:
            return ai
        st["change_text"] = text
        return [], C.CHANGE_WHICH_ACT.format(acts=_acts_lines(case))
    # AI가 있으면 예전 안전망 규칙(장소·금액 짐작)보다 먼저 읽는다: AI가 고치거나(검증 통과) 새 행위·없음으로 본 말은 그대로,
    # AI가 고칠 곳을 확정하지 못한 말만 안전망 규칙이 본다(2026-12-13: '상품권 20만원도 같이'를 금액 규칙이 현금 50만원 → 20만원으로 바꾼 결함)
    ai = _change_by_ai(case, text, n, st) if not rv.ask and not ai_done else None
    if ai is not None and (ai[0] or C.CHANGE_AI_NEW_ACT_NOTE in (ai[1] or "")):
        return ai
    # 해석기가 읽지 못한 꼴: 예전 규칙(‘…한 장소가 ○○였대’, 낱말 앞 금액 넣기, 여러 날짜 → 기간·횟수)
    old: list[dict] = []
    if not rv.ask:
        old = [] if CG._DROP.search(text) else (_place_change(case, text, n) or _amount_change(case, text, n))  # 빼 달라는 말에 값을 넣지 않는다
        old += _listed_date_items(case, own, text, n, st, flags, strict=False)
    if old:
        st.pop("change_text", None)
        st.pop("change_retry", None)
        return [_it("/case/allegation_change", "changed")] + old, None
    if ai is not None:  # 규칙이 못 읽은 말: AI의 그 말에 맞는 응답(2026-12-13 사용자 지시)
        return ai
    if st.get("change_retry"):
        st.pop("change_text", None)
        st.pop("change_retry", None)
        st["after"], st["change_note"] = "change_note", C.CHANGE_KEPT
        return [_it("/case/allegation_change", "changed")], None
    st["change_retry"] = 1
    st.pop("change_text", None)
    return [], _unread_reply(case, text, n)


def _ai_disagrees(case: dict, text: str, n: int | None, st: dict, cand: list[dict]) -> bool:
    """AI가 '고침'으로 읽고 가리킨 구절(검증에 걸려도)이 든 칸과 규칙이 바꾼 칸이 하나도 겹치지 않는다
    ('동기한테 보고하지 마라고 시켰답니다': 규칙은 칸 이름 '동기'로 읽어 동기 칸을, AI는 행위 내용을 가리킴).
    AI가 읽은 결과는 그 말의 처리에 다시 쓴다(같은 말을 두 번 묻지 않음)."""
    from . import change as CG  # noqa: PLC0415
    ask = _CHANGER.get()
    acts = [a for a in case["acts"] if n is None or a["position"] == n] or case["acts"]
    if not ask or not acts:
        return False
    prev = st.get("change_text")
    said = f"{prev} ({_ORD_KO.get(n, '그')} 일 이야기예요)" if (n is not None and prev and len(text) <= 15) else text
    r = ask(acts, said)
    st["_change_pre"] = r
    if r is None or r.kind != "고침" or r.edits or not r.refused:
        return False
    olds = [w.partition(":")[2] for w in r.refused if ":" in w]
    ai_keys = {k for a in acts for o in olds for k in ("content", "location", "target", "means", "amount", "circumstance", "count_text")
               if o and CG._squash(o) in CG._squash(CG._val(a["fields"], k))}  # noqa: SLF001
    rule_keys = {it["path"].rsplit("/", 1)[-1] for it in cand if it.get("path", "").startswith("/acts/")}
    rule_keys -= {"specific", "title", "act_sentence"}
    return bool(ai_keys) and bool(rule_keys) and not (ai_keys & rule_keys)


def _with_record(case: dict, items: list[dict], by_rule: list[dict]) -> list[dict]:
    """AI가 직접 고친 혐의사실 문장의 구절을 바꿨으면, 그 일의 기록에서 규칙이 읽은 같은 고침도 함께 넣는다(문장과 기록이 어긋나지 않게, 2027-01-01)."""
    have = {it["path"] for it in items}
    edited = {a["id"] for a in case["acts"] if plan.val(a["fields"], "act_sentence") and _ap(a["id"], "act_sentence") in have}
    return items + [it for it in by_rule if it["path"] not in have and it["path"].split("/")[2] in edited]


def _change_ai_first(case: dict, text: str, n: int | None, st: dict, covered: bool, partial: bool) -> tuple[list[dict], str | None] | None:
    """AI가 먼저 읽은 '달라진 점'의 처리. None이면 규칙 경로로(규칙 결과가 말 속 값을 모두 쓴 경우 포함).
    AI 판단 종류: 고침(검증 통과분 반영) · 없음 · 확인중(고치지 않음) · 보류(기다림) · 모름 · 새행위·불명(그 말에 맞는 물음)."""
    from . import change as CG  # noqa: PLC0415

    ask = _CHANGER.get()
    acts = [a for a in case["acts"] if n is None or a["position"] == n] or case["acts"]
    prev = st.get("change_text")
    said = f"{prev} ({_ORD_KO.get(n, '그')} 일 이야기예요)" if (n is not None and prev and len(text) <= 15) else text
    r = st.pop("_change_pre", None) or (ask(acts, said) if ask and acts else None)
    if r is None:
        return None
    if r.kind == "질문":  # AI가 규정·절차를 묻는 말로 봤다: 저장하지 않고 그 말을 짚어 질문인지 답인지 확인한다
        st.pop("change_text", None)
        st["pending"] = {"need": "q_or_a", "text": text}
        return [], C.Q_OR_A.format(text=text)
    if r.kind == "경과" and not r.edits:  # 조사·처리 경과나 관계없는 말: 혐의사실도 '변경 없음'도 적지 않는다
        st.pop("change_text", None)
        return [], C.CHANGE_PROGRESS.format(said=_short(text))
    if covered and not r.edits:  # 규칙은 말 속 값을 모두 읽었고 AI는 검증을 통과한 고침이 없다: 규칙 결과로(AI가 확인중으로 보면 저장하지 않음)
        if r.kind == "확인중" or CG.unsure_said(text):  # 확인 전·가능성뿐인 말은 규칙이 값을 읽었어도 사실로 적지 않는다(사실 보호 검사)
            st.pop("change_text", None)
            return [], C.CHANGE_UNCONFIRMED.format(said=_short(text))
        return None
    # AI가 원문과 대조해 검증된 고침을 냈으면 그것을 먼저 쓴다(규칙의 낱말 바꾸기는 문장을 깨뜨릴 수 있어 후보로만)
    if r.kind == "확인중":
        st.pop("change_text", None)
        return [], C.CHANGE_UNCONFIRMED.format(said=_short(text))
    if r.kind == "보류":
        st.pop("change_text", None)
        return [], C.HOLD
    if r.kind == "모름" and not partial:
        st.pop("change_text", None)
        st.pop("change_retry", None)
        return [_it("/case/allegation_change", None, "unknown")], None
    st["_change_reading"] = r
    out = _change_by_ai(case, text, n, st)
    if out is not None and (out[0] or out[1]):
        return out
    return None


def _partial_reply(case: dict, text: str, items: list[dict], n: int | None) -> str:
    """규칙이 말의 일부만 읽은 때: 읽은 것을 보이고, 남은 값을 짚어 그것만 묻는다(저장하지 않음)."""
    read = []
    for it in items:
        aid, _, key = it["path"].removeprefix("/acts/").partition("/")
        name = dict(_VAL_NAMES).get(key)
        if name and it.get("value"):
            read.append(f"{name} ‘{it['value']}’")
    acts = [a for a in case["acts"] if n is None or a["position"] == n] or case["acts"]
    rec = " ".join(str(plan.val(a["fields"], k) or "") for a in acts for k in a["fields"])
    got = " ".join(str(i.get("value") or "") for i in items)
    left = [t.raw for kind in ("time", "amount", "count") for t in RV.tokens(text, kind)
            if not t.weak and not any(x.canon == t.canon for x in RV.tokens(got + " " + rec, kind))]
    head = f"{', '.join(read)}(으)로 읽었지만 " if read else ""
    return C.CHANGE_PARTIAL.format(said=_short(text), read=head, left="’, ‘".join(left) or "나머지")



def _left_values(case: dict, text: str, items: list[dict], n: int | None) -> list[str]:
    """말 속 값(시각·금액·횟수) 가운데 반영한 값에도, 지금 기록에도 없는 것(오후로 읽은 시각도 같은 값으로 본다)."""
    acts = [a for a in case["acts"] if n is None or a["position"] == n] or case["acts"]
    blob = " ".join(str(plan.val(a["fields"], k) or "") for a in acts for k in a["fields"]) + " " + " ".join(
        str(i.get("value") or "") for i in items)
    out = []
    for kind in ("time", "amount", "count"):
        have = {x.canon for x in RV.tokens(blob, kind)}
        for t in RV.tokens(text, kind):
            if t.weak or t.canon in have or (kind == "time" and (RV._pm(t.canon) in have or str(t.canon) in blob)):  # noqa: SLF001
                continue
            out.append(t.raw)
    return out


def _rule_covers(case: dict, text: str, items: list[dict], n: int | None) -> bool:
    """규칙이 읽은 결과가 말 속 값(시각·금액·횟수)을 모두 썼는가. 쓰지 않은 값이 지금 기록에도 없으면(옛 값도 아님) False."""
    acts = [a for a in case["acts"] if n is None or a["position"] == n] or case["acts"]
    rec = " ".join(str(plan.val(a["fields"], k) or "") for a in acts for k in a["fields"])
    got = " ".join(str(i.get("value") or "") for i in items)
    for kind in ("time", "amount", "count"):
        for t in RV.tokens(text, kind):
            if t.weak:
                continue
            seen_in = lambda blob: any(x.canon in (t.canon, RV._pm(t.canon) if kind == "time" else t.canon)  # noqa: E731, SLF001
                                       for x in RV.tokens(blob, kind)) or (kind == "time" and str(t.canon) in blob)
            if not seen_in(got) and not seen_in(rec):
                return False
    return True


_VAL_NAMES = (("location", "장소"), ("target", "상대방"), ("means", "수단"), ("amount", "금액"), ("count_text", "횟수"),
              ("time_text", "시각"), ("leave_from", "이탈 시작"), ("leave_to", "이탈 종료"), ("circumstance", "이유"))


def _unread_reply(case: dict, said: str, n: int | None) -> str:
    """읽지 못한 '달라진 점'에 대한 응답: 그 말을 되짚고 이 사건 기록의 실제 값을 보여 준다(같은 문구 되풀이 대신)."""
    acts = [a for a in case["acts"] if n is None or a["position"] == n] or case["acts"]
    parts, example = [], ""
    for a in acts:
        vals = []
        for key, name in _VAL_NAMES:
            v = plan.val(a["fields"], key)
            if isinstance(v, str) and v.strip() and len(v) <= 30:
                vals.append(f"{name} ‘{v.strip()}’")
                if not example and key in ("location", "means", "target"):
                    example = f"{name}{_eun(name)} ○○였어요"
        if vals:
            head = f"{_ORD_KO.get(a['position'], str(a['position']) + ' 번째')} 일의 " if len(acts) > 1 else "지금 기록의 "
            parts.append(head + ", ".join(vals[:6]))
    if not parts:
        return C.CHANGE_HOW.format(acts=_acts_lines(case))
    short = said.strip()
    short = short if len(short) <= 40 else short[:38] + "…"
    return (C.CHANGE_UNREAD.format(said=short, eul=_eul(short), acts_vals="; ".join(parts), example=example or "장소는 ○○였어요")
            + "\n" + C.CHANGE_NOW.format(acts=_acts_lines(case)))


def _batchim(word: str) -> bool:
    ch = (word or " ").rstrip(" .,!?~…'\"’”")[-1:] or " "
    return "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 != 0


def _eun(word: str) -> str:
    return "은" if _batchim(word) else "는"


def _eul(word: str) -> str:
    return "을" if _batchim(word) else "를"


def _with_sentence(case: dict, items: list[dict]) -> list[dict]:
    """짧은 칸(상대방·수단·금액)만 바뀌었으면 행위 문장 속 옛 값도 함께 바꾼다(2026-12-13: 피해자를 B로 고쳤는데
    행위 내용에는 '피해자 A(후임 일병)'가 남아 혐의사실 문장이 어긋남). 옛 값 뒤 괄호 풀이는 새 값에 풀이가 있을 때 함께 바꾼다."""
    out = list(items)
    paths = {i["path"] for i in items}
    for it in items:
        aid, _, key = it["path"].removeprefix("/acts/").partition("/")
        if key not in ("target", "means", "amount"):
            continue
        act = next((a for a in case["acts"] if a["id"] == aid), None)
        old = plan.val(act["fields"], key) if act else None
        new = it.get("value")
        if not act or not old or not isinstance(new, str) or old == new:
            continue
        for k in ("content", "specific", "act_sentence"):
            path = _ap(aid, k)
            v = next((x["value"] for x in out if x["path"] == path), None) or plan.val(act["fields"], k) or ""
            i = v.find(old)
            if i < 0 or path in paths and k != "content" and False:
                continue
            end = i + len(old)
            if "(" in new and v[end:end + 1] == "(" and ")" in v[end:]:
                end = v.index(")", end) + 1
            v2 = v[:i] + new + v[end:]
            out = [x for x in out if x["path"] != path] + [_it(path, v2)]
    return out


# 아직 확인되지 않았다는 말: 'A였는지 B였는지 확실치 않대요', '…인지 모르겠대요'(고쳐 말하는 '아니라·말고'가 없을 때만)
_UNCONFIRMED = re.compile(r"(?:인지|였는지|이었는지|었는지|았는지|했는지)\s*\S{0,20}\s*(?:인지|였는지|이었는지|었는지|았는지|했는지)?\s*"
                          r"(?:확실(?:치|하지)\s*않|확실히\s*모|불확실|불분명|애매|헷갈|모르겠|모른대|모른다|몰라)")


_LATER_DO = re.compile(r"이따|나중에|좀\s*있다가|내일|다음에|잠시\s*후|조금\s*뒤")


_CHECKING = re.compile(r"확인해\s*봐야|다시\s*확인|(?:맞|인|였|했)나\s*모르|확인\s*(?:하는|하고\s*있|해\s*보는)?\s*중|알아보(?:는|고\s*있)\s*중?|정확(?:히)?(?:는)?\s*(?:모르|몰라)")


def _unconfirmed_change(text: str) -> bool:
    """'달라진 점' 답이 아직 확인되지 않은 내용인가('A였는지 B였는지 확실치 않대요'·'…일지도 몰라요'·'확인 중'·'정확히는 모르겠어요').
    고쳐 말하는 말(_CORRECTS: '아니라·말고·바꿔 …')이 있으면 아니다 — 여기 따로 있던 넓은 정의('빼·지워·대신·아니었' 포함)는 뒤 정의에 덮여
    쓰인 적이 없어 지웠다(2026-12-31; 살리면 '…아니었을지도 모르겠네요' 같은 짐작을 고침으로 읽는다 — 골든 기록에서 확인). 달라진 점 자체를 모른다는 말('아직 모르겠어요')은 여기 들지 않는다(예전처럼 '모름')."""
    return bool((_UNCONFIRMED.search(text) or _CHECKING.search(text) or any(SH.conjecture(c) for c in SH.clauses(text) or [text]))
                and not _CORRECTS.search(text))


def _short(text: str) -> str:
    t = (text or "").strip()
    return t if len(t) <= 40 else t[:38] + "…"


def _iga(word: str) -> str:
    return "이" if _batchim(word) else "가"


def _change_by_ai(case: dict, text: str, n: int | None, st: dict) -> tuple[list[dict], str | None] | None:
    """AI가 읽은 '달라진 점'(dialogue/change). AI가 없거나 호출이 실패하거나 질문이면 None(예전 규칙 응답).
    검증한 구절만 고치고, 고치지 못하면 그 말에 맞게 응답한다(같은 문구로 되묻지 않음)."""
    from . import change as CG  # noqa: PLC0415

    ask = _CHANGER.get()
    acts = [a for a in case["acts"] if n is None or a["position"] == n] or case["acts"]
    if not ask or not acts:
        return None
    prev = st.get("change_text")
    said = f"{prev} ({_ORD_KO.get(n, '그')} 일 이야기예요)" if (n is not None and prev and len(text) <= 15) else text
    r = st.pop("_change_reading", None) or ask(acts, said)
    if r is None or r.kind == "질문":
        return None
    if r.kind == "경과" and not r.edits:
        st.pop("change_text", None)
        return [], C.CHANGE_PROGRESS.format(said=_short(text))
    acts_txt = _acts_lines(case)
    if r.kind == "없음" and not r.edits:
        st.pop("change_text", None)
        if not _says_unchanged(text):  # '변경 없음'은 담당자가 없다·그대로다·같다고 말했을 때만 적는다(AI 판단의 검증)
            return [], C.CHANGE_NONE_UNSURE.format(said=_short(text))
        st.pop("change_retry", None)
        return [_it("/case/allegation_change", "none")], None
    got = CG.items(r, _ap) if r.edits else []
    notes = []
    for why in dict.fromkeys(r.refused):
        tag, _, old = why.partition(":")
        if tag == "찾지못함":
            notes.append(C.CHANGE_AI_NOT_FOUND.format(old=old))
        elif tag == "근거없음":
            notes.append(C.CHANGE_AI_UNSURE.format(old=old))
        elif tag == "일시":
            notes.append(C.CHANGE_AI_DATETIME)
        elif tag == "모호":
            notes.append(C.CHANGE_AI_VAGUE.format(old=old, iga=_iga(old)))
        elif tag == "여러일":
            notes.append(C.CHANGE_AI_WHICH.format(old=old))
    if got:
        left = _left_values(case, text, got, n)  # 말 속 값 가운데 반영하지 못한 것: 알리고 그 값만 다시 말해 달라고 한다
        if left:
            notes.append(C.CHANGE_LEFT.format(left="’, ‘".join(left)))
        st.pop("change_text", None)
        st.pop("change_retry", None)
        st["after"], st["change_note"] = "change_note", " ".join([C.CHANGE_AI_DONE] + notes)
        return [_it("/case/allegation_change", "changed")] + got, None
    st["change_text"] = text if n is None else (prev or text)
    if notes:
        return [], " ".join(notes) + "\n" + C.CHANGE_NOW.format(acts=acts_txt)
    if r.kind == "새행위":
        return [], (r.ask or C.CHANGE_AI_NEW_ACT) + "\n" + C.CHANGE_AI_NEW_ACT_NOTE
    if r.ask:
        return [], r.ask + "\n" + C.CHANGE_NOW.format(acts=acts_txt)
    return None


_UNCHANGED_SAID = re.compile(r"그대로|똑같|같(?:아|습|다|네|고|음)|동일|맞(?:아|습|다|네|고|음)|변동|변경|이상\s*없|차이")


def _says_unchanged(text: str) -> bool:
    """담당자 말이 달라진 것이 없다는 꼴이다: 서술어가 부정(없다·아니다·않다)이거나 '그대로·같다·맞다·동일'."""
    from . import early as EA  # noqa: PLC0415
    return EA.neg(text) or bool(_UNCHANGED_SAID.search(text or ""))


_ACT_TEXT_KEYS = ("content", "specific", "act_sentence")


# 'A한 게 아니라 B한 거였대요' / 'A한 게 아니라 B했대요': 행위 동사가 바뀐 말(문법 꼴: 관형형 → 과거형, 2026-12-13 실측 — 전에는 다시 묻기만 함)
_VERB_HEAD = r"([가-힣]+)\s*(?:게|것이|건|것은)\s*아니(?:라|고|었고)\s*,?\s*"


_VERB_ADN = re.compile(_VERB_HEAD + r"([가-힣]+)\s*(?:거|것)(?:였|이었|예|이에|입|이래|래|이다|\s|$)")


_VERB_PAST = re.compile(_VERB_HEAD + r"([가-힣]*(?:었|았|였|했|쳤|렸|켰|겼|졌|웠|왔|췄|셨|혔|섰|냈|봤|줬))(?:대|어|요|다|습|고|는데|$)")


# 'A 말고 B도 (같이) …': 더한 말(보탬 조사 '도', 바꾸지 않고 A 뒤에 'B'를 더한다, revise._ADDS 참고)
_ADD_NB = re.compile(r"^(?P<old>.+?)\s*말고\s+(?P<new>[^,.]+?)도(?:\s|$)(?!\s*아니)")


def _adn_stem(word: str) -> str | None:
    """관형형 → 어간: '때린' → '때리', '밀친' → '밀치', '잡은' → '잡'(모르면 None)."""
    if len(word) >= 2 and word.endswith("은"):
        return word[:-1]
    last = word[-1]
    if "가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 == 4:
        return word[:-1] + chr(ord(last) - 4)
    return None


def _past_word(word: str) -> str | None:
    """'밀친' → '밀쳤'(관형형을 과거형으로)."""
    st_ = _adn_stem(word)
    return _stem_past(st_) if st_ else None


def _acts_with(case: dict, needle: str, n: int | None) -> list[dict]:
    acts = [a for a in case["acts"] if n is None or a["position"] == n]
    return [a for a in acts if any(needle in (plan.val(a["fields"], k) or "") for k in _ACT_TEXT_KEYS)]


def _verb_change(case: dict, text: str, n: int | None) -> list[dict]:
    """'때린 게 아니라 밀친 거였대요'·'때린 게 아니라 밀쳤대요': 행위 기록의 '때렸'을 '밀쳤'으로(일이 하나로 가려질 때만)."""
    m = _VERB_ADN.search(text)
    new_p = _past_word(m.group(2)) if m else None
    if not m or not new_p:
        m = _VERB_PAST.search(text)
        new_p = m.group(2) if m else None
    if not m or not new_p:
        return []
    old_st = _adn_stem(m.group(1))
    old_p = _stem_past(old_st) if old_st else None
    if not old_p or old_p == new_p:
        return []
    acts = _acts_with(case, old_p, n)
    if len(acts) != 1:  # 어느 일인지 가릴 수 없으면 바꾸지 않는다
        return []
    a = acts[0]
    return [_it(_ap(a["id"], k), (plan.val(a["fields"], k) or "").replace(old_p, new_p))
            for k in _ACT_TEXT_KEYS if old_p in (plan.val(a["fields"], k) or "")]


def _added_phrase(case: dict, text: str, n: int | None) -> list[dict]:
    """'피해자 A 말고 피해자 B도 같이 맞았대요' → 행위 기록의 '피해자 A(후임 일병)' 뒤에 ' 및 피해자 B'(옛 값이 적힌 일이 하나일 때만)."""
    m = _ADD_NB.search(RV._LEAD.sub("", text.strip()))
    if not m:
        return []
    old, new = m.group("old").strip(" ‘’'\"“”"), m.group("new").strip(" ‘’'\"“”")
    new = re.sub(r"(?:에서|으로|로|에게|한테|을|를|이|가)$", "", new)  # '화장실에서도' → '화장실'(조사는 옛 값 뒤의 것을 그대로 씀)
    if not _acts_with(case, old, n):
        old = re.sub(r"(?:이|가|은|는|을|를)$", "", old)
    if len(old) < 2 or not new or new in old:
        return []
    acts = _acts_with(case, old, n)
    if len(acts) != 1:
        return []
    a = acts[0]
    out = []
    for k in _ACT_TEXT_KEYS + ("target",):
        v = plan.val(a["fields"], k) or ""
        i = v.find(old)
        if i < 0 or new in v:
            continue
        end = i + len(old)
        if v[end:end + 1] == "(" and ")" in v[end:]:  # '피해자 A(후임 일병)'의 괄호까지
            end = v.index(")", end) + 1
        out.append(_it(_ap(a["id"], k), v[:end] + " 및 " + new + v[end:]))
    return out


def _victim_request_items(v: dict, text: str, whole: bool = False) -> list[dict]:
    """피해자의 개최일시 안내 신청 일자·방법(훈령 제27조①, 2026-12-05 사용자 요청). 말에 있는 것만 넣는다.
    whole: 신청 일시·방법만 묻는 질문의 답 — '신청'이라는 낱말이 없어도 답 전체에서 읽는다('전화로요', 2026-12-06)."""
    out = []
    # 문장 끝 마침표에서만 나눈다('2026.12.4'·'2026. 12. 4.'의 마침표는 날짜의 일부, 2026-12-06)
    seg = text if whole else (next((c for c in re.split(r"(?<=[가-힣])[.]\s*|(?<=고)\s+", text) if "신청" in c), "")
                              or (text if "신청" in text else ""))
    if not seg:
        return out
    w = when.parse(seg)
    if w.dates:
        out.append(_it(f"/parties/{v['id']}/schedule_request_date", w.dates[0]))
    word = EY.request_method(seg)  # 매체(서면·전화·문자)가 방식(직접·방문)보다 먼저
    if word:
        out.append(_it(f"/parties/{v['id']}/schedule_request_method", word))
    if out and not plan.val(v["fields"], "schedule_notice"):
        out.append(_it(f"/parties/{v['id']}/schedule_notice", "yes"))
    return out


_V_KEYS = {"statement": "statement_intent", "schedule": "schedule_notice", "result": "result_notice"}


_SHORT_YES = re.compile(r"(?:네|예|응|넵|옙)(?:요)?[\s,.!~]*(?:알렸\S*|했\S*|맞\S*|그렇\S*|그래\S*)?[\s.!~]*")


# 남의 말을 전하는 끝맺음(짧은 답 안에서): '-대(요)', '-답니다·-랍니다', '-다고 …', '-다네요', '-다던데요'
_TOLD_END = re.compile(r"(?:대(?:요|여)?|[답랍]니다|[다라]고\s*\S+|[다라](?:네|던데)(?:요)?)[\s.!~]*$")


def _victim_pref_items(v: dict, text: str) -> list[dict]:
    """피해자 권리 고지·진술 의사·일정 안내·결과 통보(`early.victim_prefs`: 주제 낱말이 나온 조각마다 그 조각의 서술어로 읽는다).
    사용자 결정(2026-12-06): 피해자에 관해 무엇이든 읽었으면, 따로 말하지 않은 의사는 빈칸이 아니라 '모름'으로 남긴다.
    아무것도 읽지 못한 말은 저장하지 않는다(다시 묻는다)."""
    vid = v["id"]
    got = EY.victim_prefs(text)
    out: list[dict] = []
    if got.get("rights") in ("yes", "no"):
        out.append(_it(f"/parties/{vid}/rights_notified", got["rights"]))
    both = re.search(r"다\s*원|모두\s*원|둘\s*다", text)
    for k, key in _V_KEYS.items():
        val = got.get(k) or ("yes" if both and k != "statement" else None)
        if val:
            out.append(_it(f"/parties/{vid}/{key}", val, "unknown" if val == "unknown" else "known"))
    have = {i["path"] for i in out}
    out += [i for i in _victim_request_items(v, text) if i["path"] not in have]
    if not out:
        b = _bare(text).strip(" .,!~")
        if len(b) <= 12 and _SHORT_YES.fullmatch(b):       # 짧은 '네'·'아니요': 권리를 알렸는지에 대한 답
            out.append(_it(f"/parties/{vid}/rights_notified", "yes"))
        elif _short_no(text) and not _TOLD_END.search(b):
            # 전해 들은 말끝의 짧은 부정('필요 없대요', '원하지 않는답니다')은 피해자가 한 말이지 '권리를 알렸나요'의 답이 아니다:
            # 무엇을 바라지 않는지 알 수 없어 적지 않고 다시 묻는다(2026-12-07 2차 점검)
            out.append(_it(f"/parties/{vid}/rights_notified", "no"))
    if out:
        have = {i["path"] for i in out}
        out += [_it(f"/parties/{vid}/{key}", None, "unknown") for key in _V_KEYS.values()
                if f"/parties/{vid}/{key}" not in have and not plan.rec(v["fields"], key)]
    return out


def normalize_input(text: str) -> str:
    """해석 전 입력 정규화(참고: ACASia_LAW adversarial_engine/normalize, 2026-12-05 도입).
    복사·붙여넣기로 섞인 폭 0 문자·서식 문자(Unicode Cf)를 지우고 전각 문자를 NFKC로 바꾼다('２０２６' → '2026').
    한글 호환 자모(ㅋ 등)는 NFKC에서 빼서 그대로 둔다."""
    import unicodedata  # noqa: PLC0415
    t = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    return "".join(ch if "ㄱ" <= ch <= "ㆎ" else unicodedata.normalize("NFKC", ch) for ch in t)


# 기록체·과거 서술로 끝나는 말('…괴로웠다면 진심으로 사죄한다고 진술함.')은 문장 중간의 '~다면'이 있어도 가정 질문이 아니다(2026-12-06 점검)
_DECL_END = re.compile(r"(?:함|했음|하였음|였음|었음|았음|했다|하였다|했어요?|했습니다|하였습니다|했대요?)\s*[.]?\s*$")


# 묻는 끝맺음 뒤에 덧붙인 혼잣말('…왜 그러셨을까요 참')은 떼고 본다(2026-12-06)
_TRAIL_INTERJ = re.compile(r"(?:\s+(?:참|거참|허참|진짜|정말|에휴|하|허|흠|ㅠ+|ㅜ+|ㅋ+|ㅎ+))+[\s.!~…]*$")


def _split_question(text: str) -> tuple[str | None, str]:
    if _HYPO.match(text) or (_HYPO_TAIL.search(text) and not _DECL_END.search(text)):
        return text, ""
    # 날짜로 읽힌 구절 속 마침표('2026. 11. 5. 이렇게 하는 게 맞나')는 문장 끝이 아니다(2026-12-12 물음꼴 세트).
    # 날짜가 아닌 숫자 뒤 마침표는 예전처럼 나눈다(봉인 세트에서 모든 숫자 점을 묶었을 때 한 건이 달라짐 — 범위를 날짜로 좁힘)
    t0 = text.strip()
    dates = [(h.start, h.end) for h in X.find_dates(t0, known_only=False)]
    parts, last = [], 0
    # 인용한 말 끝('…안 해? 라고', '…안 해? ”라고')에서는 나누지 않는다(물음표 뒤가 '라고'·닫는 따옴표, 2026-12-13)
    for m in re.finditer(r"(?<=[.?!])\s+(?![”\"’']|" + _SAID_AFTER + r")|(?<=는데)\s+|(?<=지만)\s+|(?<=고요)\s+", t0):
        if any(a < m.start() <= b for a, b in dates):
            continue
        parts.append(t0[last:m.start()])
        last = m.end()
    parts.append(t0[last:])
    # 따옴표 안 물음표(실제로 한 말 인용)는 질문이 아니다
    # '…해야 하는 건지 모르겠네'처럼 스스로 묻는 말도 질문이다('모름' 답으로 저장하지 않는다, intent.wonders)
    # 의문사 + 현재형 끝맺음('장소는 어디에 적는 거예요')·격식체 물음('…합니까')도 묻는 말이다(intent.asks_now, 2026-12-06)
    isq = [bool(_QUESTION.search(_bare(p)) or _REQUEST.search(_bare(p)) or I.wonders(_bare(p))
                or I.asks_now(_bare(p)) or I.formal_question(_bare(p)) or I.tag_question(_bare(p))
                or (_TRAIL_INTERJ.search(_bare(p)) and _QUESTION.search(_TRAIL_INTERJ.sub("", _bare(p))))) for p in parts]
    qs = [p for p, q in zip(parts, isq) if q]
    fs = [p for p, q in zip(parts, isq) if not q]
    return (" ".join(qs) or None), " ".join(fs)


def _nth(text: str) -> int | None:
    """말이 가리킨 일의 번호. 뺐거나('두 번째 일 말고 첫 번째 일') 그대로라고 한 일('첫 번째는 그대로고 두 번째 …')은 건너뛴다(2026-12-07 감사)."""
    for m in _WHICH.finditer(text or ""):
        if EY.rejected_after(text, m.end()) or EY.unchanged_after(text, m.end()):
            continue
        return _ORD.get(m.group(1) or "") or int(m.group(2) or m.group(3))
    return None


def _ai_kind_items(got: list[dict], prefix: str) -> list[dict]:
    """규칙이 요소 질문 틀이 있는 유형을 하나도 못 찾은 행위만(말·협박 등 틀 없는 유형만 찾은 경우 포함) AI가 유형을 고른다(dialogue/kinds, 감사 6.2-2, 2026-12-12 사용자 결정).
    고른 유형은 plan이 질문을 고르는 데만 쓴다(값을 자동으로 읽지 않음). 판정한 글(kind_ai_from)이 바뀌면 쓰지 않는다."""
    ask = _KINDER.get()
    content = next((it["value"] for it in got if it["path"].endswith("/content") and isinstance(it.get("value"), str)), None)
    if ask is None or not content:
        return []
    spec = next((it["value"] for it in got if it["path"].endswith("/specific") and isinstance(it.get("value"), str)), "")
    text = " ".join(x for x in (content, spec) if x)
    if not plan.needs_ai_kind(text):  # 규칙이 요소 질문 틀이 있는 유형을 찾았으면 그대로
        return []
    got_kinds = ask(content)
    if not got_kinds:
        return []
    return [_it(prefix + "kind_ai", ",".join(got_kinds)), _it(prefix + "kind_ai_from", content)]


_AI_KIND_NO = re.compile(r"^(?:해당\s*(?:사항\s*)?(?:없|아니|안\s*(?:돼|됨|되|해))|그런\s*(?:거|건|것|일)\s*(?:아니|없))")


def _ap(act_id: str, key: str) -> str:
    return f"/acts/{act_id}/{key}"


def _it(path: str, value, state: str = "known") -> dict:
    return {"path": path, "value": value if state == "known" else None, "knowledge_state": state}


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
    return bool(m) and (ord(m.group(1)) - 0xAC00) % 28 == 20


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


# 행위 문장 뒤에 따로 적은 동기 문장(2027-01-01): '말을 듣지 않는다는 이유였습니다.' · '이유는 청소를 하지 않아서입니다.' · '이유: 지시 불이행'
_REASON_TAIL = re.compile(r"(?<=[.!]|\n)\s*(?:(?P<a>[^.!\n]*(?:다는|라는|란)\s*이유)(?:로\s*\S+|였\S*|이었\S*|입니다|임|이에요|예요)?|"
                          r"(?:이유|동기|경위)(?:는|[:：])\s*(?P<b>[^.!\n]+?)(?:입니다|이었\S*|였\S*|이에요|예요)?)\s*[.!]?\s*$")


def _reason_tail(clause: str) -> tuple[str, str | None]:
    """(동기 문장을 뗀 행위 글, 동기). 따로 적은 동기 문장이 없으면 (그대로, None)."""
    m = _REASON_TAIL.search(clause)
    if not m or not clause[: m.start()].strip():
        return clause, None
    return clause[: m.start()].strip(), (m.group("a") + "로") if m.group("a") else clean(m.group("b"))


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
    content = plan.val(f, "content") or ""
    kind = plan.act_kind(act)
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
        if concrete.kind(seg) or X.find_dates(seg, known_only=False) or _LATE.search(seg):
            return " ".join(parts[i:]).strip()
    return None


_DONE_ADN = re.compile(r"(?:끝난|마친|끝마친|지난|종료된|마치고 난|끝나고 난)\s*$")


def _strip_when(text: str, times: bool = True) -> str:
    """행위 문장에서 날짜(·시각) 구절을 뺀다(혐의사실 앞머리에 일시를 따로 쓰므로 두 번 쓰지 않음)."""
    k = when.head_end(text)  # 문장 속 일시('…에게 12. 2. 아침 출근길에 …')는 행위 내용이라 남긴다(2026-12-07)
    if k < len(text):
        return (_strip_when(text[:k], times) + " " + text[k:].strip()).strip(" ,")
    spans = [(h.start, h.end) for h in X.find_dates(text, known_only=False)]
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


def _act_items(clause: str) -> tuple[list[dict], str | None]:
    """처음 말한 행위 한 건에서 읽을 수 있는 사실을 모두 읽는다(대본 4.7: 이미 말한 것은 다시 묻지 않음).
    일시·장소·근무·상대방(‘후임 일병 피해자 A’)·늦은 출근의 시작·종료 시각과 동기. (값들, 연도를 물을 날짜 '12월 2일' 또는 None)"""
    items: list[dict] = []
    need_year = None
    clause, why = _reason_tail(clause)
    if why:
        items.append(_it(_ap("@", "circumstance"), why))
    w = when.parse(clause)
    yearless = [h for h in X.find_dates(clause, known_only=False) if h.value is None]
    if "year" in w.missing and yearless:
        h = yearless[0]
        mm = re.match(r"\s*(\d{1,2})\D+(\d{1,2})", h.quote)
        if mm:
            need_year = f"{int(mm.group(1))}월 {int(mm.group(2))}일"
            items += [_it(_ap("@", "date_mode"), "free_text"), _it(_ap("@", "date_text"), f"{int(mm.group(1))}. {int(mm.group(2))}.")]
            if w.time_text:
                items.append(_it(_ap("@", "time_text"), w.time_text))
    items += _facts_from_sentence("@", clause, include_specific=False)
    tardy = _LATE.search(clause)
    body = clause
    if tardy:
        t1, t2 = when._times(tardy.group("t1")), when._times(tardy.group("t2"))  # noqa: SLF001
        if t1 and t2:
            word = tardy.group("w")
            items += [_it(_ap("@", "leave_from"), t1[0]), _it(_ap("@", "leave_to"), t2[0]), _it(_ap("@", "late_arrival"), word)]
            motive = [m for m in _MOTIVE.finditer(_strip_when(clause[: tardy.start()])) if not _TIMEWORD.match(m.group(0))]
            if motive:
                items.append(_it(_ap("@", "circumstance"), motive[-1].group(0).strip()))
            items.append(_it(_ap("@", "specific"), f"{t1[0]}까지 {word}하여야 함에도 {t2[0]}경 {word}함"))
    if not any(i["path"].endswith("/circumstance") for i in items):
        mr = _REASON_IN.search(clause)  # '똑바로 하라는 이유로' — 행위 문장에 이미 말한 동기는 다시 묻지 않는다(2026-12-06)
        whole = _reason_clause(clause)
        if whole:  # '…때렸는데, 청소를 안 했다는 이유로': 행위 서술이 끝난 뒤의 마디는 통째로 동기(목적어를 떼지 않는다)
            items.append(_it(_ap("@", "circumstance"), whole))
        elif mr:
            words = mr.group(0).split()
            while len(words) > 2 and re.search(r"(?:에게|한테|을|를|에서|에|경|께|고|며)$", words[0]):
                words.pop(0)
            cut = max((k + 1 for k, w in enumerate(words[:-2]) if re.search(r"(?:에게|한테|을|를|에서|경|께)$", w)), default=0)
            items.append(_it(_ap("@", "circumstance"), " ".join(words[cut:])))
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
    if not tardy and body and not concrete.category(body):
        items.append(_it(_ap("@", "specific"), formal(_close_verb_go(body.strip().rstrip(",. ")))))
    return items, need_year


def _at_act_items(case: dict, text: str) -> list[dict]:
    """비위 당시 소속·직책(2026-12-05 사용자 점검: '인사과 행정병이었어' → 소속 '인사과', 직책 '행정병').
    '같아요'면 지금 값을 그대로 쓴다. 직책만 말하면 소속은 지금과 같다고 본다(질문이 '바뀌었다면 그때 소속·직책'을 묻기 때문)."""
    s = case["subject"]
    now = {k: plan.val(s, k) for k in ("unit", "rank", "position")}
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
        un = X.find_unit(text)
        if un:
            said["unit"] = un
        ps = X.find_position(text, 0, tuple((i, i + len(un)) for i in [text.find(un) if un else -1] if i >= 0))
        if ps:
            said["position"] = ps.group(1)
        return [_it(f"/subject/{k}_at_act", v) for k, v in said.items() if v]
    unit = X.find_unit(text)
    skip = tuple((i, i + len(unit)) for i in [text.find(unit) if unit else -1] if i >= 0)
    pm = X.find_position(text, 0, skip)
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


def _count(t: str) -> str:
    m = re.search(r"(한|두|세|네|다섯|\d+)\s*(?:번|회)", t)
    if not m:
        return clean(t)
    n = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5}.get(m.group(1)) or int(m.group(1))
    return "1회" if n == 1 else f"총 {n}회"


_FREE_SLOTS = {"acts"}


# 고쳐 말하는 표지('A가 아니라 B', '잘못 말했네요', '…로 바꿔 주세요')
_CORRECTS = re.compile(r"아니라|아니고|말고|잘못\s*(?:말|적|입력|알)|정정|바꿔|바꾸어|고쳐|수정해|변경해")


# 답하면 새 항목이 생기는 질문(‘모름’으로 채울 칸이 없다): 그 항목 종류의 칸 이름으로 가리킨다(2026-12-07)
_CREATES = {"materials": "material"}


def _slot_labels(q: plan.Question, case: dict, st: dict) -> list[str]:
    """그 질문이 채우는 칸들의 이름(domain.fields). 새 항목을 만드는 질문은 그 항목 종류의 칸 이름."""
    try:
        labs = R.field_labels([i["path"] for i in R.slot_items(q, case, st)[0]])
    except Exception:  # noqa: BLE001
        labs = []
    if not labs and q.slot in _CREATES:
        labs = [sp.label for sp in F.FIELDS.values() if sp.scope == _CREATES[q.slot]]
    return labs


_WORD2 = re.compile(r"[가-힣]{2,}")


_HEAD_JOSA = re.compile(r"(?<=[가-힣]{2})(?:으로|로|에서|에게|에|한테|께)$")


_STEM_JOSA = re.compile(r"(?<=[가-힣]{2})(?:이나|이랑|은|는|이|가|을|를|의|과|와|도|만|나|랑)$")


_LIST_START = re.compile(r"(?:^|\s)(?:1\.|①|예:|예\)|예시)")


_Q_OPEN = "‘'(「[·,"   # 낱말이 이 글자 뒤(또는 띄어 쓴 자리)에서 시작해야 낱말 첫머리다


_Q_NOUN_AFTER = "·’)("  # 낱말 바로 뒤에 오면 그 낱말은 명사다(나열·이름표·괄호 풀이)


_Q_PRED_END = re.compile(r"(?:[어아해에예세나까대래게네가지]요|죠|니다|니까)$")  # 서술어의 끝맺음(낱말 목록이 아니라 어미 꼴)


_Q_CONNECT = "고며면서게"  # 용언의 이음 어미로 끝난 낱말('적고·하며·하면·해서·하게')은 뒤 명사를 꾸미는 명사가 아니다


def _question_words(text: str) -> set[str]:
    """질문 글에서 보기 목록·예시 앞까지의 명사(조사 뗌, 두 글자 이상). 주제어가 칸 이름표에 없는 말로 질문을 가리켰는지 볼 때 쓴다.
    명사는 꼴로 가린다: 조사가 붙어 있던 낱말('군번을'), 가운뎃점·작은따옴표·괄호로 묶인 낱말('휴가·파견', '‘건의’', '(경고장)'),
    그런 명사 바로 앞에 조사 없이 띄어 쓴 낱말('핵심 자료를'의 '핵심').
    용언('알려·주세요·있나요·출력한')과 앞말에 붙은 조사·어미('…”이라고', '…)이나'), 큰따옴표 속 보기 답('“아직 없음”')은
    칸을 가리키는 말이 아니다(2026-12-07 감사: '아까 2생활관이라고 했는데'의 '이라고'가 징계번호 질문을 가리킨 것으로 읽혔다)."""
    body = _LIST_START.split(text or "", maxsplit=1)[0]
    body = re.sub(r"“[^”]*”|\(\s*예\s*[:：)][^)]*\)", " ", body)
    toks: list[tuple[str, bool, int, int]] = []  # (줄기, 명사인가, 시작, 끝)
    for m in _WORD2.finditer(body):
        before = body[m.start() - 1] if m.start() else " "
        if not (before.isspace() or before in _Q_OPEN):
            continue
        w = m.group(0)
        stem = _HEAD_JOSA.sub("", _STEM_JOSA.sub("", w))
        after = body[m.end()] if m.end() < len(body) else " "
        if _Q_PRED_END.search(stem):  # 작은따옴표 속 보기 답('‘없어요’')·물음 끝맺음('…이었나요')은 서술어다
            continue
        toks.append((stem, stem != w or before in "·‘(" or after in _Q_NOUN_AFTER, m.start(), m.end()))
    # 조사 없이 띄어 쓴 낱말이 바로 뒤 명사를 꾸미면 그 명사구의 앞 낱말이다('핵심 자료를', '담당자 의견으로', '그때 소속·직책을').
    # 끝 글자가 관형형(받침 ㄴ·ㄹ: '포함할 핵심', '같은 소속')이나 이음 어미('이름만 적고 파일은')면 용언이라 명사로 보지 않는다.
    nouns = [n for _s, n, _a, _b in toks]
    for k in range(len(toks) - 2, -1, -1):
        stem, noun, _a, end = toks[k]
        last = stem[-1]
        if (not noun and nouns[k + 1] and not body[end:toks[k + 1][2]].strip()
                and (ord(last) - 0xAC00) % 28 not in (4, 8) and last not in _Q_CONNECT):
            nouns[k] = True
    return {t[0] for t, n in zip(toks, nouns, strict=True) if n}


# 되묻기('…인가요?')에 대한 짧은 동의. 부정('아니요')은 _short_no로 먼저 가른다.
_AGREE = re.compile(r"^(?:네|넵|넹|예|응|어|ㅇㅇ|ㅇㅋ)(?:$|[\s,.!~]|요$)|^(?:맞아|맞습|맞음|맞는|그래|그렇|좋아|좋습|오케이|넣어)")


_AGREE_MAX = 15
