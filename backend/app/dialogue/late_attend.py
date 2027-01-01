"""6단계 출석·변호인·인정 여부."""
from __future__ import annotations

import re

from ..services.allegation import josa
from .late_members import _JOIN_SPLIT
from . import polarity


# ---- 6단계 출석·변호인(2026-12-11 사용자 점검) ----
# 의결서 '당사자 및 본인 참여여부': 변호인이 없으면 '징계심의대상자 본인이 출석하였음.', 있으면 성명까지 '징계심의대상자 및 변호인 ○○○이 출석함.'
_COUNSEL = re.compile(r"변호인|변호사|조력인|대리인")
_NOT_ATTEND = re.compile(r"불\s*출석|불참|결석|(?:출석|참석)\s*(?:하지|안|않|못)|(?:안|못)\s*(?:나왔|나오|왔|와|출석|참석)|나오지\s*(?:않|못)")
_ATTEND = re.compile(r"출석|참석|나왔|나와|참여")
_SELF = re.compile(r"본인|대상자|당사자")
_NAME_TAIL = r"(?:\s*(?:변호사|씨|님))?(?:(?:이었|였)(?:어요|습니다|음|다)?|이에요|예요|입니다|이고|이며|이|가|와|과|도|은|는)?(?=[\s,.!]|$)"
_COUNSEL_NAME = re.compile(r"(?:변호인|조력인|대리인)\s*(?:은|는|이|으로|로|:)?\s*([가-힣]{2,4}?)" + _NAME_TAIL + r"|([가-힣]{2,4})\s*변호사")
_ADMIT_VERB = re.compile(r"(?:인정|부인|시인|자백|부정)(?:함|하였음|했음|하지\s*않음|하지\s*않았음)")


def admission_object(sentence: str) -> str:
    """'징계심의대상자는 모두 인정함.' → '징계심의대상자는 징계심의대상사실을 모두 인정함.' — 무엇을 인정했는지 드러나게
    (2026-12-11 사용자 점검). 첫 문장에 인정·부인 서술어가 있고 그 앞에 무엇을 가리키는 말(…을/를/은/는/이/가/도)이 없을 때만 넣는다
    ('모두·일부만'처럼 정도만 말한 경우)."""
    head = "징계심의대상자는 "
    if not sentence.startswith(head):
        return sentence
    first, dot, rest = sentence[len(head):].partition(".")
    m = _ADMIT_VERB.search(first)
    if not m or re.search(r"[가-힣](?:을|를|은|는|이|가|도)(?:\s|$)", first[: m.start()]):  # '폭행 사실은 인정함'은 무엇을 말함
        return sentence
    return f"{head}징계심의대상사실을 {first}{dot}{rest}"


def counsel_name(text: str) -> str | None:
    """'변호인 김철수', '변호인은 김철수였어요', '김철수 변호사' → '김철수'. 서술어('없었어요')는 이름이 아니다."""
    for m in _COUNSEL_NAME.finditer(text or ""):
        name = m.group(1) or m.group(2)
        if name and not re.search(r"[요다음함어았었였]$", name) and not _COUNSEL.search(name) and name not in ("본인", "대상자", "징계심의"):
            return name
    return None


def participation_parts(text: str) -> tuple[bool | None, bool, str | None]:
    """(대상자 출석 여부 또는 None, 변호인이 있었나, 변호인 성명). 마디마다 본다('본인이 출석했고 변호인은 없었어요')."""
    clauses = [c for c in _JOIN_SPLIT.split(text or "") if c.strip()]
    attended, counsel = None, False
    for c in clauses:
        if _COUNSEL.search(c):
            counsel = counsel or not polarity.neg(c)
            if _SELF.search(c) and _ATTEND.search(c):  # '대상자와 변호인 홍길동이 출석했어요' — 한 마디에 둘 다
                attended = not _NOT_ATTEND.search(c)
        elif _NOT_ATTEND.search(c):
            attended = False
        elif _ATTEND.search(c) and not polarity.neg(c):
            attended = True
    return attended, counsel, (counsel_name(text) if counsel else None)


def participation_other(text: str) -> bool:
    """출석·변호인 말고 다른 내용을 말한 마디가 있나('중대장이 도움을 줬습니다', '소대장이 같이 왔어요').
    있으면 정해진 문장으로 바꾸지 않고 말한 내용을 기록체로 남긴다(2026-12-12: 12-11 출석란 문장에서 도움 준 사람이 빠지던 퇴보)."""
    clauses = [c for c in _JOIN_SPLIT.split(text or "") if c.strip()]
    return any(re.search(r"[가-힣]{2}", c) and not re.search(r"\d", c) and not (_COUNSEL.search(c) or _ATTEND.search(c) or _NOT_ATTEND.search(c) or _SELF.search(c))
               for c in clauses)


def participation_text(attended: bool, name: str | None) -> str:
    if not attended:
        return "징계심의대상자는 출석하지 않았음."
    if name:
        return f"징계심의대상자 및 변호인 {josa(name, '이/가')} 출석함."
    return "징계심의대상자 본인이 출석하였음."
