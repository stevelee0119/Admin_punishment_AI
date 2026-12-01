"""의무 근거 문장 제안(사용자 결정 2026-12-01).

군인의 지위 및 복무에 관한 기본법 제20조~제34조(의무 규정)에서 비위 유형에 맞는 조문을 골라,
조문 원문을 그대로 옮겨 '…에 따르면 군인은 … 아니 된다.' 문장을 만든다. 조문 문장을 바꿔 쓰지 않는다.
제안일 뿐이며 사용자가 받아들여야 사건에 들어간다. 맞는 조문이 없으면 제안하지 않는다(지어내지 않음).
행위일에 시행 중인 조문만 쓴다(예: 제34조 헌법 및 법령 준수 의무는 2026. 12. 10. 시행).
"""
from __future__ import annotations

import re

LAW = "LAW_MSB"
LAW_NAME = "군인의 지위 및 복무에 관한 기본법"

# 비위 유형(징계건명) 낱말 → [(조, 항, 호)]. 항·호가 None이면 조 전체 첫 문장.
MAP: list[tuple[str, list[tuple[str, int | None, int | None]]]] = [
    (r"근무지\s*이탈|직무\s*이탈", [("제25조", None, None), ("제29조", None, None)]),
    (r"언어폭력|폭언|폭행|구타|가혹|상해|직권남용|사적\s*제재|협박", [("제26조", None, None)]),
    (r"성희롱|성추행|성폭력|성\s*군기", [("제27조", 1, 1)]),
    (r"도박", [("제27조", 1, 4)]),
    (r"비밀|보안|개인정보", [("제28조", 1, None)]),
    (r"위\s*·?\s*변조|위조|변조|허위\s*보고|정직", [("제22조", None, None)]),
    (r"직무태만|성실|보고의무", [("제21조", None, None)]),
    (r"청렴|금품|향응", [("제23조", 1, None)]),
    (r"명령\s*불복종|복종", [("제25조", None, None)]),
    (r"법령\s*준수", [("제34조:헌법", 1, None)]),  # 2026. 12. 10. 시행 조문 — 그 전 행위에는 제안하지 않음
]
# 사용자 결정(2026-12-01): 음주운전은 도로교통법 제44조 제1항을 금지규범으로 쓴다(사용자가 정한 문장 그대로).
FIXED: list[tuple[str, str, str]] = [
    (r"음주\s*운전", "LAW_RTA:제44조",
     "도로교통법 제44조(술에 취한 상태에서의 운전 금지) 제1항에 따라 누구든지 술에 취한 상태에서 자동차등을 운전하여서는 아니 된다."),
]
_CIRCLED = "①②③④⑤⑥⑦⑧⑨"


def _article(db, locator: str, on: str | None) -> dict | None:
    """행위일(없으면 오늘)에 시행 중인 조문."""
    import datetime as _dt  # noqa: PLC0415
    day = on or _dt.date.today().isoformat()
    locator, _, title = locator.partition(":")  # '제34조:헌법' — 같은 번호의 다른 조문(시행일 전후)을 제목으로 구분
    for r in db.q("SELECT * FROM source_articles WHERE doc_id = ? AND article_locator = ?", (LAW, locator)):
        if title and title not in r["title"]:
            continue
        if (r["effective_from"] and day < r["effective_from"]) or (r["effective_to"] and day > r["effective_to"]):
            continue
        return r
    return None


def _clause(text: str, para: int | None, item: int | None) -> str | None:
    t = text.strip()
    if para:
        parts = re.split(r"(?=[①-⑨])", t)
        m = next((p for p in parts if p.startswith(_CIRCLED[para - 1])), None)
        if not m:
            return None
        t = m[1:].strip()
    if item:
        head = t.split("\n")[0]
        it = re.search(rf"(?:^|\n){item}\.\s*(.+)", t)
        if not it or "다음 각 호" not in head:
            return None
        subj = re.match(r"(군인은)\s*", head)
        return f"{subj.group(1) if subj else '군인은'} {it.group(1).strip()}{_eul(it.group(1).strip())} 하여서는 아니 된다."
    first = t.split("\n")[0].strip()
    return first if first.endswith("다.") else None


def _eul(w: str) -> str:
    ch = w[-1:]
    return "을" if ch and "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 else "를"


def _join(sentences: list[str]) -> str:
    out = []
    for i, s in enumerate(sentences):
        s = s.rstrip(".")
        if i > 0:
            s = re.sub(r"^군인은\s*", "", s)
        if i < len(sentences) - 1:
            s = re.sub(r"하여야 한다$", "하여야 하고,", s)
            s = re.sub(r"아니 된다$", "아니 되며,", s)
        out.append(s)
    return " ".join(out) + "."


def suggest(db, category: str | None, act_date: str | None) -> dict | None:
    """{'text': 제안 문장, 'articles': [조문 id…]} 또는 None."""
    if not category:
        return None
    for pat, art, text in FIXED:
        if re.search(pat, category):
            return {"text": text, "articles": [art]}
    for pat, refs in MAP:
        if not re.search(pat, category):
            continue
        sents, locs, ids = [], [], []
        for loc, para, item in refs:
            a = _article(db, loc, act_date)
            if not a:
                continue
            c = _clause(a["text"], para, item)
            if c:
                sents.append(c)
                locs.append(loc.split(":")[0] + (f" 제{para}항" if para else "") + (f" 제{item}호" if item else ""))
                ids.append(a["id"])
        if sents:
            return {"text": f"{LAW_NAME} {', '.join(locs)}에 따르면 {_join(sents)}", "articles": ids}
        return None
    return None
