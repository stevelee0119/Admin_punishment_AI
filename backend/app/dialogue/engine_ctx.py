"""턴 문맥: 이번 턴에 쓰는 AI 도구(ContextVar)·화면에 보인 추천 목록.

대화 엔진(engine.py)을 나눈 조각(2026-12-15 구조 정리, 동작 변경 없음). engine이 이 이름들을 그대로 다시 내보낸다.
"""
from __future__ import annotations

import re
from ..inference import extract as X
from ..services import cases as case_svc
from . import concrete, late, plan, when  # noqa: F401
from . import intent as I
from . import structure as SU
import contextvars as _cv


# 이번 턴에 쓸 구조 해석기(실제 AI 모델이 있을 때만 handle이 넣는다)
_STRUCTURER: "_cv.ContextVar[SU.Asker | None]" = _cv.ContextVar("structurer", default=None)


_POLISHER: "_cv.ContextVar" = _cv.ContextVar("polisher", default=None)  # 혐의사실 문장 다듬기(dialogue/polish)


_LOCATOR: "_cv.ContextVar" = _cv.ContextVar("locator", default=None)  # 행위 장소 고르기(dialogue/where, 2026-12-27)
_KINDER: "_cv.ContextVar" = _cv.ContextVar("kinder", default=None)  # 비위 유형 판정 보조(dialogue/kinds, 감사 6.2-2)


_CHANGER: "_cv.ContextVar" = _cv.ContextVar("changer", default=None)  # 4단계 달라진 점 AI 해석(dialogue/change)


# 다듬기를 별도 요청으로 미루는가(화면: '정리하고 있어요' 알림 → /polish 요청 → 결과·단계 정리, 2026-12-11 사용자 요청)
_POLISH_LATER: "_cv.ContextVar" = _cv.ContextVar("polish_later", default=False)


_RECOMMENDER: "_cv.ContextVar" = _cv.ContextVar("recommender", default=None)  # 의무 조항·건명 AI 추천(dialogue/recommend)


_DB: "_cv.ContextVar" = _cv.ContextVar("db", default=None)  # 이번 턴의 DB(보인 추천 목록을 읽는 곳에서 씀)


# ---------- 보인 추천 목록(2026-12-11): AI 추천은 부를 때마다 다를 수 있어, 화면에 보인 목록을 저장해 번호 고르기에 쓴다 ----------
_REC_WIDGET = "recommend"


def _rec_sig(*parts) -> str:
    import hashlib  # noqa: PLC0415
    return hashlib.sha1("\x1f".join(str(p or "") for p in parts).encode()).hexdigest()


def _rec_shown(db, case_id: str, act_id: str, kind: str, sig: str) -> list[dict] | None:
    d = case_svc.get_drafts(db, case_id, 2).get(_REC_WIDGET)
    got = ((d or {}).get("content") or {}).get(act_id, {}).get(kind) if d else None
    return got["recs"] if got and got.get("sig") == sig else None


def _rec_keep(db, case_id: str, act_id: str, kind: str, sig: str, recs: list[dict]) -> None:
    d = case_svc.get_drafts(db, case_id, 2).get(_REC_WIDGET)
    cont = dict((d or {}).get("content") or {})
    cont[act_id] = {**cont.get(act_id, {}), kind: {"sig": sig, "recs": recs}}
    case_svc.save_draft(db, case_id, 2, _REC_WIDGET, cont)


# ── 2단계 추천 미리 계산·기다림 화면(2026-12-14 사용자 요청) ─────────────────────────────────────────
_RECOMMEND_LATER: "_cv.ContextVar" = _cv.ContextVar("recommend_later", default=False)


def _act_label(case, act_id: str) -> str:
    """'첫 번째 일(12. 3. 14:00경 행정반)' — 기다림 화면에 지금 추천하는 일을 밝힌다(일이 하나면 '이 일')."""
    acts = sorted(case.get("acts", []), key=lambda x: x.get("position") or 0)
    a = _act(case, act_id)
    if not a:
        return "이 일"
    f = a["fields"]
    from ..services import allegation as AL_  # noqa: PLC0415
    when, _end = AL_._when_phrase(f)  # noqa: SLF001
    bits = " ".join(x for x in ("" if when.startswith("일시불상") else when, plan.val(f, "location") or "") if x)
    if len(acts) == 1:
        return f"이 일({bits})" if bits else "이 일"
    n = next((i for i, x in enumerate(acts, 1) if x["id"] == act_id), 1)
    ordn = _ORD_KO.get(n, f"{n}번째")
    return f"{ordn} 일({bits})" if bits else f"{ordn} 일"


