"""조문마다 '언제 어느 개정으로 바뀌었고 부칙이 적용 시점을 어떻게 정했는가'를 원문에서 읽는다(build_content_package.py가 쓴다).

- 개정일: 조문 글의 개정 표시(<개정 2024. 12. 3.>, [본조신설 …]). 표시의 날은 공포일이다.
- 시행일: 그 공포일의 부칙 제1조. 단서가 조문을 따로 정했으면 그 시행일.
- 적용 시점: 부칙의 다른 조(적용례·경과조치·특례) 가운데 그 조문의 개정규정을 말한 것을 원문 그대로 싣는다.
읽을 수 없는 시행일은 비워 둔다(짐작하지 않음) — 화면은 '시행일 확인 필요'로 보인다.
"""
from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

SINCE = "2020-08-05"  # 지금의 징계 종류(군기교육 등)가 시행된 날. 이보다 앞선 개정은 싣지 않는다: 시효가 남은 사건(금품 5년, 성 비위 10년은 2024. 12. 3. 이후 사유부터)에 걸리지 않는다
_DATE = r"(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})\.?"
_HEAD = re.compile(r"^\[?!\[부칙\s*<([^>]*?제[\d-]+호),\s*" + _DATE + r"\s*>")
_NOTE = re.compile(r"[<\[](?![^<>\[\]]*헌법)(?=[^<>\[\]]*(?:개정|신설|이동|삭제|전문))[^<>\[\]]*\d{4}\.[^<>\[\]]*[>\]]|삭제\s*<[^<>]*>")
_JO = re.compile(r"^제(\d+)조(?:의(\d+))?\(([^)]*)\)\s*")
_CITE = re.compile(r"(종전의\s*)?(?:(「[^」]+」)\s*)?(부칙\s*)?(?:법률\s*제\d+호[^제]{0,40})?제(\d+)조(?:의(\d+))?")
_CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"


def _iso(y, m, d) -> str:
    return date(int(y), int(m), int(d)).isoformat()


def _after(day: str, n: int, unit: str) -> str:
    """'공포 후 N개월이 경과한 날': 첫날은 세지 않으므로 N개월 뒤 같은 날의 다음 날이다(법률 제21765호: 2026. 6. 9. 공포 → 2026. 12. 10. 시행)."""
    d = date.fromisoformat(day)
    if unit == "일":
        return (d + timedelta(days=n + 1)).isoformat()
    months = d.month - 1 + n * (12 if unit == "년" else 1)
    y, m = d.year + months // 12, months % 12 + 1
    return (date(y, m, min(d.day, calendar.monthrange(y, m)[1])) + timedelta(days=1)).isoformat()


def start_day(text: str, promulgated: str) -> str | None:
    """시행일을 말한 글 하나 → 날. 읽을 수 없으면 None."""
    if m := re.search(_DATE.replace(r"\.\s*(", r"[.년]\s*(", 1).replace(r"\.\s*(\d{1,2})\.?", r"[.월]\s*(\d{1,2})[.일]?") + r"\s*부터", text):
        return _iso(*m.groups())
    if m := re.search(r"(?:공포|발령)\s*후\s*(\d+)\s*(일|개월|년)이?\s*경과한\s*날부터", text):
        return _after(promulgated, int(m[1]), m[2])
    return promulgated if re.search(r"(?:공포|발령)한\s*날부터|공포일부터", text) else None


def cited(text: str) -> list[str]:
    """부칙 글이 말하는 이 법의 조문('제60조의3제1항의 개정규정'). 다른 법의 조문과 부칙의 조는 뺀다."""
    out = [f"제{m[4]}조" + (f"의{m[5]}" if m[5] else "") for m in _CITE.finditer(text) if not m[2] and not m[3]]
    return list(dict.fromkeys(out)) + [f"별표{n}" for n in dict.fromkeys(re.findall(r"별표\s*(\d+(?:의\d+)?)", text))]


def _subjects(text: str) -> list[str]:
    """그 부칙이 적용 시점을 정한 조문: 문장마다 '개정규정' 앞에 나온 것('제44조제5항을 위반하는 경우부터'처럼 뒤에 나온 것은 대상이 아니다)."""
    heads = (x.rpartition("개정규정")[0] for x in re.split(r"(?<=다\.)\s", text))
    return list(dict.fromkeys(a for h in heads for a in cited(h)))


