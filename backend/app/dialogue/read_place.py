"""행위 글에서 장소 읽기."""
from __future__ import annotations

import re

from ..domain.hangul import jong
from ..domain import ranks as _ranks
from . import morph as M
from .engine_base import _TIMEWORD
from .engine_ctx import _LOCATOR


_PLACE_STOP = r"(?:을|를|이|가|은|는|에게|한테|께|로|와|과|고|며|서|게|도|만|에|하여|해서|없이)$"
_LOC_DATE = re.compile(r"(?<![\d.])\d{1,2}\s*\.\s*\d{1,2}\s*\.(?!\s*\d+\s*(?:[a-zA-Z가-힣%]))|\d{1,2}\s*월\s*\d{1,2}\s*일")


def _clause_start(before: str) -> bool:
    """앞말이 없거나, 쉼표·마침표로 끝났거나, 지난 일 서술의 이음꼴(받침 ㅆ + 고·으며·는데)로 끝났는가 — 새 마디의 첫머리."""
    b = before.rstrip()
    if not b or b[-1] in ",.!?":
        return True
    w = b.split()[-1]
    mm = re.search(r"([가-힣])(?:고|으며|는데)$", w)
    return bool(mm) and jong(mm.group(1)) == 20  # 받침 ㅆ('때렸고·했으며' — '창고·하고'는 아님)


def _loc_by_morph(text: str, end: int) -> str | None:
    """형태소 분석: 조사·어미 없이 이어진 체언까지가 장소 이름('서울 용산구 ○○ 호텔 3층 세미나실', 2026-12-26). 확신이 없으면 None."""
    at = M.place_start(text, end)
    if at is None:
        return None
    words = text[at:end].split()
    while len(words) > 1 and _TIMEWORD.match(words[0]):
        words = words[1:]
    if _TIMEWORD.match(words[0]) or any(re.fullmatch(_ranks.BARE, w) for w in words):
        return None
    return " ".join(words)


def _widen_name(text: str, start: int, toks: list[str]) -> list[str]:
    """'부대 자체 조사에서' — 조사 없이 이어진 앞 이름도 장소 이름의 일부다(두 낱말만 떼면 '부대'가 홀로 남음, 2026-12-12).
    앞 이름 바로 앞이 문장 첫머리·날짜·때 낱말·조사가 붙은 말일 때만(이름 묶음의 시작이 뚜렷할 때만) 넓힌다."""
    before = text[:start].split()
    edge = lambda w: bool(re.fullmatch(r"[\d.\-/:~]+", w) or _TIMEWORD.match(w) or re.search(_PLACE_STOP, w))  # noqa: E731
    name = lambda w: bool(re.fullmatch(r"[가-힣A-Za-z0-9]+", w)) and not edge(w) and not re.match(r"\d+[A-Za-z%]", w)  # noqa: E731
    for k in (1, 2):
        if len(before) >= k and all(name(w) for w in before[-k:]) and (len(before) == k or edge(before[-k - 1])):
            return before[-k:] + toks
    return toks


def _loc(text: str) -> str | None:
    """'어제 생활관에서' → '생활관'(때를 나타내는 말은 장소가 아님)."""
    dates = list(_LOC_DATE.finditer(text))
    if len(dates) > 1:  # 둘째 날짜 뒤 마디('… 11. 18. 부대 자체 조사에서 적발됨')는 행위 장소가 아니다(2026-12-12)
        text = text[: dates[1].start()]
    m = next((x for x in re.finditer(r"(\S+(?:\s\S+)?)에서\s", text) if not (M.on("c") and M.quoted(text, x.end(1)))), None)
    if not m:
        return None
    if M.on("c"):
        named = _loc_by_morph(text, m.end(1))
        if named:
            return named
    toks = [t for t in m.group(1).split() if not _TIMEWORD.match(t) and not re.fullmatch(r"[\d.\-/:~]+", t)]
    words = m.group(1).split()
    if len(words) == 2 and re.search(r"(?:은|는|던)$", words[0]):
        # 꾸미는 말('…않은 상태에서', '…근무하던 초소에서') 뒤의 '…에서'는 앞말과 한 마디라 장소만 떼면 문장이 깨진다 —
        # 꾸밈인지 주제어('피해자는')인지 꼴로 가를 수 없으므로 규칙은 정하지 않는다(위와 같음).
        return None
    while len(toks) > 1 and re.search(r"(?:을|를|이|가|은|는|에게|한테|께|로|으로)$", toks[0]):  # 와·과는 부서 이름 끝(인사기획과)과 겹쳐 보지 않는다
        toks = toks[1:]  # '트럭을 영내에서' → '영내'(조사가 붙은 앞 낱말은 장소를 꾸미는 말이 아님)
    if len(toks) == 2 and len(toks[0]) == 1 and toks == words and _clause_start(text[: m.start()]):
        # 끝난 마디(‘…때렸고’·쉼표·문장 첫머리) 바로 뒤의 한 글자 말은 장소 이름이 아니라 이음말이다
        # ('…때렸고 또 행정반에서' → '또 행정반'으로 적히던 것, 2026-12-15 사용자 요청). '부대 앞 카페'처럼 명사 뒤의 '앞'은 그대로
        toks = toks[1:]
    if len(toks) == 2 and toks == words:
        toks = _widen_name(text, m.start(), toks)
    return " ".join(toks) or None


def _act_place(text: str) -> str | None:
    """행위가 일어난 장소. '…에서'가 행위한 곳인지 떠난 곳·상태인지는 AI가 문맥으로 고르고(dialogue/where),
    AI가 없거나 답이 검사에 걸리면 규칙(_loc)을 쓴다."""
    ask = _LOCATOR.get()
    if ask is None or "에서" not in text:
        return _loc(text)
    took, place = ask(text)
    return place if took else _loc(text)