def _structured(text: str) -> "list[SU.Part] | None":
    """행위 답을 AI가 나누고 끝맺은 조각들. 단순한 말(SU.simple)·AI 없음·검사 실패는 None."""
    ask = _STRUCTURER.get()
    if ask is None or SU.simple(text):
        return None
    raw = ask(text)
    review = SU.hint(text, raw)
    if review:
        # 날짜 역할이 문장 꼴과 맞지 않으면(2026-12-14): ① AI가 낸 행위 수·끝맺음은 두고 행위 시작 날짜만 꼴로 다시 고르고,
        # ② 그래도 안 되면 까닭과 꼴을 알려 한 번 다시 묻고, ③ 그래도 맞지 않으면 규칙 결과(apply가 None)
        fixed = SU.reconcile(text, raw)
        if fixed:
            return SU.apply(text, fixed)
        try:
            raw = ask(text, review)
        except TypeError:  # 검토 글을 받지 않는 구조 해석기(시험용 가짜 등)
            return None
        raw = SU.reconcile(text, raw) or raw if SU.hint(text, raw) else raw
    return SU.apply(text, raw)


def _act_clauses(text: str) -> "list[tuple[str, list | None]]":
    """행위 답을 나눈 조각과 조각마다의 날짜 역할(AI가 정하지 않았으면 None).
    AI는 날짜에서만 자를 수 있다. 날짜로 나뉘지 않는 말을 규칙이 이음말로 나눴는데 AI가 한 조각으로 돌려주면 규칙의 나눔을 살린다
    (2026-12-08 외부 검토: 날짜 하나에 두 행위를 말하면 AI 결과가 규칙 분할을 덮어씀). 끝맺음은 AI가 다듬은 글에서 그대로 따른다.
    뒤 조각에 날짜가 있으면 그 날짜의 역할을 AI가 정한 것이므로 AI가 본 한 조각을 둔다."""
    rule = _split_acts(text) or [text]
    parts = _structured(text)
    if not parts:
        return [(c, None) for c in rule]
    if len(parts) == 1 and len(rule) > 1 and len(_split_by_dates(text)) == 1:
        sub = _split_conj(parts[0].text)
        if len(sub) == len(rule) and not any(X.find_dates(c, known_only=False) for c in sub[1:]):
            return [(sub[0], list(parts[0].roles)), *[(c, None) for c in sub[1:]]]
    return [(p.text, list(p.roles)) for p in parts]


def _says_act(text: str) -> bool | None:
    """행위 질문에서 이 말이 비위사실을 말한 것인가(2026-12-07 'AI 적극 활용').
    겉모양이 뚜렷이 단순한 지난 일 서술은 규칙으로 '그렇다', 그 밖은 구조 해석 AI의 판단. AI가 없거나 읽지 못했으면 None(예전 길)."""
    ask = _STRUCTURER.get()
    if ask is None or not text.strip():
        return None
    if SU.simple(text):
        return None if I.likely_question(text) else True
    return SU.is_act(ask(text))


def _split_by_dates(text: str) -> list[str]:
    """날짜를 기준으로 여러 일을 나눈다(2026-12-05 사용자 점검: '12. 1. …하지 않고, 12. 3.에는 …했어').
    두 번째 이후 날짜 앞에 실제 내용(한글 4자 이상)이 있고 문장 속 일시(when.inner_date)가 아닐 때만 나눈다.
    '12월 1일과 12월 3일에 두 번 …'처럼 날짜만 나열한 경우는 같은 일을 여러 번 한 것으로 보고 나누지 않는다."""
    hits = X.find_dates(text, known_only=False)
    cuts = []
    for prev, h in zip(hits, hits[1:]):
        if when.has_content(text[prev.end:h.start]) and not when.inner_date(text, prev.end, h.start, h.end, prev.quote):
            cuts.append(h.start)
    if not cuts:
        return [text]
    bounds = [0, *cuts, len(text)]
    return [text[a:b].strip(" ,.") for a, b in zip(bounds, bounds[1:]) if text[a:b].strip(" ,.")]


