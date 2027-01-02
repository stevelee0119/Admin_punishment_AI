"""법령 개정 확인: 자료 패키지의 법령·훈령이 국가법령정보센터의 현행 판과 같은지 본다(2027-01-01 사용자 결정).

- 먼저 시행일·공포번호를 견주고, 다르면 본문을 받아 **우리 자료에 든 조문이 실제로 달라졌는지** 조문별로 견준다.
- 접속이 안 되거나 본문을 읽지 못하면 '확인 못 함'이다. 최신이라고 하지 않는다.
- 자료를 고치지 않는다. 달라진 조문은 사람이 원문을 보고 자료(packages/content/raw)와 그 조문에 기댄 안내·규칙을 함께 고친다.
- 설치본을 빌드하기 전에 돌린다(CI에는 넣지 않음: 외부 접속에 기대는 검사).

사용: python3 -I scripts/check_law_updates.py   (종료 코드 0 같음 · 1 달라진 조문 있음 · 2 확인 못 한 법령 있음)
"""
from __future__ import annotations

import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "packages/content/dev-package"
BASE = "https://www.law.go.kr/LSW/"
TRIES, TIMEOUT = 5, 15  # 이 사이트는 가끔 빈 응답을 준다(2027-01-01 실측)

HEADER = re.compile(r"\[시행\s*(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})\.\]\s*\[([^\]]+)\]")
LABEL = re.compile(r"(?s)<label[^>]*>\s*(제\d+조(?:의\d+)?)(?!\d).*?</label>")  # 제목 안에 그림 링크가 든 조문도 있다
AFTER = re.compile(r"<!--\s*부칙|<[^<>]*class=\"(?:pty3|gtit)\"")  # 조문 뒤에 오는 부칙·장 제목
NOTE = re.compile(r"<[^<>]*\d{4}\.[^<>]*>|\[[^\[\]]*(?:\d{4}\.|이동|종전)[^\[\]]*\]")  # <개정 …>·[본조신설 …]


@dataclass
class Result:
    doc_id: str
    name: str
    state: str  # same(판까지 같음) · label(판은 다르나 우리 조문은 같음) · changed · unknown
    current: tuple[str, str] | None = None
    changed: list[str] = field(default_factory=list)
    added: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)


def fetch(url: str) -> str:
    for n in range(TRIES):
        try:
            with urllib.request.urlopen(url, timeout=TIMEOUT) as r:  # noqa: S310 — 고정 도메인
                text = r.read().decode("utf-8", "replace")
            if text.strip():
                return text
        except OSError:
            pass
        time.sleep(1 + n)
    return ""


def squash(s: str) -> str:
    """견줄 글: 개정 표시·띄어쓰기·가운뎃점과 따옴표 모양의 차이를 지운다."""
    prev = None
    while prev != s:
        prev, s = s, NOTE.sub("", s)
    return re.sub(r"[\s·ㆍ‧･・]+", "", s).translate(str.maketrans("“”‘’", "\"\"''"))


def articles(body: str) -> dict[str, str]:
    """본문 화면 → {조문 위치: 글}. 조 제목은 글에서 뺀다."""
    body = re.sub(r"(?is)<(script|style)\b.*?</\1>", "", body)
    hits = list(LABEL.finditer(body))
    out = {}
    for i, m in enumerate(hits):
        part = body[m.end(): hits[i + 1].start() if i + 1 < len(hits) else len(body)]
        part = AFTER.split(part)[0]
        out.setdefault(m.group(1), html.unescape(re.sub(r"<[^>]*>", "", part)))
    return out


def in_force(arts: list[dict], day: str) -> dict[str, str]:
    return {a["article_locator"]: a["text"] for a in arts
            if (a.get("effective_from") or "") <= day and day <= (a.get("effective_to") or "9999")}


def check(doc: dict, arts: list[dict], get=fetch) -> Result:
    r = Result(doc["doc_id"], doc["name"], "unknown")
    rule = "행정규칙" in doc["kind"]
    page = get(BASE + ("admRulLsInfoP.do?admRulNm=" if rule else "lsInfoP.do?lsNm=") + urllib.parse.quote(doc["name"]))
    h = HEADER.search(html.unescape(page))
    seq = re.search(r"(?:admRulSeq|lsiSeq)\s*:\s*[\"'](\d+)", page)
    if not h or not seq:
        return r
    day = date(int(h[1]), int(h[2]), int(h[3])).isoformat()
    r.current = (day, h[4].strip())
    if r.current == (doc["in_force_as_of"], doc["promulgation"]):
        r.state = "same"
        return r
    body = get(BASE + (f"admRulLsInfoR.do?admRulSeq={seq[1]}&joTpYn=Y&languageType=KO&chrClsCd=010202" if rule
                       else f"lsInfoR.do?lsiSeq={seq[1]}&efYd={day.replace('-', '')}&chrClsCd=010202&ancYnChk=0"))
    now, ours = articles(body), in_force(arts, day)
    if not now:
        return r
    r.changed = [k for k, v in ours.items() if k in now and squash(now[k]) != squash(v)]
    r.missing = [k for k in ours if k not in now]
    if len(ours) >= len(now) / 2:  # 일부 조문만 담은 자료(도로교통법 등)는 담지 않은 조문을 새 조문으로 세지 않는다
        r.added = [k for k in now if k not in ours]
    r.state = "changed" if r.changed or r.missing or r.added else "label"
    return r


def exit_code(results: list[Result]) -> int:
    states = {r.state for r in results}
    return 1 if "changed" in states else 2 if "unknown" in states else 0


SAY = {"same": "같음", "label": "판은 새것이나 자료에 든 조문은 같음", "changed": "달라진 조문 있음", "unknown": "확인 못 함"}


def main() -> int:
    docs = json.loads((PACKAGE / "package.json").read_text("utf-8"))["documents"]
    arts = json.loads((PACKAGE / "articles.json").read_text("utf-8"))
    with ThreadPoolExecutor(3) as ex:
        results = list(ex.map(lambda d: check(d, [a for a in arts if a["doc_id"] == d["doc_id"]]), docs))
    for d, r in zip(docs, results, strict=True):
        print(f"[{SAY[r.state]}] {r.name}")
        if r.state != "same":
            print(f"    자료: 시행 {d['in_force_as_of']} · {d['promulgation']}")
            if r.current:
                print(f"    현행: 시행 {r.current[0]} · {r.current[1]}")
        for label, xs in (("글이 다름", r.changed), ("자료에 없는 조문", r.added), ("현행에 없는 조문", r.missing)):
            if xs:
                print(f"    {label}: {', '.join(xs)}")
    return exit_code(results)


if __name__ == "__main__":
    sys.exit(main())
