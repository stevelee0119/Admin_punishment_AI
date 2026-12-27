"""4단계 '달라진 점' 읽기: 말한 내용을 혐의사실에서 찾아 고칠 항목으로 만든다(규칙 읽기, AI 읽기와의 대조, 되묻는 말)."""
from __future__ import annotations

import re

from . import cells as CL, change as CG, copy as C, revise as RV, shape as SH, when
from .engine_ctx import _CHANGER, _ORD_KO
from .engine_text import _it, _stem_past
from .read_act import _count, _when_items
from .read_base import _CORRECTS, _ap, _eul, _eun, _iga, _nth, _short
from .read_act import _TIMES
from . import change_check
from . import polarity
from . import revise_acts
from . import revise_text
from . import revise_values
from . import revise_words
from ..domain import util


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
            body = " ".join(x for x in (CL.val(a["fields"], "content"), CL.val(a["fields"], "specific")) if x)
            return sum(1 for w in words if len(w) >= 2 and w in body)
        best = max((score(a) for a in acts), default=0)
        acts = [a for a in acts if best and score(a) == best]
    if len(acts) != 1 or CL.val(acts[0]["fields"], "location") == new:
        return []
    return [_it(_ap(acts[0]["id"], "location"), new)]


_MONEY = re.compile(r"\d[\d,]*\s*(?:만|천|백)?\s*원")
_AMOUNT_TOPIC = re.compile(r"도박|베팅|토토|금품|현금|돈|빌(?=[려린리])|받(?=[은았])|횡령|유용|사기|절도|훔")


def _amount_change(case: dict, text: str, n: int | None) -> list[dict]:
    """'도박을 한 액수가 50만원이었어' — 옛 값을 말하지 않고 새 금액만 말한 경우(2026-12-05 사용자 점검).
    말 속의 낱말(도박·현금 등)이 들어 있는 행위 하나를 찾아, 그 문장에 금액이 하나 있으면 바꾸고 없으면 그 낱말 앞에
    '50만원 상당의 '를 넣는다. 맞는 행위가 하나가 아니면 바꾸지 않는다(짐작하지 않음)."""
    m = _MONEY.search(text)
    if not m or len(_MONEY.findall(text)) != 1 or revise_values._PART_OF.search(text[:m.start()]):  # '받은 돈 중에 20만원은' = 일부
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
    acts = [a for a in case["acts"] if revise_acts.sentence_of(case, a)]
    if len(acts) == 1:
        return revise_acts.sentence_of(case, acts[0])
    return "\n".join(f"{_ORD_KO.get(a['position'], str(a['position']) + ' 번째')} 일: {revise_acts.sentence_of(case, a)}" for a in acts)


def _listed_date_items(case: dict, own: str, text: str, n: int | None, st: dict, flags: list[str], strict: bool) -> list[dict]:
    """달라진 점에서 한 일의 날짜를 여럿 말한 꼴 → 그 일의 기간(첫 날~끝 날)·횟수. 시각이 적혀 있던 일은 나머지 때의 시각을 묻는다.
    strict: 새 값 쪽(‘…이 아니라’ 뒤)에 날짜를 늘어놓은 말만(‘부터·까지’ 기간 정정은 해석기가 읽는다)."""
    target = next((a for a in case["acts"] if a["position"] == (n or 1)), None)
    if not target:
        return []
    prev_d = CL.val(target["fields"], "date_exact") or CL.val(target["fields"], "date_start")
    src = own
    if strict:
        sp = revise_text._split_contrast(own)  # noqa: SLF001 — 'A가 아니라 B'·'A라고 했는데 B'·'A에서 B로 정정'의 B쪽만
        src = sp[1] if sp else own
        if re.search(r"부터|까지|~", src):
            return []
    w = when.parse(src, prev_year=int(prev_d[:4]) if prev_d else None)
    if len(w.dates) < 2:
        return []
    out = [i for i in _when_items(target["id"], w) if not i["path"].endswith("time_text")]
    cnts = list(_TIMES.finditer(text))  # '한 번이 아니라 세 번' → 마지막 것
    out.append(_it(_ap(target["id"], "count_text"), _count(cnts[-1].group(0)) if cnts else f"총 {len(w.dates)}회"))
    if CL.val(target["fields"], "time_text"):
        flags.append("more_times")
        st["more_times_act"] = target["id"]
    return out


def _forget_change(st: dict) -> None:
    """'달라진 점'을 다 받았다: 다시 읽으려고 둔 말과 되물은 표시를 지운다."""
    st.pop("change_text", None)
    st.pop("change_retry", None)


def _changed(st: dict, items: list[dict]) -> tuple[list[dict], None]:
    """'변경 있음'과 함께 반영한다."""
    _forget_change(st)
    return [_it("/case/allegation_change", "changed")] + items, None