def _split_acts(text: str) -> list[str]:
    """여러 일을 나눈다. 날짜가 둘 이상이면 날짜로만 나누고, 한 날짜 안의 '…하고 …했다'는 이어진 한 가지 일로 둔다
    (2026-12-05 사용자 점검: '11. 13. 오후에 후임병에게 업무를 하도록 하고 몰래 생활관에 가서 게임을 했고, 11. 15. …'은 두 가지 일).
    날짜로 나뉘지 않으면 이음말(…했고, 그리고)로 나눈다."""
    segs = _split_by_dates(text)
    if len(segs) > 1:
        for i in range(len(segs) - 1):
            # '…훔쳤고 이 사실이 | 11. 25. 신고로 드러났다' — 끝난 마디 뒤에 남은 주어는 다음 일의 주어다(2026-12-12)
            m = _TAIL_SUBJECT.search(segs[i])
            d = _DT_PHRASE.match(segs[i + 1])
            if m and d:
                segs[i], tail = segs[i][: m.start(1)].rstrip(" ,"), m.group(1)
                segs[i + 1] = segs[i + 1][: d.end()].rstrip() + " " + tail + " " + segs[i + 1][d.end():].lstrip()
        return [_comma_conj(seg) for seg in segs]
    return _split_conj(text)


_TAIL_SUBJECT = re.compile(r"(?:[았었였했갔왔쳤겼렸졌됐]고|,)\s+((?:[가-힣]+\s+){0,2}[가-힣]*[^에서로\s](?:이|가|은|는))\s*$")


_CONJ_END = r"(?<=했고|였고|었고|았고|하고|웠고|졌고|렸고|쳤고|겼고|켰고|냈고|섰고|갔고|봤고|줬고|됐고|찼고)"


def _comma_conj(seg: str) -> str:
    """한 날짜 안에서 이어진 동작('…하도록 하고 몰래 …')은 한 문장으로 두되, 이음 '-고' 뒤에 쉼표를 넣어 읽기 쉽게 한다.
    '…라고 말하고 …'처럼 말과 함께 한 동작은 쉼표를 넣지 않는다."""
    return re.sub(_CONJ_END + r"(?<!라고 말하고)(?<!다고 말하고)\s+(?!,)", ", ", seg)


def _split_conj(text: str) -> list[str]:
    text = re.sub(r"(라고|하고|다고)\s+(말하고|하고)\s+", lambda m: f"{m.group(1)} {m.group(2)}\u2060", text)  # '…라고 말하고 몸을 만졌어요'는 한 가지 일(나누지 않음)
    parts = re.split(r"(?<=했고|였고|었고|았고|하고|웠고|졌고|렸고|쳤고|겼고|켰고|냈고|섰고|갔고|봤고|줬고|됐고|찼고)\s*,?\s+|\s*,\s*(?:그리고|또)\s+|\s+그리고\s+", text.strip())
    return [p.replace("\u2060", " ") for p in (x.strip(" ,.") for x in parts) if len(p) >= 4]


_QUOTED = re.compile(r"[“\"‘'][^”\"’']*[”\"’']")


_ORD_KO = {1: "첫 번째", 2: "두 번째", 3: "세 번째", 4: "네 번째", 5: "다섯 번째"}


def _act(case: dict, act_id: str | None) -> dict | None:
    return next((a for a in case["acts"] if a["id"] == act_id), None)


_DT_PHRASE = re.compile(r"(?:\d{2,4}\s*[년.]\s*)?\d{1,2}\s*[월.]\s*\d{1,2}\s*일?\.?\s*(?:,\s*\d{1,2}\s*일)*\s*(?:에는|에)?|"
                        r"(?:오전|오후|새벽|아침|낮|저녁|밤)?\s*\d{1,2}\s*시\s*(?:\d{1,2}\s*분|반)?\s*(?:쯤|경|께|부터|까지)?\s*(?:에는|에)?|\d{1,2}:\d{2}")
