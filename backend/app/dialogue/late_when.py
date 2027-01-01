"""5~10단계 일시 읽기와 출석통지서 도달 기한 안내."""
from __future__ import annotations

import re
from datetime import datetime

from ..domain.casefields import case_value
from ..rules import deadlines as DL
from . import copy as C, when
from .engine_text import _DT_PHRASE, clean


_YEAR = re.compile(r"(?<!\d)(\d{4})(?!\d)|(?<!\d)(\d{2})\s*년")
_HHMM = re.compile(r"(\d{2}):(\d{2})")
_SAME = re.compile(r"같이|함께|동시에|한꺼번에|같은\s*(?:날|때|시간|시각)|위와\s*같|앞과\s*같|똑같|마찬가지|그때")


_YEAR_ONLY = re.compile(r"(?<!\d)(20\d{2})(?!\d)(?!\s*(?:호|층|번|동|명|원|차|회|기|대|중|연))|(?<!\d)(\d{2})\s*년")


def dt_parts(text: str) -> dict:
    """말에서 연도·월일·시각을 따로 읽는다(빠진 것은 None). 연도는 짐작하지 않는다.
    예: '12. 3. 14:00' → {y: None, md: '12-03', hm: '14:00'}, '2026' → {y: 2026, md: None, hm: None}."""
    w = when.parse(text)
    y = md = None
    if w.dates:
        y, md = int(w.dates[0][:4]), w.dates[0][5:]
    else:
        ym = _YEAR_ONLY.search(text)
        if ym:
            y = int(ym.group(1)) if ym.group(1) else 2000 + int(ym.group(2))
        w0 = when.parse(text, prev_year=2000)
        if w0.dates:
            md = w0.dates[0][5:]
    tt = (when.parse(text, prev_year=2000).time_text if md else when.parse("2000년 1월 1일 " + text).time_text) or ""
    m = _HHMM.search(tt)
    return {"y": y, "md": md, "hm": f"{m.group(1)}:{m.group(2)}" if m else None}


def _canon(p: dict) -> str:
    """합친 부분을 다시 읽을 수 있는 글로(되묻기 상태에 남김)."""
    out = []
    if p.get("y"):
        out.append(f"{p['y']}년")
    if p.get("md"):
        mm, dd = p["md"].split("-")
        out.append(f"{int(mm)}월 {int(dd)}일")
    if p.get("hm"):
        out.append(p["hm"])
    return " ".join(out)


def _finish_dt(slot: str, p: dict, st: dict, need_time: bool, extra, src: str) -> tuple[str | None, str | None, str]:
    """읽은 부분으로 값을 만들고, 빠진 부분만 되묻는다(되묻기 상태에 지금까지 들은 부분을 남긴다)."""
    canon = _canon(p)
    if not p.get("md") or not p.get("y"):
        ask = "date" if p.get("y") and not p.get("md") else "year"
        st["pending"] = {"need": "dt_year", "ask": ask, "slot": slot, "text": canon, "extra": extra}
        return None, C.ASK[ask], src
    d = f"{p['y']:04d}-{p['md']}"
    if not need_time:
        return d, None, src
    if not p.get("hm"):
        st["pending"] = {"need": "dt_time", "slot": slot, "text": canon, "date": d, "extra": extra}
        return None, C.ASK["time"], src
    return f"{d} {p['hm']}", None, src


