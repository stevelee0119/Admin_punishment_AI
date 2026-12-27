"""질문 만들기 도우미: 질문 문구·이유를 붙여 Question을 만들고, 여러 일 가운데 어느 일인지 이름을 붙인다."""
from __future__ import annotations

import re

from .. import copy as C
from ..cells import Question, val
from .registry import of


def _why(slot: str) -> str | None:
    """질문 이유: 이 질문에만 쓰는 문장(copy.WHY)이 먼저, 없으면 안내 항목의 이유(정의의 why_from, 없으면 guide)."""
    from ...services.procedure import WHY  # noqa: PLC0415 — 맨 위에서 부르면 서로를 기다린다(순환)
    sp = of(slot)
    return C.WHY.get(slot) or WHY.get(sp.why_from or sp.guide or "")


def _q(slot: str, text: str | None = None, act: dict | None = None, prefix: str = "") -> Question:
    return Question(slot, prefix + (text or C.ASK[slot]), _why(slot), act["id"] if act else None)


def A_josa(word: str) -> str:
    """'진술서는'의 은/는."""
    ch = word[-1:] if word else ""
    return "은" if ch and "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 else "는"


def _ga(word: str) -> str:
    """피해자 A가 / 피해자 갑이"""
    ch = word[-1:] if word else ""
    return "이" if ch and "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 else "가"


def _ra(word: str) -> str:
    """‘폭언’이라고 / ‘욕설’이라고 / ‘갑질’이라고 / ‘구타’라고"""
    ch = word[-1:] if word else ""
    return "이라고" if ch and "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 else "라고"


def _act_prefix(case: dict, act: dict) -> str:
    if len(case["acts"]) < 2:
        return ""
    f = act["fields"]
    title = when_where(f) or short_title(val(f, "title") or val(f, "content") or "")
    return C.ACT_PREFIX.format(nth=C.NTH.get(act["position"], f"{act['position']}번째"), title=title)


def _spoken_time(t: str) -> str | None:
    m = re.fullmatch(r"(\d{2}):(\d{2})", t or "")
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    half = "오전" if h < 12 else "오후"
    h12 = h if h <= 12 else h - 12
    return f"{half} {h12 or 12}시" + (f" {mi}분" if mi else "")


def when_where(f: dict) -> str | None:
    """여러 일을 가리킬 때 쓰는 이름: '12. 1. 오후 3시경 행정반에서 발생'(2026-12-05 사용자 점검: 어떤 일을 묻는지 알기 쉽게).
    날짜·시각·장소 중 아는 것만 쓰고, 날짜도 장소도 모르면 None(행위 내용 앞부분으로 대신)."""
    d = val(f, "date_exact") or val(f, "date_start")
    md = None
    if d and re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
        md = f"{int(d[5:7])}. {int(d[8:10])}."
    elif val(f, "date_text"):
        md = re.sub(r"\s+", " ", val(f, "date_text")).strip()
    tt = (val(f, "time_text") or "").split("~")[0].split(" ·")[0]
    spoken = _spoken_time(tt)
    loc = val(f, "location")
    if not md and not loc:
        return None
    parts = [x for x in (md, spoken + "경" if spoken else None, f"{loc}에서" if loc else None) if x]
    return " ".join(parts) + " 발생"


def short_title(t: str, n: int = 20) -> str:
    """질문에 붙이는 일 이름: 낱말 중간에서 자르지 않고 '…'를 붙인다('…갚아주)'처럼 잘리던 문제, 2026-12-05)."""
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) <= n:
        return t
    cut = t[:n]
    sp = cut.rfind(" ")
    return (cut[:sp] if sp >= n // 2 else cut).rstrip(" ,") + "…"
