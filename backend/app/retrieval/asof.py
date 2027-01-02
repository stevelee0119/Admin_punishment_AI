"""어느 날의 글을 따를 것인가: 징계사유·양정·시효처럼 행위를 평가하는 조문은 행위한 날의 글, 절차 조문은 지금 시행 중인 글(사용자 결정 2027-01-02).

근거: 행정기본법 제14조제3항(위반 행위의 성립과 제재처분은 특별한 규정이 없으면 행위 당시의 법령등), 대법원 1994. 12. 13. 선고 94다27960
(징계사유가 있는지는 행위 당시의 규정, 징계 절차는 징계할 때 시행 중인 규정). 부칙이 적용 시점을 따로 정했으면 그것이 먼저다 —
부칙 원문은 자료를 만들 때 조문마다 붙인다(scripts/law_changes.py). 같은 조 단서(행위 뒤 기준이 가벼워진 경우)는 프로그램이 판단하지 않고 알린다.
"""
from __future__ import annotations

import re
from datetime import date

from ..domain.util import loads
from .passages import in_force

# 행위를 평가하는 조문: 의무, 징계사유·징계부가금 대상·징계의 종류·시효, 양정과 감경·유예 제한, 처리기준과 그 별표
BY_ACT: dict[str, str] = {
    "LAW_MSB": r"제(2\d|3[0-4])조(의\d+)?",
    "LAW_RTA": r"제44조",
    "LAW_MPA": r"제(56조|56조의2|57조|60조의3)",
    "DEC_MDD": r"제(13조의2|20조|21조)",
    "RUL_MDD": r"제[23]조|별표.+",
    "ADM_3084": r"제([7-9]|1[0-3]|22|3[1-3]|45|46)조|별표([1-8](의\d+)?|14)",
}


def by_act(article_id: str) -> bool:
    doc, _, loc = article_id.partition(":")
    return doc in BY_ACT and re.fullmatch(BY_ACT[doc], loc.split("@")[0]) is not None


# '시행 당시 징계절차가 진행 중인 사람부터', '시행 전 징계사유가 발생하여 … 사람에게도': 행위가 앞서도 새 글을 쓰라고 정한 부칙
_EVEN_BEFORE = re.compile(r"(?:진행\s*중인\s*(?:사람|경우)부터|에게도)\s*적용한다")
# 부칙이 시행일과 다른 날을 직접 적은 꼴: '2024. 7. 2. 이후 징계사유가 발생한 경우부터 적용', '2024. 12. 3. 이전에 … 종전의 규정에 따른다'
_DATED = re.compile(r"(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})\.\s*(이후|이전|전)[^.]*(경우부터\s*적용한다|종전의\s*규정)")


def _history(r) -> dict:
    return loads(r["history_json"]) if r["history_json"] else {}


def _sentence_reaches(text: str, act_day: str) -> bool:
    if _EVEN_BEFORE.search(text):
        return True
    m = _DATED.search(text)
    if not m:
        return False
    day, edge = f"{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}", m[4]
    return act_day > day if edge == "이전" else act_day >= day


def _reaches(change: dict, act_day: str) -> bool:
    """이 개정이 시행 전의 그 행위에도 적용된다고 부칙이 정했는가. 모든 문장이 그럴 때만 — 일부 항·호만이면 화면이 부칙을 보이고 사람이 가린다."""
    text = " ".join(x["text"] for x in change["rules"])
    sentences = [x for x in re.split(r"(?<=다\.)\s", text) if x.strip()]
    return bool(sentences) and all(_sentence_reaches(x, act_day) for x in sentences)


def _later(h: dict, act_day: str, today: str) -> list[dict]:
    """행위 뒤에 시행된 개정(오래된 것부터)."""
    return sorted((c for c in h.get("changes", []) if c["effective"] and act_day < c["effective"] <= today), key=lambda c: c["effective"])


def text_day(r, act_day: str | None) -> str:
    """이 조문을 어느 날의 글로 볼 것인가. 행위일을 모르거나 절차 조문이면 오늘."""
    today = date.today().isoformat()
    if not act_day or not by_act(r["id"]):
        return today
    h = _history(r)
    pushed = [c["effective"] for c in _later(h, act_day, today) if _reaches(c, act_day)]
    # 아는 첫날보다 앞선 글은 자료에 없다: 가장 이른 글을 보이고 note가 밝힌다
    return min(max([act_day, h.get("since") or act_day, *pushed]), today)


def note(db, r, act_day: str | None) -> dict | None:
    """이 근거 조문이 행위 당시의 글인지: {"state", "from", "to", "rules"…}. 화면 문구는 웹(AsOfNote.tsx)에 있다.
    state: same(행위 때도 지금과 같은 글) · old(행위 당시 글) · new(행위 뒤 바뀌었으나 부칙이 새 글을 쓰라고 정함) · unknown(행위 때 글이 자료에 없음). 보인 글이 그 뒤 또 바뀌었으면 now에 지금 글."""
    if not act_day or not by_act(r["id"]):
        return None
    h, today = _history(r), date.today().isoformat()
    later = _later(h, act_day, today)
    out = {"act_day": act_day, "from": r["effective_from"], "to": r["effective_to"],
           "rules": [{"law": c["law"], "effective": c["effective"], **x} for c in later for x in c["rules"]]}
    if h.get("since") and act_day < h["since"] and not any(_reaches(c, act_day) for c in later):
        return {**out, "state": "unknown", "since": h["since"]}
    if r["effective_to"] and r["effective_to"] < today:
        now = db.q1("SELECT id FROM source_articles WHERE doc_id = ? AND article_locator = ? AND (effective_from IS NULL OR effective_from <= ?) "
                    "AND (effective_to IS NULL OR effective_to >= ?)", (r["doc_id"], r["article_locator"], today, today))
        out["now"] = now["id"] if now else None
    moved = any(_reaches(c, act_day) for c in later)
    return {**out, "state": "new" if moved else "old" if "now" in out else "same"}


def pick(db, article_id: str, act_day: str | None) -> str:
    """그 조문의 여러 판 가운데 이 행위일에 볼 판의 id. 절차 조문·행위일 모름이면 지금 시행 중인 판."""
    base = article_id.split("@")[0].rsplit(":", 1)
    rows = db.q("SELECT * FROM source_articles WHERE doc_id = ? AND article_locator = ?", tuple(base)) if len(base) == 2 else []
    return next((r["id"] for r in rows if in_force(r, text_day(r, act_day))), article_id)


def add_others(db, sources: list[dict], days: list[str]) -> None:
    """행위가 여러 날이면, 다른 행위일에 볼 글이 이 근거와 다른 것을 as_of.others에 적는다."""
    for s in sources:
        if "as_of" in s:
            ids = {d: pick(db, s["id"], d) for d in days}
            if others := [{"act_day": d, "id": i} for d, i in ids.items() if i != s["id"]]:
                s["as_of"]["others"] = others
