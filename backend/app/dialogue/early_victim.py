"""3단계 피해자 의사 읽기."""
from __future__ import annotations

import re

from . import shape as SH
from .polarity import V_ANCHORS, _ADV_RESULT, _ALL_NO, _STATE_WORD, _TOLD, _hard_but, _pol, _statement_pol, anchored, neg


# 권리를 알렸다는 말의 내용: '…ㄹ 수 있다고/있다는 것·점을', '…에 대해(서는)', '…권·권리·기회를' 바로 뒤(두 낱말 안)에 알렸다는 서술어.
# 그 마디의 주제 낱말(진술·일정 안내·결과 통보)은 알려 준 권리의 내용이지 피해자의 희망이 아니다(희망은 '하겠다고·원한다고').
_RIGHT_CONTENT = re.compile(r"(?:수\s*있(?:다고|다는\s*(?:것|점|건|걸|사실)\S{0,2}|음을)(?:는|도)?|에\s*(?:대해|대하여|관해|관하여)(?:서)?(?:는|도)?"
                            r"|(?:권리|권|기회)(?:이|가|은|는|을|를|도)?)\s*(?:[^\s,.]+\s+){0,2}?$")
_CAN_AND = re.compile(r"수\s*있(?:고|으며)(?:요)?[\s,]*$")


def _told_content(clause: str) -> tuple[str, str] | None:
    """알려 준 권리의 내용을 말한 마디면 (알렸다는 서술어까지, 그 뒤의 말) — '진술할 수 있다고 알려 줬는데 / 진술은 안 하겠대요'.
    아니면 None."""
    t = SH.norm(clause)
    for m in _TOLD.finditer(t):
        if _RIGHT_CONTENT.search(t[: m.start()]):
            cut = re.match(r"\S*", t[m.end():]).end() + m.end()   # 서술어의 끝맺음('…줬는데', '…했지만')까지
            return t[:cut], t[cut:].strip()
    return None


def _told_split(sent: str) -> list[tuple[str, bool]]:
    """문장을 마디로: (마디, 알려 준 권리의 내용인가)."""
    cls: list[tuple[str, bool]] = []        # (마디, 알려 준 권리의 내용인가)
    for c in SH.clauses(sent, commas=True):
        tc = _told_content(c)
        if tc is None:
            cls.append((c, False))
            continue
        cls.append((tc[0], True))
        if tc[1]:
            cls.append((tc[1], False))      # 알렸다는 말 뒤에 이어진 말은 따로 읽는다('…알려 줬고 진술은 원한다고 했어요')
    for i in range(len(cls) - 2, -1, -1):   # '진술할 수 있고 … 신청할 수 있다고 알려 줬는데': 나란히 이은 앞 마디도 내용이다
        if cls[i + 1][1] and not cls[i][1] and _CAN_AND.search(SH.norm(cls[i][0])):
            cls[i] = (cls[i][0], True)
    return cls


class _Prefs:
    """피해자 의사를 마디마다 읽으며 모은다."""

    def __init__(self):
        self.got: dict[str, str] = {}
        self.carry: list[str] = []   # 앞 문장이 '확인만 했다'고 한 주제
        self.firm = False            # '진술'을 말한 마디로 진술 의사를 정했는가: 출석·참석만 말한 마디가 뒤집지 않는다
        self.new_sentence()

    def new_sentence(self) -> None:
        self.pend: list[str] = []
        self.soft: list[str] = []    # '어렵지만'으로 끝난 조각의 주제: 바로 뒤 마디가 서술어만 말하면 그 뜻으로 바꾼다
        self.said_pred = self.seen = False

    def put(self, keys: list[str], p: str, seg: str | None = None) -> None:
        for a in keys:
            if a == "statement" and seg is not None:
                named = bool(_STATE_WORD.search(seg))
                if self.firm and not named:
                    continue   # '진술은 하고 싶은데 출석은 어렵대요': 진술할 뜻은 그대로다
                self.firm = self.firm or named
            self.got[a] = p

    def told(self, cl: str) -> None:
        """권리를 알렸다는 말."""
        if _TOLD.search(SH.norm(cl)):
            self.got["rights"] = "no" if neg(cl) else "yes"

    def predicate_only(self, cl: str) -> None:
        """주제 낱말이 없는 마디: 앞에서 말한 주제의 서술어일 수 있다."""
        p = _pol(cl)
        if (self.pend or self.carry or self.soft) and p in ("yes", "no", "unknown"):
            self.put(self.soft, p)
            self.put(self.pend + self.carry, p)
            self.pend, self.carry, self.soft, self.said_pred = [], [], [], True
        elif "rights" not in self.got:
            self.told(cl)

    def topic(self, k: str, seg: str) -> None:
        """주제 낱말이 든 조각 하나."""
        if k == "rights":
            self.pend = []   # '개최일시 안내 신청 권리'의 앞말은 권리를 꾸미는 말이다
        p = _statement_pol(seg) if k == "statement" else _pol(seg)
        if p == "check":
            self.carry += [a for a in self.pend + [k] if a not in self.carry]
            self.pend = []
        elif p is None:
            self.pend.append(k)
        else:
            self.put(self.pend, p)
            self.put([k], p, seg)
            self.soft = [k] if p == "no" and _hard_but(seg) else []
            self.pend, self.said_pred = [], True
            self.carry = [a for a in self.carry if a != k]

    def clause(self, cl: str) -> None:
        segs = anchored(cl, V_ANCHORS)
        if all(k is None for k, _ in segs):
            self.predicate_only(cl)
            return
        self.seen, self.soft = True, []
        for k, seg in segs:
            if k is not None:
                self.topic(k, seg)

    def sentence(self, sent: str) -> None:
        self.new_sentence()
        for cl, content in _told_split(sent):
            if content:
                self.told(cl)
                self.pend = []
            else:
                self.clause(cl)
        if self.pend and self.seen and not self.said_pred and not self.carry:
            self.put(self.pend, "yes")   # 문장에 서술어가 없다: 바라는 것을 이름만 말한 답('결과 통보만요')


def victim_prefs(text: str) -> dict[str, str]:
    """말에서 읽은 것만: {'rights'|'statement'|'schedule'|'result': 'yes'|'no'|'unknown'}."""
    text = _ADV_RESULT.sub(lambda m: m.group(1) + "  ", text or "")
    prefs = _Prefs()
    for sent in SH.sentences(text):
        prefs.sentence(sent)
    got = prefs.got
    # 모두를 가리키는 말('아무것도·전부·둘 다')이 있을 때만 세 의사를 함께 적는다. 주제 낱말 없이 '원치 않는다'고만 한 말은
    # 무엇을 바라지 않는지 알 수 없어 적지 않고 다시 묻는다(2026-12-07 2차 점검)
    if not any(k in got for k in ("statement", "schedule", "result")) and _ALL_NO.search(SH.norm(text or "")):
        got.update({"statement": "no", "schedule": "no", "result": "no"})
    return got