def _unchanged(st: dict) -> tuple[list[dict], None]:
    _forget_change(st)
    return [_it("/case/allegation_change", "none")], None


def _change_on_hold(text: str, st: dict) -> str | None:
    """AI가 없을 때의 대체 경로: 보류·미확인을 꼴로 가른다(AI가 있으면 AI 판단 종류 '보류'·'확인중'으로). 돌려줌: 저장하지 않고 할 말."""
    if SH.intends(text) and _LATER_DO.search(text) and not _CORRECTS.search(text) and not re.search(r"\d", text):
        st.pop("change_text", None)  # '오늘 당직이라 이따 마저 할게요': 나중에 하겠다는 말 — 저장하지 않고 기다린다
        return C.HOLD
    if _unconfirmed_change(text):  # 'A였는지 B였는지 확실치 않대요'·'…일지도 몰라요'·'확인 중': 확인되지 않은 것은 고치지 않는다
        st.pop("change_text", None)
        return C.CHANGE_UNCONFIRMED.format(said=_short(text))
    return None


def _ai_reads_change(case: dict, text: str, n: int | None, st: dict, rv, listed: list[dict]) -> tuple[list[dict], str | None] | None:
    """AI가 먼저 읽는다(규칙 결과는 대조 후보). 규칙이 말 속 값을 모두 쓴 결과가 있으면 그것이 우선이고,
    규칙이 못 읽었거나 일부만 읽은 말은 AI의 검증된 결과·판단 종류로 응답한다."""
    cand = listed or _added_phrase(case, text, n) or rv.items or _verb_change(case, text, n)
    covered = bool(cand) and _rule_covers(case, text, cand, n)
    if covered and _ai_disagrees(case, text, n, st, cand):
        covered = False  # 규칙이 읽은 칸과 AI가 가리킨 구절의 칸이 다르다: 규칙 결과를 그대로 쓰지 않고 AI 경로로 그 말에 맞게 응답
    return _change_ai_first(case, text, n, st, covered, partial=bool(cand) and not covered)


def _rule_change(case: dict, text: str, own: str, n: int | None, st: dict, rv, listed: list[dict], ai_on: bool) -> tuple[list[dict], str | None] | None:
    """규칙이 읽은 달라진 점. 읽은 것이 없으면 None."""
    if listed:
        return _changed(st, listed)
    added = _added_phrase(case, text, n)  # 'A 말고 B도 …'는 바꾸는 말이 아니라 더한 말(칸 읽기보다 먼저, 2026-12-13 실측)
    if added:
        return _changed(st, added)
    if rv.items:
        if ai_on and not _rule_covers(case, text, rv.items, n):
            # AI가 읽고도 고칠 곳을 정하지 못했고 규칙은 말 속 값을 다 쓰지 못했다: 일부만 저장하지 않고 읽은 것과 남은 값을 짚어 묻는다
            # (AI가 없으면 예전처럼 규칙 결과 — AI가 있을 때가 없을 때보다 나빠지지 않게)
            st.pop("_change_ai_done", None)
            st["change_text"] = text
            return [], _partial_reply(case, text, rv.items, n)
        return _changed(st, _with_sentence(case, rv.items))
    extra = _verb_change(case, text, n)  # 바뀐 행위 동사('때린 게 아니라 밀친 거였대요', 2026-12-13 실측)
    if extra:
        return _changed(st, extra)
    if rv.same:
        st["after"], st["change_note"] = "change_note", C.CHANGE_SAME
        return _unchanged(st)
    if not rv.said and not when.parse(own).dates and _NO_CHANGE.search(text):
        return _unchanged(st)
    return None


def _safety_net(case: dict, text: str, own: str, n: int | None, st: dict, flags: list[str]) -> list[dict]:
    """해석기가 읽지 못한 꼴: 예전 규칙(‘…한 장소가 ○○였대’, 낱말 앞 금액 넣기, 여러 날짜 → 기간·횟수)."""
    old = [] if change_check._DROP.search(text) else (_place_change(case, text, n) or _amount_change(case, text, n))  # 빼 달라는 말에 값을 넣지 않는다
    return old + _listed_date_items(case, own, text, n, st, flags, strict=False)


