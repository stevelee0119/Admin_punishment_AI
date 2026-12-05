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

_WORK = r"(?:업무|근무|일|작업|임무|당직|경계|청소|작업)"
WORK_SHIRK = (_WORK + r"\S{0,2}\s+(?:\S+\s+){0,2}?(?:대신\s*(?:하|시키|맡기)|떠넘|떠맡|미루|하도록\s*(?:하|시키)|시키고|시켰|맡기고|맡겼)"
              r"|(?:근무|업무|일과|당직|경계)\s*(?:시간|중)\S*\s+(?:\S+\s+){0,6}?(?:게임|잠|취침|자고|잤|휴대\s*전화|핸드폰|개인\s*용무|놀)")
LEAVE_POST = r"(?:몰래|무단으로|허가\s*없이|허락\s*없이|말없이|보고\s*없이)\s+(?:\S+\s+){0,3}?\S*(?:가서|갔|나가|나갔|이탈|비우|비웠)"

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
    # 맡은 일을 남에게 미루거나 허가 없이 자리를 벗어난 일(2026-12-05 사용자 점검: '후임병에게 업무를 하도록 하고 몰래 생활관에 가서
    # 게임을 했다' → 성실의 의무(제21조)·직무이탈 금지(제29조)). 낱말 목록이 아니라 '일을 시킴/떠넘김'·'몰래·무단으로 감' 꼴로 찾는다.
    (WORK_SHIRK + "|" + LEAVE_POST, [
        ([("제21조", None, None), ("제29조", None, None)], "맡은 업무를 성실히 하지 않고(제21조) 허가 없이 근무지를 벗어난(제29조) 일을 함께 적어요."),
        ([("제21조", None, None)], "맡은 업무를 다른 사람에게 미루는 등 성실히 하지 않은 점만 적을 때예요."),
        ([("제29조", None, None)], "허가 없이 근무지·직무를 벗어난 점만 적을 때예요.")]),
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
        if i < len(sentences) - 1:  # 앞 문장의 끝맺음만 이음꼴로(낱말은 원문 그대로)
            s = re.sub(r"야 한다$", "야 하고,", s)
            s = re.sub(r"아니 된다$", "아니 되며,", s)
            s = re.sub(r"수 없다$", "수 없으며,", s)
            s = re.sub(r"진다$", "지며,", s)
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
        art = loc.split(":")[0]
        where = art + (f" 제{para}항" if para else "") + (f" 제{item}호" if item else "")
        if locs and para and locs[-1][0] == art and locs[-1][1]:  # 같은 조의 여러 항: '제23조 제1항 및 제2항'
            locs[-1][1].append(where[len(art) + 1:])
        else:
            locs.append([art, [where[len(art) + 1:]] if para else []])
        labels.append(f"{where}({a['title']})")
        ids.append(a["id"])
    cites = [art + (" " + _and(rest) if rest else "") for art, rest in locs]
    return {"text": f"{LAW_NAME} {', '.join(cites)}에 따르면 {_join(sents)}", "articles": list(dict.fromkeys(ids)), "label": "·".join(labels)}