def _resolve_dt(slot: str, text: str, st: dict, need_time: bool) -> tuple[str | None, str | None, str]:
    """반환: (값 또는 None, 되물을 질문 또는 None, 날짜를 읽은 원문). 연도·시간이 빠지면 pending에 남기고 묻는다.
    되묻는 중이면 앞서 들은 부분에 새 답을 합친다: 빠진 부분은 채우고, 겹치는 부분은 새로 말한 값으로 바꾼다
    (사용자 요청 2026-12-05: '12. 3. 14:00' → '2026'이면 2026-12-03 14:00)."""
    pend = st.get("pending") or {}
    extra = st.get("_extra") or pend.get("extra")
    if pend.get("slot") == slot and pend.get("need") in ("dt_year", "dt_time"):
        old = dt_parts(pend.get("text") or "")
        if pend.get("date"):
            old["y"], old["md"] = old["y"] or int(pend["date"][:4]), old["md"] or pend["date"][5:]
        new = dt_parts(text)
        if pend["need"] == "dt_year" and not new["y"] and when.bare_year(text):  # 연도만 답한 '26'(2026-12-11 사용자 점검)
            new["y"] = when.bare_year(text)
        if not any(new.values()):  # 다시 묻는다(되물음 상태는 그대로 둔다)
            ask = "time" if pend["need"] == "dt_time" else pend.get("ask") or "year"
            return None, C.ASK[ask], pend.get("text") or text
        merged = {k: new[k] or old[k] for k in old}
        st.pop("pending", None)
        return _finish_dt(slot, merged, st, need_time, extra, pend.get("text") or text)
    w = when.parse(text)
    if "year" in w.missing or (not w.dates and any(dt_parts(text).values())):
        return _finish_dt(slot, dt_parts(text), st, need_time, extra, text)
    if not w.dates:
        return None, None, text
    return _finish_dt(slot, dt_parts(text), st, need_time, extra, text)


def _without_dt(text: str) -> str:
    t = re.sub(r"(?<!\d)\d{1,2}\s*:\s*\d{2}(?:\s*경)?", " ", text)  # '12. 3. 14:00'의 시각을 먼저 뗀다
    t = re.sub(r"(?<!\d)\d{4}-\d{1,2}-\d{1,2}(?!\d)", " ", t)  # '2026-12-15 14시 본부 회의실'(2026-12-06)
    t = _DT_PHRASE.sub(" ", t)
    t = re.sub(r"(?<!\d)\d{4}\s*년\s*", " ", t)
    return clean(re.sub(r"\s+", " ", t).strip(" ,.")).strip(" ,")


# 일시를 뗀 자리에 남는 이음 끝('2시고 장소는 …'의 '고')과 칸 이름('장소는')은 장소 값이 아니다(2026-12-25)
_LEAD_JOIN = re.compile(r"^\s*(?:이고요?|고요?|이며|며|인데요?|이구요|구요)[,\s]+")
_TRAIL_JOIN = re.compile(r"(?<=[가-힣])(?:이고요?|이며|인데요?|이구요)[,\s]*$")  # '본관 소회의실이고 (12월 15일 14시)'
_PLACE_TOPIC = re.compile(r"^\s*(?:장소|곳)(?:은|는|이|가|도)?[,\s]+(?=\S)")


def _after_dt(text: str) -> str:
    """일시를 뗀 나머지에서 이음 끝 찌꺼기와 '장소는'을 뗀 글."""
    return _TRAIL_JOIN.sub("", _PLACE_TOPIC.sub("", _LEAD_JOIN.sub("", _without_dt(text))))


# 문장이 끝난 뒤 남은 한 글자('대대 회의실이요. 아' — 뒤의 시각을 뗀 나머지)는 장소 이름이 아니다(2027-01-01)
_LEFT_SYLLABLE = re.compile(r"(?<=[요다])[.!?~]+\s+[가-힣]?[\s.,!?~]*$")


def _place(t: str) -> str | None:
    t = _LEFT_SYLLABLE.sub("", t or "")
    t = clean((t or "").strip(" ,."))
    t = re.sub(r"(?:에서|에)\s*(?:열려|열립니다|열렸어|열릴|해요|합니다|예정)\S*$", "", t).strip(" ,")
    if re.search(r"장소(?:은|는)\s", t):  # '비위 장소는 3생활관': 다른 장소를 가리킨 말이다(장소 이름에는 '장소는'이 없다)
        return None
    if len(t) < 2 or re.fullmatch(r"(?:열려|열립니다|열렸어|열릴\s*예정|예정|해요|합니다|없어|몰라|모름)\S*", t):
        return None
    return t