def supplements(lines: list[str]) -> list[dict]:
    """부칙마다 {law, promulgated, effective, except: {조문: 시행일}, rules: [{title, text, articles}]}."""
    out: list[dict] = []
    cur: dict | None = None
    for raw in lines:
        ln = raw.replace("\\", "").strip()
        if h := _HEAD.match(ln):
            cur = {"law": h[1].strip(), "promulgated": _iso(*h.groups()[1:4]), "arts": []}
            out.append(cur)
        elif cur is None or not ln:
            continue
        elif ln.startswith(("- [", "- ![", "**법령정보", "[![")):
            cur = None
        elif m := _JO.match(ln):
            cur["arts"].append({"n": f"제{m[1]}조" + (f"의{m[2]}" if m[2] else ""), "title": m[3], "text": ln[m.end():]})
        elif cur["arts"]:
            cur["arts"][-1]["text"] += "\n" + ln
        else:  # 조를 나누지 않은 부칙('이 영은 공포한 날부터 시행한다.')
            cur["arts"].append({"n": "", "title": "시행일", "text": ln})
    for s in out:
        first = next((a for a in s["arts"] if "시행일" in a["title"]), None)
        body, _, proviso = (first["text"] if first else "").partition("다만,")
        s["effective"] = start_day(body, s["promulgated"])
        s["except"] = {}
        for part in re.split(r"(?<=시행한다)[.,]|,\s*(?=제\d+조[^,]*개정규정은)", proviso):
            if day := start_day(part, s["promulgated"]):
                s["except"].update(dict.fromkeys(cited(part), day))
        s["rules"] = [{"title": f"부칙 {a['n']}({a['title']})", "text": a["text"], "articles": _subjects(a["text"])}
                      for a in s["arts"] if a is not first and not a["title"].startswith(("다른 법", "다른 훈령"))]
        del s["arts"]
    return out


def amended(text: str) -> dict[str, list[str]]:
    """조문 글의 개정 표시 → {공포일: [그 표시가 달린 항]}. 항이 없는 자리·조 전체의 표시는 ''."""
    out: dict[str, list[str]] = {}
    at = ""
    for line in (text or "").split("\n"):
        at = line[0] if line[:1] in _CIRCLED and line else at
        for note in _NOTE.findall(line):
            where = "" if note.startswith("[") else at
            for d in re.findall(_DATE, note):
                day = _iso(*d)
                if where not in out.setdefault(day, []):
                    out[day].append(where)
    return out


def changes(article: dict, sups: list[dict]) -> list[dict]:
    """이 조문의 개정(SINCE 이후, 새것부터): law·promulgated·effective·at(항)·rules(적용 시점을 정한 부칙 원문)."""
    loc, notes, out = article["article_locator"], amended(article["text"]), []
    for s in sups:
        rules = [{"title": r["title"], "text": r["text"]} for r in s["rules"] if loc in r["articles"]]
        if s["promulgated"] < SINCE or not (s["promulgated"] in notes or rules or loc in s["except"]):
            continue
        out.append({"law": s["law"], "promulgated": s["promulgated"], "effective": s["except"].get(loc, s["effective"]),
                    "at": [a for a in notes.get(s["promulgated"], []) if a], "rules": rules})
    for day, at in notes.items():  # 부칙을 찾지 못한 개정 표시도 버리지 않는다
        if day >= SINCE and not any(c["promulgated"] == day for c in out):
            out.append({"law": None, "promulgated": day, "effective": None, "at": [a for a in at if a], "rules": []})
    return sorted(out, key=lambda c: (c["promulgated"], c["effective"] or ""), reverse=True)


def _start(text: str, sups: list[dict], loc: str, seen: str | None, marked: bool) -> str | None:
    """이 글이 시행된 첫날. 개정 표시를 다는 문서면 마지막 개정의 시행일(SINCE보다 앞이면 SINCE), 아니면 그 글을 처음 본 판의 시행일."""
    if not marked:
        return seen
    days = [s["except"].get(loc, s["effective"]) for s in sups if s["promulgated"] >= SINCE and s["promulgated"] in amended(text)]
    return max((d for d in days if d and (not seen or d <= seen)), default=SINCE)


def versions(article: dict, texts: list[dict], sups: list[dict], squash, marked: bool) -> list[dict]:
    """조문의 판들(옛것부터) [{"text", "effective_from", "effective_to"}]. texts: 모은 판에서 글이 바뀔 때마다 {"seen": 그 판의 시행일, "text"}."""
    now, loc, last = squash(article["text"]), article["article_locator"], article["effective_to"]
    texts = [t for t in texts if not last or t["seen"] <= last]
    first = next((t["seen"] for t in texts if squash(t["text"]) == now), None)
    rows = [t for t in texts if squash(t["text"]) != now] + [{"seen": first, "text": article["text"]}]
    out = [{"text": t["text"], "effective_from": _start(t["text"], sups, loc, t["seen"], marked), "effective_to": last} for t in rows]
    for a, b in zip(out, out[1:], strict=False):
        a["effective_to"] = (date.fromisoformat(b["effective_from"]) - timedelta(days=1)).isoformat()
    return out