def _change_items(case: dict, text: str, st: dict, flags: list[str]) -> tuple[list[dict], str | None]:
    """4단계 '달라진 점'(2026-12-06 사용자 요청): 달라진 내용을 혐의사실(행위 칸·문장)에서 찾아 고친다(`revise.read`).
    - 읽어서 고칠 것이 있으면 '변경 있음'과 함께 반영한다.
    - 어느 일인지 가릴 수 없으면 번호를 묻고(말은 기억해 두었다가 번호만 답해도 다시 읽는다), 어느 값인지 가릴 수 없거나
      달라졌다고만 하면 지금 혐의사실 문장을 보여 주고 어디가 어떻게 달라졌는지 묻는다(저장하지 않음).
      두 번째에도 읽지 못하면 '변경 있음'만 적고 문장은 그대로 둔다고 알린다(같은 질문을 되풀이하지 않음).
    - 말한 새 값이 이미 혐의사실에 적힌 값이면 고치지 않고 알린다."""
    n = _nth(text)
    text = revise_values.sino_digits(text)  # '칠십만 원' → '70만 원'(규칙이 금액으로 읽게)
    ai_on = _CHANGER.get() is not None
    if not ai_on and (wait := _change_on_hold(text, st)):
        return [], wait
    rv = RV.read(case, text, n)
    # 다른 칸의 날짜를 말한 문장('…신청일을 12월 3일로 고쳐 주세요')은 행위 날짜 규칙에 쓰지 않는다
    own = " ".join(x for x in SH.sentences(text) if not revise_words.OTHER_DT.search(x)) or ("" if revise_words.OTHER_DT.search(text) else text)
    prev = st.get("change_text")
    if not rv.said and n is not None and prev:   # '두 번째 일이에요': 앞서 어느 일인지 물은 말을 그 번호로 다시 읽는다
        rv = RV.read(case, prev, n)
    # 새 값 쪽(‘…이 아니라’ 뒤)에 날짜를 여럿 늘어놓은 말('한 번이 아니라 11월 3일, 7일, 10일 세 번')은 한 값의 정정이 아니라
    # 여러 차례로 바뀐 것: 기간·횟수로 적는다(해석기가 횟수만 바꾸고 끝내지 않게, 2026-12-07)
    listed = _listed_date_items(case, own, text, n, st, flags, strict=True)
    simple = len(text.strip()) <= 15 and not re.search(r"\d", text) and bool(_NO_CHANGE.search(text))  # '없어요'·'그대로예요'
    if ai_on and not simple:
        res = _ai_reads_change(case, text, n, st, rv, listed)
        if res is not None:
            return res
        st["_change_ai_done"] = 1
    res = _rule_change(case, text, own, n, st, rv, listed, ai_on)
    if res is not None:
        return res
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
    old = _safety_net(case, text, own, n, st, flags) if not rv.ask else []
    if old:
        return _changed(st, old)
    if ai is not None:  # 규칙이 못 읽은 말: AI의 그 말에 맞는 응답(2026-12-13 사용자 지시)
        return ai
    if st.get("change_retry"):
        st["after"], st["change_note"] = "change_note", C.CHANGE_KEPT
        return _changed(st, [])
    st["change_retry"] = 1
    st.pop("change_text", None)
    return [], _unread_reply(case, text, n)


def _ai_disagrees(case: dict, text: str, n: int | None, st: dict, cand: list[dict]) -> bool:
    """AI가 '고침'으로 읽고 가리킨 구절(검증에 걸려도)이 든 칸과 규칙이 바꾼 칸이 하나도 겹치지 않는다
    ('동기한테 보고하지 마라고 시켰답니다': 규칙은 칸 이름 '동기'로 읽어 동기 칸을, AI는 행위 내용을 가리킴).
    AI가 읽은 결과는 그 말의 처리에 다시 쓴다(같은 말을 두 번 묻지 않음)."""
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
               if o and util.squash(o) in util.squash(change_check._val(a["fields"], k))}  # noqa: SLF001
    rule_keys = {it["path"].rsplit("/", 1)[-1] for it in cand if it.get("path", "").startswith("/acts/")}
    rule_keys -= {"specific", "title", "act_sentence"}
    return bool(ai_keys) and bool(rule_keys) and not (ai_keys & rule_keys)


def _change_ai_first(case: dict, text: str, n: int | None, st: dict, covered: bool, partial: bool) -> tuple[list[dict], str | None] | None:
    """AI가 먼저 읽은 '달라진 점'의 처리. None이면 규칙 경로로(규칙 결과가 말 속 값을 모두 쓴 경우 포함).
    AI 판단 종류: 고침(검증 통과분 반영) · 없음 · 확인중(고치지 않음) · 보류(기다림) · 모름 · 새행위·불명(그 말에 맞는 물음)."""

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
        if r.kind == "확인중" or change_check.unsure_said(text):  # 확인 전·가능성뿐인 말은 규칙이 값을 읽었어도 사실로 적지 않는다(사실 보호 검사)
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
    rec = " ".join(str(CL.val(a["fields"], k) or "") for a in acts for k in a["fields"])
    got = " ".join(str(i.get("value") or "") for i in items)
    left = [t.raw for kind in ("time", "amount", "count") for t in revise_values.tokens(text, kind)
            if not t.weak and not any(x.canon == t.canon for x in revise_values.tokens(got + " " + rec, kind))]
    head = f"{', '.join(read)}(으)로 읽었지만 " if read else ""
    return C.CHANGE_PARTIAL.format(said=_short(text), read=head, left="’, ‘".join(left) or "나머지")