# ---- 출석통지서 도달 기한(군인 징계령 제9조①·훈령 제25조①: 개최일 3일 전 도달, 부득이하면 단축 가능) ----
# 사용자 결정 2026-12-05(계산 방식은 2026-12-31, rules/deadlines): 개최 일시를 받으면 도달 기한을 안내하고, 지금 시각이나 실제 받은 일시가
# 기한을 넘으면 위반 소지를 알린다. 안내·경고만 하고 요건 충족 여부를 자동 판정하지 않는다(단서의 '부득이한 경우'는 담당자 판단).
NOTICE_SOURCES = ["DEC_MDD:제9조", "ADM_3084:제25조"]
_WATCH = ("/case/hearing_datetime", "/case/attend_received_at", "/case/notice_received_at")


def _now():
    return datetime.now()


def _show(d) -> str:
    return f"{d.year}. {d.month}. {d.day}. {d:%H:%M}"


def _subject_names(case: dict) -> tuple[str, ...]:
    """진술의 주어로 쓰였을 수 있는 징계심의대상자 이름·계급(사건 정보에 있는 값만)."""
    sub = case.get("subject") or {}
    val = [x.get("value") if isinstance(x, dict) else x for x in (sub.get("rank"), sub.get("name"))]
    return tuple(x for x in val if isinstance(x, str) and x)


def notice_period_note(case: dict, changed_paths: set[str]) -> dict | None:
    """개최 일시·전달 일시가 새로 들어왔을 때 도달 기한 안내(또는 경고). 반환: {'level', 'text'} 또는 None."""
    if not changed_paths & set(_WATCH):
        return None
    hearing, last = DL.hearing_at(case), DL.last_day(case)
    if not hearing:
        return None
    due = f"{last.year}. {last.month}. {last.day}."
    base = (f"개최 일시 {_show(hearing)} 기준으로 출석통지서는 {due}까지 심의대상자(또는 대리인)에게 도달되도록 해야 해요"
            f"(군인 징계령 제9조제1항, 훈령 제25조제1항). 개최일과 도달일을 빼고 그 사이에 온전한 3일을 두는 날짜예요(토요일·공휴일 포함). 요구 고지서도 함께 전달한다면 같은 때까지 전달해 두세요.")
    tail = " 부득이한 사정으로 기간을 줄였다면 그 사정을 ‘통지 관련 특별한 사정’에 적어 두세요(제9조제1항 단서)."
    got_at = None
    late_docs = [(label, got) for _k, label, got in DL.late_docs(case)]
    if late_docs:
        same = len({g for _l, g in late_docs}) == 1
        labels = "·".join(lab for lab, _g in late_docs)
        got_at = late_docs[0][1] if same else None
        when_txt = f"({_show(got_at)})" if got_at else ""
        att = any(lab == "출석통지서" for lab, _g in late_docs)
        law = ("군인 징계령 제9조제1항(개최일 3일 전 도달) 위반 소지가 있어요." if att
               else "요구 고지서는 3일 기준 조문이 따로 없지만, 출석통지서와 함께 늦어지지 않았는지 확인해 주세요.")
        # highlight: 화면에서 형광 표시로 돋보이게 할 위반 소지 문장(2026-12-05 사용자 요청)
        return {"level": "warning", "procedural": True, "highlight": [law] if att else [],
                "text": f"{labels}를 받은 일시{when_txt}가 개최 일시 {_show(hearing)} 기준 도달 기한({due}까지)보다 늦어요. {law}{tail}"}
    now = _now()
    if "/case/hearing_datetime" in changed_paths and now.date() > last and not any(case_value(case, k) for k in ("attend_received_at",)):
        return {"level": "warning", "procedural": True, "highlight": ["군인 징계령 제9조제1항 위반 소지가 있어요."],
                "text": f"지금({_show(now)}) 기준으로 개최 일시 {_show(hearing)}까지 온전한 3일이 남지 않았어요. 출석통지서를 {due}까지 "
                        f"도달시킬 수 없어 군인 징계령 제9조제1항 위반 소지가 있어요. 개최 일시를 늦추는 것을 검토해 주세요." + tail}
    if "/case/hearing_datetime" in changed_paths:
        return {"level": "info", "text": base}
    return None
