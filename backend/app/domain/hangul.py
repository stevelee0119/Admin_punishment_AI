"""한글 음절 계산(받침·모음)과 받침에 따른 조사 고르기. 글자 번호 계산은 여기에만 둔다."""
from __future__ import annotations

_FIRST, _COUNT = 0xAC00, 11172
NIEUN, RIEUL, MIEUM, BIEUP, SSANG_SIOT = 4, 8, 16, 17, 20  # 받침 번호(없음 0)


def jamo(ch: str) -> tuple[int, int, int] | None:
    """음절 → (첫소리, 가운뎃소리, 받침) 번호. 한글 음절이 아니면 None."""
    c = ord(ch) - _FIRST if ch else -1
    return (c // 588, (c // 28) % 21, c % 28) if 0 <= c < _COUNT else None


def syllable(lead: int, vowel: int, tail: int = 0) -> str:
    return chr(_FIRST + lead * 588 + vowel * 28 + tail)


def jong(ch: str) -> int:
    """받침 번호(받침 없으면 0, 한글 음절이 아니면 -1)."""
    j = jamo(ch)
    return j[2] if j else -1


def closed(word: str | None) -> bool:
    """마지막 글자가 받침 있는 한글 음절인가."""
    return jong((word or "")[-1:]) > 0


def particle(word: str | None, pair: str) -> str:
    """받침에 맞는 조사만: particle('진술서', '은/는') → '는'. 한글로 끝나지 않으면 뒤엣것."""
    after_closed, after_open = pair.split("/")
    return after_closed if closed(word) else after_open


def past_daga(text: str) -> bool:
    """'…갔다가'처럼 지난 일(받침 ㅆ) + 이음 어미 '-다가'로 끝나는가."""
    return len(text) > 2 and text.endswith("다가") and jong(text[-3]) == SSANG_SIOT