def _left_values(case: dict, text: str, items: list[dict], n: int | None) -> list[str]:
    """말 속 값(시각·금액·횟수) 가운데 반영한 값에도, 지금 기록에도 없는 것(오후로 읽은 시각도 같은 값으로 본다)."""
    acts = [a for a in case["acts"] if n is None or a["position"] == n] or case["acts"]
    blob = " ".join(str(CL.val(a["fields"], k) or "") for a in acts for k in a["fields"]) + " " + " ".join(
        str(i.get("value") or "") for i in items)
    out = []
    for kind in ("time", "amount", "count"):
        have = {x.canon for x in revise_values.tokens(blob, kind)}
        for t in revise_values.tokens(text, kind):
            if t.weak or t.canon in have or (kind == "time" and (revise_values._pm(t.canon) in have or str(t.canon) in blob)):  # noqa: SLF001
                continue
            out.append(t.raw)
    return out


def _rule_covers(case: dict, text: str, items: list[dict], n: int | None) -> bool:
    """규칙이 읽은 결과가 말 속 값(시각·금액·횟수)을 모두 썼는가. 쓰지 않은 값이 지금 기록에도 없으면(옛 값도 아님) False."""
    acts = [a for a in case["acts"] if n is None or a["position"] == n] or case["acts"]
    rec = " ".join(str(CL.val(a["fields"], k) or "") for a in acts for k in a["fields"])
    got = " ".join(str(i.get("value") or "") for i in items)
    for kind in ("time", "amount", "count"):
        for t in revise_values.tokens(text, kind):
            if t.weak:
                continue
            seen_in = lambda blob: any(x.canon in (t.canon, revise_values._pm(t.canon) if kind == "time" else t.canon)  # noqa: E731, SLF001
                                       for x in revise_values.tokens(blob, kind)) or (kind == "time" and str(t.canon) in blob)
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
            v = CL.val(a["fields"], key)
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
        old = CL.val(act["fields"], key) if act else None
        new = it.get("value")
        if not act or not old or not isinstance(new, str) or old == new:
            continue
        for k in ("content", "specific", "act_sentence"):
            path = _ap(aid, k)
            v = next((x["value"] for x in out if x["path"] == path), None) or CL.val(act["fields"], k) or ""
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
    고쳐 말하는 말('아니라·말고·빼')이 있으면 아니다. 달라진 점 자체를 모른다는 말('아직 모르겠어요')은 여기 들지 않는다(예전처럼 '모름')."""
    return bool((_UNCONFIRMED.search(text) or _CHECKING.search(text) or any(SH.conjecture(c) for c in SH.clauses(text) or [text]))
                and not _CORRECTS.search(text))


def _change_by_ai(case: dict, text: str, n: int | None, st: dict) -> tuple[list[dict], str | None] | None:
    """AI가 읽은 '달라진 점'(dialogue/change). AI가 없거나 호출이 실패하거나 질문이면 None(예전 규칙 응답).
    검증한 구절만 고치고, 고치지 못하면 그 말에 맞게 응답한다(같은 문구로 되묻지 않음)."""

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
    return polarity.neg(text) or bool(_UNCHANGED_SAID.search(text or ""))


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
    return [a for a in acts if any(needle in (CL.val(a["fields"], k) or "") for k in _ACT_TEXT_KEYS)]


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
    return [_it(_ap(a["id"], k), (CL.val(a["fields"], k) or "").replace(old_p, new_p))
            for k in _ACT_TEXT_KEYS if old_p in (CL.val(a["fields"], k) or "")]


def _added_phrase(case: dict, text: str, n: int | None) -> list[dict]:
    """'피해자 A 말고 피해자 B도 같이 맞았대요' → 행위 기록의 '피해자 A(후임 일병)' 뒤에 ' 및 피해자 B'(옛 값이 적힌 일이 하나일 때만)."""
    m = _ADD_NB.search(revise_words._LEAD.sub("", text.strip()))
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
        v = CL.val(a["fields"], k) or ""
        i = v.find(old)
        if i < 0 or new in v:
            continue
        end = i + len(old)
        if v[end:end + 1] == "(" and ")" in v[end:]:  # '피해자 A(후임 일병)'의 괄호까지
            end = v.index(")", end) + 1
        out.append(_it(_ap(a["id"], k), v[:end] + " 및 " + new + v[end:]))
    return out
