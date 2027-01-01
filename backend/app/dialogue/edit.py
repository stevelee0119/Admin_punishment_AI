"""말로 고치기·지우기(사용자 점검 2026-11-30 ⑤). 모든 단계 공통.

- ‘장소를 3생활관으로 바꿔 줘’, ‘계급을 병장으로 변경해 주세요’ → 그 칸을 새 값으로(이전 값은 이력에 남음)
- ‘장소는 지워 주세요’ → 그 칸을 비움(말로 ‘취소해 주세요’ 하면 되돌림)
- ‘두 번째 일은 삭제해 줘’ → 그 행위를 보관 처리(사건 기록에서 빠짐, 되돌리기 가능)
항목 이름은 서식 칸 이름(fields.FIELDS의 label)과 자주 쓰는 말(이름·일시·피해자 등)로 찾는다. 찾지 못하면 아무것도 바꾸지 않는다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..domain import fields as F
from . import shape as SH

_END = r"\s*(?:좀\s*)?(?:줘요?|주세요|줄래요?|주실래요?|주시겠어요|주십시오)?\s*[.!?~]?\s*$"
_NTH = r"(?:(첫|두|세|네|다섯|\d)\s*번째\s*(?:일|행위)\s*(?:의|에서)?\s*)?"
_SET = re.compile(rf"^\s*{_NTH}(.+?)\s*(?:을|를|은|는|이|가)\s+(.+?)\s*(?:으로|로)\s*(?:바꿔|바꾸어|변경해|수정해|고쳐){_END}")
_CLEAR = re.compile(rf"^\s*{_NTH}(.+?)\s*(?:을|를|은|는)?\s*(?:지워|삭제해|빼|없애|비워){_END}")
_DROP_ACT = re.compile(rf"^\s*(첫|두|세|네|다섯|\d)\s*번째\s*(?:일|행위)\s*(?:은|는|을|를)?\s*(?:지워|삭제해|빼|없애){_END}")
_ORD = {"첫": 1, "두": 2, "세": 3, "네": 4, "다섯": 5}

# 자주 쓰는 말 → (범위, 칸). 'when'은 행위 일시(여러 칸)를 뜻한다.
ALIAS = {"이름": ("subject", "name"), "성명": ("subject", "name"), "소속": ("subject", "unit"), "계급": ("subject", "rank"),
         "직책": ("subject", "position"), "군번": ("subject", "service_number"),
         "일시": ("act", "when"), "날짜": ("act", "when"), "시간": ("act", "when"), "행위 일시": ("act", "when"),
         "장소": ("act", "location"), "상대방": ("act", "target"), "피해자": ("act", "target"),
         "경위": ("act", "circumstance"), "이유": ("act", "circumstance"), "횟수": ("act", "count_text"),
         "내용": ("act", "specific"), "혐의사실 문장": ("act", "act_sentence"), "혐의사실": ("act", "act_sentence"),
         "행위 문장": ("act", "act_sentence"), "징계권자": ("case", "authority_title"), "징계위원회": ("case", "committee_name"), "부위": ("act", "body_part"), "행동": ("act", "specific"), "한 말": ("act", "specific"), "행위 내용": ("act", "specific"), "적법성심사 회신": ("case", "legality_reply"), "적법성심사 의견": ("case", "legality_reply")}
_ACT_SLOT = {"when": "when", "location": "location", "target": "target", "circumstance": "circumstance",
             "count_text": "count", "specific": "specific"}


@dataclass
class Command:
    kind: str            # set | clear | drop_act | swap(행위 문장 속 구절: label=옛 구절, value=새 구절)
    scope: str = ""      # subject | case | act
    key: str = ""
    label: str = ""
    value: str = ""
    nth: int | None = None
    ftype: str = "text"


def _nth(g: str | None) -> int | None:
    if not g:
        return None
    return int(g) if g.isdigit() else _ORD.get(g)


def _elsewhere(w: str) -> bool:
    """제 이름이 따로 있는 항목인가: '위원회 장소'는 '장소'(비위 장소)가 아니다(2027-01-01). '2생활관이라는 장소'는 '장소'다."""
    sq = re.sub(r"\s+", "", w)
    return any(sq.endswith(n) for n in F.called() if len(n) > 2)


def find_field(word: str, step: int) -> tuple[str, str, str, str] | None:
    """(scope, key, label, type) — 같은 단계의 칸을 먼저 찾는다."""
    w = re.sub(r"\s+", " ", word.strip())
    if w in ALIAS:
        scope, key = ALIAS[w]
        if key == "when":
            return scope, key, "일시", "when"
        spec = F.FIELDS.get(f"{scope}/{key}")
        return scope, key, spec.label if spec else w, spec.type if spec else "text"
    cands = [s for s in F.FIELDS.values() if s.scope in ("subject", "case", "act") and s.type in ("text", "date", "datetime")
             and (s.label == w or w in s.label or (not _elsewhere(w) and s.label in w))]
    if not cands:
        return None
    cands.sort(key=lambda s: (s.label != w, s.step != step, len(s.label)))
    s = cands[0]
    return s.scope, s.key, s.label, s.type


_LABELS = {s.label for s in F.FIELDS.values()}
_LABEL_END = re.compile(r"(?:을|를|은|는|이|가)\s+")


def _split_at_label(head: str, rest: str, value: str) -> tuple[str, str]:
    """'○○을 △△로'의 (항목, 새 값). 칸 이름 속 글자를 조사로 읽어 끊었으면('찾아오|는 방법을 …', '남|은 절차를 …')
    칸 이름과 글자까지 같은 자리에서 다시 끊는다. 그런 자리가 없으면 처음 끊은 그대로."""
    whole = head + rest
    for m in _LABEL_END.finditer(whole):
        if whole[:m.start()].strip() in _LABELS and m.end() < len(whole):
            return whole[:m.start()].strip(), whole[m.end():]
    return head, value


def parse(text: str, step: int) -> Command | None:
    t = (text or "").strip()
    if len(t) > 120:
        return None
    m = _DROP_ACT.match(t)
    if m:
        return Command("drop_act", "act", nth=_nth(m.group(1)), label="일")
    m = _SET.match(t)
    if m and len(SH.sentences(t)) > 1:  # 문장이 둘 이상이면 고치기 한 마디가 아니다('건명은 1번이요. 그런데 …로 바꿔 주세요').
        return None                      # 날짜의 마침표('2026. 11. 4.')는 문장 끝이 아니다(shape.sentences)
    if m:
        label, value = _split_at_label(m.group(2), t[m.end(2):m.end(3)], m.group(3))
        f = find_field(label, step)
        if f:
            return Command("set", f[0], f[1], f[2], value.strip(" ‘’'\""), _nth(m.group(1)), f[3])
        # 칸 이름이 아니면 혐의사실 문장 속 구절 바꾸기('‘소령 김한솔’을 ‘중령 정민영, 소령 김한솔’로 바꿔줘', 2026-12-13 사용자 점검).
        # 바꿀 구절이 행위 기록에 글자 그대로 있을 때만 바꾼다(engine._edit).
        old, new = m.group(2).strip(" ‘’'\"“”"), m.group(3).strip(" ‘’'\"“”")
        quoted = re.match(r"\s*[‘'\"“]", m.group(2)) is not None  # 한 글자 구절('뺨')은 따옴표로 짚었을 때만(다른 낱말 속 글자와 섞이지 않게)
        if (len(old) >= 2 or (len(old) == 1 and quoted)) and new and old != new:
            return Command("swap", "act", "", old, new, _nth(m.group(1)))
        return None
    m = _CLEAR.match(t)
    if m:
        f = find_field(m.group(2), step)
        if f:
            return Command("clear", f[0], f[1], f[2], nth=_nth(m.group(1)), ftype=f[3])
    return None
