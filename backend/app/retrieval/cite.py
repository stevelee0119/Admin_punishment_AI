"""챗봇 문장 속 조문 표기('군인 징계령 제9조제1항', '훈령 제42조①', '같은 법 제25조')를 자료 패키지 조문 ID로 찾는다.

2026-12-05 사용자 요청: 챗봇이 유의사항·질문에서 조문을 밝히면 그 조문을 눌러 원문을 볼 수 있어야 한다.
자료 패키지에 실제로 있는 조문만 돌려준다(없는 조문을 지어내지 않음). '같은 법 제N조'는 앞서 밝힌 법령으로 보고,
법령 이름 없이 쓴 '제20조제2항'은 어느 법령인지 짐작하지 않는다(찾지 않음).
"""
from __future__ import annotations

import re

from . import knowledge

# 긴 이름을 먼저(‘군인 징계령 시행규칙’이 ‘군인 징계령’보다 앞)
_DOCS = (
    (r"군인\s*징계령\s*시행규칙|징계령\s*시행규칙", "RUL_MDD"),
    (r"군인\s*징계령|징계령", "DEC_MDD"),
    (r"(?:국방부\s*)?(?:군인·군무원\s*)?징계업무\s*처리\s*훈령|훈령", "ADM_3084"),
    (r"군인의\s*지위\s*및\s*복무에\s*관한\s*기본법|군인복무기본법", "LAW_MSB"),
    (r"군인사법", "LAW_MPA"),
    (r"도로교통법", "LAW_RTA"),
    (r"행정절차법", "LAW_APA"),  # 제21·27·27조의2만(서면경고 사전통지, 2026-12-13)
)
_NAME = "|".join(f"(?P<d{i}>{rx})" for i, (rx, _) in enumerate(_DOCS))
_TOKEN = re.compile(rf"(?:(?:{_NAME})|(?P<same>같은\s*(?:법|영|훈령|규칙)))?\s*제\s*(?P<n>\d+)\s*조(?P<sub>의\s*\d+)?(?!\s*서식)")


def find(text: str) -> list[str]:
    """문장에 나온 조문 ID(문서ID:제N조[의M]) 목록, 나온 순서·중복 없이. 자료에 있는지는 확인하지 않는다."""
    out: list[str] = []
    last: str | None = None
    for m in _TOKEN.finditer(text or ""):
        doc = next((_DOCS[i][1] for i in range(len(_DOCS)) if m.group(f"d{i}")), None)
        if doc is None and m.group("same"):
            doc = last  # '같은 법 제25조': 앞서 밝힌 법령
        if doc is None:
            continue
        last = doc
        loc = f"제{m.group('n')}조" + (re.sub(r"\s+", "", m.group("sub")) if m.group("sub") else "")
        aid = f"{doc}:{loc}"
        if aid not in out:
            out.append(aid)
    return out


def places(text: str) -> list[str]:
    """문장이 말하는 자리를 항까지('징계령 제9조제1항' → 'DEC_MDD:제9조①'). 항을 말하지 않으면 조문."""
    out: list[str] = []
    last = None
    for m in _TOKEN.finditer(text or ""):
        doc = next((_DOCS[i][1] for i in range(len(_DOCS)) if m.group(f"d{i}")), None) or (last if m.group("same") else None)
        if doc is None:
            continue
        last = doc
        after = re.match(r"\s*제\s*(\d+)\s*항|\s*([①-⑳])", text[m.end():])
        unit = (after.group(2) or chr(0x245F + int(after.group(1)))) if after and int(after.group(1) or 1) <= 20 else ""
        out.append(f"{doc}:{knowledge.locator(m.group('n'), re.sub(r'[의\s]', '', m.group('sub') or '') or None)}{unit}")
    return list(dict.fromkeys(out))


def refs(db, *texts: str) -> list[dict]:
    """여러 문장의 조문 표기를 자료 패키지 조문으로(있는 것만). [{'id','document_name','article_locator','title'}]"""
    ids: list[str] = []
    for t in texts:
        for i in find(t or ""):
            if i not in ids:
                ids.append(i)
    out = []
    for i in ids:
        r = db.q1("SELECT id, document_name, article_locator, title FROM source_articles WHERE id = ?", (knowledge.current_id(db, i),))
        if r:
            out.append({"id": r["id"], "document_name": r["document_name"], "article_locator": r["article_locator"], "title": r["title"]})
    return out