def _and(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " 및 " + parts[-1]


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


_MSB_NAME = r"(?:군인의\s*지위\s*및\s*복무에\s*관한\s*기본법|군인\s*복무\s*기본법|군인\s*기본법|복무\s*기본법|군인복무기본법|같은\s*법|기본법)"
_OTHER_LAW = re.compile(r"도로교통법|군형법|형법|군인사법|징계령|훈령|시행규칙|병역법|법률\s*제")
_CITE = re.compile(r"제\s*(\d+)\s*조(?:\s*의\s*(\d+))?(?:\s*제?\s*(\d+)\s*항)?(?:\s*제?\s*(\d+)\s*호)?")


def from_citation(db, text: str, act_date: str | None) -> str | None:
    """'군인복무기본법 제21조'·'제21조, 제29조'처럼 조문 번호만 말한 답을 조문 원문으로 만든 의무 문장으로 바꾼다(2026-12-05 사용자 요청).
    조문 원문을 그대로 쓰고(바꿔 쓰지 않음), 행위일에 시행 중인 조문만. 다른 법령을 말했거나 의무 문장을 직접 적었으면 None(답 그대로 씀).
    번호만으로 문장을 만들 수 없는 조문(각 호 중 어느 것인지 모름 등)도 None."""
    t = (text or "").strip()
    if _OTHER_LAW.search(t) or re.search(r"아니\s*된다|하여야\s*한다|해야\s*한다", t):
        return None
    if not re.search(_MSB_NAME, t) and not re.fullmatch(r"[\s제조의항호\d,.와과및그리고이요으로해줘주세요할게요]+", t):
        return None  # 법 이름 없이 다른 말이 섞였으면 조문을 짐작하지 않는다
    refs = _cited_refs(db, t, act_date)
    if not refs or any(isinstance(r, dict) for r in refs):
        return None
    b = _build(db, refs, act_date)
    return b["text"] if b else None


def citation_choices(db, text: str, act_date: str | None) -> list[dict] | None:
    """조문 번호만 말했는데 그 조가 '다음 각 호의 행위'처럼 호를 골라야 문장이 되면 고를 호 목록(2026-12-05).
    [{'cite': '제27조 제1항 제1호', 'label': '성희롱ㆍ성추행 및 성폭력 등의 행위', 'loc','para'}]. 고를 것이 없으면 None."""
    t = (text or "").strip()
    if _OTHER_LAW.search(t) or re.search(r"아니\s*된다|하여야\s*한다|해야\s*한다", t):
        return None
    if not re.search(_MSB_NAME, t) and not re.fullmatch(r"[\s제조의항호\d,.와과및그리고이요으로해줘주세요할게요]+", t):
        return None
    refs = _cited_refs(db, t, act_date) or []
    out = [c for r in refs if isinstance(r, dict) for c in r["choices"]]
    return out or None


def _cited_refs(db, t: str, act_date: str | None) -> list | None:
    """말한 조문 번호 → 조문 묶음. 항·호를 말하지 않았으면 조문 원문에서 군인의 의무를 정한 항을 모두 쓴다
    ('군인은 …'으로 시작하는 항; '대통령령으로 정한다'·'국방부장관은 …' 같은 위임·기관 규정은 뺌).
    그 항이 '다음 각 호'로 끝나 호를 골라야 하면 {'choices': [...]}를 넣는다. 의무 규정(제20조~제34조의2) 밖이면 None."""
    refs: list = []
    for m in _CITE.finditer(t):
        loc = f"제{m.group(1)}조" + (f"의{m.group(2)}" if m.group(2) else "")
        if not (20 <= int(m.group(1)) <= 34):
            return None  # 의무 규정(제20조~제34조의2) 밖이면 짐작하지 않는다
        if loc == "제34조" and act_date and act_date >= "2026-12-10":
            loc = "제34조:헌법"
        para, item = (int(m.group(3)) if m.group(3) else None), (int(m.group(4)) if m.group(4) else None)
        if para or item:
            refs.append((loc, para, item))
            continue
        a = _article(db, loc, act_date)
        if not a:
            return None
        refs += _bare_refs(loc, a["text"])
    return refs or None


def _bare_refs(loc: str, text: str) -> list:
    """항·호 없이 조 번호만 말한 조문 → 쓸 항 목록(또는 호 고르기)."""
    t = text.strip()
    if not re.search(r"[①-⑨]", t):
        return [(loc, None, None)]
    paras = [(_CIRCLED.index(p[0]) + 1, p[1:].strip()) for p in re.split(r"(?=[①-⑨])", t) if p and p[0] in _CIRCLED]
    # 군인의 의무를 정한 항만: '군인은 …'으로 시작하고 다른 주체(국방부장관 등)의 의무가 섞이지 않은 항
    duty = [(n, body) for n, body in paras if body.startswith("군인은") and not re.search(r"국방부장관은|국방부장관이\s|(?:대통령령|국방부령)으로\s*정한다", body)]
    art = loc.split(":")[0]
    if not any("다음 각 호" in body.split("\n")[0] for _, body in duty):
        return [(loc, n, None) for n, _ in duty]
    choices = []  # 호를 골라야 하는 항이 있으면 그 조의 의무 항·호를 모두 고를 거리로 보인다(짐작해 고르지 않음)
    for n, body in duty:
        head = body.split("\n")[0].strip()
        if "다음 각 호" in head:
            for it in re.finditer(r"(?:^|\n)(\d+)\\?\.\s*(.+)", body):
                choices.append({"cite": f"{art} 제{n}항 제{it.group(1)}호", "label": it.group(2).strip(), "loc": loc, "para": n, "item": int(it.group(1))})
        else:
            choices.append({"cite": f"{art} 제{n}항", "label": head, "loc": loc, "para": n, "item": None})
    return [{"choices": choices}]


def reference_articles(db, act_date: str | None) -> list[dict]:
    """추천할 조문을 찾지 못했을 때 참고로 보일 의무 규정(제20조 충성의 의무 ~ 전쟁법 준수의 의무). 행위일에 시행 중인 조문만.
    2026-12-05 사용자 요청: 추천이 없으면 제20조부터 제34조의2까지를 참조할 수 있게."""
    import datetime as _dt  # noqa: PLC0415
    day = act_date or _dt.date.today().isoformat()
    out = []
    for r in db.q("SELECT id, document_name, article_locator, title, effective_from, effective_to FROM source_articles WHERE doc_id = ?", (LAW,)):
        m = re.fullmatch(r"제(\d+)조(?:의(\d+))?", r["article_locator"] or "")
        if not m or not (20 <= int(m.group(1)) <= 34):
            continue
        if (r["effective_from"] and day < r["effective_from"]) or (r["effective_to"] and day > r["effective_to"]):
            continue
        out.append({"id": r["id"], "document_name": r["document_name"], "article_locator": r["article_locator"], "title": r["title"],
                    "_k": (int(m.group(1)), int(m.group(2) or 0))})
    out.sort(key=lambda x: x.pop("_k"))
    return out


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
