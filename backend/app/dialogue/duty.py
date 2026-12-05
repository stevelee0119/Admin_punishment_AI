"""의무 근거 문장 제안(사용자 결정 2026-12-01).

군인의 지위 및 복무에 관한 기본법 제20조~제34조(의무 규정)에서 비위 유형에 맞는 조문을 골라,
조문 원문을 그대로 옮겨 '…에 따르면 군인은 … 아니 된다.' 문장을 만든다. 조문 문장을 바꿔 쓰지 않는다.
제안일 뿐이며 사용자가 받아들여야 사건에 들어간다. 맞는 조문이 없으면 제안하지 않는다(지어내지 않음).
행위일에 시행 중인 조문만 쓴다(예: 제34조 헌법 및 법령 준수 의무는 2026. 12. 10. 시행).
"""
from __future__ import annotations

import re

from .charges import MONEY_RECEIPT

LAW = "LAW_MSB"
LAW_NAME = "군인의 지위 및 복무에 관한 기본법"

# 비위 유형(징계건명) 낱말 → [(조문 묶음, 추천 이유)]. 첫 묶음이 기본 제안, 나머지는 다른 후보(2026-12-03 사용자 요청:
# 비위 유형 추천처럼 어떤 의무 조항이 맞는지 번호로 추천). 조문 묶음의 항·호가 None이면 조 전체 첫 문장.
Ref = tuple[str, int | None, int | None]
RECS: list[tuple[str, list[tuple[list[Ref], str]]]] = [
    (r"근무지\s*이탈|직무\s*이탈", [
        ([("제25조", None, None), ("제29조", None, None)], "근무 명령을 어기고(제25조) 허가 없이 근무지를 벗어난(제29조) 일을 함께 적어요."),
        ([("제29조", None, None)], "명령 위반은 빼고 허가 없이 직무를 이탈한 점만 적을 때예요."),
        ([("제21조", None, None)], "맡은 근무를 성실히 하지 않은 점에 무게를 둘 때예요.")]),
    (r"언어폭력|폭언|폭행|구타|가혹|상해|사적\s*제재|협박", [
        ([("제26조", None, None)], "구타·폭언·가혹행위 같은 사적 제재를 금지하는 조문이에요.")]),
    (r"직권남용", [
        ([("제26조", None, None)], "직권 남용을 금지하는 조문이에요."),
        ([("제24조", 1, None)], "직무와 관계없는 일이나 권한 밖의 일을 시킨 점에 무게를 둘 때예요.")]),
    (r"성희롱|성추행|성폭력|성\s*군기", [([("제27조", 1, 1)], "성희롱·성추행·성폭력을 금지하는 조문이에요.")]),
    (r"도박|베팅|토토|카지노", [([("제27조", 1, 4)], "도박 등 군기 문란 행위를 금지하는 조문이에요.")]),
    # 갑질(2026-12-05 사용자 점검: 후임병에게 빌린 담배를 갚지 않은 일 → 갑질일 수 있음)
    (r"갑질|(?:후임|부하|하급자|후배)\S*\s.*(?:빌려|빌린|빌리고|받아|받고).*(?:갚지|갚아\s*주지|안\s*갚|돌려\s*주지|돌려주지)", [
        ([("제27조", 1, 4)], "지위를 이용해 하급자에게 부당한 일을 한 점을 군기 문란 행위로 적을 때예요."),
        ([("제26조", None, None)], "직권을 남용한 점에 무게를 둘 때예요(직권이 있는 관계일 때).")]),
    (r"비밀|보안|개인정보", [
        ([("제28조", 1, None)], "복무 중 알게 된 비밀을 지켜야 하는 의무예요."),
        ([("제28조", 2, None)], "직무상 알게 된 비밀을 공무 밖의 목적으로 쓴 경우예요.")]),
    (r"위\s*·?\s*변조|위조|변조|허위\s*보고|정직", [
        ([("제22조", None, None)], "보고·통보를 정직하게 해야 하는 의무예요."),
        ([("제21조", None, None)], "직무를 성실하게 하지 않은 점에 무게를 둘 때예요.")]),
    (r"보고의무", [
        ([("제21조", None, None)], "보고를 빠뜨려 직무를 성실하게 하지 않은 일이에요."),
        ([("제22조", None, None)], "보고를 사실과 다르게 한 경우예요.")]),
    (r"직무태만|성실", [
        ([("제21조", None, None)], "맡은 직무를 성실하게 해야 하는 의무예요."),
        ([("제25조", None, None)], "상관의 근무 명령을 따르지 않은 점에 무게를 둘 때예요.")]),
    (r"청렴|금품|향응|뇌물|" + MONEY_RECEIPT, [([("제23조", 1, None)], "직무와 관련해 사례·증여·향응을 주고받지 않을 의무예요.")]),
    (r"명령\s*불복종|복종", [
        ([("제25조", None, None)], "상관의 직무상 명령에 복종할 의무예요."),
        ([("제26조", None, None)], "상관에게 폭언·폭행을 한 점에 무게를 둘 때예요.")]),
    (r"법령\s*준수", [([("제34조:헌법", 1, None)], "헌법과 법령을 지키며 직무를 수행할 의무예요.")]),  # 2026. 12. 10. 시행 조문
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


def _build(db, refs: list[Ref], act_date: str | None) -> dict | None:
    sents, locs, labels, ids = [], [], [], []
    for loc, para, item in refs:
        a = _article(db, loc, act_date)
        if not a:
            return None  # 묶음의 조문이 그때 시행 중이 아니면 그 후보를 내지 않는다
        c = _clause(a["text"], para, item)
        if not c:
            return None
        sents.append(c)
        where = loc.split(":")[0] + (f" 제{para}항" if para else "") + (f" 제{item}호" if item else "")
        locs.append(where)
        labels.append(f"{where}({a['title']})")
        ids.append(a["id"])
    return {"text": f"{LAW_NAME} {', '.join(locs)}에 따르면 {_join(sents)}", "articles": ids, "label": "·".join(labels)}


def recommend(db, category: str | None, act_date: str | None, hint: str | None = None) -> list[dict]:
    """의무 조항 후보(번호 순). [{'label','reason','text','articles'}]. 맞는 조문이 없으면 [].
    건명이 '그 밖의 비행사실'·'기타'처럼 내용을 말하지 않으면 행위 내용(hint)의 낱말로 고른다(2026-12-04 공식 건명 전환)."""
    # 2026-12-05: 의무 조항을 징계건명보다 먼저 정하므로 건명이 없으면 행위 내용(hint)으로 고른다.
    if not category and not hint:
        return []
    if not category:
        category = hint or ""
    elif hint and re.search(r"\((?:그 밖의 비행사실|기타)\)$", category):
        category = f"{category} {hint}"
    for pat, art, text in FIXED:
        if re.search(pat, category):
            return [{"label": "도로교통법 제44조 제1항", "reason": "음주운전에 쓰기로 정한 금지 규정이에요.", "text": text, "articles": [art]}]
    for pat, options in RECS:
        if not re.search(pat, category):
            continue
        out = []
        for refs, reason in options:
            b = _build(db, refs, act_date)
            if b:
                out.append({**b, "reason": reason})
        return out
    return []


def suggest(db, category: str | None, act_date: str | None, hint: str | None = None) -> dict | None:
    """기본 제안 {'text', 'articles'} 또는 None(추천 1번)."""
    recs = recommend(db, category, act_date, hint)
    return {"text": recs[0]["text"], "articles": recs[0]["articles"]} if recs else None


_LOC = re.compile(r"제\d+조(?:의\d+)?(?:\s*제\d+항)?(?:\s*제\d+호)?")


def topics_of(duty_text: str | None) -> list[str]:
    """고른 의무 문장이 어느 비위 유형 묶음(RECS 정규식)의 조항인지. 징계건명 추천을 의무 조항에 맞추는 데 쓴다(2026-12-05)."""
    if not duty_text:
        return []
    if any(re.search(pat, "음주운전") for pat, _, _ in FIXED) and "도로교통법 제44조" in duty_text:
        return [FIXED[0][0]]
    head = duty_text.split("에 따르면")[0]
    chosen = {re.sub(r"\s+", " ", x) for x in _LOC.findall(head)}
    out = []
    for pat, options in RECS:
        for refs, _ in options:
            locs = {loc.split(":")[0] + (f" 제{para}항" if para else "") + (f" 제{item}호" if item else "") for loc, para, item in refs}
            if locs and locs == chosen:
                out.append(pat)
                break
    return out
